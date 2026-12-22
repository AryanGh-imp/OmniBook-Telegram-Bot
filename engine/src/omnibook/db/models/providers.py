"""SQLAlchemy mappings for providers."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ._shared import deferred_foreign_key, sequence_id, tenant_key
from .base import Base

if TYPE_CHECKING:
    from .catalog import BookingResources
    from .forms import FormSchemas
    from .identity import TenantMemberships
    from .tenancy import Tenants


class Providers(Base):
    __tablename__ = "Providers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "personnel_code", name="uq_providers_1"),
        UniqueConstraint("tenant_id", "membership_id", name="uq_providers_2"),
        UniqueConstraint("tenant_id", "national_id", name="uq_providers_3"),
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_providers_1"),
        deferred_foreign_key(
            ["tenant_id", "id"],
            ["omnibook.BookingResources.tenant_id", "omnibook.BookingResources.id"],
            name="fk_providers_2",
        ),
        deferred_foreign_key(
            ["tenant_id", "membership_id"],
            ["omnibook.TenantMemberships.tenant_id", "omnibook.TenantMemberships.id"],
            name="fk_providers_3",
        ),
        deferred_foreign_key(
            ["tenant_id", "form_schema_id"],
            ["omnibook.FormSchemas.tenant_id", "omnibook.FormSchemas.id"],
            name="fk_providers_4",
        ),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_providers_1"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_providers_2"),
        CheckConstraint("membership_id IS NULL OR membership_id > 0", name="ck_providers_3"),
        CheckConstraint("form_schema_id IS NULL OR form_schema_id > 0", name="ck_providers_4"),
        CheckConstraint(
            "personnel_code IS NULL OR (length(btrim(personnel_code)) > 0 AND length(personnel_code) <= 2048)",
            name="ck_providers_5",
        ),
        CheckConstraint(
            "first_name IS NULL OR (length(btrim(first_name)) > 0 AND length(first_name) <= 2048)",
            name="ck_providers_6",
        ),
        CheckConstraint(
            "last_name IS NULL OR (length(btrim(last_name)) > 0 AND length(last_name) <= 2048)",
            name="ck_providers_7",
        ),
        CheckConstraint(
            "national_id IS NULL OR (length(btrim(national_id)) > 0 AND length(national_id) <= 2048)",
            name="ck_providers_8",
        ),
        CheckConstraint(
            "job_title IS NULL OR (length(btrim(job_title)) > 0 AND length(job_title) <= 2048)",
            name="ck_providers_9",
        ),
        CheckConstraint(
            "calendar_color IS NULL OR (length(btrim(calendar_color)) > 0 AND length(calendar_color) <= 2048)",
            name="ck_providers_10",
        ),
        CheckConstraint(
            "jsonb_typeof(custom_data) = 'object' AND octet_length(custom_data::text) <= 262144",
            name="ck_providers_11",
        ),
        CheckConstraint("isfinite(birth_date)", name="ck_providers_finite_clock"),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=False, nullable=False
    )
    personnel_code: Mapped[str] = mapped_column(Text, nullable=False)
    membership_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    first_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    national_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    job_title: Mapped[str | None] = mapped_column(Text, nullable=True)
    calendar_color: Mapped[str | None] = mapped_column(Text, nullable=True)
    form_schema_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    custom_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[Providers.tenant_id]", viewonly=True, lazy="raise"
    )
    shared_parent: Mapped["BookingResources"] = relationship(
        "BookingResources",
        foreign_keys="[Providers.tenant_id, Providers.id]",
        viewonly=True,
        lazy="raise",
    )
    membership: Mapped["TenantMemberships | None"] = relationship(
        "TenantMemberships",
        foreign_keys="[Providers.tenant_id, Providers.membership_id]",
        viewonly=True,
        lazy="raise",
    )
    form_version: Mapped["FormSchemas | None"] = relationship(
        "FormSchemas",
        foreign_keys="[Providers.tenant_id, Providers.form_schema_id]",
        viewonly=True,
        lazy="raise",
    )


class ProviderPhones(Base):
    __tablename__ = "ProviderPhones"
    __table_args__ = (
        UniqueConstraint("tenant_id", "provider_id", "phone_number", name="uq_providerphones_1"),
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_providerphones_1"),
        deferred_foreign_key(
            ["tenant_id", "provider_id"],
            ["omnibook.Providers.tenant_id", "omnibook.Providers.id"],
            name="fk_providerphones_2",
        ),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_providerphones_1"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_providerphones_2"),
        CheckConstraint("provider_id IS NULL OR provider_id > 0", name="ck_providerphones_3"),
        CheckConstraint(
            "phone_number IS NULL OR (length(btrim(phone_number)) > 0 AND length(phone_number) <= 2048)",
            name="ck_providerphones_4",
        ),
        CheckConstraint(
            "label IS NULL OR (length(btrim(label)) > 0 AND length(label) <= 2048)",
            name="ck_providerphones_5",
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("providerphones_id_seq")
    provider_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    phone_number: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str | None] = mapped_column(Text, nullable=True)
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[ProviderPhones.tenant_id]", viewonly=True, lazy="raise"
    )
    provider: Mapped["Providers"] = relationship(
        "Providers",
        foreign_keys="[ProviderPhones.tenant_id, ProviderPhones.provider_id]",
        viewonly=True,
        lazy="raise",
    )
