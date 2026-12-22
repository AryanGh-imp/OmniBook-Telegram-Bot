"""SQLAlchemy mappings for tenancy."""

from __future__ import annotations

from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ._shared import deferred_foreign_key, sequence_id
from .base import Base


class Tenants(Base):
    __tablename__ = "Tenants"
    __table_args__ = (
        CheckConstraint("status IN ('ACTIVE', 'INACTIVE')", name="ck_tenants_1"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_tenants_2"),
        CheckConstraint(
            "name IS NULL OR (length(btrim(name)) > 0 AND length(name) <= 2048)",
            name="ck_tenants_3",
        ),
        CheckConstraint(
            "timezone IS NULL OR (length(btrim(timezone)) > 0 AND length(timezone) <= 2048)",
            name="ck_tenants_4",
        ),
        CheckConstraint(
            "status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048)",
            name="ck_tenants_5",
        ),
        {"schema": "omnibook"},
    )
    id: Mapped[int] = sequence_id("tenants_id_seq")
    name: Mapped[str] = mapped_column(Text, nullable=False)
    timezone: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'ACTIVE'"))


class TenantConfig(Base):
    __tablename__ = "TenantConfig"
    __table_args__ = (
        deferred_foreign_key(["id"], ["omnibook.Tenants.id"], name="fk_tenantconfig_1"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_tenantconfig_1"),
        CheckConstraint(
            "industry_key IS NULL OR (length(btrim(industry_key)) > 0 AND length(industry_key) <= 2048)",
            name="ck_tenantconfig_2",
        ),
        CheckConstraint(
            "jsonb_typeof(enabled_modules) = 'object' AND octet_length(enabled_modules::text) <= 262144",
            name="ck_tenantconfig_3",
        ),
        CheckConstraint(
            "jsonb_typeof(branding) = 'object' AND octet_length(branding::text) <= 262144",
            name="ck_tenantconfig_4",
        ),
        CheckConstraint(
            "jsonb_typeof(terminology) = 'object' AND octet_length(terminology::text) <= 262144",
            name="ck_tenantconfig_5",
        ),
        CheckConstraint(
            "jsonb_typeof(booking_policy) = 'object' AND octet_length(booking_policy::text) <= 262144",
            name="ck_tenantconfig_6",
        ),
        CheckConstraint(
            "jsonb_typeof(form_selection) = 'object' AND octet_length(form_selection::text) <= 262144",
            name="ck_tenantconfig_7",
        ),
        {"schema": "omnibook"},
    )
    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=False, nullable=False
    )
    industry_key: Mapped[str] = mapped_column(Text, nullable=False)
    enabled_modules: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    branding: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    terminology: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    booking_policy: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    form_selection: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    shared_parent: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[TenantConfig.id]", viewonly=True, lazy="raise"
    )
