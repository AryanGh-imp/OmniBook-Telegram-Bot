"""SQLAlchemy mappings for customers."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ._shared import deferred_foreign_key, sequence_id, tenant_key
from .base import Base

if TYPE_CHECKING:
    from .forms import FormSchemas
    from .identity import TenantMemberships
    from .tenancy import Tenants


class Customers(Base):
    __tablename__ = "Customers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "membership_code", name="uq_customers_1"),
        UniqueConstraint("tenant_id", "membership_id", name="uq_customers_2"),
        UniqueConstraint("tenant_id", "national_id", name="uq_customers_3"),
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_customers_1"),
        deferred_foreign_key(
            ["tenant_id", "membership_id"],
            ["omnibook.TenantMemberships.tenant_id", "omnibook.TenantMemberships.id"],
            name="fk_customers_2",
        ),
        deferred_foreign_key(
            ["tenant_id", "form_schema_id"],
            ["omnibook.FormSchemas.tenant_id", "omnibook.FormSchemas.id"],
            name="fk_customers_3",
        ),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_customers_1"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_customers_2"),
        CheckConstraint("membership_id IS NULL OR membership_id > 0", name="ck_customers_3"),
        CheckConstraint("form_schema_id IS NULL OR form_schema_id > 0", name="ck_customers_4"),
        CheckConstraint(
            "membership_code IS NULL OR (length(btrim(membership_code)) > 0 AND length(membership_code) <= 2048)",
            name="ck_customers_5",
        ),
        CheckConstraint("isfinite(registered_at)", name="ck_customers_6"),
        CheckConstraint(
            "first_name IS NULL OR (length(btrim(first_name)) > 0 AND length(first_name) <= 2048)",
            name="ck_customers_7",
        ),
        CheckConstraint(
            "last_name IS NULL OR (length(btrim(last_name)) > 0 AND length(last_name) <= 2048)",
            name="ck_customers_8",
        ),
        CheckConstraint(
            "national_id IS NULL OR (length(btrim(national_id)) > 0 AND length(national_id) <= 2048)",
            name="ck_customers_9",
        ),
        CheckConstraint(
            "jsonb_typeof(custom_data) = 'object' AND octet_length(custom_data::text) <= 262144",
            name="ck_customers_10",
        ),
        CheckConstraint("isfinite(birth_date)", name="ck_customers_finite_clock"),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("customers_id_seq")
    membership_code: Mapped[str] = mapped_column(Text, nullable=False)
    registered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("clock_timestamp()")
    )
    membership_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    first_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    national_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    form_schema_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    custom_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[Customers.tenant_id]", viewonly=True, lazy="raise"
    )
    membership: Mapped["TenantMemberships | None"] = relationship(
        "TenantMemberships",
        foreign_keys="[Customers.tenant_id, Customers.membership_id]",
        viewonly=True,
        lazy="raise",
    )
    form_version: Mapped["FormSchemas | None"] = relationship(
        "FormSchemas",
        foreign_keys="[Customers.tenant_id, Customers.form_schema_id]",
        viewonly=True,
        lazy="raise",
    )


class CustomerPhones(Base):
    __tablename__ = "CustomerPhones"
    __table_args__ = (
        UniqueConstraint("tenant_id", "customer_id", "phone_number", name="uq_customerphones_1"),
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_customerphones_1"),
        deferred_foreign_key(
            ["tenant_id", "customer_id"],
            ["omnibook.Customers.tenant_id", "omnibook.Customers.id"],
            name="fk_customerphones_2",
        ),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_customerphones_1"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_customerphones_2"),
        CheckConstraint("customer_id IS NULL OR customer_id > 0", name="ck_customerphones_3"),
        CheckConstraint(
            "phone_number IS NULL OR (length(btrim(phone_number)) > 0 AND length(phone_number) <= 2048)",
            name="ck_customerphones_4",
        ),
        CheckConstraint(
            "label IS NULL OR (length(btrim(label)) > 0 AND length(label) <= 2048)",
            name="ck_customerphones_5",
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("customerphones_id_seq")
    customer_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    phone_number: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str | None] = mapped_column(Text, nullable=True)
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[CustomerPhones.tenant_id]", viewonly=True, lazy="raise"
    )
    customer: Mapped["Customers"] = relationship(
        "Customers",
        foreign_keys="[CustomerPhones.tenant_id, CustomerPhones.customer_id]",
        viewonly=True,
        lazy="raise",
    )


class CustomerAddresses(Base):
    __tablename__ = "CustomerAddresses"
    __table_args__ = (
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_customeraddresses_1"),
        deferred_foreign_key(
            ["tenant_id", "customer_id"],
            ["omnibook.Customers.tenant_id", "omnibook.Customers.id"],
            name="fk_customeraddresses_2",
        ),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_customeraddresses_1"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_customeraddresses_2"),
        CheckConstraint("customer_id IS NULL OR customer_id > 0", name="ck_customeraddresses_3"),
        CheckConstraint(
            "province IS NULL OR (length(btrim(province)) > 0 AND length(province) <= 2048)",
            name="ck_customeraddresses_4",
        ),
        CheckConstraint(
            "city IS NULL OR (length(btrim(city)) > 0 AND length(city) <= 2048)",
            name="ck_customeraddresses_5",
        ),
        CheckConstraint(
            "street IS NULL OR (length(btrim(street)) > 0 AND length(street) <= 2048)",
            name="ck_customeraddresses_6",
        ),
        CheckConstraint(
            "building_number IS NULL OR (length(btrim(building_number)) > 0 AND length(building_number) <= 2048)",
            name="ck_customeraddresses_7",
        ),
        CheckConstraint(
            "postal_code IS NULL OR (length(btrim(postal_code)) > 0 AND length(postal_code) <= 2048)",
            name="ck_customeraddresses_8",
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("customeraddresses_id_seq")
    customer_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    province: Mapped[str | None] = mapped_column(Text, nullable=True)
    city: Mapped[str | None] = mapped_column(Text, nullable=True)
    street: Mapped[str | None] = mapped_column(Text, nullable=True)
    building_number: Mapped[str | None] = mapped_column(Text, nullable=True)
    postal_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[CustomerAddresses.tenant_id]", viewonly=True, lazy="raise"
    )
    customer: Mapped["Customers"] = relationship(
        "Customers",
        foreign_keys="[CustomerAddresses.tenant_id, CustomerAddresses.customer_id]",
        viewonly=True,
        lazy="raise",
    )
