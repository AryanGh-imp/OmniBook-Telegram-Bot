"""Regression checks for service boundaries and availability query cost."""

import cProfile
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import event

from omnibook import services as svc
from omnibook.db import models as m
from omnibook.db.session import transaction
from omnibook.domain import DomainError
from omnibook.provisioning import provision_admin
from omnibook.services.availability import _candidate_starts


@pytest.mark.parametrize(
    "model,identifier",
    [(m.TenantConfig, True), (m.TenantConfig, 1.0), (m.Services, "4"), (m.Services, 4.0)],
)
def test_record_identifiers_do_not_accept_coercion(db, admin, model, identifier):
    with transaction(db["engine"], admin) as session:
        session.get(model, 1 if model is m.TenantConfig else (1, 4))
        with pytest.raises(DomainError):
            svc.update_record(session, model, identifier)
        svc.update_record(session, m.Services, 4, description="Valid subsequent update")


@pytest.mark.parametrize(
    "start_at",
    [
        datetime.max.replace(tzinfo=timezone.utc),
        datetime.min.replace(tzinfo=timezone(timedelta(hours=14))),
    ],
)
def test_booking_datetime_overflow_is_a_domain_error(db, admin, start_at):
    with transaction(db["engine"], admin) as session, pytest.raises(DomainError):
        svc.book(session, customer_id=7, resource_service_id=9, start_at=start_at)


@pytest.mark.parametrize("day", [date.min, date.max])
def test_availability_datetime_overflow_is_a_domain_error(db, admin, day):
    with transaction(db["engine"], admin) as session, pytest.raises(DomainError):
        svc.available_slots(session, 9, day)


@pytest.mark.parametrize("tenant_id", [True, 1.0, "1", None, 0, -1, 2**63])
def test_admin_provisioning_validates_tenant_before_database_access(tenant_id):
    engine = Mock()
    with pytest.raises(DomainError):
        provision_admin(engine, tenant_id=tenant_id, login="new_admin", password="Long-password-12")
    engine.begin.assert_not_called()


def test_availability_uses_one_database_availability_query(db, admin):
    queries = []
    durations = []
    profiler = cProfile.Profile()

    def observed(connection, cursor, statement, parameters, context, executemany):
        if "slot_available" in statement:
            queries.append(statement)

    event.listen(db["engine"], "before_cursor_execute", observed)
    try:
        with transaction(db["engine"], admin) as session:
            day = (db["start"] + timedelta(hours=5.5)).date()
            for repeat in range(3):
                started = perf_counter()
                if repeat == 0:
                    profiler.enable()
                slots = svc.available_slots(session, 9, day)
                profiler.disable()
                durations.append(perf_counter() - started)
                assert db["start"] in slots
                assert slots == sorted(set(slots))
    finally:
        event.remove(db["engine"], "before_cursor_execute", observed)
    destination = os.environ.get("OMNIBOOK_REVIEW_OUTPUT")
    if destination:
        directory = Path(destination).resolve()
        assert directory.is_relative_to(Path.cwd().resolve() / "Project Reports")
        directory.mkdir(exist_ok=True)
        (directory / "availability_measurement.json").write_text(
            json.dumps(
                {
                    "availability_queries_per_call": len(queries) // 3,
                    "median_seconds": median(durations),
                    "slot_count": len(slots),
                },
                indent=2,
            )
            + "\n",
            encoding="utf8",
        )
        profiler.dump_stats(directory / "availability.prof")
    assert len(queries) == 3


@pytest.mark.parametrize(
    "zone,day,count",
    [
        ("America/New_York", date(2027, 3, 14), 92),
        ("America/New_York", date(2027, 11, 7), 92),
        ("Pacific/Apia", date(2011, 12, 30), 0),
        ("Asia/Kolkata", date(2027, 1, 9), 96),
    ],
)
def test_civil_candidates_preserve_dst_and_skipped_days(zone, day, count):
    starts = _candidate_starts(day, ZoneInfo(zone), 15, datetime(2000, 1, 1, tzinfo=timezone.utc))
    assert len(starts) == count
    assert starts == sorted(set(starts))
    assert all(start.astimezone(ZoneInfo(zone)).date() == day for start in starts)


def test_booking_relies_on_rls_aware_availability_without_repeating_visible_overlap_query(
    db, admin
):
    observed = []

    def capture(connection, cursor, statement, parameters, context, executemany):
        if statement.lstrip().startswith("SELECT") and '"Appointments"' in statement:
            observed.append(statement)

    event.listen(db["engine"], "before_cursor_execute", capture)
    try:
        with transaction(db["engine"], admin) as session:
            result = svc.book(session, customer_id=7, resource_service_id=9, start_at=db["start"])
            assert result.status == "PENDING"
    finally:
        event.remove(db["engine"], "before_cursor_execute", capture)
    assert not observed


def test_text_form_definition_keys_remain_supported(db, admin):
    with transaction(db["engine"], admin) as session:
        definition = svc.get_record(session, m.FormDefinitions, "intake")
        assert definition.schema_key == "intake"
