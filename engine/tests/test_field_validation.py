"""Application field rules must also protect standard profile and contact writes."""

import pytest
from conftest import owner_connection
from sqlalchemy import func, select, text

from omnibook import services as svc
from omnibook.db import models as m
from omnibook.db.session import transaction
from omnibook.domain import DomainError


def test_standard_field_schema_validates_before_profile_mutation(db, admin):
    with transaction(db["engine"], admin) as session:
        svc.create_record(
            session,
            m.FieldPolicies,
            target_scope="CUSTOMER",
            field_key="first_name",
            mode="OPTIONAL",
            validation_rules={"schema": {"type": "string", "pattern": "^a.b$"}},
        )
    with transaction(db["engine"], admin) as session:
        original = session.get(m.Customers, (1, 7))
        with pytest.raises(DomainError):
            svc.update_record(session, m.Customers, 7, first_name="a\nb")
        assert original.first_name == "Alice"
        svc.update_record(session, m.Services, 4, description="Continued after field rejection")


@pytest.mark.parametrize("user", [1, 4])
def test_required_provider_fields_use_application_schema_before_booking(db, admin, user):
    with owner_connection(db) as connection:
        connection.execute(
            text('UPDATE omnibook."Providers" SET first_name=:name WHERE tenant_id=1 AND id=3'),
            {"name": "a\nb"},
        )
    with transaction(db["engine"], admin) as session:
        svc.create_record(
            session,
            m.FieldPolicies,
            target_scope="PROVIDER",
            field_key="first_name",
            mode="REQUIRED",
            validation_rules={"schema": {"type": "string", "pattern": "^a.b$"}},
        )
    from omnibook.db.session import Principal

    with transaction(db["engine"], Principal(1, user)) as session:
        with pytest.raises(DomainError):
            svc.book(session, customer_id=7, resource_service_id=9, start_at=db["start"])


def test_contact_schema_rejection_rolls_back_only_the_contact_command(db, admin):
    pattern = r"^(\+1202555[0-9]{4}|a.b)$"
    with transaction(db["engine"], admin) as session:
        svc.update_record(
            session,
            m.FieldPolicies,
            3,
            validation_rules={
                "schema": {"type": "array", "items": {"type": "string", "pattern": pattern}}
            },
        )
    with transaction(db["engine"], admin) as session:
        before = session.scalar(select(func.count()).select_from(m.CustomerPhones))
        with pytest.raises(DomainError):
            svc.create_record(session, m.CustomerPhones, customer_id=7, phone_number="a\nb")
        assert session.scalar(select(func.count()).select_from(m.CustomerPhones)) == before
        svc.update_record(session, m.Services, 4, description="Continued after contact rejection")


def test_address_schema_rejection_does_not_persist_a_partial_row(db, admin):
    with transaction(db["engine"], admin) as session:
        svc.create_record(
            session,
            m.FieldPolicies,
            target_scope="CUSTOMER",
            field_key="address",
            mode="OPTIONAL",
            validation_rules={
                "schema": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "city": {"type": "string", "pattern": "^(Example City|ValidCity|a.b)$"}
                        },
                    },
                }
            },
        )
    with transaction(db["engine"], admin) as session:
        before = session.scalar(select(func.count()).select_from(m.CustomerAddresses))
        with pytest.raises(DomainError):
            svc.create_record(session, m.CustomerAddresses, customer_id=7, city="a\nb")
        assert session.scalar(select(func.count()).select_from(m.CustomerAddresses)) == before


@pytest.mark.parametrize("tenant,customer", [(2, 7), (1, 8)])
def test_provider_validation_projection_requires_tenant_and_booking_access(db, tenant, customer):
    from conftest import native

    with native(db, user=4) as connection:
        assert (
            connection.scalar(
                text("SELECT omnibook.booking_provider_fields(:t,:customer,9)"),
                {"t": tenant, "customer": customer},
            )
            is None
        )
