"""Atomic booking creation, status transitions and replacement bookings."""

import copy
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..db import models as m
from ..db.session import lock_write
from ..domain import CONTRACT, DomainError, amount, custom_input, fields, json_object
from ._queries import _lock_booking, _tenant_record, get_record


def book(
    session: Session,
    *,
    customer_id: int,
    resource_service_id: int,
    start_at: datetime,
    form_schema_id=None,
    custom_data=None,
    agreed_amount=None,
    replaces_appointment_id=None,
) -> m.Appointments:
    principal = lock_write(session)
    if (
        not isinstance(start_at, datetime)
        or start_at.tzinfo is None
        or start_at.utcoffset() is None
    ):
        raise DomainError("Timezone-aware start time required")
    try:
        start_at = start_at.astimezone(timezone.utc)
    except (OverflowError, ValueError):
        raise DomainError("Booking time is outside the supported datetime range") from None
    if start_at < datetime.now(timezone.utc):
        raise DomainError("New booking cannot start in the past")
    pair = get_record(session, m.ResourceServices, resource_service_id)
    _lock_booking(
        session,
        customer_id,
        [pair.resource_id],
        [replaces_appointment_id] if replaces_appointment_id else [],
    )
    customer = get_record(session, m.Customers, customer_id)
    resource = get_record(session, m.BookingResources, pair.resource_id)
    service = get_record(session, m.Services, pair.service_id)
    business = _tenant_record(session, m.Tenants)
    cfg = _tenant_record(session, m.TenantConfig)
    if (
        any(x.status != "ACTIVE" for x in (pair, resource, service, business))
        or resource.kind == "STAFF"
        and not cfg.enabled_modules.get("providers", False)
    ):
        raise DomainError("Booking target is inactive")
    fields(session, customer, "CUSTOMER", required_only=True)
    fields(session, service, "SERVICE", required_only=True)
    if resource.kind == "STAFF":
        required_values = session.scalar(
            text("SELECT omnibook.booking_provider_fields(:t,:customer,:pair)"),
            {"t": principal.tenant_id, "customer": customer.id, "pair": pair.id},
        )
        if required_values is None:
            raise PermissionError("Provider validation requires booking permission")
        fields(
            session,
            m.Providers(tenant_id=principal.tenant_id, id=resource.id),
            "PROVIDER",
            required_only=True,
            resolved_values=required_values,
        )
    total = service.duration_minutes + service.buffer_time_minutes
    try:
        end = start_at + timedelta(minutes=total)
    except OverflowError:
        raise DomainError("Booking time is outside the supported datetime range") from None
    if not session.execute(
        text("SELECT omnibook.slot_available(:t,:pair,:a,:b)"),
        {"t": principal.tenant_id, "pair": pair.id, "a": start_at, "b": end},
    ).scalar_one():
        raise DomainError("Time is unavailable")
    value = service.base_price if agreed_amount is None else amount(agreed_amount)
    if (
        agreed_amount is not None
        and not session.execute(
            text("SELECT omnibook.has_role(:t,:u,ARRAY['ADMIN','RECEPTIONIST'])"),
            {"t": principal.tenant_id, "u": principal.user_id},
        ).scalar_one()
    ):
        raise PermissionError("Price override requires staff permission")
    record = m.Appointments(
        tenant_id=principal.tenant_id,
        tracking_code=secrets.token_urlsafe(18),
        customer_id=customer_id,
        resource_service_id=pair.id,
        start_at=start_at,
        duration_at_booking=service.duration_minutes,
        buffer_at_booking=service.buffer_time_minutes,
        amount_at_booking=amount(value),
        currency=service.currency,
        status="PENDING",
        form_schema_id=form_schema_id,
        custom_intake_data=copy.deepcopy(json_object(custom_data, allow_none=True)),
        replaces_appointment_id=replaces_appointment_id,
    )
    custom_input(session, record, "APPOINTMENT", service_id=pair.service_id)
    fields(session, record, "APPOINTMENT", supplied={"form_schema_id"})
    session.add(record)
    session.flush()
    session.execute(
        text("SELECT omnibook.add_event(:t,:a,NULL,'PENDING',:u,NULL)"),
        {"t": principal.tenant_id, "a": record.id, "u": principal.user_id},
    )
    return record


def change_status(
    session: Session, appointment_id: int, new_status: str, *, reason: str | None = None
) -> m.Appointments:
    principal = lock_write(session)
    record = get_record(session, m.Appointments, appointment_id)
    pair = get_record(session, m.ResourceServices, record.resource_service_id)
    _lock_booking(session, record.customer_id, [pair.resource_id], [record.id])
    previous = record.status
    if new_status not in CONTRACT["transitions"].get(previous, []):
        raise DomainError("Invalid status transition")
    record.status = new_status
    session.flush()
    session.execute(
        text("SELECT omnibook.add_event(:t,:a,:p,:n,:u,:why)"),
        {
            "t": principal.tenant_id,
            "a": record.id,
            "p": previous,
            "n": new_status,
            "u": principal.user_id,
            "why": reason,
        },
    )
    return record


def reschedule(
    session: Session,
    appointment_id: int,
    *,
    resource_service_id: int,
    start_at: datetime,
    form_schema_id=None,
    custom_data=None,
    agreed_amount=None,
    reason: str | None = None,
) -> m.Appointments:
    principal = lock_write(session)
    old = get_record(session, m.Appointments, appointment_id)
    old_pair = get_record(session, m.ResourceServices, old.resource_service_id)
    new_pair = get_record(session, m.ResourceServices, resource_service_id)
    _lock_booking(session, old.customer_id, [old_pair.resource_id, new_pair.resource_id], [old.id])
    if old.status not in ("PENDING", "CONFIRMED"):
        raise DomainError("Only active bookings can be rescheduled")
    if (
        session.scalar(
            select(m.Appointments.id).where(
                m.Appointments.tenant_id == principal.tenant_id,
                m.Appointments.replaces_appointment_id == old.id,
            )
        )
        is not None
    ):
        raise DomainError("Booking already has a replacement")
    manager = session.execute(
        text(
            "SELECT omnibook.has_role(:t,:u,ARRAY['ADMIN','RECEPTIONIST']) OR (omnibook.has_role(:t,:u,ARRAY['PROVIDER']) AND omnibook.own_provider(:t,:r))"
        ),
        {"t": principal.tenant_id, "u": principal.user_id, "r": old_pair.resource_id},
    ).scalar_one()
    # Keep cancellation and replacement atomic when the caller catches a failure.
    with session.begin_nested():
        change_status(
            session,
            old.id,
            "CANCELLED_BY_PROVIDER" if manager else "CANCELLED_BY_CUSTOMER",
            reason=reason,
        )
        return book(
            session,
            customer_id=old.customer_id,
            resource_service_id=resource_service_id,
            start_at=start_at,
            form_schema_id=form_schema_id,
            custom_data=custom_data,
            agreed_amount=agreed_amount,
            replaces_appointment_id=old.id,
        )
