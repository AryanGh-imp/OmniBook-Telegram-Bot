"""Tenant login and identity; account provisioning remains an operational command."""

import hashlib
from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import func, select, text, update

from ...auth import check_login, hash_password
from ...db import models as m
from ...db.session import transaction
from ..dependencies import Verified, require_admin
from ..invitations import accept_invitation, issue_invitation
from ..limits import client_peer
from ..schemas.auth import (
    AccessToken,
    Identity,
    InvitationAccept,
    InvitationCreate,
    InvitationIssued,
    InvitationView,
    Login,
    PasswordChange,
    Refresh,
    SessionView,
)

router = APIRouter(tags=["authentication"])


@contextmanager
def password_capacity(request: Request, tenant: int, account: str):
    limiter = request.app.state.login_limiter
    limiter.check(tenant, account, client_peer(request))
    if not limiter.hash_slots.acquire(blocking=False):
        raise HTTPException(429, "Authentication capacity reached", headers={"Retry-After": "1"})
    try:
        yield
    finally:
        limiter.hash_slots.release()


def invalid_credentials(error: PermissionError) -> HTTPException:
    return HTTPException(
        401, "Invalid credentials or membership", headers={"WWW-Authenticate": "Bearer"}
    )


@router.post("/auth/token", response_model=AccessToken)
def login(payload: Login, request: Request) -> AccessToken:
    with password_capacity(request, payload.tenant_id, payload.username):
        try:
            return request.app.state.sessions.login(
                payload.tenant_id, payload.username, payload.password.get_secret_value()
            )
        except PermissionError as error:
            raise invalid_credentials(error) from None


@router.post("/auth/refresh", response_model=AccessToken)
def refresh(payload: Refresh, request: Request) -> AccessToken:
    digest = hashlib.sha256(payload.refresh_token.get_secret_value().encode()).hexdigest()
    with password_capacity(request, 0, "refresh_" + digest):
        try:
            return request.app.state.sessions.refresh(payload.refresh_token.get_secret_value())
        except PermissionError as error:
            raise invalid_credentials(error) from None


@router.post("/auth/invitations", response_model=InvitationIssued, status_code=201)
def invite(payload: InvitationCreate, request: Request, identity: Verified) -> InvitationIssued:
    with transaction(request.app.state.engine, identity) as session:
        result = issue_invitation(
            session, identity, payload, request.app.state.settings.invitation_seconds
        )
    return result


@router.get("/auth/invitations", response_model=list[InvitationView])
def invitations(
    request: Request,
    identity: Verified,
    after: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[InvitationView]:
    with transaction(request.app.state.engine, identity) as session:
        require_admin(session, identity)
        query = select(m.Invitations).order_by(m.Invitations.id).limit(limit)
        if after is not None:
            query = query.where(m.Invitations.id > after)
        result = [InvitationView.model_validate(row) for row in session.scalars(query)]
    return result


@router.delete("/auth/invitations/{identifier}", status_code=204)
def revoke_invitation(identifier: UUID, request: Request, identity: Verified) -> Response:
    with transaction(request.app.state.engine, identity) as session:
        require_admin(session, identity)
        record = session.get(m.Invitations, identifier)
        if record is None:
            raise HTTPException(404, "Invitation not found")
        record.revoked_at = func.now()
    return Response(status_code=204)


@router.post("/auth/invitations/accept", response_model=AccessToken)
def accept(payload: InvitationAccept, request: Request) -> AccessToken:
    digest = hashlib.sha256(payload.token.get_secret_value().encode()).hexdigest()
    with password_capacity(request, 0, "invite_" + digest):
        try:
            return accept_invitation(
                request.app.state.sessions,
                payload.token.get_secret_value(),
                payload.password.get_secret_value(),
            )
        except PermissionError as error:
            raise invalid_credentials(error) from None


@router.get("/auth/sessions", response_model=list[SessionView])
def sessions(
    request: Request,
    identity: Verified,
    after: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[SessionView]:
    with transaction(request.app.state.engine, identity) as session:
        query = select(m.AuthSessions).order_by(m.AuthSessions.id).limit(limit)
        if after is not None:
            query = query.where(m.AuthSessions.id > after)
        result = [SessionView.model_validate(row) for row in session.scalars(query)]
    return result


@router.delete("/auth/sessions/{identifier}", status_code=204)
def revoke_session(identifier: UUID, request: Request, identity: Verified) -> Response:
    with transaction(request.app.state.engine, identity) as session:
        record = session.get(m.AuthSessions, identifier)
        if record is None:
            raise HTTPException(404, "Session not found")
        record.revoked_at = func.now()
    return Response(status_code=204)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, identity: Verified) -> Response:
    return revoke_session(request.state.auth_session_id, request, identity)


@router.post("/auth/logout-all", status_code=204)
def logout_all(request: Request, identity: Verified) -> Response:
    with transaction(request.app.state.engine, identity) as session:
        session.execute(
            update(m.AuthSessions)
            .where(m.AuthSessions.revoked_at.is_(None))
            .values(revoked_at=func.now())
        )
    return Response(status_code=204)


@router.post("/auth/password", status_code=204)
def change_password(payload: PasswordChange, request: Request, identity: Verified) -> Response:
    with password_capacity(request, identity.tenant_id, f"account_{identity.user_id}"):
        try:
            with transaction(request.app.state.engine, identity) as session:
                login = session.scalar(text("SELECT omnibook.auth_username()"))
                account, snapshot = check_login(
                    session, login, payload.current_password.get_secret_value()
                )
                if account != identity.user_id or not session.scalar(
                    text("SELECT omnibook.auth_change_password(:snapshot,:encoded)"),
                    {
                        "snapshot": snapshot,
                        "encoded": hash_password(payload.new_password.get_secret_value()),
                    },
                ):
                    raise PermissionError("Invalid account credentials")
        except PermissionError as error:
            raise invalid_credentials(error) from None
    return Response(status_code=204)


@router.get("/auth/me", response_model=Identity)
def me(request: Request, identity: Verified) -> Identity:
    with transaction(request.app.state.engine, identity) as session:
        roles = list(
            session.scalars(
                select(m.Roles.code)
                .join(m.MembershipRoles, m.MembershipRoles.role_id == m.Roles.id)
                .join(
                    m.TenantMemberships,
                    (m.TenantMemberships.tenant_id == m.MembershipRoles.tenant_id)
                    & (m.TenantMemberships.id == m.MembershipRoles.membership_id),
                )
                .where(
                    m.TenantMemberships.tenant_id == identity.tenant_id,
                    m.TenantMemberships.user_id == identity.user_id,
                )
                .order_by(m.Roles.code)
            )
        )
        result = Identity(tenant_id=identity.tenant_id, user_id=identity.user_id, roles=roles)
    return result
