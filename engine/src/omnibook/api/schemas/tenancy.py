"""Explicit tenancy input, patch and response contracts."""

from typing import Literal

from .common import DTO, Identifier, JsonObject, PatchDTO, Text

ActiveStatus = Literal["ACTIVE", "INACTIVE"]


class MembershipCreate(DTO):
    user_id: Identifier
    supervisor_membership_id: Identifier | None = None
    status: ActiveStatus = "ACTIVE"


class MembershipPatch(PatchDTO):
    user_id: Identifier | None = None
    supervisor_membership_id: Identifier | None = None
    status: ActiveStatus | None = None
    nonnullable = frozenset(["user_id", "status"])


class MembershipView(DTO):
    id: Identifier
    user_id: Identifier
    supervisor_membership_id: Identifier | None
    status: ActiveStatus


class TenantPatch(PatchDTO):
    name: Text | None = None
    timezone: Text | None = None
    status: ActiveStatus | None = None
    nonnullable = frozenset(["name", "timezone", "status"])


class TenantView(DTO):
    id: Identifier
    name: Text
    timezone: Text
    status: ActiveStatus


class ConfigPatch(PatchDTO):
    industry_key: Text | None = None
    enabled_modules: JsonObject | None = None
    branding: JsonObject | None = None
    terminology: JsonObject | None = None
    booking_policy: JsonObject | None = None
    form_selection: JsonObject | None = None
    nonnullable = frozenset(
        [
            "industry_key",
            "enabled_modules",
            "branding",
            "terminology",
            "booking_policy",
            "form_selection",
        ]
    )


class ConfigView(DTO):
    id: Identifier
    industry_key: Text
    enabled_modules: JsonObject
    branding: JsonObject
    terminology: JsonObject
    booking_policy: JsonObject
    form_selection: JsonObject
