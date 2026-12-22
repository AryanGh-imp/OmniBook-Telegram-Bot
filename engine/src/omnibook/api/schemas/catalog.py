"""Explicit catalog input, patch and response contracts."""

from typing import Annotated, Literal

from pydantic import Field

from .common import DTO, Identifier, LongText, Money, PatchDTO, Text

ActiveStatus = Literal["ACTIVE", "INACTIVE"]


class CategoryCreate(DTO):
    name: Text


class CategoryPatch(PatchDTO):
    name: Text | None = None
    nonnullable = frozenset(["name"])


class CategoryView(DTO):
    id: Identifier
    name: Text


class ServiceCreate(DTO):
    category_id: Identifier | None = None
    title: Text
    description: LongText | None = None
    duration_minutes: Annotated[int, Field(strict=True, gt=0, le=10080)]
    buffer_time_minutes: Annotated[int, Field(strict=True, ge=0, le=10080)] = 0
    base_price: Money
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    status: ActiveStatus = "ACTIVE"


class ServicePatch(PatchDTO):
    category_id: Identifier | None = None
    title: Text | None = None
    description: LongText | None = None
    duration_minutes: Annotated[int, Field(strict=True, gt=0, le=10080)] | None = None
    buffer_time_minutes: Annotated[int, Field(strict=True, ge=0, le=10080)] | None = None
    base_price: Money | None = None
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")] | None = None
    status: ActiveStatus | None = None
    nonnullable = frozenset(
        ["title", "duration_minutes", "buffer_time_minutes", "base_price", "currency", "status"]
    )


class ServiceView(DTO):
    id: Identifier
    category_id: Identifier | None
    title: Text
    description: LongText | None
    duration_minutes: Annotated[int, Field(strict=True, gt=0, le=10080)]
    buffer_time_minutes: Annotated[int, Field(strict=True, ge=0, le=10080)]
    base_price: Money
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    status: ActiveStatus


class ResourcePatch(PatchDTO):
    name: Text | None = None
    kind: Literal["STAFF", "BUSINESS_CALENDAR"] | None = None
    status: ActiveStatus | None = None
    nonnullable = frozenset(["name", "kind", "status"])


class ResourceView(DTO):
    id: Identifier
    name: Text
    kind: Literal["STAFF", "BUSINESS_CALENDAR"]
    status: ActiveStatus


class QualificationCreate(DTO):
    resource_id: Identifier
    service_id: Identifier
    status: ActiveStatus = "ACTIVE"


class QualificationPatch(PatchDTO):
    resource_id: Identifier | None = None
    service_id: Identifier | None = None
    status: ActiveStatus | None = None
    nonnullable = frozenset(["resource_id", "service_id", "status"])


class QualificationView(DTO):
    id: Identifier
    resource_id: Identifier
    service_id: Identifier
    status: ActiveStatus
