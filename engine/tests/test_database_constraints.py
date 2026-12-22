from datetime import datetime, timezone

import pytest
from conftest import native, owner_connection, raises_sqlstate
from sqlalchemy import text

from omnibook import services as svc
from omnibook.db import models as m
from omnibook.db.session import Principal, transaction
from omnibook.domain import DomainError


def test_status_actor_cannot_fabricate_event(db):
    with native(db, user=4) as c:
        with raises_sqlstate("23514"):
            c.execute(text("SELECT omnibook.add_event(1,20,'PENDING','CONFIRMED',4,'fabricated')"))
        c.rollback()


def test_native_log_timestamps_may_tie(db):
    with owner_connection(db) as c:
        c.execute(
            text(
                "UPDATE omnibook.\"Appointments\" SET status='CONFIRMED' WHERE tenant_id=1 AND id=20"
            )
        )
        c.execute(
            text(
                "INSERT INTO omnibook.\"AppointmentLogs\"(tenant_id,appointment_id,sequence_no,changed_at,from_status,to_status,actor_kind,actor_user_id) SELECT 1,20,2,changed_at,'PENDING','CONFIRMED','HUMAN',1 FROM omnibook.\"AppointmentLogs\" WHERE tenant_id=1 AND appointment_id=20 AND sequence_no=1"
            )
        )
    with native(db) as c:
        assert (
            c.execute(
                text(
                    'SELECT count(DISTINCT changed_at) FROM omnibook."AppointmentLogs" WHERE tenant_id=1 AND appointment_id=20'
                )
            ).fetchone()[0]
            == 1
        )


@pytest.mark.parametrize("sequence,earlier", [(3, False), (2, True)])
def test_native_rejects_gaps_and_decreasing_log_time(db, sequence, earlier):
    with owner_connection(db) as c:
        with raises_sqlstate("23514"):
            c.execute(
                text(
                    "UPDATE omnibook.\"Appointments\" SET status='CONFIRMED' WHERE tenant_id=1 AND id=20"
                )
            )
            c.execute(
                text(
                    "INSERT INTO omnibook.\"AppointmentLogs\"(tenant_id,appointment_id,sequence_no,changed_at,from_status,to_status,actor_kind,actor_user_id) SELECT 1,20,:p0,changed_at-:p1*interval '1 second','PENDING','CONFIRMED','HUMAN',1 FROM omnibook.\"AppointmentLogs\" WHERE tenant_id=1 AND appointment_id=20 AND sequence_no=1"
                ),
                {"p0": sequence, "p1": 1 if earlier else 0},
            )
            c.commit()
        c.rollback()


def test_native_premature_completion_and_customer_deadline(db, admin):
    with transaction(db["engine"], admin) as s:
        svc.change_status(s, 20, "CONFIRMED")
    with pytest.raises(DomainError):
        with transaction(db["engine"], admin) as s:
            svc.change_status(s, 20, "COMPLETED")
    with transaction(db["engine"], admin) as s:
        cfg = s.get(m.TenantConfig, 1)
        policy = dict(cfg.booking_policy)
        policy["cancellation_hours"] = 10000
        svc.update_record(s, m.TenantConfig, 1, booking_policy=policy)
    with pytest.raises(DomainError):
        with transaction(db["engine"], Principal(1, 4)) as s:
            svc.change_status(s, 20, "CANCELLED_BY_CUSTOMER")


def test_customer_cannot_grant_admin_role(db):
    with native(db, user=4) as c:
        with raises_sqlstate("42501"):
            c.execute(
                text(
                    'INSERT INTO omnibook."MembershipRoles"(tenant_id,membership_id,role_id) VALUES(1,4,1)'
                )
            )
        c.rollback()


def test_global_admin_deactivation_preserves_minimum_manager(db):
    with owner_connection(db) as c:
        with raises_sqlstate("23514"):
            c.execute(text("UPDATE omnibook.\"Users\" SET status='INACTIVE' WHERE id=1"))
            c.commit()
        c.rollback()


def test_history_is_not_rechecked_against_current_calendar(db):
    with owner_connection(db) as c:
        c.execute(text('ALTER TABLE omnibook."Appointments" DISABLE TRIGGER USER'))
        c.execute(
            text(
                "UPDATE omnibook.\"Appointments\" SET start_at=start_at-interval '14 days' WHERE tenant_id=1"
            )
        )
        c.execute(text('ALTER TABLE omnibook."Appointments" ENABLE TRIGGER USER'))
    with transaction(db["engine"], Principal(1, 1)) as s:
        svc.update_record(
            s, m.WeeklySchedules, 5, start_time=datetime.strptime("11:00", "%H:%M").time()
        )
        assert s.get(m.Appointments, (1, 20)).start_at < datetime.now(timezone.utc)


def test_cross_tenant_foreign_key_cannot_borrow_local_id(db):
    with native(db, tenant=2) as c:
        with raises_sqlstate("23503"):
            c.execute(
                text(
                    "INSERT INTO omnibook.\"CustomerAddresses\"(tenant_id,customer_id,city) VALUES(2,8,'test')"
                )
            )
            c.commit()
        c.rollback()
