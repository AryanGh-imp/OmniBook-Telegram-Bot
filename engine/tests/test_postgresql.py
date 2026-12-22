import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone
from threading import Barrier

import pytest
from conftest import native, owner_connection, raises_sqlstate
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import selectinload

from omnibook import services as svc
from omnibook.auth import authenticate, hash_password, verify_password
from omnibook.db import models as m
from omnibook.db.session import Principal, make_engine, transaction
from omnibook.domain import DomainError, amount


def booking(session, db, **kw):
    values = dict(
        customer_id=7,
        resource_service_id=9,
        start_at=db["start"],
        form_schema_id=1,
        custom_data={"chief_complaint": "example"},
    )
    values.update(kw)
    return svc.book(session, **values)


def test_same_local_ids_and_rls(db, admin):
    with transaction(db["engine"], admin) as s:
        assert s.get(m.Customers, (1, 7)).first_name == "Alice"
        assert s.get(m.Customers, (2, 7)) is None
    with transaction(db["engine"], Principal(2, 1)) as s:
        assert s.get(m.Customers, (2, 7)).first_name == "Casey"


def test_customer_and_provider_visibility(db):
    with transaction(db["engine"], Principal(1, 4)) as s:
        assert list(s.scalars(select(m.Customers.id))) == [7]
        assert list(s.scalars(select(m.Appointments.id))) == [20]
        assert not list(s.scalars(select(m.Providers.id)))
    with transaction(db["engine"], Principal(1, 3)) as s:
        assert list(s.scalars(select(m.Providers.id))) == [3]
        assert list(s.scalars(select(m.Customers.id))) == [7]


def test_missing_and_stale_context(db):
    with db["engine"].connect() as c:
        assert c.execute(text('SELECT count(*) FROM omnibook."Customers"')).scalar_one() == 0
    with pytest.raises(PermissionError):
        with transaction(db["engine"], Principal(2, 4)):
            pass
    with owner_connection(db) as c:
        c.execute(text("UPDATE omnibook.\"Users\" SET status='INACTIVE' WHERE id=4"))
    with pytest.raises(PermissionError):
        with transaction(db["engine"], Principal(1, 4)):
            pass


def test_pool_context_is_transaction_local(db, admin):
    for principal in (admin, Principal(2, 1), Principal(1, 4)):
        with transaction(db["engine"], principal) as s:
            assert (
                s.execute(text("SELECT omnibook.ctx_tenant()")).scalar_one() == principal.tenant_id
            )
        with db["engine"].connect() as c:
            assert c.execute(text("SELECT omnibook.ctx_tenant(),omnibook.ctx_user()")).one() == (
                None,
                None,
            )
    with pytest.raises(RuntimeError):
        with transaction(db["engine"], admin):
            raise RuntimeError("rollback")
    with db["engine"].connect() as c:
        assert c.execute(text("SELECT omnibook.ctx_user()")).scalar_one() is None


def test_authentication_and_injection(db):
    assert authenticate(db["engine"], 1, " ADMIN_DEMO ", db["password"]) == Principal(1, 1)
    for login, pw in [
        ("admin_demo", "incorrect"),
        ("admin_demo' OR 1=1 --", db["password"]),
        ("missing", db["password"]),
    ]:
        with pytest.raises(PermissionError):
            authenticate(db["engine"], 1, login, pw)
    with pytest.raises(PermissionError):
        authenticate(db["engine"], 2, "customer_demo", db["password"])


def test_runtime_has_no_secret_or_owner_permissions(db):
    for query in [
        'SELECT password_hash FROM omnibook."Users"',
        "SET ROLE omnibook_owner",
        "SELECT omnibook.assert_tenant(1)",
        'TRUNCATE omnibook."Customers"',
    ]:
        with native(db) as c:
            with raises_sqlstate("42501"):
                c.execute(text(query))
            c.rollback()
    with owner_connection(db) as c:
        with raises_sqlstate("23514"):
            c.execute(text("UPDATE omnibook.\"Users\" SET password_hash='plain-text' WHERE id=1"))
        c.rollback()


def test_sanitized_database_errors(db, admin):
    with pytest.raises(DomainError) as exc:
        with transaction(db["engine"], admin) as s:
            svc.update_record(s, m.Services, 4, duration_minutes=0)
    assert "SELECT" not in str(exc.value) and "omnibook" not in str(exc.value)


def test_booking_and_derived_times(db, admin):
    with transaction(db["engine"], admin) as s:
        a = booking(s, db)
        new_id = a.id
        assert a.end_at - a.start_at == timedelta(minutes=50)
        assert a.occupied_until - a.start_at == timedelta(minutes=60)
    with native(db) as c:
        assert c.execute(
            text(
                'SELECT sequence_no,to_status FROM omnibook."AppointmentLogs" WHERE tenant_id=1 AND appointment_id=:p0'
            ),
            {"p0": new_id},
        ).fetchall() == [(1, "PENDING")]
        assert c.execute(
            text(
                "SELECT occupied_until-end_at FROM omnibook.appointment_times WHERE tenant_id=1 AND id=:p0"
            ),
            {"p0": new_id},
        ).fetchone()[0] == timedelta(minutes=10)


def test_customer_booking_checks_hidden_conflicts(db, admin):
    with transaction(db["engine"], admin) as s:
        booking(s, db, customer_id=8)
    with transaction(db["engine"], Principal(1, 4)) as s:
        assert s.scalar(select(m.Appointments.id).where(m.Appointments.customer_id == 8)) is None
        with pytest.raises(DomainError):
            booking(s, db)


@pytest.mark.parametrize("delta", [-15, 0, 30])
def test_native_sql_overlap_including_buffer(db, delta):
    start = db["start"] - timedelta(minutes=60) + timedelta(minutes=delta)
    with native(db) as c:
        with pytest.raises(DBAPIError):
            c.execute(
                text(
                    "INSERT INTO omnibook.\"Appointments\"(tenant_id,tracking_code,customer_id,resource_service_id,start_at,duration_at_booking,buffer_at_booking,amount_at_booking,currency,status,form_schema_id,custom_intake_data) VALUES(1,'SQL_TEST',7,9,:p0,50,10,5000000,'IRR','PENDING',1,'{\"chief_complaint\":\"test\"}') RETURNING id"
                ),
                {"p0": start},
            )
            aid = c.execute(
                text("SELECT id FROM omnibook.\"Appointments\" WHERE tracking_code='SQL_TEST'")
            ).fetchone()[0]
            c.execute(text("SELECT omnibook.add_event(1,:p0,NULL,'PENDING',1,NULL)"), {"p0": aid})
            c.commit()
        c.rollback()


@pytest.mark.parametrize(
    "change",
    [
        {"start_at": datetime(2030, 1, 1, tzinfo=timezone.utc)},
        {"amount_at_booking": 1},
        {"duration_at_booking": 30},
        {"buffer_at_booking": 0},
        {"custom_intake_data": {}},
        {"tracking_code": "changed"},
    ],
)
def test_native_booking_facts_immutable(db, change):
    key, value = next(iter(change.items()))
    with native(db) as c:
        with raises_sqlstate("23514"):
            c.execute(
                update(m.Appointments)
                .where(m.Appointments.tenant_id == 1, m.Appointments.id == 20)
                .values({key: value})
            )
        c.rollback()


def test_atomic_status_and_history(db, admin):
    with transaction(db["engine"], admin) as s:
        svc.change_status(s, 20, "CONFIRMED")
    with transaction(db["engine"], admin) as s:
        svc.change_status(s, 20, "CANCELLED_BY_PROVIDER")
    with native(db) as c:
        assert c.execute(
            text(
                'SELECT sequence_no,from_status,to_status FROM omnibook."AppointmentLogs" WHERE tenant_id=1 AND appointment_id=20 ORDER BY sequence_no'
            )
        ).fetchall() == [
            (1, None, "PENDING"),
            (2, "PENDING", "CONFIRMED"),
            (3, "CONFIRMED", "CANCELLED_BY_PROVIDER"),
        ]


def test_status_without_log_rolls_back(db):
    with native(db) as c:
        with raises_sqlstate("23514"):
            c.execute(
                text(
                    "UPDATE omnibook.\"Appointments\" SET status='CONFIRMED' WHERE tenant_id=1 AND id=20"
                )
            )
            c.commit()
        c.rollback()
        c.execute(
            text(
                "SELECT set_config('omnibook.tenant_id','1',true),set_config('omnibook.user_id','1',true)"
            )
        )
        assert (
            c.execute(
                text('SELECT status FROM omnibook."Appointments" WHERE tenant_id=1 AND id=20')
            ).fetchone()[0]
            == "PENDING"
        )


def test_customer_cannot_confirm_or_override_price(db):
    for command in ("confirm", "price"):
        with pytest.raises(PermissionError):
            with transaction(db["engine"], Principal(1, 4)) as s:
                if command == "confirm":
                    svc.change_status(s, 20, "CONFIRMED")
                else:
                    booking(s, db, agreed_amount=1)


def test_provider_can_confirm_assigned_booking(db):
    with transaction(db["engine"], Principal(1, 3)) as s:
        svc.change_status(s, 20, "CONFIRMED")


def test_reschedule_atomic_and_linked(db, admin):
    with transaction(db["engine"], admin) as s:
        a = svc.reschedule(
            s,
            20,
            resource_service_id=9,
            start_at=db["start"],
            form_schema_id=1,
            custom_data={"chief_complaint": "new"},
        )
        aid = a.id
    with transaction(db["engine"], admin) as s:
        assert s.get(m.Appointments, (1, 20)).status == "CANCELLED_BY_PROVIDER"
        a = s.scalar(
            select(m.Appointments)
            .where(m.Appointments.id == aid)
            .options(selectinload(m.Appointments.predecessor))
        )
        assert a.predecessor.id == 20


def test_reschedule_failure_preserves_original(db, admin):
    with pytest.raises(DomainError):
        with transaction(db["engine"], admin) as s:
            svc.reschedule(
                s,
                20,
                resource_service_id=9,
                start_at=db["start"] + timedelta(minutes=60),
                form_schema_id=1,
                custom_data={"chief_complaint": "new"},
            )
    with transaction(db["engine"], admin) as s:
        assert s.get(m.Appointments, (1, 20)).status == "PENDING"
        assert (
            s.scalar(select(m.AppointmentLogs.id).where(m.AppointmentLogs.sequence_no == 2)) is None
        )


def test_append_only_log_permissions_and_actor(db):
    for query in [
        'DELETE FROM omnibook."AppointmentLogs"',
        'UPDATE omnibook."AppointmentLogs" SET sequence_no=2',
        "SELECT omnibook.add_event(1,20,NULL,'PENDING',2,NULL)",
    ]:
        with native(db) as c:
            with raises_sqlstate("42501"):
                c.execute(text(query))
            c.rollback()


@pytest.mark.parametrize(
    "query",
    [
        'UPDATE omnibook."ResourceServices" SET service_id=100 WHERE tenant_id=1 AND id=9',
        "UPDATE omnibook.\"BookingResources\" SET kind='BUSINESS_CALENDAR' WHERE tenant_id=1 AND id=3",
        "UPDATE omnibook.\"FormSchemas\" SET definition='{}' WHERE tenant_id=1 AND id=1",
        "UPDATE omnibook.\"FormSchemas\" SET status='DRAFT' WHERE tenant_id=1 AND id=1",
        "UPDATE omnibook.\"FormDefinitions\" SET target_scope='CUSTOMER' WHERE tenant_id=1 AND schema_key='intake'",
        'DELETE FROM omnibook."Providers" WHERE tenant_id=1 AND id=3',
        "UPDATE omnibook.\"TenantMemberships\" SET status='INACTIVE' WHERE tenant_id=1 AND id=1",
        'UPDATE omnibook."TenantMemberships" SET supervisor_membership_id=2 WHERE tenant_id=1 AND id=1',
    ],
)
def test_native_domain_integrity(db, query):
    with native(db) as c:
        with pytest.raises(DBAPIError):
            c.execute(text(query))
            c.commit()
        c.rollback()


def test_disabled_optional_and_required_fields(db, admin):
    with transaction(db["engine"], Principal(2, 1)) as s:
        a = svc.create_record(s, m.Customers, membership_code="GUEST", custom_data={})
        assert a.national_id is None and a.birth_date is None
    with pytest.raises(DomainError):
        with transaction(db["engine"], Principal(2, 1)) as s:
            svc.create_record(
                s, m.Customers, membership_code="BAD", national_id="1234567890", custom_data={}
            )
    with pytest.raises(DomainError):
        with transaction(db["engine"], admin) as s:
            svc.create_record(s, m.Customers, membership_code="NO_PHONE", custom_data={})


def test_required_contact_can_be_collected_in_same_transaction(db, admin):
    with transaction(db["engine"], admin) as s:
        customer = svc.create_record(s, m.Customers, membership_code="NEW", custom_data={})
        svc.create_record(
            s, m.CustomerPhones, customer_id=customer.id, phone_number="+989199999999"
        )


@pytest.mark.parametrize(
    "rules",
    [
        {"min_length": -1},
        {"min_items": 1.5},
        {"not_future": "yes"},
        {"enum": []},
        {"minimum": "small"},
        {"min_length": 10, "max_length": 5},
        {"pattern": "["},
        {"unknown": True},
    ],
)
def test_native_rejects_invalid_policies(db, admin, rules):
    with pytest.raises(DomainError):
        with transaction(db["engine"], admin) as s:
            svc.update_record(s, m.FieldPolicies, 1, validation_rules=rules)


def test_field_pattern_and_address_schema(db, admin):
    with transaction(db["engine"], admin) as s:
        svc.update_record(s, m.FieldPolicies, 1, validation_rules={"pattern": "[0-9]{10}"})
        svc.create_record(
            s,
            m.FieldPolicies,
            target_scope="CUSTOMER",
            field_key="address",
            mode="OPTIONAL",
            validation_rules={
                "schema": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["city"],
                        "properties": {"city": {"type": "string"}},
                    },
                }
            },
        )
    with pytest.raises(DomainError):
        with transaction(db["engine"], admin) as s:
            svc.update_record(s, m.Customers, 7, national_id="bad")
    with pytest.raises(DomainError):
        with transaction(db["engine"], admin) as s:
            svc.create_record(s, m.CustomerAddresses, customer_id=7, street="sample")


def test_policy_change_preserves_history_and_blocks_fresh_booking(db, admin):
    with transaction(db["engine"], admin) as s:
        svc.update_record(s, m.FieldPolicies, 1, mode="REQUIRED")
    with transaction(db["engine"], admin) as s:
        assert s.get(m.Appointments, (1, 20)) is not None
    with pytest.raises(DomainError):
        with transaction(db["engine"], admin) as s:
            booking(s, db)


def test_retired_form_history_and_selected_fresh_form(db, admin):
    with transaction(db["engine"], admin) as s:
        svc.update_record(s, m.FormSchemas, 1, status="RETIRED")
    with pytest.raises(DomainError):
        with transaction(db["engine"], admin) as s:
            booking(s, db)
    with transaction(db["engine"], admin) as s:
        booking(s, db, form_schema_id=2)


@pytest.mark.parametrize(
    "schema",
    [
        {"format": "email"},
        {"$ref": "https://example.com/x"},
        {"type": "wrong"},
        {"required": "name"},
        {"properties": {"a": 3}},
        {"minLength": -1},
    ],
)
def test_native_rejects_unsupported_or_malformed_schema(db, schema):
    with native(db) as c:
        with raises_sqlstate("23514"):
            c.execute(
                text(
                    "INSERT INTO omnibook.\"FormSchemas\"(tenant_id,schema_key,version,definition) VALUES(1,'intake',50,CAST(:p0 AS jsonb))"
                ),
                {"p0": json.dumps(schema)},
            )
        c.rollback()


def test_native_json_schema_subset_with_local_reference(db):
    with native(db) as c:
        with raises_sqlstate("42501"):
            c.execute(text("SELECT omnibook.json_matches('{}','{}')"))
        c.rollback()
    with owner_connection(db) as c:
        schema = {
            "type": "object",
            "$defs": {"age": {"type": "integer", "minimum": 0}},
            "properties": {"age": {"$ref": "#/$defs/age"}},
            "required": ["age"],
            "additionalProperties": False,
        }
        assert c.execute(
            text("SELECT omnibook.json_matches(CAST(:p0 AS jsonb),CAST(:p1 AS jsonb))"),
            {"p0": json.dumps(schema), "p1": json.dumps({"age": 12})},
        ).fetchone()[0]
        assert not c.execute(
            text("SELECT omnibook.json_matches(CAST(:p0 AS jsonb),CAST(:p1 AS jsonb))"),
            {"p0": json.dumps(schema), "p1": json.dumps({"age": -1})},
        ).fetchone()[0]


def test_calendar_adjacency_break_and_overnight(db, admin):
    with transaction(db["engine"], admin) as s:
        assert db["start"] in svc.available_slots(
            s, 9, (db["start"] + timedelta(hours=3.5)).date(), 30
        )
        svc.update_record(s, m.WeeklySchedules, 5, end_time=time(13))
        svc.create_record(
            s,
            m.WeeklySchedules,
            resource_id=3,
            weekday=0,
            start_time=time(13),
            end_time=time(17),
            valid_from=db["start"].date() - timedelta(days=1),
        )
        resource = svc.create_resource(s, name="Night", kind="BUSINESS_CALENDAR")
        svc.create_record(
            s, m.ResourceServices, resource_id=resource.id, service_id=4, status="ACTIVE"
        )
        schedule = svc.create_record(
            s,
            m.WeeklySchedules,
            resource_id=resource.id,
            weekday=0,
            start_time=time(22),
            end_time=time(2),
            valid_from=db["start"].date() - timedelta(days=1),
        )
        svc.create_record(
            s,
            m.ScheduleBreaks,
            schedule_id=schedule.id,
            start_time=time(0, 30),
            end_time=time(0, 45),
        )
        rid = resource.id
    with native(db) as c:
        day = db["start"].date()
        a = datetime.combine(day, time(7, 15), tzinfo=timezone.utc)
        assert c.execute(
            text("SELECT omnibook.calendar_covers(1,3,:p0,:p1)"),
            {"p0": a, "p1": a + timedelta(hours=1)},
        ).fetchone()[0]
        a = datetime.combine(day, time(18), tzinfo=timezone.utc)
        assert c.execute(
            text("SELECT omnibook.calendar_covers(1,:p0,:p1,:p2)"),
            {"p0": rid, "p1": a, "p2": a + timedelta(minutes=50)},
        ).fetchone()[0]
        assert not c.execute(
            text("SELECT omnibook.calendar_covers(1,:p0,:p1,:p2)"),
            {"p0": rid, "p1": a, "p2": a + timedelta(minutes=90)},
        ).fetchone()[0]


@pytest.mark.parametrize("wall", [datetime(2027, 3, 14, 2, 30), datetime(2027, 11, 7, 1, 30)])
def test_dst_nonexistent_or_ambiguous_boundary(db, wall):
    with native(db) as c:
        with raises_sqlstate("23514"):
            c.execute(text("SELECT omnibook.local_boundary(:p0,'America/New_York')"), {"p0": wall})
        c.rollback()


def test_calendar_change_cannot_invalidate_future_booking(db, admin):
    with pytest.raises(DomainError):
        with transaction(db["engine"], admin) as s:
            svc.create_record(
                s,
                m.ScheduleExceptions,
                resource_id=None,
                start_at=db["start"] - timedelta(minutes=60),
                end_at=db["start"],
            )


def test_concurrent_same_slot(db, admin):
    barrier = Barrier(2)

    def run(customer):
        barrier.wait()
        try:
            with transaction(db["engine"], admin) as s:
                booking(s, db, customer_id=customer)
            return True
        except DomainError:
            return False

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(run, [7, 8])) == [False, True]


def test_concurrent_customer_limit_across_resources(db, admin):
    with transaction(db["engine"], admin) as s:
        cfg = s.get(m.TenantConfig, 1)
        policy = dict(cfg.booking_policy)
        policy["active_booking_limit"] = 2
        svc.update_record(s, m.TenantConfig, 1, booking_policy=policy)
        r = svc.create_resource(s, name="Second", kind="BUSINESS_CALENDAR")
        pair = svc.create_record(
            s, m.ResourceServices, resource_id=r.id, service_id=4, status="ACTIVE"
        )
        svc.create_record(
            s,
            m.WeeklySchedules,
            resource_id=r.id,
            weekday=0,
            start_time=time(9),
            end_time=time(17),
            valid_from=db["start"].date() - timedelta(days=1),
        )
        other = pair.id
    barrier = Barrier(2)

    def run(pair_id):
        barrier.wait()
        try:
            with transaction(db["engine"], admin) as worker_session:
                booking(worker_session, db, resource_service_id=pair_id)
            return True
        except DomainError:
            return False

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(run, [9, other])) == [False, True]


def test_concurrent_booking_and_calendar_closure(db, admin):
    barrier = Barrier(2)

    def run(kind):
        barrier.wait()
        try:
            with transaction(db["engine"], admin) as s:
                if kind == "book":
                    booking(s, db)
                else:
                    svc.create_record(
                        s,
                        m.ScheduleExceptions,
                        resource_id=None,
                        start_at=db["start"],
                        end_at=db["start"] + timedelta(hours=1),
                    )
            return True
        except DomainError:
            return False

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(run, ["book", "closure"])) == [False, True]


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-1", "1.001"])
def test_money_is_finite_nonnegative_and_exact(value):
    with pytest.raises(DomainError):
        amount(value)


def test_remote_tls_required():
    with pytest.raises(ValueError):
        make_engine("postgresql+psycopg://u:p@db.example.test/d")


def test_argon2_parameters_and_verification():
    encoded = hash_password("Long-test-password-12")
    assert "$argon2id$v=19$m=65536,t=3,p=2$" in encoded
    assert verify_password(encoded, "Long-test-password-12")
    assert not verify_password(encoded, "incorrect")
