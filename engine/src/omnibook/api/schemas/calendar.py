"""Explicit calendar input, patch and response contracts."""

from typing import Annotated

from pydantic import Field

from .common import DTO, Clock, Day, Identifier, Instant, PatchDTO, Text


class ScheduleCreate(DTO):
    resource_id: Identifier
    weekday: Annotated[
        int,
        Field(
            strict=True,
            ge=0,
            le=6,
            description="Saturday=0, Sunday=1, Monday=2, Tuesday=3, Wednesday=4, Thursday=5, Friday=6",
        ),
    ]
    start_time: Clock
    end_time: Clock
    valid_from: Day
    valid_until: Day | None = None


class SchedulePatch(PatchDTO):
    resource_id: Identifier | None = None
    weekday: (
        Annotated[
            int,
            Field(
                strict=True,
                ge=0,
                le=6,
                description="Saturday=0, Sunday=1, Monday=2, Tuesday=3, Wednesday=4, Thursday=5, Friday=6",
            ),
        ]
        | None
    ) = None
    start_time: Clock | None = None
    end_time: Clock | None = None
    valid_from: Day | None = None
    valid_until: Day | None = None
    nonnullable = frozenset(["resource_id", "weekday", "start_time", "end_time", "valid_from"])


class ScheduleView(DTO):
    id: Identifier
    resource_id: Identifier
    weekday: Annotated[
        int,
        Field(
            strict=True,
            ge=0,
            le=6,
            description="Saturday=0, Sunday=1, Monday=2, Tuesday=3, Wednesday=4, Thursday=5, Friday=6",
        ),
    ]
    start_time: Clock
    end_time: Clock
    valid_from: Day
    valid_until: Day | None


class ScheduleBreakCreate(DTO):
    schedule_id: Identifier
    start_time: Clock
    end_time: Clock


class ScheduleBreakPatch(PatchDTO):
    schedule_id: Identifier | None = None
    start_time: Clock | None = None
    end_time: Clock | None = None
    nonnullable = frozenset(["schedule_id", "start_time", "end_time"])


class ScheduleBreakView(DTO):
    id: Identifier
    schedule_id: Identifier
    start_time: Clock
    end_time: Clock


class ScheduleExceptionCreate(DTO):
    resource_id: Identifier | None = None
    start_at: Instant
    end_at: Instant
    reason: Text | None = None


class ScheduleExceptionPatch(PatchDTO):
    resource_id: Identifier | None = None
    start_at: Instant | None = None
    end_at: Instant | None = None
    reason: Text | None = None
    nonnullable = frozenset(["start_at", "end_at"])


class ScheduleExceptionView(DTO):
    id: Identifier
    resource_id: Identifier | None
    start_at: Instant
    end_at: Instant
    reason: Text | None
