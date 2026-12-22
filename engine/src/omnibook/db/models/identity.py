"""SQLAlchemy mappings for identity."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ._shared import deferred_foreign_key, sequence_id, tenant_key
from .base import Base

if TYPE_CHECKING:
    from .tenancy import Tenants


class Users(Base):
    __tablename__ = "Users"
    __table_args__ = (
        UniqueConstraint("username", name="uq_users_1"),
        CheckConstraint("status IN ('ACTIVE', 'INACTIVE')", name="ck_users_1"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_users_2"),
        CheckConstraint(
            "username IS NULL OR (length(btrim(username)) > 0 AND length(username) <= 2048)",
            name="ck_users_3",
        ),
        CheckConstraint(
            "password_hash IS NULL OR (length(btrim(password_hash)) > 0 AND length(password_hash) <= 2048)",
            name="ck_users_4",
        ),
        CheckConstraint(
            "status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048)",
            name="ck_users_5",
        ),
        CheckConstraint("username ~ '^[a-z0-9][a-z0-9_.@+-]{2,127}$'", name="ck_users_6"),
        CheckConstraint(
            "password_hash LIKE '$argon2id$%' AND length(password_hash) <= 512", name="ck_users_7"
        ),
        {"schema": "omnibook"},
    )
    id: Mapped[int] = sequence_id("users_id_seq")
    username: Mapped[str] = mapped_column(Text, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'ACTIVE'"))


class Roles(Base):
    __tablename__ = "Roles"
    __table_args__ = (
        UniqueConstraint("code", name="uq_roles_1"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_roles_1"),
        CheckConstraint(
            "code IS NULL OR (length(btrim(code)) > 0 AND length(code) <= 2048)", name="ck_roles_2"
        ),
        CheckConstraint(
            "name IS NULL OR (length(btrim(name)) > 0 AND length(name) <= 2048)", name="ck_roles_3"
        ),
        {"schema": "omnibook"},
    )
    id: Mapped[int] = sequence_id("roles_id_seq")
    code: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)


class TenantMemberships(Base):
    __tablename__ = "TenantMemberships"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", name="uq_tenantmemberships_1"),
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_tenantmemberships_1"),
        deferred_foreign_key(["user_id"], ["omnibook.Users.id"], name="fk_tenantmemberships_2"),
        deferred_foreign_key(
            ["tenant_id", "supervisor_membership_id"],
            ["omnibook.TenantMemberships.tenant_id", "omnibook.TenantMemberships.id"],
            name="fk_tenantmemberships_3",
        ),
        CheckConstraint(
            "supervisor_membership_id IS NULL OR supervisor_membership_id != id",
            name="ck_tenantmemberships_1",
        ),
        CheckConstraint("status IN ('ACTIVE', 'INACTIVE')", name="ck_tenantmemberships_2"),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_tenantmemberships_3"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_tenantmemberships_4"),
        CheckConstraint("user_id IS NULL OR user_id > 0", name="ck_tenantmemberships_5"),
        CheckConstraint(
            "supervisor_membership_id IS NULL OR supervisor_membership_id > 0",
            name="ck_tenantmemberships_6",
        ),
        CheckConstraint(
            "status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048)",
            name="ck_tenantmemberships_7",
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("tenantmemberships_id_seq")
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    supervisor_membership_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'ACTIVE'"))
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[TenantMemberships.tenant_id]", viewonly=True, lazy="raise"
    )
    user: Mapped["Users"] = relationship(
        "Users", foreign_keys="[TenantMemberships.user_id]", viewonly=True, lazy="raise"
    )
    supervisor: Mapped["TenantMemberships | None"] = relationship(
        "TenantMemberships",
        remote_side="[TenantMemberships.tenant_id, TenantMemberships.id]",
        foreign_keys="[TenantMemberships.tenant_id, TenantMemberships.supervisor_membership_id]",
        viewonly=True,
        lazy="raise",
    )


class MembershipRoles(Base):
    __tablename__ = "MembershipRoles"
    __table_args__ = (
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_membershiproles_1"),
        deferred_foreign_key(
            ["tenant_id", "membership_id"],
            ["omnibook.TenantMemberships.tenant_id", "omnibook.TenantMemberships.id"],
            name="fk_membershiproles_2",
        ),
        deferred_foreign_key(["role_id"], ["omnibook.Roles.id"], name="fk_membershiproles_3"),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_membershiproles_1"),
        CheckConstraint("membership_id IS NULL OR membership_id > 0", name="ck_membershiproles_2"),
        CheckConstraint("role_id IS NULL OR role_id > 0", name="ck_membershiproles_3"),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    membership_id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=False, nullable=False
    )
    role_id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=False, nullable=False
    )
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[MembershipRoles.tenant_id]", viewonly=True, lazy="raise"
    )
    membership: Mapped["TenantMemberships"] = relationship(
        "TenantMemberships",
        foreign_keys="[MembershipRoles.tenant_id, MembershipRoles.membership_id]",
        viewonly=True,
        lazy="raise",
    )
    role: Mapped["Roles"] = relationship(
        "Roles", foreign_keys="[MembershipRoles.role_id]", viewonly=True, lazy="raise"
    )


# Query indexes are separate from business candidate keys.
Index("ix_membership_user", TenantMemberships.user_id, TenantMemberships.tenant_id)
