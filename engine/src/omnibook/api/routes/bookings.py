"""Booking commands commit before an HTTP success response is constructed."""

from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy import select

from ... import services
from ...db import models as m
from ...db.session import transaction
from ..dependencies import Verified
from ..schemas.bookings import (
    BookingCreate,
    BookingReschedule,
    BookingTransition,
    BookingView,
    EventView,
    ResourceCreate,
)
from ..schemas.catalog import ResourceView
from ..schemas.common import Day
from .records import RecordId, record_router

router = APIRouter(tags=["bookings"])
router.include_router(
    record_router("appointments", m.Appointments, None, None, BookingView, allow_delete=False)
)


@router.post("/appointments", response_model=BookingView, status_code=201)
def book(payload: BookingCreate, request: Request, identity: Verified) -> BookingView:
    with transaction(request.app.state.engine, identity) as session:
        result = BookingView.model_validate(services.book(session, **payload.model_dump()))
    return result


@router.post("/appointments/{identifier}/status", response_model=BookingView)
def transition(
    identifier: RecordId, payload: BookingTransition, request: Request, identity: Verified
) -> BookingView:
    with transaction(request.app.state.engine, identity) as session:
        result = BookingView.model_validate(
            services.change_status(session, identifier, **payload.model_dump())
        )
    return result


@router.post("/appointments/{identifier}/reschedule", response_model=BookingView, status_code=201)
def reschedule(
    identifier: RecordId, payload: BookingReschedule, request: Request, identity: Verified
) -> BookingView:
    with transaction(request.app.state.engine, identity) as session:
        result = BookingView.model_validate(
            services.reschedule(session, identifier, **payload.model_dump())
        )
    return result


@router.get("/appointments/{identifier}/events", response_model=list[EventView])
def events(
    identifier: RecordId,
    request: Request,
    identity: Verified,
    after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[EventView]:
    with transaction(request.app.state.engine, identity) as session:
        services.get_record(session, m.Appointments, identifier)
        result = [
            EventView.model_validate(row)
            for row in session.scalars(
                select(m.AppointmentLogs)
                .where(
                    m.AppointmentLogs.tenant_id == identity.tenant_id,
                    m.AppointmentLogs.appointment_id == identifier,
                    m.AppointmentLogs.sequence_no > after,
                )
                .order_by(m.AppointmentLogs.sequence_no)
                .limit(limit)
            )
        ]
    return result


@router.get("/availability", response_model=list[str])
def availability(
    request: Request,
    identity: Verified,
    resource_service_id: Annotated[int, Query(gt=0, lt=2**63)],
    day: Day,
    step_minutes: Annotated[int, Query(ge=1, le=120)] = 15,
) -> list[str]:
    with transaction(request.app.state.engine, identity) as session:
        result = [
            slot.isoformat()
            for slot in services.available_slots(
                session, resource_service_id=resource_service_id, day=day, step_minutes=step_minutes
            )
        ]
    return result


@router.post("/resources", response_model=ResourceView, status_code=201, tags=["resources"])
def resource(payload: ResourceCreate, request: Request, identity: Verified) -> ResourceView:
    with transaction(request.app.state.engine, identity) as session:
        result = ResourceView.model_validate(
            services.create_resource(session, **payload.model_dump(exclude_unset=True))
        )
    return result
