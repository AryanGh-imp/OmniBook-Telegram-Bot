"""Exercise a freshly provisioned disposable deployment over verified HTTPS.

Read credentials from stdin, never arguments or environment variables. This
script runs in the proxy's network namespace with only the CA secret mounted.
"""

import json
import ssl
import sys
import uuid
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener


def verify(credentials: dict) -> dict[str, int]:
    context = ssl.create_default_context(cafile="/run/secrets/ca_cert")
    client = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
    checks: dict[str, int] = {}
    authorization: dict[str, str] = {}

    def request(name, path, *, method="GET", payload=None, status=200, headers=None):
        data = None if payload is None else json.dumps(payload).encode()
        message = Request(
            "https://localhost:8443" + path,
            data=data,
            method=method,
            headers={
                **authorization,
                "Content-Type": "application/json",
                **(headers or {}),
            },
        )
        try:
            response = client.open(message, timeout=20)
        except HTTPError as error:
            response = error
        with response:
            checks[name] = response.code
            if response.code != status:
                raise RuntimeError(f"{name}: expected HTTP {status}, got {response.code}")
            body = response.read()
            if response.code == 204 or response.headers.get_content_type() != "application/json":
                return None
            return json.loads(body)

    request("ready", "/health/ready")
    request("missing_token", "/v1/auth/me", status=401)
    token = request("login", "/v1/auth/token", method="POST", payload=credentials)
    authorization["Authorization"] = "Bearer " + token["access_token"]
    identity = request("identity", "/v1/auth/me")
    if identity["roles"] != ["ADMIN"] or identity["tenant_id"] != credentials["tenant_id"]:
        raise RuntimeError("The provisioned identity does not have the expected tenant and role")
    resource = request(
        "resource",
        "/v1/resources",
        method="POST",
        status=201,
        payload={"name": "Verification calendar", "kind": "BUSINESS_CALENDAR"},
    )
    service = request(
        "service",
        "/v1/services",
        method="POST",
        status=201,
        payload={
            "title": "Verification service",
            "duration_minutes": 20,
            "base_price": "25.00",
            "currency": "USD",
        },
    )
    qualification = request(
        "qualification",
        "/v1/resource-services",
        method="POST",
        status=201,
        payload={"resource_id": resource["id"], "service_id": service["id"]},
    )
    day = (datetime.now(timezone.utc) + timedelta(days=3)).date()
    request(
        "schedule",
        "/v1/weekly-schedules",
        method="POST",
        status=201,
        payload={
            "resource_id": resource["id"],
            "weekday": (day.weekday() + 2) % 7,
            "start_time": "09:00:00",
            "end_time": "12:00:00",
            "valid_from": day.isoformat(),
        },
    )
    customer = request(
        "customer",
        "/v1/customers",
        method="POST",
        status=201,
        payload={"membership_code": "VERIFY-001", "first_name": "Verification"},
    )
    query = urlencode({"resource_service_id": qualification["id"], "day": day.isoformat()})
    slots = request("availability", "/v1/availability?" + query)
    if not slots:
        raise RuntimeError("A fresh calendar has no available slots")
    payload = {
        "customer_id": customer["id"],
        "resource_service_id": qualification["id"],
        "start_at": slots[0],
    }
    appointment = request("booking", "/v1/appointments", method="POST", payload=payload, status=201)
    request("overlap_rejected", "/v1/appointments", method="POST", payload=payload, status=422)
    path = f"/v1/appointments/{appointment['id']}"
    persisted = request("persisted_booking", path)
    if persisted["status"] != "PENDING" or persisted["amount_at_booking"] != "25.00":
        raise RuntimeError("Booking state or price was not persisted")
    request("confirm", path + "/status", method="POST", payload={"new_status": "CONFIRMED"})
    request(
        "cancel",
        path + "/status",
        method="POST",
        payload={"new_status": "CANCELLED_BY_PROVIDER", "reason": "Deployment verification"},
    )
    events = request("events", path + "/events")
    if [event["to_status"] for event in events] != [
        "PENDING",
        "CONFIRMED",
        "CANCELLED_BY_PROVIDER",
    ]:
        raise RuntimeError("Booking audit history is incomplete")
    if slots[0] not in request("released_slot", "/v1/availability?" + query):
        raise RuntimeError("Cancellation did not release the reserved slot")
    request("host_rejected", "/v1/services", headers={"Host": "foreign.invalid"}, status=400)
    invitation = request(
        "invitation",
        "/v1/auth/invitations",
        method="POST",
        status=201,
        payload={"username": "verification_member", "roles": ["RECEPTIONIST"]},
    )
    member = request(
        "accept_invitation",
        "/v1/auth/invitations/accept",
        method="POST",
        payload={"token": invitation["token"], "password": credentials["password"]},
    )
    member_headers = {"Authorization": "Bearer " + member["access_token"]}
    if request("invited_identity", "/v1/auth/me", headers=member_headers)["roles"] != [
        "RECEPTIONIST"
    ]:
        raise RuntimeError("Invitation roles were not preserved")
    request(
        "member_cannot_invite",
        "/v1/auth/invitations",
        method="POST",
        status=403,
        headers=member_headers,
        payload={"username": "unauthorized_member", "roles": ["ADMIN"]},
    )
    request(
        "invitation_single_use",
        "/v1/auth/invitations/accept",
        method="POST",
        status=401,
        payload={"token": invitation["token"], "password": credentials["password"]},
    )
    request("member_logout", "/v1/auth/logout", method="POST", status=204, headers=member_headers)
    request("member_access_revoked", "/v1/auth/me", status=401, headers=member_headers)
    request(
        "member_refresh_revoked",
        "/v1/auth/refresh",
        method="POST",
        status=401,
        payload={"refresh_token": member["refresh_token"]},
    )
    rotated = request(
        "refresh_rotation",
        "/v1/auth/refresh",
        method="POST",
        payload={"refresh_token": token["refresh_token"]},
    )
    request("previous_access_revoked", "/v1/auth/me", status=401)
    authorization["Authorization"] = "Bearer " + rotated["access_token"]
    request("renewed_identity", "/v1/auth/me")
    request(
        "refresh_reuse_rejected",
        "/v1/auth/refresh",
        method="POST",
        status=401,
        payload={"refresh_token": token["refresh_token"]},
    )
    request("replayed_session_revoked", "/v1/auth/me", status=401)
    token = request("login_after_replay", "/v1/auth/token", method="POST", payload=credentials)
    authorization["Authorization"] = "Bearer " + token["access_token"]
    request(
        "password_change",
        "/v1/auth/password",
        method="POST",
        status=204,
        payload={
            "current_password": credentials["password"],
            "new_password": credentials["password"] + "-Rotated",
        },
    )
    request("password_change_revokes_access", "/v1/auth/me", status=401)
    changed = request(
        "login_after_password_change",
        "/v1/auth/token",
        method="POST",
        payload={**credentials, "password": credentials["password"] + "-Rotated"},
    )
    authorization["Authorization"] = "Bearer " + changed["access_token"]
    request("changed_password_identity", "/v1/auth/me")
    direct = build_opener(ProxyHandler({}))

    def direct_refresh(forwarded_for: str) -> int:
        token = (uuid.uuid4().hex + uuid.uuid4().hex)[:51]
        message = Request(
            "http://api:8000/v1/auth/refresh",
            data=json.dumps({"refresh_token": token}).encode(),
            method="POST",
            headers={
                "Host": "localhost",
                "Content-Type": "application/json",
                "X-Forwarded-For": forwarded_for,
            },
        )
        try:
            with direct.open(message, timeout=20) as response:
                return response.status
        except HTTPError as error:
            with error:
                return error.code

    if [direct_refresh("203.0.113.50") for _ in range(30)] != [401] * 30:
        raise RuntimeError("Trusted proxy peer quota did not count thirty attempts")
    if direct_refresh("203.0.113.50") != 429:
        raise RuntimeError("Trusted proxy peer quota did not exhaust")
    if direct_refresh("203.0.113.51") != 401:
        raise RuntimeError("Trusted proxy peers shared one authentication quota")
    checks["trusted_proxy_peer_isolation"] = 401
    return checks


if __name__ == "__main__":
    try:
        result = verify(json.load(sys.stdin))
    except Exception as error:
        # Do not echo credentials, responses or request headers on failure.
        print(f"Deployment verification failed: {type(error).__name__}: {error}", file=sys.stderr)
        raise SystemExit(1) from None
    print(json.dumps(result, indent=2))
