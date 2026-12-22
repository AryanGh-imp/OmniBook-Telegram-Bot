"""SQLAlchemy mappings for appointments."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ColumnElement,
    DateTime,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ._shared import deferred_foreign_key, sequence_id, tenant_key
from .base import Base

if TYPE_CHECKING:
    from .catalog import ResourceServices
    from .customers import Customers
    from .forms import FormSchemas
    from .identity import TenantMemberships
    from .tenancy import Tenants


class Appointments(Base):
    __tablename__ = "Appointments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "tracking_code", name="uq_appointments_1"),
        UniqueConstraint("tenant_id", "replaces_appointment_id", name="uq_appointments_2"),
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_appointments_1"),
        deferred_foreign_key(
            ["tenant_id", "customer_id"],
            ["omnibook.Customers.tenant_id", "omnibook.Customers.id"],
            name="fk_appointments_2",
        ),
        deferred_foreign_key(
            ["tenant_id", "resource_service_id"],
            ["omnibook.ResourceServices.tenant_id", "omnibook.ResourceServices.id"],
            name="fk_appointments_3",
        ),
        deferred_foreign_key(
            ["tenant_id", "form_schema_id"],
            ["omnibook.FormSchemas.tenant_id", "omnibook.FormSchemas.id"],
            name="fk_appointments_4",
        ),
        deferred_foreign_key(
            ["tenant_id", "replaces_appointment_id"],
            ["omnibook.Appointments.tenant_id", "omnibook.Appointments.id"],
            name="fk_appointments_5",
        ),
        CheckConstraint("duration_at_booking > 0", name="ck_appointments_1"),
        CheckConstraint("buffer_at_booking >= 0", name="ck_appointments_2"),
        CheckConstraint("amount_at_booking >= 0", name="ck_appointments_3"),
        CheckConstraint(
            "status IN ('PENDING', 'CONFIRMED', 'COMPLETED', 'NO_SHOW', 'CANCELLED_BY_CUSTOMER', 'CANCELLED_BY_PROVIDER')",
            name="ck_appointments_4",
        ),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_appointments_5"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_appointments_6"),
        CheckConstraint("customer_id IS NULL OR customer_id > 0", name="ck_appointments_7"),
        CheckConstraint(
            "resource_service_id IS NULL OR resource_service_id > 0", name="ck_appointments_8"
        ),
        CheckConstraint("form_schema_id IS NULL OR form_schema_id > 0", name="ck_appointments_9"),
        CheckConstraint(
            "replaces_appointment_id IS NULL OR replaces_appointment_id != id",
            name="ck_appointments_10",
        ),
        CheckConstraint(
            "amount_at_booking NOT IN ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)",
            name="ck_appointments_11",
        ),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_appointments_12"),
        CheckConstraint(
            "tracking_code IS NULL OR (length(btrim(tracking_code)) > 0 AND length(tracking_code) <= 2048)",
            name="ck_appointments_13",
        ),
        CheckConstraint("isfinite(start_at)", name="ck_appointments_14"),
        CheckConstraint(
            "currency IS NULL OR (length(btrim(currency)) > 0 AND length(currency) <= 2048)",
            name="ck_appointments_15",
        ),
        CheckConstraint(
            "status IS NULL OR (length(btrim(status)) > 0 AND length(status) <= 2048)",
            name="ck_appointments_16",
        ),
        CheckConstraint(
            "jsonb_typeof(custom_intake_data) = 'object' AND octet_length(custom_intake_data::text) <= 262144",
            name="ck_appointments_17",
        ),
        CheckConstraint(
            "duration_at_booking + buffer_at_booking <= 10080", name="ck_appointments_18"
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("appointments_id_seq")
    tracking_code: Mapped[str] = mapped_column(Text, nullable=False)
    customer_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    resource_service_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_at_booking: Mapped[int] = mapped_column(BigInteger, nullable=False)
    buffer_at_booking: Mapped[int] = mapped_column(BigInteger, nullable=False)
    amount_at_booking: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'PENDING'"))
    form_schema_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    custom_intake_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    replaces_appointment_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[Appointments.tenant_id]", viewonly=True, lazy="raise"
    )
    customer: Mapped["Customers"] = relationship(
        "Customers",
        foreign_keys="[Appointments.tenant_id, Appointments.customer_id]",
        viewonly=True,
        lazy="raise",
    )
    qualification: Mapped["ResourceServices"] = relationship(
        "ResourceServices",
        foreign_keys="[Appointments.tenant_id, Appointments.resource_service_id]",
        viewonly=True,
        lazy="raise",
    )
    form_version: Mapped["FormSchemas | None"] = relationship(
        "FormSchemas",
        foreign_keys="[Appointments.tenant_id, Appointments.form_schema_id]",
        viewonly=True,
        lazy="raise",
    )
    predecessor: Mapped["Appointments | None"] = relationship(
        "Appointments",
        remote_side="[Appointments.tenant_id, Appointments.id]",
        foreign_keys="[Appointments.tenant_id, Appointments.replaces_appointment_id]",
        viewonly=True,
        lazy="raise",
    )

    @hybrid_property
    def end_at(self) -> datetime:
        return self.start_at + timedelta(minutes=self.duration_at_booking)

    @end_at.inplace.expression
    @classmethod
    def _end_at_expression(cls) -> ColumnElement[datetime]:
        return cls.start_at + cls.duration_at_booking * text("interval '1 minute'")

    @hybrid_property
    def occupied_until(self) -> datetime:
        return self.end_at + timedelta(minutes=self.buffer_at_booking)

    @occupied_until.inplace.expression
    @classmethod
    def _occupied_expression(cls) -> ColumnElement[datetime]:
        return cls.start_at + (cls.duration_at_booking + cls.buffer_at_booking) * text(
            "interval '1 minute'"
        )


class AppointmentLogs(Base):
    __tablename__ = "AppointmentLogs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "appointment_id", "sequence_no", name="uq_appointmentlogs_1"),
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_appointmentlogs_1"),
        deferred_foreign_key(
            ["tenant_id", "appointment_id"],
            ["omnibook.Appointments.tenant_id", "omnibook.Appointments.id"],
            name="fk_appointmentlogs_2",
        ),
        deferred_foreign_key(
            ["tenant_id", "actor_user_id"],
            ["omnibook.TenantMemberships.tenant_id", "omnibook.TenantMemberships.user_id"],
            name="fk_appointmentlogs_3",
        ),
        CheckConstraint("actor_kind IN ('HUMAN', 'SYSTEM')", name="ck_appointmentlogs_1"),
        CheckConstraint(
            "(actor_kind = 'HUMAN' AND actor_user_id IS NOT NULL) OR (actor_kind = 'SYSTEM' AND actor_user_id IS NULL)",
            name="ck_appointmentlogs_2",
        ),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_appointmentlogs_3"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_appointmentlogs_4"),
        CheckConstraint(
            "appointment_id IS NULL OR appointment_id > 0", name="ck_appointmentlogs_5"
        ),
        CheckConstraint("actor_user_id IS NULL OR actor_user_id > 0", name="ck_appointmentlogs_6"),
        CheckConstraint(
            "to_status IN ('PENDING', 'CONFIRMED', 'COMPLETED', 'NO_SHOW', 'CANCELLED_BY_CUSTOMER', 'CANCELLED_BY_PROVIDER')",
            name="ck_appointmentlogs_7",
        ),
        CheckConstraint(
            "from_status IS NULL OR from_status IN ('PENDING', 'CONFIRMED', 'COMPLETED', 'NO_SHOW', 'CANCELLED_BY_CUSTOMER', 'CANCELLED_BY_PROVIDER')",
            name="ck_appointmentlogs_8",
        ),
        CheckConstraint("sequence_no > 0", name="ck_appointmentlogs_9"),
        CheckConstraint("isfinite(changed_at)", name="ck_appointmentlogs_10"),
        CheckConstraint(
            "from_status IS NULL OR (length(btrim(from_status)) > 0 AND length(from_status) <= 2048)",
            name="ck_appointmentlogs_11",
        ),
        CheckConstraint(
            "to_status IS NULL OR (length(btrim(to_status)) > 0 AND length(to_status) <= 2048)",
            name="ck_appointmentlogs_12",
        ),
        CheckConstraint(
            "actor_kind IS NULL OR (length(btrim(actor_kind)) > 0 AND length(actor_kind) <= 2048)",
            name="ck_appointmentlogs_13",
        ),
        CheckConstraint(
            "reason IS NULL OR (length(btrim(reason)) > 0 AND length(reason) <= 2048)",
            name="ck_appointmentlogs_14",
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("appointmentlogs_id_seq")
    appointment_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sequence_no: Mapped[int] = mapped_column(BigInteger, nullable=False)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("clock_timestamp()")
    )
    from_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    to_status: Mapped[str] = mapped_column(Text, nullable=False)
    actor_kind: Mapped[str] = mapped_column(Text, nullable=False)
    actor_user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[AppointmentLogs.tenant_id]", viewonly=True, lazy="raise"
    )
    appointment: Mapped["Appointments"] = relationship(
        "Appointments",
        foreign_keys="[AppointmentLogs.tenant_id, AppointmentLogs.appointment_id]",
        viewonly=True,
        lazy="raise",
    )
    actor_membership: Mapped["TenantMemberships | None"] = relationship(
        "TenantMemberships",
        foreign_keys="[AppointmentLogs.tenant_id, AppointmentLogs.actor_user_id]",
        viewonly=True,
        lazy="raise",
    )


# Query indexes are separate from business candidate keys.
Index(
    "ix_appointment_resource_time",
    Appointments.tenant_id,
    Appointments.resource_service_id,
    Appointments.start_at,
)
Index(
    "ix_appointment_customer_active",
    Appointments.tenant_id,
    Appointments.customer_id,
    postgresql_where=text("status IN ('PENDING','CONFIRMED')"),
)
Index(
    "ix_appointment_tenant_time",
    Appointments.tenant_id,
    Appointments.start_at,
)
Index(
    "ix_logs_time",
    AppointmentLogs.tenant_id,
    AppointmentLogs.appointment_id,
    AppointmentLogs.sequence_no,
)
