"""Authentication requests and safe responses."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr

from .common import DTO, Identifier


class Login(DTO):
    tenant_id: Identifier
    username: str = Field(min_length=1, max_length=128)
    password: SecretStr = Field(min_length=1, max_length=256)


class AccessToken(DTO):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    refresh_token: str


class Refresh(DTO):
    refresh_token: SecretStr = Field(min_length=51, max_length=51)


class InvitationCreate(DTO):
    username: str = Field(min_length=3, max_length=128)
    roles: list[Literal["ADMIN", "RECEPTIONIST", "PROVIDER", "CUSTOMER"]] = Field(
        min_length=1, max_length=4
    )


class InvitationAccept(DTO):
    token: SecretStr = Field(min_length=50, max_length=50)
    password: SecretStr = Field(min_length=12, max_length=256)


class InvitationView(DTO):
    id: UUID
    username: str
    roles: list[str]
    created_at: datetime
    expires_at: datetime
    used_at: datetime | None
    revoked_at: datetime | None


class InvitationIssued(InvitationView):
    token: str


class SessionView(DTO):
    id: UUID
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None


class PasswordChange(DTO):
    current_password: SecretStr = Field(min_length=1, max_length=256)
    new_password: SecretStr = Field(min_length=12, max_length=256)


class Identity(DTO):
    tenant_id: Identifier
    user_id: Identifier
    roles: list[str]


class RoleCommand(DTO):
    role_code: Literal["ADMIN", "RECEPTIONIST", "PROVIDER", "CUSTOMER"]
