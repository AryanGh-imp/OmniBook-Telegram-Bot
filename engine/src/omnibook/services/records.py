"""Validated record changes and atomic resource/provider creation."""

import copy
import secrets
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from ..db import models as m
from ..db.session import lock_write
from ..domain import (
    DomainError,
    amount,
    custom_input,
    fields,
    json_object,
    validate_pattern,
    validate_schema,
)
from ._queries import Model, _tenant_record, get_record, validate_identifier


def _prepare_values(cls: type[m.Base], values: dict[str, Any]) -> dict[str, Any]:
    for column in inspect(cls).columns:
        if isinstance(column.type, JSONB) and column.name in values:
            values[column.name] = json_object(values[column.name])
    if cls is m.FormSchemas and "definition" in values:
        validate_schema(values["definition"])
    if cls is m.FieldPolicies and "schema" in values.get("validation_rules", {}):
        validate_schema(values["validation_rules"]["schema"])
    if cls is m.FieldPolicies and "pattern" in values.get("validation_rules", {}):
        validate_pattern(values["validation_rules"]["pattern"])
    return values


SCOPES = {m.Customers: "CUSTOMER", m.Providers: "PROVIDER", m.Services: "SERVICE"}
CONTACTS = {
    m.CustomerPhones: (m.Customers, "customer_id", "contact_phone"),
    m.ProviderPhones: (m.Providers, "provider_id", "contact_phone"),
    m.CustomerAddresses: (m.Customers, "customer_id", "address"),
}


def _profile_link(session: Session, cls: type[m.Base], values: dict[str, Any]) -> None:
    if cls in (m.Customers, m.Providers) and "membership_id" in values:
        principal = session.info["principal"]
        if not session.scalar(
            text("SELECT omnibook.has_role(:t,:u,ARRAY['ADMIN'])"),
            {"t": principal.tenant_id, "u": principal.user_id},
        ):
            raise PermissionError("Profile account links require administrator permission")


def _contact_fields(session: Session, cls: type[m.Base], owners: set[int]) -> None:
    profile, _, key = CONTACTS[cls]
    for identifier in owners:
        record = get_record(session, profile, identifier)
        fields(session, record, SCOPES[profile], supplied={key}, defer_required=True)


def create_record(session: Session, cls: type[Model], **values: Any) -> Model:
    """Trusted server selects cls. Business callers never submit table identifiers."""
    principal = lock_write(session)
    if cls in (m.Appointments, m.AppointmentLogs, m.Tenants, m.TenantConfig, m.Users, m.Roles):
        raise DomainError("Use the dedicated booking/provisioning command")
    if cls is m.TenantMemberships:
        raise DomainError("Use invitation acceptance to create a membership")
    allowed = {c.name for c in inspect(cls).columns} - {"tenant_id"}
    if set(values) - allowed:
        raise DomainError("Unknown/protected field")
    if "id" in values and cls is not m.Providers:
        raise DomainError("IDs are allocated by PostgreSQL")
    if cls is m.FormSchemas and "definition" not in values:
        raise DomainError("Form definition is required")
    if cls in (m.Customers, m.Providers):
        values.setdefault("custom_data", {})
    values = _prepare_values(cls, values)
    for k in ("base_price", "amount_at_booking"):
        if k in values:
            values[k] = amount(values[k])
    _profile_link(session, cls, {k: v for k, v in values.items() if v is not None})
    record = cls(tenant_id=principal.tenant_id, **copy.deepcopy(values))
    if cls in (m.Customers, m.Providers):
        custom_input(session, record, "CUSTOMER" if cls is m.Customers else "PROVIDER")
    if cls in SCOPES:
        fields(session, record, SCOPES[cls], supplied=set(values), defer_required=True)
    if cls in CONTACTS:
        with session.begin_nested():
            session.add(record)
            session.flush()
            _contact_fields(session, cls, {getattr(record, CONTACTS[cls][1])})
    else:
        session.add(record)
        session.flush()
    return record


def update_record(
    session: Session, cls: type[Model], identifier: int | str, **changes: Any
) -> Model:
    validate_identifier(cls, identifier)
    principal = lock_write(session)
    if cls in (m.Appointments, m.AppointmentLogs, m.Users, m.Roles, m.MembershipRoles):
        raise DomainError("Use a dedicated command")
    protected = {c.name for c in inspect(cls).primary_key} | {"tenant_id"}
    if set(changes) - {c.name for c in inspect(cls).columns} or set(changes) & protected:
        raise DomainError("Unknown/protected field")
    if cls in (m.Tenants, m.TenantConfig) and identifier != principal.tenant_id:
        raise DomainError("Record missing or access denied")
    record = (
        session.get(cls, identifier, populate_existing=True)
        if cls in (m.Tenants, m.TenantConfig)
        else get_record(session, cls, identifier)
    )
    if record is None:
        raise DomainError("Record missing or access denied")
    if isinstance(record, m.TenantMemberships) and "user_id" in changes:
        if changes["user_id"] != record.user_id:
            raise DomainError("Membership account identity cannot be reassigned")
        changes.pop("user_id")
    _profile_link(session, cls, {k: v for k, v in changes.items() if v != getattr(record, k)})
    changes = _prepare_values(cls, changes)
    if (
        isinstance(record, (m.Customers, m.Providers))
        and {"form_schema_id", "custom_data"} & changes.keys()
    ):
        candidate = type(record)(
            tenant_id=record.tenant_id,
            form_schema_id=changes.get("form_schema_id", record.form_schema_id),
            custom_data=changes.get("custom_data", record.custom_data),
        )
        custom_input(session, candidate, "CUSTOMER" if cls is m.Customers else "PROVIDER")
    if cls in SCOPES:
        standard_candidate = cls(
            **{
                column.name: copy.deepcopy(changes.get(column.name, getattr(record, column.name)))
                for column in inspect(cls).columns
            }
        )
        fields(session, standard_candidate, SCOPES[cls], supplied=set(changes), defer_required=True)
    if cls is m.Services and "base_price" in changes:
        changes["base_price"] = amount(changes["base_price"])
    if cls in CONTACTS:
        owner_key = CONTACTS[cls][1]
        if owner_key in changes and changes[owner_key] != getattr(record, owner_key):
            raise DomainError("Contact ownership cannot be reassigned")
        owners = {getattr(record, owner_key), changes.get(owner_key, getattr(record, owner_key))}
        with session.begin_nested():
            for key, value in changes.items():
                setattr(record, key, copy.deepcopy(value))
            session.flush()
            _contact_fields(session, cls, owners)
    else:
        for key, value in changes.items():
            setattr(record, key, copy.deepcopy(value))
        session.flush()
    return record


def create_resource(
    session: Session, *, name: str, kind: str, provider_data=None
) -> m.BookingResources:
    lock_write(session)
    if provider_data is not None and not isinstance(provider_data, dict):
        raise DomainError("Provider profile must be an object")
    if provider_data is not None and {"id", "tenant_id"} & provider_data.keys():
        raise DomainError("Provider identity is allocated with its resource")
    if kind not in ("STAFF", "BUSINESS_CALENDAR"):
        raise DomainError("Invalid resource kind")
    if kind == "STAFF" and not _tenant_record(session, m.TenantConfig).enabled_modules.get(
        "providers", False
    ):
        raise DomainError("Providers are disabled")
    if kind == "BUSINESS_CALENDAR" and provider_data:
        raise DomainError("Business calendar has no provider profile")
    with session.begin_nested():
        resource = create_record(session, m.BookingResources, name=name, kind=kind, status="ACTIVE")
        if kind == "STAFF":
            profile = copy.deepcopy(provider_data or {})
            profile.setdefault("personnel_code", secrets.token_urlsafe(12))
            profile.setdefault("custom_data", {})
            create_record(session, m.Providers, id=resource.id, **profile)
        return resource


def delete_record(session: Session, cls: type[m.Base], identifier: int | str) -> None:
    """Delete unused optional records; PostgreSQL protects references and history."""
    lock_write(session)
    if cls in (
        m.Appointments,
        m.AppointmentLogs,
        m.Tenants,
        m.TenantConfig,
        m.Users,
        m.Roles,
        m.MembershipRoles,
        m.TenantMemberships,
    ):
        raise DomainError("Use a dedicated command")
    row = get_record(session, cls, identifier)
    if cls in CONTACTS:
        owners = {getattr(row, CONTACTS[cls][1])}
        with session.begin_nested():
            session.delete(row)
            session.flush()
            _contact_fields(session, cls, owners)
    else:
        session.delete(row)
        session.flush()
