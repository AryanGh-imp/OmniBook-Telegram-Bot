"""Idempotent demo seed for the OmniBook Telegram bot.

Run inside the Engine image with access to the migration URL secret and the
Engine HTTP API. It provisions the tenant and first administrator through the
existing provisioning functions, creates a restricted RECEPTIONIST service
account through the normal invitation flow, and writes a small catalog through
the HTTP API. No repository logic is modified.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from sqlalchemy import text

from omnibook.db.session import make_engine
from omnibook.provisioning import provision_admin, provision_tenant


class ApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class Api:
    def __init__(self, base_url: str, host_header: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.host_header = host_header
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.token = ""

    def call(self, method: str, path: str, payload: dict | None = None, *, token: str | None = None):
        headers = {"Accept": "application/json"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        if self.host_header:
            headers["Host"] = self.host_header
        use_token = self.token if token is None else token
        if use_token:
            headers["Authorization"] = f"Bearer {use_token}"
        data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf8")
        request = urllib.request.Request(
            self.base_url + path, data=data, method=method, headers=headers
        )
        try:
            with self.opener.open(request, timeout=20) as response:
                body = response.read()
                if not body:
                    return None
                return json.loads(body.decode("utf8"))
        except urllib.error.HTTPError as error:
            message = str(error.reason)
            try:
                parsed = json.loads(error.read().decode("utf8"))
                if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict):
                    message = parsed["error"].get("message", message)
            except Exception:
                pass
            raise ApiError(error.code, message) from None
        except urllib.error.URLError as error:
            raise ApiError(0, "Engine is not reachable") from error

    def login(self, tenant_id: int, username: str, password: str) -> str:
        result = self.call(
            "POST",
            "/v1/auth/token",
            {"tenant_id": tenant_id, "username": username, "password": password},
            token="",
        )
        self.token = result["access_token"]
        return self.token

    def list_all(self, resource: str) -> list[dict]:
        items: list[dict] = []
        cursor = None
        while True:
            query = {"limit": "100"}
            if cursor is not None:
                query["after"] = str(cursor)
            page = self.call("GET", f"/v1/{resource}?{urllib.parse.urlencode(query)}")
            if not isinstance(page, dict):
                break
            items.extend(page.get("items") or [])
            cursor = page.get("next_cursor")
            if cursor is None:
                break
        return items

    def post(self, path: str, payload: dict) -> dict:
        return self.call("POST", path, payload)


def find_tenant(engine, name: str) -> int | None:
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE omnibook_owner"))
        row = connection.execute(
            text('SELECT id FROM omnibook."Tenants" WHERE name=:name ORDER BY id LIMIT 1'),
            {"name": name},
        ).first()
        return int(row[0]) if row else None


def username_exists(engine, username: str) -> bool:
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE omnibook_owner"))
        row = connection.execute(
            text('SELECT 1 FROM omnibook."Users" WHERE username=:username'),
            {"username": username},
        ).first()
        return row is not None


def ensure_tenant_and_admin(engine) -> tuple[int, bool]:
    tenant_name = os.environ.get("OMNIBOOK_TENANT_NAME", "OmniBook Demo").strip()
    timezone_name = os.environ.get("OMNIBOOK_TENANT_TIMEZONE", "Asia/Tehran").strip()
    industry = os.environ.get("OMNIBOOK_TENANT_INDUSTRY", "general").strip()
    admin_username = os.environ.get("OMNIBOOK_BOT_ADMIN_USERNAME", "first_admin").strip()
    admin_password = os.environ["OMNIBOOK_BOT_ADMIN_PASSWORD"]

    tenant_id = find_tenant(engine, tenant_name)
    created = False
    if tenant_id is None:
        tenant_id = provision_tenant(
            engine,
            name=tenant_name,
            timezone=timezone_name,
            industry_key=industry,
            admin_username=admin_username,
            admin_password=admin_password,
        )
        created = True
        print(f"Tenant created: id={tenant_id} name={tenant_name!r}")
    else:
        print(f"Tenant already exists: id={tenant_id} name={tenant_name!r}")

    if not username_exists(engine, admin_username):
        provision_admin(
            engine,
            tenant_id=tenant_id,
            login=admin_username,
            password=admin_password,
        )
        print(f"Administrator created: {admin_username}")

    return tenant_id, created


def ensure_bot_account(api: Api, tenant_id: int) -> None:
    admin_username = os.environ.get("OMNIBOOK_BOT_ADMIN_USERNAME", "first_admin").strip()
    admin_password = os.environ["OMNIBOOK_BOT_ADMIN_PASSWORD"]
    bot_username = os.environ.get("OMNIBOOK_BOT_USERNAME", "bot_service").strip()
    bot_password = os.environ["OMNIBOOK_BOT_PASSWORD"]

    api.login(tenant_id, admin_username, admin_password)

    try:
        api.login(tenant_id, bot_username, bot_password)
        print(f"Bot service account already available: {bot_username}")
        api.login(tenant_id, admin_username, admin_password)
        return
    except ApiError as error:
        if error.status not in (401, 403):
            raise
        api.login(tenant_id, admin_username, admin_password)

    invitation = api.post(
        "/v1/auth/invitations",
        {"username": bot_username, "roles": ["RECEPTIONIST"]},
    )
    token = invitation["token"]
    api.call(
        "POST",
        "/v1/auth/invitations/accept",
        {"token": token, "password": bot_password},
        token="",
    )
    print(f"Bot service account created with RECEPTIONIST role: {bot_username}")
    api.login(tenant_id, admin_username, admin_password)


def ensure_catalog(api: Api) -> None:
    config = api.call("GET", "/v1/config")
    enabled = dict(config.get("enabled_modules") or {})
    if not enabled.get("customer_phones"):
        enabled["customer_phones"] = True
        api.call("PATCH", "/v1/config", {"enabled_modules": enabled})
        print("Enabled tenant module: customer_phones")

    services = api.list_all("services")
    if not services:
        api.post(
            "/v1/services",
            {
                "title": "مشاوره عمومی",
                "description": "جلسه مشاوره ۳۰ دقیقه‌ای",
                "duration_minutes": 30,
                "buffer_time_minutes": 0,
                "base_price": "500000.00",
                "currency": "IRR",
            },
        )
        api.post(
            "/v1/services",
            {
                "title": "ویزیت تخصصی",
                "description": "جلسه تخصصی ۶۰ دقیقه‌ای",
                "duration_minutes": 60,
                "buffer_time_minutes": 10,
                "base_price": "1200000.00",
                "currency": "IRR",
            },
        )
        services = api.list_all("services")
        print(f"Catalog services created: {len(services)}")

    resources = api.list_all("resources")
    calendar = next(
        (
            item
            for item in resources
            if item.get("kind") == "BUSINESS_CALENDAR" and item.get("status") == "ACTIVE"
        ),
        None,
    )
    if calendar is None:
        calendar = api.post(
            "/v1/resources",
            {"name": "تقویم اصلی کسب‌وکار", "kind": "BUSINESS_CALENDAR"},
        )
        print(f"Business calendar resource created: id={calendar['id']}")

    links = api.list_all("resource-services")
    for service in services:
        if service.get("status") != "ACTIVE":
            continue
        exists = any(
            link.get("resource_id") == calendar["id"] and link.get("service_id") == service["id"]
            for link in links
        )
        if not exists:
            api.post(
                "/v1/resource-services",
                {"resource_id": calendar["id"], "service_id": service["id"]},
            )
            print(f"Service linked to calendar: service_id={service['id']}")

    schedules = api.list_all("weekly-schedules")
    if not any(item.get("resource_id") == calendar["id"] for item in schedules):
        for weekday in range(7):
            api.post(
                "/v1/weekly-schedules",
                {
                    "resource_id": calendar["id"],
                    "weekday": weekday,
                    "start_time": "09:00:00",
                    "end_time": "18:00:00",
                    "valid_from": "2024-01-01",
                },
            )
        print("Weekly schedule created: all weekdays 09:00-18:00")

    customers = api.list_all("customers")
    sample = next((item for item in customers if item.get("membership_code") == "BOT-001"), None)
    if sample is None:
        sample = api.post(
            "/v1/customers",
            {
                "membership_code": "BOT-001",
                "first_name": "مشتری",
                "last_name": "نمونه",
                "custom_data": {},
            },
        )
        print(f"Sample customer created: id={sample['id']} membership_code=BOT-001")

    phones = api.list_all("customer-phones")
    if not any(
        item.get("customer_id") == sample["id"] and item.get("phone_number") == "09120000000"
        for item in phones
    ):
        api.post(
            "/v1/customer-phones",
            {"customer_id": sample["id"], "phone_number": "09120000000", "label": "موبایل"},
        )
        print("Sample customer phone created: 09120000000")


def main() -> int:
    url_file = Path(os.environ.get("OMNIBOOK_MIGRATION_URL_FILE", "/run/secrets/migration_url"))
    url = url_file.read_text(encoding="utf8").strip()
    engine = make_engine(url)
    try:
        tenant_id, _ = ensure_tenant_and_admin(engine)
        api = Api(
            os.environ.get("ENGINE_URL", "http://api:8000"),
            os.environ.get("ENGINE_HOST_HEADER", "localhost"),
        )
        ensure_bot_account(api, tenant_id)
        ensure_catalog(api)
    finally:
        engine.dispose()
    print(f"TENANT_ID={tenant_id}")
    print("Seed completed successfully.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ApiError as error:
        print(f"Seed API error ({error.status}): {error.message}", file=sys.stderr)
        sys.exit(1)
    except KeyError as error:
        print(f"Missing required environment variable: {error.args[0]}", file=sys.stderr)
        sys.exit(1)
