"""Reusable HTTP field constraints and strict write contracts."""

from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Any, ClassVar, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)

from ...domain import DomainError, amount, json_object


def nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("Nonblank text required")
    return value


def money(value: object) -> Decimal:
    if not isinstance(value, (str, Decimal)):
        raise ValueError("Money must be an exact decimal string")
    try:
        return amount(value)
    except DomainError:
        raise ValueError("Invalid monetary amount") from None


def object_value(value: object) -> dict[str, Any]:
    try:
        return json_object(value)
    except DomainError:
        raise ValueError("Invalid JSON object") from None


def iso_value(value: object) -> object:
    if not isinstance(value, (str, date, datetime, time)):
        raise ValueError("ISO formatted date or time required")
    return value


Identifier = Annotated[int, Field(strict=True, gt=0, lt=2**63)]
Text = Annotated[str, Field(strict=True, min_length=1, max_length=2048), AfterValidator(nonblank)]
LongText = Annotated[
    str, Field(strict=True, min_length=1, max_length=8192), AfterValidator(nonblank)
]
Money = Annotated[Decimal, BeforeValidator(money), Field(ge=0, max_digits=18, decimal_places=2)]
JsonObject = Annotated[dict[str, Any], BeforeValidator(object_value)]


def date_value(value: object) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str) and len(value) == 10 and value[4] == value[7] == "-":
        return date.fromisoformat(value)
    raise ValueError("Calendar date in YYYY-MM-DD format required")


Day = Annotated[date, BeforeValidator(date_value)]


def civil_clock(value: time) -> time:
    if value.tzinfo is not None:
        raise ValueError("Civil schedule times must not include a timezone")
    return value


Clock = Annotated[time, BeforeValidator(iso_value), AfterValidator(civil_clock)]


class DTO(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True, hide_input_in_errors=True)


class ErrorDetail(DTO):
    path: list[str | int]
    type: str


class ErrorBody(DTO):
    code: str
    message: str
    details: list[ErrorDetail] | None = None


class ErrorResponse(DTO):
    error: ErrorBody


class PatchDTO(DTO):
    nonnullable: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="after")
    def valid_changes(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("At least one change is required")
        if any(getattr(self, key) is None for key in self.model_fields_set & self.nonnullable):
            raise ValueError("Required fields cannot be null")
        return self


Instant = Annotated[AwareDatetime, BeforeValidator(iso_value)]
