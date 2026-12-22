"""HTTPX-backed API tests with real PostgreSQL transactions and tenant policies."""

import hashlib
import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from functools import partial

import anyio
import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import ValidationError
from sqlalchemy import text

from omnibook.api import Settings, create_app
from omnibook.api.tokens import TokenManager
from omnibook.db.session import Principal, transaction


@pytest.fixture(scope="session")
def api_settings(tmp_path_factory):
    directory = tmp_path_factory.mktemp("api_keys")
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_file, public_file = directory / "private.pem", directory / "public.pem"
    private_file.write_bytes(
        private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    public_file.write_bytes(
        private.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    return Settings(
        database_url="postgresql+psycopg://unused@127.0.0.1/unused",
        jwt_private_key_file=private_file,
        jwt_public_key_files={"test": public_file},
        jwt_active_kid="test",
        jwt_issuer="omnibook-test",
        jwt_audience="omnibook-api",
        allowed_hosts=["testserver"],
        allow_local_insecure=True,
    )


class APIClient:
    def __init__(self, app, portal, transport):
        self.app, self.portal, self.transport = app, portal, transport

    def request(self, method, url, **kwargs):
        return self.portal.call(partial(self.transport.request, method, url, **kwargs))

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)

    def patch(self, url, **kwargs):
        return self.request("PATCH", url, **kwargs)

    def delete(self, url, **kwargs):
        return self.request("DELETE", url, **kwargs)


@pytest.fixture
def client(db, api_settings):
    app = create_app(api_settings, engine=db["engine"])
    with anyio.from_thread.start_blocking_portal() as portal:
        transport = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://testserver",
        )
        lifespan = app.router.lifespan_context(app)
        portal.call(lifespan.__aenter__)
        try:
            wrapper = APIClient(app, portal, transport)
            wrapper.db = db
            yield wrapper
        finally:
            portal.call(transport.aclose)
            portal.call(partial(lifespan.__aexit__, None, None, None))


def headers(client, tenant=1, user=1):
    token = client.app.state.tokens.issue(Principal(tenant, user))
    _, identifier = client.app.state.tokens.verify_details(token)
    from sqlalchemy.orm import Session

    from omnibook.db import models as m

    with client.db["owner_engine"].begin() as connection:
        connection.execute(text("SET LOCAL ROLE omnibook_owner"))
        with Session(bind=connection) as session:
            session.add(
                m.AuthSessions(
                    id=uuid.uuid4(),
                    tenant_id=tenant,
                    user_id=user,
                    access_jti=identifier,
                    refresh_hash=hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
                    expires_at=datetime.now(timezone.utc) + timedelta(days=1),
                )
            )
            session.flush()
    return {"Authorization": "Bearer " + token}


def test_token_round_trip(api_settings):
    manager = TokenManager(api_settings)
    assert manager.verify(manager.issue(Principal(1, 4))) == Principal(1, 4)


@pytest.mark.parametrize(
    "change",
    [
        {"exp": 1},
        {"iss": "foreign"},
        {"aud": "foreign"},
        {"aud": ["omnibook-api"]},
        {"sub": "01"},
        {"sub": 1},
        {"tenant_id": True},
        {"tenant_id": 1.0},
        {"token_use": "refresh"},
        {"jti": "invalid"},
        {"iat": "123"},
        {"exp": "9999999999"},
        {"exp": None},
        {"nbf": int(time.time()) + 3600},
        {"exp": int(time.time()) + 3600},
    ],
)
def test_invalid_claims_rejected(api_settings, change):
    manager = TokenManager(api_settings)
    claims = jwt.decode(
        manager.issue(Principal(1, 4)),
        manager.public_keys["test"],
        algorithms=["RS256"],
        issuer=api_settings.jwt_issuer,
        audience=api_settings.jwt_audience,
    )
    claims.update(change)
    token = jwt.encode(
        claims, manager.private_key, algorithm="RS256", headers={"kid": "test", "typ": "at+jwt"}
    )
    with pytest.raises(PermissionError):
        manager.verify(token)


@pytest.mark.parametrize(
    "claim", ["exp", "iat", "nbf", "iss", "aud", "sub", "tenant_id", "jti", "token_use"]
)
def test_missing_claim_rejected(api_settings, claim):
    manager = TokenManager(api_settings)
    claims = jwt.decode(
        manager.issue(Principal(1, 4)),
        manager.public_keys["test"],
        algorithms=["RS256"],
        issuer=api_settings.jwt_issuer,
        audience=api_settings.jwt_audience,
    )
    del claims[claim]
    token = jwt.encode(
        claims, manager.private_key, algorithm="RS256", headers={"kid": "test", "typ": "at+jwt"}
    )
    with pytest.raises(PermissionError):
        manager.verify(token)


@pytest.mark.parametrize("header", [{"kid": "foreign"}, {"typ": "JWT"}, {"crit": ["jku"]}])
def test_invalid_headers_rejected(api_settings, header):
    manager = TokenManager(api_settings)
    claims = jwt.decode(
        manager.issue(Principal(1, 4)),
        manager.public_keys["test"],
        algorithms=["RS256"],
        issuer=api_settings.jwt_issuer,
        audience=api_settings.jwt_audience,
    )
    token = jwt.encode(
        claims,
        manager.private_key,
        algorithm="RS256",
        headers={"kid": "test", "typ": "at+jwt", **header},
    )
    with pytest.raises(PermissionError):
        manager.verify(token)


def test_none_algorithm_rejected(api_settings):
    manager = TokenManager(api_settings)
    token = jwt.encode(
        {"sub": "1"}, key=None, algorithm="none", headers={"kid": "test", "typ": "at+jwt"}
    )
    with pytest.raises(PermissionError):
        manager.verify(token)


@pytest.mark.parametrize(
    "hosts,origins",
    [
        (["*"], []),
        (["testserver"], ["*"]),
        (["testserver"], ["http://external.invalid"]),
        (["testserver"], ["https://example.com/path"]),
    ],
)
def test_unsafe_network_settings(api_settings, hosts, origins):
    with pytest.raises(ValidationError):
        Settings(**{**api_settings.model_dump(), "allowed_hosts": hosts, "cors_origins": origins})


def test_health_hosts_docs_and_auth(client):
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200
    assert client.get("/docs").status_code == 404
    assert client.get("/v1/services", headers={"Host": "foreign.invalid"}).status_code == 400
    response = client.get("/v1/services")
    assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
    assert response.headers["cache-control"] == "no-store"
    assert client.get("/v1/services?token=anything").status_code == 401


def test_login_and_safe_identity(client, db):
    response = client.post(
        "/v1/auth/token",
        json={"tenant_id": 1, "username": "admin_demo", "password": db["password"]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["expires_in"] == 600 and body["token_type"] == "bearer"
    me = client.get("/v1/auth/me", headers={"Authorization": "Bearer " + body["access_token"]})
    assert me.json() == {"tenant_id": 1, "user_id": 1, "roles": ["ADMIN", "RECEPTIONIST"]}
    assert "password" not in me.text


def test_login_failure_and_validation_hide_password(client):
    password = "SecretValueForRegression"
    response = client.post(
        "/v1/auth/token", json={"tenant_id": 1, "username": "absent", "password": password}
    )
    assert response.status_code == 401 and password not in response.text
    response = client.post(
        "/v1/auth/token",
        json={
            "tenant_id": True,
            "username": "admin_demo",
            "password": password,
            "unexpected": password,
        },
    )
    assert response.status_code == 422 and password not in response.text


def test_login_capacity_and_rate_limit(client):
    limiter = client.app.state.login_limiter
    limiter.hash_slots.acquire()
    limiter.hash_slots.acquire()
    try:
        response = client.post(
            "/v1/auth/token", json={"tenant_id": 1, "username": "admin_demo", "password": "wrong"}
        )
        assert response.status_code == 429
    finally:
        limiter.hash_slots.release()
        limiter.hash_slots.release()
    for _ in range(10):
        limiter.check(1, "throttled_login", "peer")
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        limiter.check(1, "throttled_login", "other_peer")


def test_live_membership_and_roles(client, db):
    auth = headers(client, user=2)
    with db["owner_engine"].begin() as connection:
        connection.execute(
            text(
                'UPDATE omnibook."TenantMemberships" SET status=:status WHERE tenant_id=1 AND id=2'
            ),
            {"status": "INACTIVE"},
        )
    assert client.get("/v1/services", headers=auth).status_code == 403


def test_tenant_isolation_and_hidden_objects(client):
    first = client.get("/v1/services/4", headers=headers(client)).json()
    second = client.get("/v1/services/4", headers=headers(client, tenant=2)).json()
    assert first["title"] != second["title"]
    assert client.get("/v1/customers/8", headers=headers(client, user=4)).status_code == 404
    assert client.get("/v1/memberships", headers=headers(client, user=4)).status_code == 403
    assert (
        client.post(
            "/v1/categories", json={"name": "Unauthorized"}, headers=headers(client, user=4)
        ).status_code
        == 403
    )


@pytest.mark.parametrize("extra", [{"id": 40}, {"tenant_id": 2}, {"password_hash": "secret"}])
def test_mass_assignment_rejected(client, extra):
    response = client.post(
        "/v1/categories", headers=headers(client), json={"name": "Category", **extra}
    )
    assert response.status_code == 422


@pytest.mark.parametrize("identifier", [True, 1.0, "1", -1, 0, 2**63])
def test_strict_json_ids(client, identifier):
    response = client.post(
        "/v1/resource-services",
        headers=headers(client),
        json={"resource_id": identifier, "service_id": 4},
    )
    assert response.status_code == 422


def test_crud_pagination_and_patch(client):
    auth = headers(client)
    first = client.post("/v1/categories", headers=auth, json={"name": "Second"})
    assert first.status_code == 201, first.text
    identifier = first.json()["id"]
    page = client.get("/v1/categories?limit=1", headers=auth).json()
    assert page["next_cursor"] == 1
    following = client.get(f"/v1/categories?after={page['next_cursor']}", headers=auth).json()
    assert following["items"][0]["id"] == identifier
    assert (
        client.patch(
            f"/v1/categories/{identifier}", headers=auth, json={"name": "Changed"}
        ).status_code
        == 200
    )
    assert client.patch(f"/v1/categories/{identifier}", headers=auth, json={}).status_code == 422
    assert (
        client.patch(f"/v1/categories/{identifier}", headers=auth, json={"name": None}).status_code
        == 422
    )
    assert client.delete(f"/v1/categories/{identifier}", headers=auth).status_code == 204
    assert client.get(f"/v1/categories/{identifier}", headers=auth).status_code == 404


def test_deferred_constraint_fails_before_success(client, db):
    auth = headers(client)
    response = client.post(
        "/v1/services",
        headers=auth,
        json={
            "category_id": 9999,
            "title": "Invalid FK",
            "duration_minutes": 20,
            "base_price": "10.00",
            "currency": "USD",
        },
    )
    assert response.status_code == 409, response.text
    with transaction(db["engine"], Principal(1, 1)) as session:
        assert (
            session.scalar(
                text('SELECT count(*) FROM omnibook."Services" WHERE title=:title'),
                {"title": "Invalid FK"},
            )
            == 0
        )
    response = client.delete("/v1/memberships/1/roles/ADMIN", headers=auth)
    assert response.status_code == 409, response.text
    assert "ADMIN" in client.get("/v1/auth/me", headers=auth).json()["roles"]


def test_booking_reschedule_status_and_events(client, db):
    auth = headers(client)
    payload = {
        "customer_id": 7,
        "resource_service_id": 9,
        "start_at": db["start"].isoformat(),
        "form_schema_id": 1,
        "custom_data": {"chief_complaint": "HTTP regression"},
    }
    response = client.post("/v1/appointments", headers=auth, json=payload)
    assert response.status_code == 201, response.text
    booking = response.json()
    assert booking["amount_at_booking"] == "50.00"
    events = client.get(f"/v1/appointments/{booking['id']}/events", headers=auth)
    assert events.status_code == 200 and events.json()[0]["to_status"] == "PENDING"
    response = client.post(
        f"/v1/appointments/{booking['id']}/reschedule",
        headers=auth,
        json={
            k: v
            for k, v in {
                **payload,
                "start_at": (db["start"] + timedelta(hours=4)).isoformat(),
            }.items()
            if k != "customer_id"
        },
    )
    assert response.status_code == 201, response.text
    replacement = response.json()
    assert replacement["replaces_appointment_id"] == booking["id"]
    assert (
        client.get(f"/v1/appointments/{booking['id']}", headers=auth).json()["status"]
        == "CANCELLED_BY_PROVIDER"
    )
    assert (
        client.post(
            f"/v1/appointments/{replacement['id']}/status",
            headers=auth,
            json={"new_status": "CONFIRMED"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/v1/appointments/{replacement['id']}/status",
            headers=auth,
            json={"new_status": "PENDING"},
        ).status_code
        == 422
    )


def test_failed_reschedule_is_atomic(client, db):
    auth = headers(client)
    original = client.get("/v1/appointments/20", headers=auth).json()
    response = client.post(
        "/v1/appointments/20/reschedule",
        headers=auth,
        json={
            "resource_service_id": 9,
            "start_at": original["start_at"],
            "form_schema_id": 1,
            "custom_data": {},
        },
    )
    assert response.status_code == 422, response.text
    assert client.get("/v1/appointments/20", headers=auth).json()["status"] == original["status"]


def test_availability_forms_resource_and_config(client, db):
    auth = headers(client)
    day = db["start"].astimezone(__import__("zoneinfo").ZoneInfo("Asia/Kolkata")).date()
    response = client.get(f"/v1/availability?resource_service_id=9&day={day}", headers=auth)
    assert response.status_code == 200 and response.json()
    response = client.post(
        "/v1/form-definitions",
        headers=auth,
        json={"schema_key": "http_profile", "target_scope": "CUSTOMER"},
    )
    assert response.status_code == 201, response.text
    assert client.get("/v1/form-definitions/http_profile", headers=auth).status_code == 200
    response = client.post(
        "/v1/resources", headers=auth, json={"name": "Office", "kind": "BUSINESS_CALENDAR"}
    )
    assert response.status_code == 201, response.text
    assert (
        client.patch(
            "/v1/config", headers=headers(client, user=2), json={"branding": {}}
        ).status_code
        == 403
    )
    assert (
        client.patch("/v1/config", headers=auth, json={"branding": {"name": "Example"}}).status_code
        == 200
    )


def test_tenant_config_and_role_routes(client, db):
    auth = headers(client)
    tenant = client.get("/v1/tenant", headers=auth)
    assert tenant.status_code == 200 and tenant.json()["id"] == 1
    updated = client.patch("/v1/tenant", headers=auth, json={"name": "Renamed Business"})
    assert updated.status_code == 200 and updated.json()["name"] == "Renamed Business"
    config = client.get("/v1/config", headers=auth)
    assert config.status_code == 200 and config.json()["id"] == 1
    provider = headers(client, user=3)
    assert (
        client.post(
            "/v1/memberships/3/roles", headers=auth, json={"role_code": "RECEPTIONIST"}
        ).status_code
        == 204
    )
    assert "RECEPTIONIST" in client.get("/v1/auth/me", headers=provider).json()["roles"]
    assert client.delete("/v1/memberships/3/roles/RECEPTIONIST", headers=auth).status_code == 204
    assert "RECEPTIONIST" not in client.get("/v1/auth/me", headers=provider).json()["roles"]


def test_body_limits_and_invalid_json(client):
    auth = headers(client)
    response = client.post(
        "/v1/categories",
        headers={**auth, "Content-Type": "application/json"},
        content=b"x" * 300001,
    )
    assert response.status_code == 413
    assert client.post("/v1/categories", headers=auth, content="name=value").status_code == 415
    assert (
        client.post(
            "/v1/categories",
            headers={**auth, "Content-Type": "application/json"},
            content='{"name":NaN}',
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/v1/categories",
            headers={**auth, "Content-Type": "application/json"},
            content="[" * 2000 + "0" + "]" * 2000,
        ).status_code
        == 400
    )


def test_openapi_contract(api_settings):
    app = create_app(api_settings)
    schema = app.openapi()
    operations = [operation for item in schema["paths"].values() for operation in item.values()]
    ids = [operation["operationId"] for operation in operations]
    assert len(ids) == len(set(ids))
    for path, item in schema["paths"].items():
        if path.startswith("/v1/") and path not in {
            "/v1/auth/token",
            "/v1/auth/refresh",
            "/v1/auth/invitations/accept",
        }:
            for operation in item.values():
                assert operation.get("security"), path
    assert "password_hash" not in json.dumps(schema)
    app.state.engine.dispose()


@pytest.mark.parametrize("identifier", ["4.0", "04", "+4", "-4", "9223372036854775808"])
def test_strict_path_identifiers(client, identifier):
    assert client.get(f"/v1/services/{identifier}", headers=headers(client)).status_code == 422


def test_json_duplicate_keys_rejected(client):
    response = client.post(
        "/v1/categories",
        headers={**headers(client), "Content-Type": "application/json"},
        content='{"name":"one","name":"two"}',
    )
    assert response.status_code == 400


def test_readiness_rejects_owner_credentials(db, api_settings):
    app = create_app(api_settings, engine=db["owner_engine"])
    with anyio.from_thread.start_blocking_portal() as portal:
        transport = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://testserver",
        )
        try:
            response = portal.call(partial(transport.get, "/health/ready"))
            assert response.status_code == 403
        finally:
            portal.call(transport.aclose)


def test_database_failure_is_sanitized(client, monkeypatch):
    from sqlalchemy.exc import OperationalError

    def unavailable(*args, **kwargs):
        raise OperationalError(
            "secret statement", {"password": "secret credential"}, OSError("offline")
        )

    monkeypatch.setattr(client.app.state.engine, "connect", unavailable)
    response = client.get("/health/ready")
    assert response.status_code == 503 and "secret" not in response.text
    assert response.headers["cache-control"] == "no-store"


def test_civil_schedule_rejects_timezone(client, db):
    response = client.post(
        "/v1/weekly-schedules",
        headers=headers(client),
        json={
            "resource_id": 3,
            "weekday": 0,
            "start_time": "09:00:00+02:00",
            "end_time": "17:00:00",
            "valid_from": "2035-01-01",
        },
    )
    assert response.status_code == 422


@pytest.mark.parametrize("body", [b'{"name":"\\ud800"}', b'{"name":"\\udfff"}'])
def test_invalid_unicode_json_is_rejected_before_database_encoding(client, body):
    response = client.post(
        "/v1/categories",
        headers={**headers(client), "Content-Type": "application/json"},
        content=body,
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_json"


@pytest.mark.parametrize(
    "origin",
    [
        "https://example.com:bad",
        "https://example.com:0",
        "https://example.com:65536",
        "https://example.com\n",
    ],
)
def test_cors_origin_rejects_invalid_port_or_whitespace(api_settings, origin):
    with pytest.raises(ValidationError):
        Settings(**{**api_settings.model_dump(), "cors_origins": [origin]})


def test_date_contract_rejects_midnight_datetime_strings():
    from omnibook.api.schemas.profiles import CustomerCreate

    with pytest.raises(ValidationError):
        CustomerCreate(membership_code="DATE-REGRESSION", birth_date="2035-01-01T00:00:00Z")


def test_openapi_validation_error_describes_the_actual_error_envelope(client):
    response = client.post("/v1/categories", headers=headers(client), json={"name": ""})
    assert response.status_code == 422
    assert "error" in response.json()
    operation = client.app.openapi()["paths"]["/v1/categories"]["post"]
    documented = operation["responses"]["422"]["content"]["application/json"]["schema"]
    assert documented["$ref"] == "#/components/schemas/ErrorResponse"


def test_availability_rejects_datetime_query(client, db):
    response = client.get(
        "/v1/availability",
        headers=headers(client),
        params={
            "resource_service_id": 9,
            "day": "2035-01-01T00:00:00Z",
        },
    )
    assert response.status_code == 422


@pytest.mark.parametrize("target", ["booking", "exception"])
def test_reason_length_matches_database_contract(client, db, target):
    if target == "booking":
        response = client.post(
            "/v1/appointments/20/status",
            headers=headers(client),
            json={"new_status": "CONFIRMED", "reason": "x" * 2049},
        )
    else:
        response = client.post(
            "/v1/schedule-exceptions",
            headers=headers(client),
            json={
                "start_at": (db["start"] + timedelta(days=2)).isoformat(),
                "end_at": (db["start"] + timedelta(days=2, hours=1)).isoformat(),
                "reason": "x" * 2049,
            },
        )
    assert response.status_code == 422
