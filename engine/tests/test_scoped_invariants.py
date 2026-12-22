"""Regression checks for scoped deferred invariants and large-tenant booking latency."""

from datetime import datetime, time, timedelta, timezone
from time import perf_counter

import pytest
from conftest import native, owner_connection, raises_sqlstate
from sqlalchemy import text
from test_api import api_settings as api_settings
from test_api import client as client
from test_api import headers

from omnibook import services as svc
from omnibook.db import models as m
from omnibook.db.session import Principal, transaction
from omnibook.domain import DomainError


def test_scoped_schedule_change_rejects_uncovered_future_booking(db, admin):
    with pytest.raises(DomainError):
        with transaction(db["engine"], admin) as session:
            svc.update_record(session, m.WeeklySchedules, 5, start_time=time(10))
    with transaction(db["engine"], admin) as session:
        assert session.get(m.WeeklySchedules, (1, 5)).start_time == time(9)


def test_scoped_break_change_rejects_overlapping_break(db, admin):
    with pytest.raises(DomainError):
        with transaction(db["engine"], admin) as session:
            svc.create_record(
                session,
                m.ScheduleBreaks,
                schedule_id=5,
                start_time=time(12, 15),
                end_time=time(12, 45),
            )


def test_scoped_checks_reject_last_admin_removal_and_provider_deletion(db):
    with owner_connection(db) as connection:
        with raises_sqlstate("23514"):
            connection.execute(
                text(
                    'DELETE FROM omnibook."MembershipRoles" WHERE tenant_id=1 AND membership_id=1 AND role_id=1'
                )
            )
            connection.commit()
        connection.rollback()
    with owner_connection(db) as connection:
        with raises_sqlstate("23514"):
            connection.execute(
                text('DELETE FROM omnibook."ProviderPhones" WHERE tenant_id=1 AND provider_id=3')
            )
            connection.execute(text('DELETE FROM omnibook."Providers" WHERE tenant_id=1 AND id=3'))
            connection.commit()
        connection.rollback()


def test_scoped_checks_reject_overlapping_raw_booking(db):
    start = db["start"] - timedelta(minutes=60)
    with native(db, tenant=2, user=1) as connection:
        with raises_sqlstate("23514"):
            appointment_id = connection.execute(
                text(
                    'INSERT INTO omnibook."Appointments"(tenant_id,tracking_code,customer_id,'
                    "resource_service_id,start_at,duration_at_booking,buffer_at_booking,"
                    "amount_at_booking,currency,status) VALUES(2,'SCOPED_OVERLAP',7,9,:p0,"
                    "30,0,25.00,'USD','PENDING') RETURNING id"
                ),
                {"p0": start},
            ).scalar_one()
            connection.execute(
                text("SELECT omnibook.add_event(2,:p0,NULL,'PENDING',1,NULL)"),
                {"p0": appointment_id},
            )
            connection.commit()
        connection.rollback()


def test_scoped_writes_remain_fast_on_large_tenant(db):
    base = (datetime.now(timezone.utc) + timedelta(days=2)).date()
    seeded = 10000
    tables = (
        "Customers",
        "Appointments",
        "AppointmentLogs",
        "WeeklySchedules",
        "ScheduleBreaks",
        "ScheduleExceptions",
    )
    with owner_connection(db) as connection:
        try:
            for table in tables:
                connection.execute(text(f'ALTER TABLE omnibook."{table}" DISABLE TRIGGER USER'))
            connection.execute(text('DELETE FROM omnibook."AppointmentLogs" WHERE tenant_id=2'))
            connection.execute(text('DELETE FROM omnibook."Appointments" WHERE tenant_id=2'))
            connection.execute(text('DELETE FROM omnibook."ScheduleBreaks" WHERE tenant_id=2'))
            connection.execute(text('DELETE FROM omnibook."ScheduleExceptions" WHERE tenant_id=2'))
            connection.execute(text('DELETE FROM omnibook."WeeklySchedules" WHERE tenant_id=2'))
            for weekday in range(7):
                connection.execute(
                    text(
                        'INSERT INTO omnibook."WeeklySchedules"(tenant_id,resource_id,weekday,'
                        "start_time,end_time,valid_from,valid_until) VALUES(2,3,:p0,"
                        "'08:00','20:00',:p1,:p2)"
                    ),
                    {
                        "p0": weekday,
                        "p1": base - timedelta(days=1),
                        "p2": base + timedelta(days=600),
                    },
                )
            connection.execute(
                text(
                    'INSERT INTO omnibook."Customers"(tenant_id,membership_code) '
                    "SELECT 2,'BIG-'||lpad(g::text,6,'0') "
                    "FROM generate_series(1,CAST(:p0 AS integer)) g"
                ),
                {"p0": seeded},
            )
            connection.execute(
                text(
                    """WITH cust AS (
                           SELECT id, membership_code FROM omnibook."Customers"
                           WHERE tenant_id=2 AND membership_code LIKE 'BIG-%'
                       ), nums AS (
                           SELECT g FROM generate_series(1, CAST(:p0 AS integer)) g
                       )
                       INSERT INTO omnibook."Appointments"(tenant_id,tracking_code,customer_id,
                           resource_service_id,start_at,duration_at_booking,buffer_at_booking,
                           amount_at_booking,currency,status)
                       SELECT 2,'BIG-'||g,cust.id,9,
                              (((CAST(:p1 AS date) + ((g-1)/24)::int)::timestamp + time '08:00'
                                + (((g-1) % 24) * interval '30 minutes')) AT TIME ZONE 'Asia/Kolkata'),
                              30,0,25.00,'USD','PENDING'
                       FROM nums JOIN cust ON cust.membership_code='BIG-'||lpad(nums.g::text,6,'0')"""
                ),
                {"p0": seeded, "p1": base},
            )
            connection.execute(
                text(
                    'INSERT INTO omnibook."AppointmentLogs"(tenant_id,appointment_id,sequence_no,'
                    "changed_at,from_status,to_status,actor_kind,actor_user_id) "
                    "SELECT a.tenant_id,a.id,1,now(),NULL,'PENDING','HUMAN',1 "
                    'FROM omnibook."Appointments" a WHERE a.tenant_id=2'
                )
            )
            # Commit to clear pending foreign-key events before re-enabling user triggers.
            connection.commit()
        finally:
            try:
                for table in tables:
                    connection.execute(text(f'ALTER TABLE omnibook."{table}" ENABLE TRIGGER USER'))
                connection.commit()
            except Exception:
                connection.rollback()
                for table in tables:
                    connection.execute(text(f'ALTER TABLE omnibook."{table}" ENABLE TRIGGER USER'))
                connection.commit()
        assert (
            connection.scalar(
                text('SELECT count(*) FROM omnibook."Appointments" WHERE tenant_id=2')
            )
            == seeded
        )
        last_start, customer_id = connection.execute(
            text(
                'SELECT max(start_at), (SELECT id FROM omnibook."Customers" '
                "WHERE tenant_id=2 AND membership_code='BIG-000001') "
                'FROM omnibook."Appointments" WHERE tenant_id=2'
            )
        ).one()
    principal = Principal(2, 1)
    started = perf_counter()
    with transaction(db["engine"], principal) as session:
        booking = svc.book(
            session,
            customer_id=customer_id,
            resource_service_id=9,
            start_at=last_start + timedelta(minutes=30),
        )
    elapsed = perf_counter() - started
    assert booking.status == "PENDING"
    assert elapsed < 1.0, f"booking took {elapsed * 1000:.0f} ms"
    started = perf_counter()
    with transaction(db["engine"], principal) as session:
        replacement = svc.reschedule(
            session,
            booking.id,
            resource_service_id=9,
            start_at=last_start + timedelta(minutes=60),
        )
    elapsed = perf_counter() - started
    assert replacement.status == "PENDING"
    assert elapsed < 1.0, f"reschedule took {elapsed * 1000:.0f} ms"


def test_last_required_contact_cannot_move_to_another_customer(client, db, admin):
    with transaction(db["engine"], admin) as session:
        svc.create_record(
            session,
            m.FieldPolicies,
            target_scope="CUSTOMER",
            field_key="address",
            mode="REQUIRED",
            validation_rules={},
        )
        source = svc.create_record(session, m.Customers, membership_code="MOVE_SRC", custom_data={})
        target = svc.create_record(session, m.Customers, membership_code="MOVE_DST", custom_data={})
        source_phone = svc.create_record(
            session,
            m.CustomerPhones,
            customer_id=source.id,
            phone_number="+12025550191",
        )
        svc.create_record(
            session,
            m.CustomerPhones,
            customer_id=target.id,
            phone_number="+12025550192",
        )
        source_address = svc.create_record(
            session, m.CustomerAddresses, customer_id=source.id, city="Source"
        )
        svc.create_record(session, m.CustomerAddresses, customer_id=target.id, city="Target")
        source_id, target_id = source.id, target.id
        phone_id, address_id = source_phone.id, source_address.id

    auth_headers = headers(client)
    for path in (
        f"/v1/customer-phones/{phone_id}",
        f"/v1/customer-addresses/{address_id}",
    ):
        attempt = client.patch(path, headers=auth_headers, json={"customer_id": target_id})
        assert attempt.status_code == 422

    with pytest.raises(DomainError, match="ownership"):
        with transaction(db["engine"], admin) as session:
            svc.update_record(session, m.CustomerPhones, phone_id, customer_id=target_id)
    with pytest.raises(DomainError, match="ownership"):
        with transaction(db["engine"], admin) as session:
            svc.update_record(session, m.CustomerAddresses, address_id, customer_id=target_id)

    with owner_connection(db) as connection:
        for table, row_id in (
            ("CustomerPhones", phone_id),
            ("CustomerAddresses", address_id),
        ):
            with raises_sqlstate("23514"):
                connection.execute(
                    text(
                        f'UPDATE omnibook."{table}" SET customer_id=:p0 '
                        "WHERE tenant_id=1 AND id=:p1"
                    ),
                    {"p0": target_id, "p1": row_id},
                )
                connection.commit()
            connection.rollback()

    with native(db) as connection:
        assert (
            connection.scalar(
                text(
                    'SELECT customer_id FROM omnibook."CustomerPhones" WHERE tenant_id=1 AND id=:p0'
                ),
                {"p0": phone_id},
            )
            == source_id
        )
        assert (
            connection.scalar(
                text(
                    'SELECT customer_id FROM omnibook."CustomerAddresses" '
                    "WHERE tenant_id=1 AND id=:p0"
                ),
                {"p0": address_id},
            )
            == source_id
        )
