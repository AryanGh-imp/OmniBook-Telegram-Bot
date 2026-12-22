"""Profile writes must apply application form validation before changing rows."""

import pytest
from sqlalchemy import select

from omnibook import services as svc
from omnibook.db import models as m
from omnibook.db.session import Principal, transaction
from omnibook.domain import DomainError


def test_profile_form_validation_precedes_persistent_changes(db):
    principal = Principal(2, 1)
    with transaction(db["engine"], principal) as session:
        svc.create_record(session, m.FormDefinitions, schema_key="profile", target_scope="CUSTOMER")
        schema = svc.create_record(
            session,
            m.FormSchemas,
            schema_key="profile",
            version=1,
            status="PUBLISHED",
            definition={
                "type": "object",
                "properties": {"code": {"type": "string", "pattern": "."}},
                "required": ["code"],
            },
        )
        cfg = session.get(m.TenantConfig, 2)
        svc.update_record(
            session,
            m.TenantConfig,
            2,
            enabled_modules={**cfg.enabled_modules, "forms": True},
            form_selection={"CUSTOMER": "profile"},
        )
        customer = svc.create_record(
            session,
            m.Customers,
            membership_code="FORM_VALID",
            form_schema_id=schema.id,
            custom_data={"code": "valid"},
        )
        customer_id, schema_id = customer.id, schema.id
    with transaction(db["engine"], principal) as session:
        original = session.get(m.Customers, (2, customer_id))
        with pytest.raises(DomainError):
            svc.update_record(session, m.Customers, customer_id, custom_data={"code": "\n"})
        assert original.custom_data == {"code": "valid"}
        with pytest.raises(DomainError):
            svc.create_record(
                session,
                m.Customers,
                membership_code="FORM_INVALID",
                form_schema_id=schema_id,
                custom_data={"code": "\n"},
            )
    with transaction(db["engine"], principal) as session:
        assert (
            session.scalar(
                select(m.Customers.id).where(m.Customers.membership_code == "FORM_INVALID")
            )
            is None
        )
