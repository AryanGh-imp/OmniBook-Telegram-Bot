"""Civil-time slot candidates and one PostgreSQL availability query per day."""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..db import models as m
from ..domain import DomainError
from ._queries import _tenant_record, get_record


def _candidate_starts(
    day: date, zone: ZoneInfo, step_minutes: int, now: datetime
) -> list[datetime]:
    local_start = datetime.combine(day, time.min)
    result = []
    try:
        for minute in range(0, 1440, step_minutes):
            wall = local_start + timedelta(minutes=minute)
            candidates = set()
            for fold in (0, 1):
                candidate = wall.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
                if candidate.astimezone(zone).replace(tzinfo=None) == wall:
                    candidates.add(candidate)
            # Exclude both nonexistent and ambiguous civil times.
            if len(candidates) == 1:
                start = candidates.pop()
                if start >= now:
                    result.append(start)
    except (OverflowError, ValueError):
        raise DomainError("Date is outside the supported datetime range") from None
    return result


def available_slots(
    session: Session, resource_service_id: int, day: date, step_minutes: int = 15
) -> list[datetime]:
    if not isinstance(day, date) or isinstance(day, datetime):
        raise DomainError("A date without a time is required")
    if day in (date.min, date.max):
        raise DomainError("Date is outside the supported datetime range")
    if (
        isinstance(step_minutes, bool)
        or not isinstance(step_minutes, int)
        or not 1 <= step_minutes <= 120
    ):
        raise DomainError("Invalid slot step")
    principal = session.info["principal"]
    pair = get_record(session, m.ResourceServices, resource_service_id)
    service = get_record(session, m.Services, pair.service_id)
    resource = get_record(session, m.BookingResources, pair.resource_id)
    if any(target.status != "ACTIVE" for target in (pair, service, resource)):
        return []
    zone = ZoneInfo(_tenant_record(session, m.Tenants).timezone)
    minutes = service.duration_minutes + service.buffer_time_minutes
    latest = datetime.max.replace(tzinfo=timezone.utc) - timedelta(minutes=minutes)
    starts = [
        start
        for start in _candidate_starts(day, zone, step_minutes, datetime.now(timezone.utc))
        if start <= latest
    ]
    if not starts:
        return []
    # The owner function retains RLS-aware overlap, module and calendar checks.
    return list(
        session.scalars(
            text(
                "SELECT start_at FROM unnest(CAST(:starts AS timestamptz[])) AS candidates(start_at) "
                "WHERE omnibook.slot_available(:tenant,:pair,start_at,"
                "start_at + :minutes * interval '1 minute') ORDER BY start_at"
            ),
            {"starts": starts, "tenant": principal.tenant_id, "pair": pair.id, "minutes": minutes},
        )
    )
