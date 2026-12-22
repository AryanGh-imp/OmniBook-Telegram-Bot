"""Regression cases for cached state and users holding multiple tenant roles."""

from decimal import Decimal

import pytest

from omnibook import services as svc
from omnibook.db import models as m
from omnibook.db.session import Principal, transaction
from omnibook.domain import DomainError


def test_booking_refreshes_cached_service_price_after_write_lock(db, admin):
    with transaction(db["engine"], admin) as session:
        cached = session.get(m.Services, (1, 4))
        with transaction(db["engine"], admin) as writer:
            svc.update_record(writer, m.Services, 4, base_price=Decimal("75.00"))
        assert cached.base_price != Decimal("75.00")
        booking = svc.book(session, customer_id=7, resource_service_id=9, start_at=db["start"])
        assert booking.amount_at_booking == Decimal("75.00")


def test_booking_refreshes_cached_form_configuration(db, admin):
    with pytest.raises(DomainError) as error:
        with transaction(db["engine"], admin) as session:
            cached = session.get(m.TenantConfig, 1)
            with transaction(db["engine"], admin) as writer:
                cfg = writer.get(m.TenantConfig, 1)
                svc.update_record(
                    writer,
                    m.TenantConfig,
                    1,
                    enabled_modules={**cfg.enabled_modules, "forms": False},
                )
            assert cached.enabled_modules["forms"] is True
            svc.book(
                session,
                customer_id=7,
                resource_service_id=9,
                start_at=db["start"],
                form_schema_id=1,
                custom_data={"chief_complaint": "Example"},
            )
    assert error.value.code == "validation_failed"


def test_provider_role_does_not_change_customer_reschedule_authority(db, admin):
    with transaction(db["engine"], admin) as session:
        svc.assign_role(session, 4, "PROVIDER")
    with transaction(db["engine"], Principal(1, 4)) as session:
        replacement = svc.reschedule(session, 20, resource_service_id=9, start_at=db["start"])
        assert session.get(m.Appointments, (1, 20)).status == "CANCELLED_BY_CUSTOMER"
        assert replacement.replaces_appointment_id == 20


@pytest.mark.parametrize("payload", [[], "", 0, False])
def test_booking_rejects_non_object_payloads_instead_of_discarding_them(db, admin, payload):
    with pytest.raises(DomainError):
        with transaction(db["engine"], admin) as session:
            svc.book(
                session,
                customer_id=7,
                resource_service_id=9,
                start_at=db["start"],
                custom_data=payload,
            )


def test_numeric_rule_on_string_field_does_not_raise_type_error(db, admin):
    with transaction(db["engine"], admin) as session:
        svc.create_record(
            session,
            m.FieldPolicies,
            target_scope="CUSTOMER",
            field_key="first_name",
            mode="REQUIRED",
            validation_rules={"minimum": 1},
        )
    with transaction(db["engine"], admin) as session:
        booking = svc.book(session, customer_id=7, resource_service_id=9, start_at=db["start"])
        assert booking.id > 0
