"""Shared field and form validation for the booking domain."""

import json
import math
import re
from datetime import date, datetime, timezone
from decimal import Decimal, DecimalException
from pathlib import Path
from time import monotonic
from typing import Any

import jsonschema
import regex
from referencing import Registry
from referencing.exceptions import Unresolvable
from sqlalchemy import select
from sqlalchemy.orm import InstrumentedAttribute

from .db import models as m

CONTRACT = json.loads(Path(__file__).with_name("domain_contract.json").read_text(encoding="utf8"))
MAX_SCHEMA_STEPS = 4096
MAX_VALIDATION_STEPS = 10000
VALIDATION_TIMEOUT = 0.25
PATTERN_TIMEOUT = 0.05
MAX_PATTERN_LENGTH = 2048
SCHEMA_KEYS = {
    "$schema",
    "$id",
    "$defs",
    "$ref",
    "title",
    "description",
    "default",
    "examples",
    "type",
    "properties",
    "required",
    "additionalProperties",
    "items",
    "minItems",
    "maxItems",
    "minLength",
    "maxLength",
    "minimum",
    "maximum",
    "enum",
    "const",
    "pattern",
    "allOf",
    "anyOf",
    "oneOf",
    "not",
}


class DomainError(ValueError):
    code = "validation_failed"


class RecordNotFoundError(DomainError):
    code = "not_found"


def json_object(value, *, allow_none=False):
    """Validate an object payload before handing it to the database serializer."""
    if value is None and allow_none:
        return {}
    if not isinstance(value, dict):
        raise DomainError("JSON input must be an object")

    def walk(node, depth=0):
        if depth > 32:
            raise DomainError("JSON input is too deeply nested")
        if isinstance(node, dict):
            if any(not isinstance(key, str) for key in node):
                raise DomainError("JSON object keys must be strings")
            for child in node.values():
                walk(child, depth + 1)
        elif isinstance(node, list):
            for child in node:
                walk(child, depth + 1)
        elif isinstance(node, float) and not math.isfinite(node):
            raise DomainError("JSON numbers must be finite")
        elif node is not None and not isinstance(node, (str, int, float, bool)):
            raise DomainError("JSON input contains an unsupported value")

    walk(value)
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf8")
    except (ValueError, TypeError, UnicodeError):
        raise DomainError("Invalid JSON input") from None
    if len(encoded) > 262144:
        raise DomainError("JSON input exceeds 256 KiB")
    return value


def validate_schema(definition):
    if not isinstance(definition, bool):
        json_object(definition)
    try:
        jsonschema.Draft202012Validator.check_schema(definition)
    except (jsonschema.SchemaError, RecursionError):
        raise DomainError("Invalid form definition") from None

    steps = 0

    def walk(node, depth=0, ancestors=frozenset()):
        nonlocal steps
        steps += 1
        if steps > MAX_SCHEMA_STEPS:
            raise DomainError("Form definition is too complex")
        if depth > 32:
            raise DomainError("Unsupported SQL form schema")
        if isinstance(node, bool):
            return
        if not isinstance(node, dict) or set(node) - SCHEMA_KEYS:
            raise DomainError("Unsupported SQL form schema")
        if id(node) in ancestors:
            raise DomainError("Recursive form references are unsupported")
        ancestors = ancestors | {id(node)}
        if node is not definition and ({"$id", "$schema"} & node.keys()):
            raise DomainError("Nested schema identifiers or dialects are unsupported")
        if (
            "$schema" in node
            and node["$schema"].rstrip("#") != "https://json-schema.org/draft/2020-12/schema"
        ):
            raise DomainError("Only JSON Schema Draft 2020-12 is supported")
        if "pattern" in node:
            validate_pattern(node["pattern"])
        if "$ref" in node:
            reference = node["$ref"]
            if (
                not reference.startswith("#/")
                or "%" in reference
                or re.search(r"~(?![01])", reference)
            ):
                raise DomainError("Only local non-root JSON Pointer references are supported")
            target = definition
            try:
                for segment in reference[2:].split("/"):
                    key = segment.replace("~1", "/").replace("~0", "~")
                    if isinstance(target, list):
                        if not re.fullmatch(r"0|[1-9][0-9]*", key):
                            raise ValueError("Invalid array pointer")
                        target = target[int(key)]
                    else:
                        target = target[key]
            except (KeyError, IndexError, ValueError, TypeError):
                raise DomainError("Unresolved local form reference") from None
            walk(target, depth + 1, ancestors)
        if "type" in node and not isinstance(node["type"], str):
            raise DomainError("SQL form types must be single strings")
        for key in ("minLength", "maxLength", "minItems", "maxItems"):
            if node.get(key, 0) > 2147483647:
                raise DomainError("Form size limit exceeds the database range")
        for k in ("properties", "$defs"):
            for child in node.get(k, {}).values():
                walk(child, depth + 1, ancestors)
        for k in ("items", "additionalProperties", "not"):
            if k in node:
                walk(node[k], depth + 1, ancestors)
        for k in ("allOf", "anyOf", "oneOf"):
            for child in node.get(k, []):
                walk(child, depth + 1, ancestors)

    walk(definition)


def validate_pattern(pattern):
    if not isinstance(pattern, str) or len(pattern) > MAX_PATTERN_LENGTH:
        raise DomainError("Invalid or oversized field pattern")
    try:
        return regex.compile(pattern, flags=regex.VERSION0)
    except (regex.error, RecursionError):
        raise DomainError("Invalid field pattern") from None


def pattern_matches(pattern, value, *, full=False):
    expression = validate_pattern(pattern)
    try:
        match = (
            expression.fullmatch(value, timeout=PATTERN_TIMEOUT)
            if full
            else expression.search(value, timeout=PATTERN_TIMEOUT)
        )
    except TimeoutError:
        raise DomainError("Pattern validation exceeded its time limit") from None
    return match is not None


def validate_response(definition, payload):
    """Validate supported forms without allowing remote reference retrieval."""
    started = monotonic()
    validate_schema(definition)
    steps = 0

    def pattern(validator, expression, instance, _schema):
        if validator.is_type(instance, "string") and not pattern_matches(expression, instance):
            yield jsonschema.ValidationError("String does not match the field pattern")

    def bounded(function):
        def check(validator, constraint, instance, schema):
            nonlocal steps
            steps += 1
            if steps > MAX_VALIDATION_STEPS or monotonic() - started > VALIDATION_TIMEOUT:
                raise DomainError("Form validation exceeded its complexity or time limit")
            yield from function(validator, constraint, instance, schema)

        return check

    callbacks = {
        key: bounded(function)
        for key, function in jsonschema.Draft202012Validator.VALIDATORS.items()
    }
    callbacks["pattern"] = bounded(pattern)
    validator_class = jsonschema.validators.extend(jsonschema.Draft202012Validator, callbacks)
    try:
        validator_class(definition, registry=Registry()).validate(payload)
    except (jsonschema.ValidationError, Unresolvable, RecursionError):
        raise DomainError("Form response is invalid") from None


def amount(value):
    try:
        result = Decimal(str(value))
    except (DecimalException, ValueError, TypeError):
        raise DomainError("Invalid money amount") from None
    if (
        not result.is_finite()
        or result < 0
        or result >= Decimal("10000000000000000")
        or result != result.quantize(Decimal(".01"))
    ):
        raise DomainError("Amount must be finite, nonnegative and have at most two decimals")
    return result


def module_for(scope, key):
    return {
        "category_id": "categories",
        "form_schema_id": "forms",
        "address": "customer_addresses",
        "contact_phone": "provider_phones" if scope == "PROVIDER" else "customer_phones",
        "membership_id": "provider_login" if scope == "PROVIDER" else "customer_login",
    }.get(key)


def fields(
    session,
    record,
    scope,
    *,
    supplied=None,
    required_only=False,
    defer_required=False,
    resolved_values=None,
):
    cfg = session.get(m.TenantConfig, record.tenant_id, populate_existing=True)
    policies = {
        p.field_key: p
        for p in session.scalars(
            select(m.FieldPolicies).where(
                m.FieldPolicies.tenant_id == record.tenant_id, m.FieldPolicies.target_scope == scope
            )
        )
    }
    value: Any
    for key in CONTRACT["field_registry"][scope]:
        p = policies.get(key)
        mode = p.mode if p else "OPTIONAL"
        rules = p.validation_rules if p else {}
        if required_only and mode != "REQUIRED":
            continue
        if resolved_values is not None:
            value = resolved_values.get(key)
        elif key == "contact_phone":
            phone_number: InstrumentedAttribute[str]
            phone_tenant: InstrumentedAttribute[int]
            phone_owner: InstrumentedAttribute[int]
            if scope == "PROVIDER":
                phone_number = m.ProviderPhones.phone_number
                phone_tenant = m.ProviderPhones.tenant_id
                phone_owner = m.ProviderPhones.provider_id
            else:
                phone_number = m.CustomerPhones.phone_number
                phone_tenant = m.CustomerPhones.tenant_id
                phone_owner = m.CustomerPhones.customer_id
            value = list(
                session.scalars(
                    select(phone_number).where(
                        phone_tenant == record.tenant_id, phone_owner == record.id
                    )
                )
            )
        elif key == "address":
            value = [
                {c.name: getattr(r, c.name) for c in r.__table__.columns}
                for r in session.scalars(
                    select(m.CustomerAddresses).where(
                        m.CustomerAddresses.tenant_id == record.tenant_id,
                        m.CustomerAddresses.customer_id == record.id,
                    )
                )
            ]
        else:
            value = getattr(record, key, None)
        if isinstance(value, date):
            value = value.isoformat()
        present = value is not None and value != [] and value != ""
        if mode == "REQUIRED" and not present and not defer_required:
            raise DomainError("A business-required field is missing")
        if not present or (supplied is not None and key not in supplied and not required_only):
            continue
        feature = module_for(scope, key)
        if not required_only and (
            mode == "DISABLED" or (feature and not cfg.enabled_modules.get(feature, False))
        ):
            raise DomainError("This field is disabled")
        if "schema" in rules:
            validate_response(rules["schema"], value)
        if "pattern" in rules and not all(
            isinstance(v, str) and pattern_matches(rules["pattern"], v, full=True)
            for v in (value if isinstance(value, list) else [value])
        ):
            raise DomainError("Field pattern mismatch")
        for low, high in [("min_length", "max_length"), ("min_items", "max_items")]:
            if not isinstance(value, str if low == "min_length" else list):
                continue
            if (
                low in rules
                and len(value) < rules[low]
                or high in rules
                and len(value) > rules[high]
            ):
                raise DomainError("Field size mismatch")
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and (
                ("minimum" in rules and value < rules["minimum"])
                or ("maximum" in rules and value > rules["maximum"])
            )
        ):
            raise DomainError("Field bounds mismatch")
        if "enum" in rules and value not in rules["enum"]:
            raise DomainError("Field value mismatch")
        if rules.get("not_future"):
            if not isinstance(value, str):
                raise DomainError("Field must contain a valid date")
            try:
                parsed = date.fromisoformat(value)
            except (ValueError, TypeError):
                raise DomainError("Field must contain a valid date") from None
            if parsed > datetime.now(timezone.utc).date():
                raise DomainError("Date is in the future")


def custom_input(session, record, scope, *, service_id=None, fresh=True):
    payload = record.custom_intake_data if scope == "APPOINTMENT" else record.custom_data
    if record.form_schema_id is None:
        if payload != {}:
            raise DomainError("Custom input needs a form version")
        return
    version = session.get(
        m.FormSchemas, (record.tenant_id, record.form_schema_id), populate_existing=True
    )
    if version is None:
        raise DomainError("Unknown form version")
    definition = session.get(
        m.FormDefinitions, (record.tenant_id, version.schema_key), populate_existing=True
    )
    if (
        definition is None
        or definition.target_scope != scope
        or definition.service_id is not None
        and definition.service_id != service_id
    ):
        raise DomainError("Form scope mismatch")
    if version.status not in ("PUBLISHED", "RETIRED"):
        raise DomainError("Unpublished form version")
    if fresh:
        cfg = session.get(m.TenantConfig, record.tenant_id, populate_existing=True)
        selected = cfg.form_selection.get(scope)
        if scope == "APPOINTMENT":
            selected = cfg.form_selection.get("services", {}).get(str(service_id), selected)
        if (
            not cfg.enabled_modules.get("forms", False)
            or version.status != "PUBLISHED"
            or version.schema_key != selected
        ):
            raise DomainError("Use the selected published form")
    validate_response(version.definition, payload)
