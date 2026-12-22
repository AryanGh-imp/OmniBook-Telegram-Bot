"""SQLAlchemy mappings for calendar."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Index,
    Text,
    Time,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ._shared import deferred_foreign_key, sequence_id, tenant_key
from .base import Base

if TYPE_CHECKING:
    from .catalog import BookingResources
    from .tenancy import Tenants


class WeeklySchedules(Base):
    __tablename__ = "WeeklySchedules"
    __table_args__ = (
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_weeklyschedules_1"),
        deferred_foreign_key(
            ["tenant_id", "resource_id"],
            ["omnibook.BookingResources.tenant_id", "omnibook.BookingResources.id"],
            name="fk_weeklyschedules_2",
        ),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="ck_weeklyschedules_1"),
        CheckConstraint("start_time != end_time", name="ck_weeklyschedules_2"),
        CheckConstraint(
            "valid_until IS NULL OR valid_from <= valid_until", name="ck_weeklyschedules_3"
        ),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_weeklyschedules_4"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_weeklyschedules_5"),
        CheckConstraint("resource_id IS NULL OR resource_id > 0", name="ck_weeklyschedules_6"),
        CheckConstraint(
            "isfinite(valid_from) AND (valid_until IS NULL OR isfinite(valid_until)) AND start_time < time '24:00' AND end_time < time '24:00'",
            name="ck_weeklyschedules_finite_clock",
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("weeklyschedules_id_seq")
    resource_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    weekday: Mapped[int] = mapped_column(BigInteger, nullable=False)
    start_time: Mapped[time] = mapped_column(Time(timezone=False), nullable=False)
    end_time: Mapped[time] = mapped_column(Time(timezone=False), nullable=False)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[WeeklySchedules.tenant_id]", viewonly=True, lazy="raise"
    )
    resource: Mapped["BookingResources"] = relationship(
        "BookingResources",
        foreign_keys="[WeeklySchedules.tenant_id, WeeklySchedules.resource_id]",
        viewonly=True,
        lazy="raise",
    )


class ScheduleBreaks(Base):
    __tablename__ = "ScheduleBreaks"
    __table_args__ = (
        deferred_foreign_key(["tenant_id"], ["omnibook.Tenants.id"], name="fk_schedulebreaks_1"),
        deferred_foreign_key(
            ["tenant_id", "schedule_id"],
            ["omnibook.WeeklySchedules.tenant_id", "omnibook.WeeklySchedules.id"],
            name="fk_schedulebreaks_2",
        ),
        CheckConstraint("start_time != end_time", name="ck_schedulebreaks_1"),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_schedulebreaks_2"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_schedulebreaks_3"),
        CheckConstraint("schedule_id IS NULL OR schedule_id > 0", name="ck_schedulebreaks_4"),
        CheckConstraint(
            "start_time < time '24:00' AND end_time < time '24:00'",
            name="ck_schedulebreaks_finite_clock",
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("schedulebreaks_id_seq")
    schedule_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    start_time: Mapped[time] = mapped_column(Time(timezone=False), nullable=False)
    end_time: Mapped[time] = mapped_column(Time(timezone=False), nullable=False)
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[ScheduleBreaks.tenant_id]", viewonly=True, lazy="raise"
    )
    schedule: Mapped["WeeklySchedules"] = relationship(
        "WeeklySchedules",
        foreign_keys="[ScheduleBreaks.tenant_id, ScheduleBreaks.schedule_id]",
        viewonly=True,
        lazy="raise",
    )


class ScheduleExceptions(Base):
    __tablename__ = "ScheduleExceptions"
    __table_args__ = (
        deferred_foreign_key(
            ["tenant_id"], ["omnibook.Tenants.id"], name="fk_scheduleexceptions_1"
        ),
        deferred_foreign_key(
            ["tenant_id", "resource_id"],
            ["omnibook.BookingResources.tenant_id", "omnibook.BookingResources.id"],
            name="fk_scheduleexceptions_2",
        ),
        CheckConstraint("start_at < end_at", name="ck_scheduleexceptions_1"),
        CheckConstraint("tenant_id IS NULL OR tenant_id > 0", name="ck_scheduleexceptions_2"),
        CheckConstraint("id IS NULL OR id > 0", name="ck_scheduleexceptions_3"),
        CheckConstraint("resource_id IS NULL OR resource_id > 0", name="ck_scheduleexceptions_4"),
        CheckConstraint("isfinite(start_at)", name="ck_scheduleexceptions_5"),
        CheckConstraint("isfinite(end_at)", name="ck_scheduleexceptions_6"),
        CheckConstraint(
            "reason IS NULL OR (length(btrim(reason)) > 0 AND length(reason) <= 2048)",
            name="ck_scheduleexceptions_7",
        ),
        {"schema": "omnibook"},
    )
    tenant_id: Mapped[int] = tenant_key()
    id: Mapped[int] = sequence_id("scheduleexceptions_id_seq")
    resource_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    tenant: Mapped["Tenants"] = relationship(
        "Tenants", foreign_keys="[ScheduleExceptions.tenant_id]", viewonly=True, lazy="raise"
    )
    resource: Mapped["BookingResources | None"] = relationship(
        "BookingResources",
        foreign_keys="[ScheduleExceptions.tenant_id, ScheduleExceptions.resource_id]",
        viewonly=True,
        lazy="raise",
    )


# Query indexes are separate from business candidate keys.
Index(
    "ix_schedules_resource_day",
    WeeklySchedules.tenant_id,
    WeeklySchedules.resource_id,
    WeeklySchedules.weekday,
)
Index(
    "ix_exceptions_resource_time",
    ScheduleExceptions.tenant_id,
    ScheduleExceptions.resource_id,
    ScheduleExceptions.start_at,
)
Index(
    "ix_schedulebreaks_schedule",
    ScheduleBreaks.tenant_id,
    ScheduleBreaks.schedule_id,
)
