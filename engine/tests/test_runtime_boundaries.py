"""Regression coverage for atomic operations and public input boundaries."""

import os
import subprocess
import sys
from datetime import date, datetime
from typing import Any
from unittest.mock import Mock

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from omnibook import services as svc
from omnibook.auth import authenticate, username, verify_password
from omnibook.db import models as m
from omnibook.db.session import Principal, make_engine, transaction
from omnibook.domain import DomainError


@pytest.mark.parametrize("failure", ["naive", "payload", "form"])
def test_reschedule_failure_is_local_to_operation(db, admin, failure):
    with transaction(db["engine"], admin) as session:
        original = session.get(m.Appointments, (1, 20))
        options = {"start_at": db["start"]}
        if failure == "naive":
            options["start_at"] = db["start"].replace(tzinfo=None)
        elif failure == "payload":
            options["custom_data"] = []
        else:
            options["form_schema_id"] = 999999
        with pytest.raises(DomainError):
            svc.reschedule(session, 20, resource_service_id=9, **options)
        assert original.status == "PENDING"
        assert (
            session.scalar(
                select(func.count())
                .select_from(m.AppointmentLogs)
                .where(m.AppointmentLogs.tenant_id == 1, m.AppointmentLogs.appointment_id == 20)
            )
            == 1
        )
        svc.update_record(session, m.Services, 4, description="Unrelated successful operation")
    with transaction(db["engine"], admin) as session:
        assert session.get(m.Appointments, (1, 20)).status == "PENDING"
        assert session.get(m.Services, (1, 4)).description == "Unrelated successful operation"


@pytest.mark.parametrize(
    "model,changes",
    [
        (m.Tenants, {"name": "Wrong target"}),
        (m.TenantConfig, {"branding": {"title": "Wrong target"}}),
    ],
)
def test_update_rejects_foreign_tenant_target(db, admin, model, changes):
    with transaction(db["engine"], admin) as session:
        with pytest.raises(DomainError):
            svc.update_record(session, model, 2, **changes)


def test_membership_role_updates_require_dedicated_commands(db, admin):
    with transaction(db["engine"], admin) as session:
        with pytest.raises(DomainError):
            svc.update_record(session, m.MembershipRoles, 1)


@pytest.mark.parametrize("field", ["tenant_id", "user_id"])
@pytest.mark.parametrize("invalid", [True, 1.5, "1", None, 0, -1, 2**63])
def test_principal_rejects_non_positive_bigint_identity(field, invalid):
    values = {"tenant_id": 1, "user_id": 1, field: invalid}
    with pytest.raises(ValueError):
        Principal(**values)


def test_principal_accepts_postgresql_bigint_limit():
    assert Principal(2**63 - 1, 1).tenant_id == 2**63 - 1


@pytest.mark.parametrize("invalid", [None, 12, True, []])
def test_username_rejects_non_text_input(invalid: Any):
    with pytest.raises(ValueError):
        username(invalid)


@pytest.mark.parametrize("invalid", [None, True, 1, b"hash"])
def test_password_verification_rejects_non_text_hash(invalid: Any):
    assert not verify_password(invalid, "Long-password-12")


@pytest.mark.parametrize(
    "url", [None, "not-a-url", "postgresql+psycopg://user:DO_NOT_LEAK@localhost:bad/db"]
)
def test_connection_url_errors_are_normalized(url):
    with pytest.raises(ValueError, match="Invalid PostgreSQL connection URL"):
        make_engine(url)


@pytest.mark.parametrize(
    "url", ["not-a-url", "postgresql+psycopg://user:DO_NOT_LEAK@localhost:bad/db"]
)
def test_cli_rejects_malformed_url_without_traceback_or_secret(url):
    environment = dict(os.environ, OMNIBOOK_MIGRATION_URL=url)
    result = subprocess.run(
        [sys.executable, "-B", "-m", "omnibook.cli", "migrate"],
        env=environment,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 2
    assert "Traceback" not in result.stderr and "DO_NOT_LEAK" not in result.stderr


@pytest.mark.parametrize("step", [True, False, 1.5, "15", None, 0, 121])
def test_slot_step_is_validated_before_database_access(step):
    with Session() as session, pytest.raises(DomainError):
        svc.available_slots(session, 9, date(2035, 1, 8), step)


@pytest.mark.parametrize("day", [None, "2035-01-08", datetime(2035, 1, 8)])
def test_slot_day_requires_a_date_without_time(day):
    with Session() as session, pytest.raises(DomainError):
        svc.available_slots(session, 9, day)


@pytest.mark.parametrize("tenant_id", [True, 1.5, "1", None, 0, -1, 2**63])
def test_authentication_rejects_invalid_tenant_before_database_access(tenant_id: Any):
    engine = Mock()
    with pytest.raises(PermissionError):
        authenticate(engine, tenant_id, "admin", "Long-password-12")
    engine.connect.assert_not_called()


@pytest.mark.parametrize("start_at", [None, "2035-01-08T10:00:00Z", date(2035, 1, 8)])
def test_booking_rejects_non_datetime_input(db, admin, start_at: Any):
    with transaction(db["engine"], admin) as session, pytest.raises(DomainError):
        svc.book(session, customer_id=7, resource_service_id=9, start_at=start_at)


@pytest.mark.parametrize("profile", [{"custom_data": []}, {"form_schema_id": 999999}])
def test_failed_provider_creation_does_not_leave_a_resource(db, admin, profile):
    with transaction(db["engine"], admin) as session:
        previous = session.scalar(select(func.count()).select_from(m.BookingResources))
        with pytest.raises(DomainError):
            svc.create_resource(
                session, name="Failed creation", kind="STAFF", provider_data=profile
            )
        assert session.scalar(select(func.count()).select_from(m.BookingResources)) == previous
        svc.update_record(session, m.Services, 4, description="Continued after profile failure")
