"""Persistent invitation and session state; raw bearer secrets are never stored."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY, TIMESTAMP, UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Invitations(Base):
    __tablename__ = "Invitations"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_invitations_token_hash"),
        CheckConstraint("token_hash ~ '^[0-9a-f]{64}$'", name="ck_invitations_hash"),
        CheckConstraint(
            "username ~ '^[a-z0-9][a-z0-9_.@+-]{2,127}$'", name="ck_invitations_username"
        ),
        CheckConstraint(
            "cardinality(roles) BETWEEN 1 AND 4 AND roles <@ ARRAY['ADMIN','RECEPTIONIST','PROVIDER','CUSTOMER']::text[] AND array_position(roles,NULL) IS NULL",
            name="ck_invitations_roles",
        ),
        CheckConstraint("expires_at > created_at", name="ck_invitations_expiry"),
        {"schema": "omnibook"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("omnibook.Tenants.id"), nullable=False
    )
    issued_by: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("omnibook.Users.id"), nullable=False
    )
    username: Mapped[str] = mapped_column(Text, nullable=False)
    roles: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))


class AuthSessions(Base):
    __tablename__ = "AuthSessions"
    __table_args__ = (
        UniqueConstraint("access_jti", name="uq_authsessions_jti"),
        UniqueConstraint("refresh_hash", name="uq_authsessions_refresh"),
        CheckConstraint("refresh_hash ~ '^[0-9a-f]{64}$'", name="ck_authsessions_hash"),
        CheckConstraint("expires_at > created_at", name="ck_authsessions_expiry"),
        {"schema": "omnibook"},
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("omnibook.Tenants.id"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("omnibook.Users.id"), nullable=False
    )
    access_jti: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    refresh_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))


class ConsumedRefreshTokens(Base):
    __tablename__ = "ConsumedRefreshTokens"
    __table_args__ = (Index("ix_consumedrefresh_session", "session_id"), {"schema": "omnibook"})
    token_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("omnibook.AuthSessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    consumed_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=text("now()"), nullable=False
    )
