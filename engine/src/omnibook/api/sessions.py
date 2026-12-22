"""Revocable sessions and rotating opaque refresh credentials."""

import hashlib
import re
import secrets
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from ..auth import check_login
from ..db import models as m
from ..db.session import Principal, transaction, valid_identity, validate_runtime_connection
from .schemas.auth import AccessToken
from .settings import Settings
from .tokens import TokenManager


def secret_digest(value: str, kind: str) -> str:
    if not re.fullmatch(re.escape(kind) + r"\.[A-Za-z0-9_-]{43}", value):
        raise PermissionError("Invalid or expired credential")
    return hashlib.sha256(value.encode()).hexdigest()


def new_secret(kind: str) -> tuple[str, str]:
    raw = kind + "." + secrets.token_urlsafe(32)
    return raw, secret_digest(raw, kind)


@contextmanager
def authentication_connection(engine: Engine):
    with engine.begin() as connection:
        validate_runtime_connection(connection)
        connection.execute(
            text("SET LOCAL statement_timeout='5000'; SET LOCAL lock_timeout='3000'")
        )
        yield connection


class SessionManager:
    def __init__(self, engine: Engine, tokens: TokenManager, settings: Settings):
        self.engine, self.tokens, self.settings = engine, tokens, settings

    def start(self, session: Session, identity: Principal) -> AccessToken:
        if (
            session.scalar(select(m.Tenants.status).where(m.Tenants.id == identity.tenant_id))
            != "ACTIVE"
        ):
            raise PermissionError("Inactive business")
        refresh, digest = new_secret("refresh")
        identifier = uuid.uuid4()
        session.add(
            m.AuthSessions(
                id=uuid.uuid4(),
                tenant_id=identity.tenant_id,
                user_id=identity.user_id,
                access_jti=identifier,
                refresh_hash=digest,
                expires_at=datetime.now(timezone.utc)
                + timedelta(seconds=self.settings.session_seconds),
            )
        )
        session.flush()
        return AccessToken(
            access_token=self.tokens.issue(identity, identifier=identifier),
            expires_in=self.settings.access_token_seconds,
            refresh_token=refresh,
        )

    def create(self, identity: Principal) -> AccessToken:
        with transaction(self.engine, identity) as session:
            result = self.start(session, identity)
        return result

    def login(self, tenant_id: int, login: str, password: str) -> AccessToken:
        if not valid_identity(tenant_id):
            raise PermissionError("Invalid credentials or membership")
        with authentication_connection(self.engine) as connection:
            identifier, snapshot = check_login(connection, login, password)
            if not connection.scalar(
                text("SELECT omnibook.auth_login_guard(:t,:u,:snapshot)"),
                {"t": tenant_id, "u": identifier, "snapshot": snapshot},
            ):
                raise PermissionError("Invalid credentials or membership")
            identity = Principal(tenant_id, identifier)
            connection.execute(
                text(
                    "SELECT set_config('omnibook.tenant_id',:t,true),set_config('omnibook.user_id',:u,true)"
                ),
                {"t": str(tenant_id), "u": str(identifier)},
            )
            with Session(bind=connection) as session:
                result = self.start(session, identity)
        return result

    def check_access(self, identity: Principal, identifier: uuid.UUID) -> uuid.UUID | None:
        with transaction(self.engine, identity) as session:
            if (
                session.scalar(select(m.Tenants.status).where(m.Tenants.id == identity.tenant_id))
                != "ACTIVE"
            ):
                raise PermissionError("Inactive business")
            return session.scalar(
                select(m.AuthSessions.id).where(
                    m.AuthSessions.access_jti == identifier,
                    m.AuthSessions.expires_at > func.now(),
                    m.AuthSessions.revoked_at.is_(None),
                )
            )

    def refresh(self, credential: str) -> AccessToken:
        digest = secret_digest(credential, "refresh")
        replacement, replacement_digest = new_secret("refresh")
        identifier = uuid.uuid4()
        result = None
        with authentication_connection(self.engine) as connection:
            record = (
                connection.execute(
                    text("SELECT * FROM omnibook.auth_rotate_refresh(:old,:new,:jti)"),
                    {"old": digest, "new": replacement_digest, "jti": identifier},
                )
                .mappings()
                .first()
            )
            if record and record["accepted"]:
                identity = Principal(record["tenant"], record["account"])
                result = AccessToken(
                    access_token=self.tokens.issue(identity, identifier=identifier),
                    expires_in=self.settings.access_token_seconds,
                    refresh_token=replacement,
                )
        # Reuse revocation must commit even when the request returns an authentication error.
        if result is None:
            raise PermissionError("Invalid or expired refresh credential")
        return result
