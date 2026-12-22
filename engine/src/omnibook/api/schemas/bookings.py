"""Booking commands expose business inputs, never stored snapshots or actor fields."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field

from .common import DTO, Identifier, Instant, JsonObject, Money, Text
from .profiles import ProviderCreate

BookingStatus = Literal[
    "PENDING", "CONFIRMED", "COMPLETED", "NO_SHOW", "CANCELLED_BY_CUSTOMER", "CANCELLED_BY_PROVIDER"
]


class BookingCreate(DTO):
    customer_id: Identifier
    resource_service_id: Identifier
    start_at: Instant
    form_schema_id: Identifier | None = None
    custom_data: JsonObject = Field(default_factory=dict)
    agreed_amount: Money | None = None


class BookingReschedule(DTO):
    resource_service_id: Identifier
    start_at: Instant
    form_schema_id: Identifier | None = None
    custom_data: JsonObject = Field(default_factory=dict)
    agreed_amount: Money | None = None
    reason: Text | None = None


class BookingTransition(DTO):
    new_status: BookingStatus
    reason: Text | None = None


class BookingView(DTO):
    id: Identifier
    tracking_code: str
    customer_id: Identifier
    resource_service_id: Identifier
    start_at: datetime
    end_at: datetime
    duration_at_booking: int
    buffer_at_booking: int
    amount_at_booking: Decimal
    currency: str
    status: BookingStatus
    form_schema_id: Identifier | None
    custom_intake_data: JsonObject
    replaces_appointment_id: Identifier | None


class EventView(DTO):
    id: Identifier
    appointment_id: Identifier
    sequence_no: int
    changed_at: datetime
    from_status: BookingStatus | None
    to_status: BookingStatus
    actor_kind: str
    reason: str | None


class ResourceCreate(DTO):
    name: str = Field(min_length=1, max_length=2048)
    kind: Literal["STAFF", "BUSINESS_CALENDAR"]
    provider_data: ProviderCreate | None = None
