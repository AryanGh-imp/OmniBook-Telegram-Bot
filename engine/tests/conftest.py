"""PostgreSQL integration fixtures using separate owner and runtime engines."""

import os
import secrets
from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fixtures import rows_for
from sqlalchemy import Sequence, Table, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from omnibook.auth import hash_password
from omnibook.db import models as m
from omnibook.db.session import Principal, make_engine, transaction
from omnibook.migration import upgrade
from omnibook.services import book


@pytest.fixture(scope="session")
def engines():
    migration = os.environ.get("OMNIBOOK_TEST_MIGRATION_URL")
    runtime = os.environ.get("OMNIBOOK_TEST_DATABASE_URL")
    if not migration or not runtime:
        pytest.skip("Set dedicated PostgreSQL integration connection URLs")
    owner_url, runtime_url = make_url(migration), make_url(runtime)
    if (
        not owner_url.database
        or not owner_url.database.startswith("omnibook_test")
        or (owner_url.host, owner_url.port, owner_url.database)
        != (runtime_url.host, runtime_url.port, runtime_url.database)
    ):
        pytest.fail("Both URLs must address the same dedicated omnibook_test* database")
    owner = make_engine(migration, allow_local_insecure=True)
    runtime_engine = make_engine(runtime, allow_local_insecure=True)
    upgrade(owner)
    try:
        yield owner, runtime_engine, migration
    finally:
        owner.dispose()
        runtime_engine.dispose()


@pytest.fixture
def db(engines):
    owner, runtime, migration = engines
    password = "FixtureOnly-" + secrets.token_urlsafe(24)
    encoded = hash_password(password)
    local_now = datetime.now(ZoneInfo("Asia/Kolkata"))
    local_date = local_now.date()
    days = (5 - local_date.weekday()) % 7 or 7
    booked_at = datetime.combine(
        local_date + timedelta(days=days), time(9, 30), ZoneInfo("Asia/Kolkata")
    ).astimezone(timezone.utc)
    # Shared bookings must remain outside the default customer cancellation window.
    if booked_at <= local_now + timedelta(hours=48):
        booked_at += timedelta(days=7)
    mapped_tables: list[Table] = list(m.Base.metadata.sorted_tables)
    sequences = [
        column.default
        for table in mapped_tables
        for column in table.columns
        if isinstance(column.default, Sequence)
    ]
    with owner.begin() as connection:
        connection.execute(text("SET LOCAL ROLE omnibook_owner"))
        tables = ", ".join(
            f'omnibook."{t.name}"' for t in m.Base.metadata.sorted_tables if t.name != "Roles"
        )
        connection.execute(text("TRUNCATE " + tables + " CASCADE"))
        # Reset only fixture-owned sequences; role definitions come from the migration.
        for sequence in sequences:
            if sequence.name != "roles_id_seq":
                connection.execute(text(f"ALTER SEQUENCE omnibook.{sequence.name} RESTART WITH 1"))
        with Session(bind=connection) as session:
            session.add_all(
                [
                    m.Users(id=1, username="admin_demo", password_hash=encoded),
                    m.Users(id=2, username="desk_demo", password_hash=encoded),
                    m.Users(id=3, username="staff_demo", password_hash=encoded),
                ]
            )
            session.flush()
            rows = rows_for(booked_at)
            order = [
                "Tenants",
                "TenantMemberships",
                "MembershipRoles",
                "TenantConfig",
                "ServiceCategories",
                "Services",
                "BookingResources",
                "ResourceServices",
                "FormDefinitions",
                "FormSchemas",
                "Customers",
                "Providers",
                "CustomerPhones",
                "CustomerAddresses",
                "ProviderPhones",
                "WeeklySchedules",
                "ScheduleBreaks",
                "ScheduleExceptions",
                "FieldPolicies",
            ]
            for name in order:
                session.add_all(getattr(m, name)(**row) for row in rows[name])
                session.flush()
            session.add_all(
                [
                    m.Users(id=4, username="customer_demo", password_hash=encoded),
                    m.Users(id=5, username="other_demo", password_hash=encoded),
                    m.TenantMemberships(tenant_id=1, id=4, user_id=4),
                    m.TenantMemberships(tenant_id=1, id=5, user_id=5),
                    m.MembershipRoles(tenant_id=1, membership_id=4, role_id=4),
                    m.MembershipRoles(tenant_id=1, membership_id=5, role_id=4),
                ]
            )
            cfg = session.get(m.TenantConfig, 1)
            cfg.enabled_modules = {**cfg.enabled_modules, "customer_login": True}
            session.get(m.Customers, (1, 7)).membership_id = 4
            session.get(m.Customers, (1, 8)).membership_id = 5
            session.flush()
        for sequence in sequences:
            if sequence.name == "roles_id_seq":
                continue
            table = next(t for t in mapped_tables if any(c.default is sequence for c in t.columns))
            connection.execute(
                text(
                    f"SELECT setval('omnibook.{sequence.name}', greatest(coalesce((SELECT max(id) FROM omnibook.\"{table.name}\"),0),1),true)"
                )
            )
        connection.execute(text("SELECT setval('omnibook.appointments_id_seq',20,false)"))
    with transaction(runtime, Principal(1, 1)) as session:
        book(
            session,
            customer_id=7,
            resource_service_id=9,
            start_at=booked_at,
            form_schema_id=1,
            custom_data={"chief_complaint": "Example intake"},
        )
    with owner.begin() as connection:
        connection.execute(text("SELECT setval('omnibook.appointments_id_seq',20,false)"))
    with transaction(runtime, Principal(2, 1)) as session:
        book(session, customer_id=7, resource_service_id=9, start_at=booked_at)
    return {
        "engine": runtime,
        "owner_engine": owner,
        "start": booked_at + timedelta(minutes=60),
        "password": password,
        "admin": migration,
    }


@pytest.fixture
def admin():
    return Principal(1, 1)


@contextmanager
def native(db, user=1, tenant=1):
    with db["engine"].connect() as connection:
        connection.execute(
            text(
                "SELECT set_config('omnibook.tenant_id',:tenant,true),set_config('omnibook.user_id',:user,true),set_config('statement_timeout','10000',true),set_config('lock_timeout','5000',true)"
            ),
            {"tenant": str(tenant), "user": str(user)},
        )
        try:
            yield connection
            if connection.in_transaction():
                connection.commit()
        except BaseException:
            connection.rollback()
            raise


@contextmanager
def owner_connection(db):
    with db["owner_engine"].connect() as connection:
        connection.execute(text("SET LOCAL ROLE omnibook_owner"))
        try:
            yield connection
            if connection.in_transaction():
                connection.commit()
        except BaseException:
            connection.rollback()
            raise


@contextmanager
def raises_sqlstate(state):
    with pytest.raises(DBAPIError) as error:
        yield
    assert getattr(error.value.orig, "sqlstate", None) == state
