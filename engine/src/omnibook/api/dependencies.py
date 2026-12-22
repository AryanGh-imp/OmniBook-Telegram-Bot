"""HTTP identity validation. Transactions recheck active membership on every operation."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..db.session import Principal

bearer = HTTPBearer(auto_error=False)


def principal(
    request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> Principal:
    if credentials is None:
        raise HTTPException(
            401, "Bearer access token required", headers={"WWW-Authenticate": "Bearer"}
        )
    try:
        identity, identifier = request.app.state.tokens.verify_details(credentials.credentials)
    except PermissionError:
        raise HTTPException(
            401, "Invalid access token", headers={"WWW-Authenticate": "Bearer"}
        ) from None
    session_id = request.app.state.sessions.check_access(identity, identifier)
    if session_id is None:
        raise HTTPException(
            401, "Invalid or revoked access token", headers={"WWW-Authenticate": "Bearer"}
        )
    request.state.auth_session_id = session_id
    return identity


Verified = Annotated[Principal, Depends(principal)]


def require_admin(session: Session, identity: Principal) -> None:
    if not session.scalar(
        text("SELECT omnibook.has_role(:t,:u,ARRAY['ADMIN'])"),
        {"t": identity.tenant_id, "u": identity.user_id},
    ):
        raise PermissionError("Administrator permission required")
