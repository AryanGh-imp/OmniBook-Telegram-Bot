"""Administrator-issued, single-use onboarding without public registration."""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..auth import hash_password, username, verify_password
from ..db import models as m
from ..db.session import Principal
from ..domain import DomainError
from .dependencies import require_admin
from .schemas.auth import AccessToken, InvitationCreate, InvitationIssued, InvitationView
from .sessions import SessionManager, authentication_connection, new_secret, secret_digest


def issue_invitation(
    session: Session, identity: Principal, payload: InvitationCreate, seconds: int
) -> InvitationIssued:
    require_admin(session, identity)
    try:
        login = username(payload.username)
    except ValueError:
        raise DomainError("Invalid invitation username") from None
    if len(set(payload.roles)) != len(payload.roles):
        raise DomainError("Invitation roles must be unique")
    existing = (
        session.execute(text("SELECT * FROM omnibook.lookup_login(:login)"), {"login": login})
        .mappings()
        .first()
    )
    if existing and session.scalar(
        select(m.TenantMemberships.id).where(m.TenantMemberships.user_id == existing["id"])
    ):
        raise DomainError("Account is already a member of this business")
    secret, digest = new_secret("invite")
    record = m.Invitations(
        id=uuid.uuid4(),
        tenant_id=identity.tenant_id,
        issued_by=identity.user_id,
        username=login,
        roles=payload.roles,
        token_hash=digest,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=seconds),
    )
    session.add(record)
    session.flush()
    return InvitationIssued(**InvitationView.model_validate(record).model_dump(), token=secret)


def accept_invitation(manager: SessionManager, secret: str, password: str) -> AccessToken:
    digest = secret_digest(secret, "invite")
    with authentication_connection(manager.engine) as connection:
        invitation = (
            connection.execute(
                text("SELECT * FROM omnibook.auth_invitation_context(:hash)"), {"hash": digest}
            )
            .mappings()
            .first()
        )
        if invitation is None:
            raise PermissionError("Invalid or expired invitation")
        user = (
            connection.execute(
                text("SELECT * FROM omnibook.lookup_login(:login)"), {"login": invitation["login"]}
            )
            .mappings()
            .first()
        )
        if user:
            if user["status"] != "ACTIVE" or not verify_password(user["password_hash"], password):
                raise PermissionError("Invalid invitation or account credentials")
            encoded = user["password_hash"]
        else:
            encoded = hash_password(password)
        accepted = (
            connection.execute(
                text("SELECT * FROM omnibook.auth_accept_invitation(:hash,:account,:encoded)"),
                {"hash": digest, "account": user["id"] if user else None, "encoded": encoded},
            )
            .mappings()
            .first()
        )
        if not accepted:
            raise PermissionError("Invalid invitation or account credentials")
        identity = Principal(accepted["tenant"], accepted["account"])
        connection.execute(
            text(
                "SELECT set_config('omnibook.tenant_id',:t,true),set_config('omnibook.user_id',:u,true)"
            ),
            {"t": str(identity.tenant_id), "u": str(identity.user_id)},
        )
        with Session(bind=connection) as session:
            result = manager.start(session, identity)
    return result
