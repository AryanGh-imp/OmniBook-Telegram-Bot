"""Explicit profiles input, patch and response contracts."""

from datetime import datetime

from pydantic import Field

from .common import (
    DTO,
    Day,
    Identifier,
    JsonObject,
    PatchDTO,
    Text,
)


class CustomerCreate(DTO):
    membership_code: Text
    membership_id: Identifier | None = None
    first_name: Text | None = None
    last_name: Text | None = None
    national_id: Text | None = None
    birth_date: Day | None = None
    form_schema_id: Identifier | None = None
    custom_data: JsonObject = Field(default_factory=dict)


class CustomerPatch(PatchDTO):
    membership_code: Text | None = None
    membership_id: Identifier | None = None
    first_name: Text | None = None
    last_name: Text | None = None
    national_id: Text | None = None
    birth_date: Day | None = None
    form_schema_id: Identifier | None = None
    custom_data: JsonObject | None = None
    nonnullable = frozenset(["membership_code", "custom_data"])


class CustomerView(DTO):
    id: Identifier
    registered_at: datetime
    membership_code: Text
    membership_id: Identifier | None
    first_name: Text | None
    last_name: Text | None
    national_id: Text | None
    birth_date: Day | None
    form_schema_id: Identifier | None
    custom_data: JsonObject


class ProviderCreate(DTO):
    personnel_code: Text
    membership_id: Identifier | None = None
    first_name: Text | None = None
    last_name: Text | None = None
    national_id: Text | None = None
    birth_date: Day | None = None
    job_title: Text | None = None
    calendar_color: Text | None = None
    form_schema_id: Identifier | None = None
    custom_data: JsonObject = Field(default_factory=dict)


class ProviderPatch(PatchDTO):
    personnel_code: Text | None = None
    membership_id: Identifier | None = None
    first_name: Text | None = None
    last_name: Text | None = None
    national_id: Text | None = None
    birth_date: Day | None = None
    job_title: Text | None = None
    calendar_color: Text | None = None
    form_schema_id: Identifier | None = None
    custom_data: JsonObject | None = None
    nonnullable = frozenset(["personnel_code", "custom_data"])


class ProviderView(DTO):
    id: Identifier
    personnel_code: Text
    membership_id: Identifier | None
    first_name: Text | None
    last_name: Text | None
    national_id: Text | None
    birth_date: Day | None
    job_title: Text | None
    calendar_color: Text | None
    form_schema_id: Identifier | None
    custom_data: JsonObject


class CustomerPhoneCreate(DTO):
    customer_id: Identifier
    phone_number: Text
    label: Text | None = None


class CustomerPhonePatch(PatchDTO):
    phone_number: Text | None = None
    label: Text | None = None
    nonnullable = frozenset(["phone_number"])


class CustomerPhoneView(DTO):
    id: Identifier
    customer_id: Identifier
    phone_number: Text
    label: Text | None


class CustomerAddressCreate(DTO):
    customer_id: Identifier
    province: Text | None = None
    city: Text | None = None
    street: Text | None = None
    building_number: Text | None = None
    postal_code: Text | None = None


class CustomerAddressPatch(PatchDTO):
    province: Text | None = None
    city: Text | None = None
    street: Text | None = None
    building_number: Text | None = None
    postal_code: Text | None = None


class CustomerAddressView(DTO):
    id: Identifier
    customer_id: Identifier
    province: Text | None
    city: Text | None
    street: Text | None
    building_number: Text | None
    postal_code: Text | None


class ProviderPhoneCreate(DTO):
    provider_id: Identifier
    phone_number: Text
    label: Text | None = None


class ProviderPhonePatch(PatchDTO):
    phone_number: Text | None = None
    label: Text | None = None
    nonnullable = frozenset(["phone_number"])


class ProviderPhoneView(DTO):
    id: Identifier
    provider_id: Identifier
    phone_number: Text
    label: Text | None
