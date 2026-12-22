"""SQLAlchemy mappings for catalog."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ._shared import deferred_foreign_key, sequence_id, tenant_key
from .base import Base

if TYPE_CHECKING:
    from .tenancy import Tenants


class ServiceCategories(Base):
    __tablename__ = "ServiceCategories"
    __table_args__ = (
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_servicecategories_1"),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_servicecategories_1"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_servicecategories_2"),
        CheckConstraint(
            "name IS NULL OR (length(btrim(name)) > 0 AND length(name) <= 2048)",
            name="ck_servicecategories_3",
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("servicecategories_id_seq")
    name: Mapped[str] = mapped_column(Text, nullable=False)
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[ServiceCategories.tenant_id]", viewonly=True, lazy="raise"
    )


class Services(Base):
    __tablename__ = "Services"
    __table_args__ = (
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_services_1"),
        deferred_foreign_key(
            ["tenant_id", "category_id"],
            ["omnibook.ServiceCategories.tenant_id", "omnibook.ServiceCategories.id"],
            name="fk_services_2",
        ),
        CheckConstraint("duration_minutes > 0", name="ck_services_1"),
        CheckConstraint("buffer_time_minutes >= 0", name="ck_services_2"),
        CheckConstraint("base_price >= 0", name="ck_services_3"),
        CheckConstraint("status IN ('ACTIVE', 'INACTIVE')", name="ck_services_4"),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_services_5"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_services_6"),
        CheckConstraint("category_id IS NULL OR category_id > 0", name="ck_services_7"),
        CheckConstraint(
            "base_price NOT IN ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)",
            name="ck_services_8",
        ),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_services_9"),
        CheckConstraint(
            "title IS NULL OR (length(btrim(title)) > 0 AND length(title) <= 2048)",
            name="ck_services_10",
        ),
        CheckConstraint(
            "description IS NULL OR (length(btrim(description)) > 0 AND length(description) <= 8192)",
            name="ck_services_11",
        ),
        CheckConstraint(
            "currency IS NULL OR (length(btrim(currency)) > 0 AND length(currency) <= 2048)",
            name="ck_services_12",
        ),
        CheckConstraint(
            "status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048)",
            name="ck_services_13",
        ),
        CheckConstraint("duration_minutes + buffer_time_minutes <= 10080", name="ck_services_14"),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("services_id_seq")
    category_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_minutes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    buffer_time_minutes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    base_price: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'ACTIVE'"))
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[Services.tenant_id]", viewonly=True, lazy="raise"
    )
    category: Mapped["ServiceCategories | None"] = relationship(
        "ServiceCategories",
        foreign_keys="[Services.tenant_id, Services.category_id]",
        viewonly=True,
        lazy="raise",
    )


class BookingResources(Base):
    __tablename__ = "BookingResources"
    __table_args__ = (
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_bookingresources_1"),
        CheckConstraint("kind IN ('STAFF', 'BUSINESS_CALENDAR')", name="ck_bookingresources_1"),
        CheckConstraint("status IN ('ACTIVE', 'INACTIVE')", name="ck_bookingresources_2"),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_bookingresources_3"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_bookingresources_4"),
        CheckConstraint(
            "name IS NULL OR (length(btrim(name)) > 0 AND length(name) <= 2048)",
            name="ck_bookingresources_5",
        ),
        CheckConstraint(
            "kind IS NULL OR (length(btrim(kind)) > 0 AND length(kind) <= 2048)",
            name="ck_bookingresources_6",
        ),
        CheckConstraint(
            "status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048)",
            name="ck_bookingresources_7",
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("bookingresources_id_seq")
    name: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'ACTIVE'"))
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[BookingResources.tenant_id]", viewonly=True, lazy="raise"
    )


class ResourceServices(Base):
    __tablename__ = "ResourceServices"
    __table_args__ = (
        UniqueConstraint("tenant_id", "resource_id", "service_id", name="uq_resourceservices_1"),
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_resourceservices_1"),
        deferred_foreign_key(
            ["tenant_id", "resource_id"],
            ["omnibook.BookingResources.tenant_id", "omnibook.BookingResources.id"],
            name="fk_resourceservices_2",
        ),
        deferred_foreign_key(
            ["tenant_id", "service_id"],
            ["omnibook.Services.tenant_id", "omnibook.Services.id"],
            name="fk_resourceservices_3",
        ),
        CheckConstraint("status IN ('ACTIVE', 'INACTIVE')", name="ck_resourceservices_1"),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_resourceservices_2"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_resourceservices_3"),
        CheckConstraint("resource_id IS NULL OR resource_id > 0", name="ck_resourceservices_4"),
        CheckConstraint("service_id IS NULL OR service_id > 0", name="ck_resourceservices_5"),
        CheckConstraint(
            "status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048)",
            name="ck_resourceservices_6",
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("resourceservices_id_seq")
    resource_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    service_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'ACTIVE'"))
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[ResourceServices.tenant_id]", viewonly=True, lazy="raise"
    )
    resource: Mapped["BookingResources"] = relationship(
        "BookingResources",
        foreign_keys="[ResourceServices.tenant_id, ResourceServices.resource_id]",
        viewonly=True,
        lazy="raise",
    )
    service: Mapped["Services"] = relationship(
        "Services",
        foreign_keys="[ResourceServices.tenant_id, ResourceServices.service_id]",
        viewonly=True,
        lazy="raise",
    )
