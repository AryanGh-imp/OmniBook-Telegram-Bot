"""Synthetic tenant, customer and calendar fixtures."""

import copy
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

ROWS: dict[str, list[dict[str, Any]]] = {
    "Tenants": [
        {"id": 1, "name": "Example Business", "timezone": "Asia/Kolkata", "status": "ACTIVE"},
        {"id": 2, "name": "Example Business", "timezone": "Asia/Kolkata", "status": "ACTIVE"},
    ],
    "TenantMemberships": [
        {
            "tenant_id": 1,
            "id": 1,
            "user_id": 1,
            "supervisor_membership_id": None,
            "status": "ACTIVE",
        },
        {"tenant_id": 1, "id": 2, "user_id": 2, "supervisor_membership_id": 1, "status": "ACTIVE"},
        {"tenant_id": 1, "id": 3, "user_id": 3, "supervisor_membership_id": 1, "status": "ACTIVE"},
        {
            "tenant_id": 2,
            "id": 1,
            "user_id": 1,
            "supervisor_membership_id": None,
            "status": "ACTIVE",
        },
    ],
    "MembershipRoles": [
        {"tenant_id": 1, "membership_id": 1, "role_id": 1},
        {"tenant_id": 1, "membership_id": 1, "role_id": 2},
        {"tenant_id": 1, "membership_id": 2, "role_id": 2},
        {"tenant_id": 1, "membership_id": 3, "role_id": 3},
        {"tenant_id": 2, "membership_id": 1, "role_id": 1},
    ],
    "ServiceCategories": [{"tenant_id": 1, "id": 1, "name": "Consultation"}],
    "Services": [
        {
            "tenant_id": 1,
            "id": 4,
            "category_id": 1,
            "title": "Consultation",
            "description": None,
            "duration_minutes": 50,
            "buffer_time_minutes": 10,
            "base_price": 50,
            "currency": "USD",
            "status": "ACTIVE",
        },
        {
            "tenant_id": 2,
            "id": 4,
            "category_id": None,
            "title": "Office Service",
            "description": None,
            "duration_minutes": 30,
            "buffer_time_minutes": 0,
            "base_price": 25,
            "currency": "USD",
            "status": "ACTIVE",
        },
    ],
    "BookingResources": [
        {"tenant_id": 1, "id": 3, "name": "Staff Calendar", "kind": "STAFF", "status": "ACTIVE"},
        {
            "tenant_id": 2,
            "id": 3,
            "name": "Office Calendar",
            "kind": "BUSINESS_CALENDAR",
            "status": "ACTIVE",
        },
    ],
    "ResourceServices": [
        {"tenant_id": 1, "id": 9, "resource_id": 3, "service_id": 4, "status": "ACTIVE"},
        {"tenant_id": 2, "id": 9, "resource_id": 3, "service_id": 4, "status": "ACTIVE"},
    ],
    "FormDefinitions": [
        {"tenant_id": 1, "schema_key": "intake", "target_scope": "APPOINTMENT", "service_id": 4},
        {
            "tenant_id": 1,
            "schema_key": "customer_profile",
            "target_scope": "CUSTOMER",
            "service_id": None,
        },
    ],
    "FormSchemas": [
        {
            "tenant_id": 1,
            "id": 1,
            "schema_key": "intake",
            "version": 1,
            "definition": {
                "type": "object",
                "properties": {"chief_complaint": {"type": "string"}},
                "required": ["chief_complaint"],
                "additionalProperties": False,
            },
            "status": "PUBLISHED",
        },
        {
            "tenant_id": 1,
            "id": 2,
            "schema_key": "intake",
            "version": 2,
            "definition": {
                "type": "object",
                "properties": {
                    "chief_complaint": {"type": "string"},
                    "previous_visit": {"type": "boolean"},
                },
                "required": ["chief_complaint"],
                "additionalProperties": False,
            },
            "status": "PUBLISHED",
        },
        {
            "tenant_id": 1,
            "id": 3,
            "schema_key": "customer_profile",
            "version": 1,
            "definition": {
                "type": "object",
                "properties": {"preferred_contact": {"type": "string"}},
                "additionalProperties": False,
            },
            "status": "PUBLISHED",
        },
    ],
    "Customers": [
        {
            "tenant_id": 1,
            "id": 7,
            "membership_code": "C007",
            "registered_at": None,
            "membership_id": None,
            "first_name": "Alice",
            "last_name": "Example",
            "national_id": None,
            "birth_date": None,
            "form_schema_id": 3,
            "custom_data": {"preferred_contact": "phone"},
        },
        {
            "tenant_id": 1,
            "id": 8,
            "membership_code": "C008",
            "registered_at": None,
            "membership_id": None,
            "first_name": "Bob",
            "last_name": None,
            "national_id": None,
            "birth_date": None,
            "form_schema_id": None,
            "custom_data": {},
        },
        {
            "tenant_id": 2,
            "id": 7,
            "membership_code": "C007",
            "registered_at": None,
            "membership_id": None,
            "first_name": "Casey",
            "last_name": None,
            "national_id": None,
            "birth_date": None,
            "form_schema_id": None,
            "custom_data": {},
        },
    ],
    "Providers": [
        {
            "tenant_id": 1,
            "id": 3,
            "personnel_code": "P003",
            "membership_id": 3,
            "first_name": "Taylor",
            "last_name": "Example",
            "national_id": None,
            "birth_date": None,
            "job_title": "Consultant",
            "calendar_color": "#4c7795",
            "form_schema_id": None,
            "custom_data": {},
        }
    ],
    "CustomerPhones": [
        {
            "tenant_id": 1,
            "id": 1,
            "customer_id": 7,
            "phone_number": "+12025550101",
            "label": "Mobile",
        },
        {
            "tenant_id": 1,
            "id": 2,
            "customer_id": 7,
            "phone_number": "+12025550102",
            "label": "Home",
        },
        {
            "tenant_id": 1,
            "id": 3,
            "customer_id": 8,
            "phone_number": "+12025550103",
            "label": "Mobile",
        },
    ],
    "CustomerAddresses": [
        {
            "tenant_id": 1,
            "id": 1,
            "customer_id": 7,
            "province": "Example City",
            "city": "Example City",
            "street": "Example Street",
            "building_number": "12",
            "postal_code": None,
        }
    ],
    "ProviderPhones": [
        {"tenant_id": 1, "id": 1, "provider_id": 3, "phone_number": "+12025550104", "label": None}
    ],
    "WeeklySchedules": [
        {
            "tenant_id": 1,
            "id": 5,
            "resource_id": 3,
            "weekday": 0,
            "start_time": "09:00:00",
            "end_time": "17:00:00",
            "valid_from": None,
            "valid_until": None,
        },
        {
            "tenant_id": 2,
            "id": 5,
            "resource_id": 3,
            "weekday": 0,
            "start_time": "09:00:00",
            "end_time": "17:00:00",
            "valid_from": None,
            "valid_until": None,
        },
    ],
    "ScheduleBreaks": [
        {
            "tenant_id": 1,
            "id": 1,
            "schedule_id": 5,
            "start_time": "12:00:00",
            "end_time": "12:30:00",
        }
    ],
    "ScheduleExceptions": [
        {
            "tenant_id": 1,
            "id": 1,
            "resource_id": 3,
            "start_at": None,
            "end_at": None,
            "reason": "Unavailable",
        },
        {
            "tenant_id": 2,
            "id": 1,
            "resource_id": None,
            "start_at": None,
            "end_at": None,
            "reason": "Office Closure",
        },
    ],
    "TenantConfig": [
        {
            "id": 1,
            "industry_key": "CLINIC",
            "enabled_modules": {
                "categories": True,
                "providers": True,
                "forms": True,
                "customer_addresses": True,
                "customer_phones": True,
                "customer_login": False,
                "provider_login": True,
                "provider_phones": True,
            },
            "branding": {"display_name": "Example Business"},
            "terminology": {"customer": "Customer"},
            "booking_policy": {"active_booking_limit": 3, "cancellation_hours": 24},
            "form_selection": {"CUSTOMER": "customer_profile", "services": {"4": "intake"}},
        },
        {
            "id": 2,
            "industry_key": "OFFICE",
            "enabled_modules": {
                "categories": False,
                "providers": False,
                "forms": False,
                "customer_addresses": False,
                "customer_phones": False,
                "customer_login": False,
                "provider_login": False,
                "provider_phones": False,
            },
            "branding": {"display_name": "Example Business"},
            "terminology": {"customer": "Customer"},
            "booking_policy": {"active_booking_limit": 3, "cancellation_hours": 24},
            "form_selection": {},
        },
    ],
    "FieldPolicies": [
        {
            "tenant_id": 1,
            "id": 1,
            "target_scope": "CUSTOMER",
            "field_key": "national_id",
            "mode": "OPTIONAL",
            "validation_rules": {},
        },
        {
            "tenant_id": 1,
            "id": 2,
            "target_scope": "CUSTOMER",
            "field_key": "birth_date",
            "mode": "OPTIONAL",
            "validation_rules": {},
        },
        {
            "tenant_id": 1,
            "id": 3,
            "target_scope": "CUSTOMER",
            "field_key": "contact_phone",
            "mode": "REQUIRED",
            "validation_rules": {},
        },
        {
            "tenant_id": 2,
            "id": 1,
            "target_scope": "CUSTOMER",
            "field_key": "national_id",
            "mode": "DISABLED",
            "validation_rules": {},
        },
        {
            "tenant_id": 2,
            "id": 2,
            "target_scope": "CUSTOMER",
            "field_key": "birth_date",
            "mode": "DISABLED",
            "validation_rules": {},
        },
        {
            "tenant_id": 2,
            "id": 3,
            "target_scope": "SERVICE",
            "field_key": "category_id",
            "mode": "DISABLED",
            "validation_rules": {},
        },
    ],
}


def rows_for(start: datetime) -> dict[str, list[dict[str, Any]]]:
    rows = copy.deepcopy(ROWS)
    for records in rows.values():
        for row in records:
            for key in ("start_time", "end_time"):
                if isinstance(row.get(key), str):
                    row[key] = time.fromisoformat(row[key])
            for key in ("birth_date", "valid_until"):
                if isinstance(row.get(key), str):
                    row[key] = date.fromisoformat(row[key])
    now = datetime.now(timezone.utc)
    for customer in rows["Customers"]:
        customer["registered_at"] = now
    for shift in rows["WeeklySchedules"]:
        shift["valid_from"] = start.astimezone(ZoneInfo("Asia/Kolkata")).date() - timedelta(days=14)
    for item in rows["ScheduleExceptions"]:
        item["start_at"] = start + timedelta(days=7)
        item["end_at"] = item["start_at"] + timedelta(hours=2 if item["tenant_id"] == 1 else 24)
    return rows
