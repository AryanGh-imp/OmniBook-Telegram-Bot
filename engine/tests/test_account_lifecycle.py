"""Real PostgreSQL regressions for invitation, credential and session boundaries."""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from conftest import owner_connection
from sqlalchemy import text
from test_api import api_settings as api_settings
from test_api import client as client
from test_api import headers

from omnibook.auth import verify_password
from omnibook.domain import DomainError
from omnibook.provisioning import reset_password


def login(client, db, *, tenant=1, user="admin_demo", password=None):
    response = client.post(
        "/v1/auth/token",
        json={"tenant_id": tenant, "username": user, "password": password or db["password"]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def bearer(tokens):
    return {"Authorization": "Bearer " + tokens["access_token"]}


def invite(client, *, username="new_member", tenant=1, roles=None):
    response = client.post(
        "/v1/auth/invitations",
        headers=headers(client, tenant=tenant),
        json={"username": username, "roles": roles or ["CUSTOMER"]},
    )
    assert response.status_code == 201, response.text
    return response.json()


def accept(client, invitation, password="NewAccount-Password123"):
    return client.post(
        "/v1/auth/invitations/accept", json={"token": invitation["token"], "password": password}
    )


def test_invitation_creates_account_once_and_stores_only_digest(client, db):
    invitation = invite(client)
    assert "token_hash" not in invitation
    with owner_connection(db) as connection:
        stored = connection.scalar(
            text('SELECT token_hash FROM omnibook."Invitations" WHERE id=:id'),
            {"id": invitation["id"]},
        )
    assert stored == hashlib.sha256(invitation["token"].encode()).hexdigest()
    response = accept(client, invitation)
    assert response.status_code == 200, response.text
    identity = client.get("/v1/auth/me", headers=bearer(response.json())).json()
    assert identity["tenant_id"] == 1 and identity["roles"] == ["CUSTOMER"]
    assert accept(client, invitation).status_code == 401
    with owner_connection(db) as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM omnibook.\"Users\" WHERE username='new_member'")
            )
            == 1
        )
    listing = client.get("/v1/auth/invitations", headers=headers(client))
    assert (
        listing.status_code == 200
        and invitation["token"] not in listing.text
        and stored not in listing.text
    )


@pytest.mark.parametrize("user", [2, 3, 4])
def test_only_administrators_issue_invitations(client, user):
    response = client.post(
        "/v1/auth/invitations",
        headers=headers(client, user=user),
        json={"username": "new_member", "roles": ["CUSTOMER"]},
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "payload",
    [
        {"username": "bad space", "roles": ["CUSTOMER"]},
        {"username": "new_member", "roles": ["CUSTOMER", "CUSTOMER"]},
        {"username": "new_member", "roles": []},
        {"username": "new_member", "roles": ["OWNER"]},
        {"username": "new_member", "roles": ["ADMIN"], "tenant_id": 2},
    ],
)
def test_invitation_fields_are_strict(client, payload):
    assert (
        client.post("/v1/auth/invitations", headers=headers(client), json=payload).status_code
        == 422
    )


def test_invitation_revocation_and_tenant_isolation(client):
    invitation = invite(client)
    foreign = headers(client, tenant=2)
    assert client.get("/v1/auth/invitations", headers=foreign).json() == []
    assert (
        client.delete(f"/v1/auth/invitations/{invitation['id']}", headers=foreign).status_code
        == 404
    )
    assert (
        client.delete(
            f"/v1/auth/invitations/{invitation['id']}", headers=headers(client)
        ).status_code
        == 204
    )
    assert accept(client, invitation).status_code == 401


def test_another_business_admin_can_revoke_invitation(client, db):
    invitation = invite(client)
    with owner_connection(db) as connection:
        connection.execute(
            text(
                'INSERT INTO omnibook."MembershipRoles"(tenant_id,membership_id,role_id) VALUES(1,2,1)'
            )
        )
    assert (
        client.delete(
            f"/v1/auth/invitations/{invitation['id']}", headers=headers(client, user=2)
        ).status_code
        == 204
    )
    assert accept(client, invitation).status_code == 401


def test_expired_invitation_rejected(client, db):
    invitation = invite(client)
    with owner_connection(db) as connection:
        connection.execute(
            text(
                "UPDATE omnibook.\"Invitations\" SET created_at=now()-interval '2 days',expires_at=now()-interval '1 day' WHERE id=:id"
            ),
            {"id": invitation["id"]},
        )
    assert accept(client, invitation).status_code == 401


def test_invitation_rechecks_issuer_role(client, db):
    invitation = invite(client)
    with owner_connection(db) as connection:
        connection.execute(
            text(
                'INSERT INTO omnibook."MembershipRoles"(tenant_id,membership_id,role_id) VALUES(1,2,1)'
            )
        )
        connection.execute(
            text(
                'DELETE FROM omnibook."MembershipRoles" WHERE tenant_id=1 AND membership_id=1 AND role_id=1'
            )
        )
    assert accept(client, invitation).status_code == 401


def test_existing_account_requires_its_current_password(client, db):
    invitation = invite(client, username="staff_demo", tenant=2)
    with owner_connection(db) as connection:
        original = connection.scalar(text('SELECT password_hash FROM omnibook."Users" WHERE id=3'))
    assert accept(client, invitation).status_code == 401
    accepted = accept(client, invitation, db["password"])
    assert accepted.status_code == 200, accepted.text
    assert client.get("/v1/auth/me", headers=bearer(accepted.json())).json()["tenant_id"] == 2
    with owner_connection(db) as connection:
        assert (
            connection.scalar(text('SELECT password_hash FROM omnibook."Users" WHERE id=3'))
            == original
        )


def test_failed_session_creation_rolls_back_invitation_acceptance(client, db, monkeypatch):
    invitation = invite(client)
    original = client.app.state.sessions.start

    def fail(session, identity):
        original(session, identity)
        raise DomainError("Synthetic session failure")

    monkeypatch.setattr(client.app.state.sessions, "start", fail)
    assert accept(client, invitation).status_code == 422
    with owner_connection(db) as connection:
        assert (
            connection.scalar(
                text("SELECT count(*) FROM omnibook.\"Users\" WHERE username='new_member'")
            )
            == 0
        )
        assert (
            connection.scalar(
                text('SELECT used_at FROM omnibook."Invitations" WHERE id=:id'),
                {"id": invitation["id"]},
            )
            is None
        )


def test_unregistered_signed_access_token_is_rejected(client):
    from omnibook.db.session import Principal

    token = client.app.state.tokens.issue(Principal(1, 1))
    assert (
        client.get("/v1/auth/me", headers={"Authorization": "Bearer " + token}).status_code == 401
    )


def test_logout_revokes_access_and_refresh_but_preserves_other_session(client, db):
    first, second = login(client, db), login(client, db)
    assert client.post("/v1/auth/logout", headers=bearer(first)).status_code == 204
    assert client.get("/v1/auth/me", headers=bearer(first)).status_code == 401
    assert (
        client.post("/v1/auth/refresh", json={"refresh_token": first["refresh_token"]}).status_code
        == 401
    )
    assert client.get("/v1/auth/me", headers=bearer(second)).status_code == 200


def test_refresh_rotation_and_reuse_revoke_session_family(client, db):
    first, unrelated = login(client, db), login(client, db)
    rotated = client.post("/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
    assert rotated.status_code == 200, rotated.text
    assert first["refresh_token"] != rotated.json()["refresh_token"]
    assert client.get("/v1/auth/me", headers=bearer(first)).status_code == 401
    assert client.get("/v1/auth/me", headers=bearer(rotated.json())).status_code == 200
    assert (
        client.post("/v1/auth/refresh", json={"refresh_token": first["refresh_token"]}).status_code
        == 401
    )
    assert client.get("/v1/auth/me", headers=bearer(rotated.json())).status_code == 401
    assert (
        client.post(
            "/v1/auth/refresh", json={"refresh_token": rotated.json()["refresh_token"]}
        ).status_code
        == 401
    )
    assert client.get("/v1/auth/me", headers=bearer(unrelated)).status_code == 200


def test_concurrent_refresh_is_single_use(client, db):
    first = login(client, db)
    barrier = Barrier(2)

    def attempt():
        barrier.wait(timeout=10)
        return client.post("/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: attempt(), range(2)))
    assert sorted(r.status_code for r in responses) == [200, 401]
    winning = next(r.json() for r in responses if r.status_code == 200)
    assert client.get("/v1/auth/me", headers=bearer(winning)).status_code == 401
    with owner_connection(db) as connection:
        assert connection.scalar(text('SELECT count(*) FROM omnibook."ConsumedRefreshTokens"')) == 1


def test_session_expiry_is_enforced_before_access_expiry(client, db):
    tokens = login(client, db)
    with owner_connection(db) as connection:
        connection.execute(
            text(
                "UPDATE omnibook.\"AuthSessions\" SET created_at=now()-interval '2 days',expires_at=now()-interval '1 day'"
            )
        )
    assert client.get("/v1/auth/me", headers=bearer(tokens)).status_code == 401
    assert (
        client.post("/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code
        == 401
    )


def test_disabled_business_blocks_login_and_existing_sessions(client, db):
    tokens = login(client, db)
    with owner_connection(db) as connection:
        connection.execute(text("UPDATE omnibook.\"Tenants\" SET status='INACTIVE' WHERE id=1"))
    assert client.get("/v1/auth/me", headers=bearer(tokens)).status_code == 403
    assert (
        client.post(
            "/v1/auth/token",
            json={"tenant_id": 1, "username": "admin_demo", "password": db["password"]},
        ).status_code
        == 401
    )
    assert (
        client.post("/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code
        == 401
    )


def test_sessions_are_scoped_to_user_and_business(client, db):
    first, foreign = login(client, db), login(client, db, tenant=2)
    listing = client.get("/v1/auth/sessions", headers=bearer(first))
    assert len(listing.json()) == 1
    assert "refresh_hash" not in listing.text and "access_jti" not in listing.text
    assert (
        client.delete(
            "/v1/auth/sessions/" + listing.json()[0]["id"], headers=bearer(foreign)
        ).status_code
        == 404
    )
    assert client.post("/v1/auth/logout-all", headers=bearer(first)).status_code == 204
    assert client.get("/v1/auth/me", headers=bearer(first)).status_code == 401
    assert client.get("/v1/auth/me", headers=bearer(foreign)).status_code == 200


def test_password_change_revokes_global_sessions_without_affecting_other_users(client, db):
    first, second, other = (
        login(client, db),
        login(client, db, tenant=2),
        login(client, db, user="desk_demo"),
    )
    new_password = "ReplacementPassword123"
    assert (
        client.post(
            "/v1/auth/password",
            headers=bearer(first),
            json={"current_password": "wrong", "new_password": new_password},
        ).status_code
        == 401
    )
    response = client.post(
        "/v1/auth/password",
        headers=bearer(first),
        json={"current_password": db["password"], "new_password": new_password},
    )
    assert response.status_code == 204, response.text
    for tokens in (first, second):
        assert client.get("/v1/auth/me", headers=bearer(tokens)).status_code == 401
    assert client.get("/v1/auth/me", headers=bearer(other)).status_code == 200
    login(client, db, password=new_password)


def test_operator_password_recovery_revokes_sessions(client, db):
    tokens = login(client, db)
    reset_password(db["owner_engine"], login="admin_demo", password="RecoveryPassword123")
    assert client.get("/v1/auth/me", headers=bearer(tokens)).status_code == 401
    login(client, db, password="RecoveryPassword123")


def test_operator_recovery_cli_uses_owner_connection_and_revokes_sessions(
    client, db, monkeypatch, capsys
):
    from omnibook.cli import main

    tokens = login(client, db)
    monkeypatch.setenv("OMNIBOOK_MIGRATION_URL", db["admin"])
    monkeypatch.delenv("OMNIBOOK_MIGRATION_URL_FILE", raising=False)
    monkeypatch.setenv("OMNIBOOK_ALLOW_LOCAL_INSECURE", "1")
    monkeypatch.setattr("sys.argv", ["omnibook", "reset-password", "--username", "admin_demo"])
    monkeypatch.setattr("getpass.getpass", lambda _: "CommandRecovery123")
    main()
    output = capsys.readouterr().out
    assert "all sessions revoked" in output and "CommandRecovery123" not in output
    assert client.get("/v1/auth/me", headers=bearer(tokens)).status_code == 401
    login(client, db, password="CommandRecovery123")


def test_readiness_rejects_missing_authentication_schema(client, db):
    # Simulate a deployment still at the pre-session schema without deleting any data.
    with owner_connection(db) as connection:
        connection.execute(
            text('ALTER TABLE omnibook."AuthSessions" RENAME TO "AuthSessionsReadinessProbe"')
        )
    try:
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "database_unavailable"
    finally:
        with owner_connection(db) as connection:
            connection.execute(
                text('ALTER TABLE omnibook."AuthSessionsReadinessProbe" RENAME TO "AuthSessions"')
            )
    assert client.get("/health/ready").status_code == 200


def test_password_reset_during_login_prevents_stale_session_creation(client, db, monkeypatch):
    import omnibook.auth as authentication

    original, changed = authentication.verify_password, False

    def verify(encoded, password):
        nonlocal changed
        valid = original(encoded, password)
        if valid and not changed:
            changed = True
            reset_password(db["owner_engine"], login="admin_demo", password="RaceReplacement123")
        return valid

    monkeypatch.setattr(authentication, "verify_password", verify)
    response = client.post(
        "/v1/auth/token",
        json={"tenant_id": 1, "username": "admin_demo", "password": db["password"]},
    )
    assert response.status_code == 401
    with owner_connection(db) as connection:
        assert connection.scalar(text('SELECT count(*) FROM omnibook."AuthSessions"')) == 0


def test_reset_during_existing_account_invitation_does_not_accept_stale_proof(
    client, db, monkeypatch
):
    import omnibook.api.invitations as invitations

    invitation = invite(client, username="staff_demo", tenant=2)
    original = invitations.verify_password

    def verify(encoded, password):
        valid = original(encoded, password)
        if valid:
            reset_password(db["owner_engine"], login="staff_demo", password="RaceReplacement123")
        return valid

    monkeypatch.setattr(invitations, "verify_password", verify)
    assert accept(client, invitation, db["password"]).status_code == 401
    with owner_connection(db) as connection:
        assert (
            connection.scalar(
                text(
                    'SELECT count(*) FROM omnibook."TenantMemberships" WHERE tenant_id=2 AND user_id=3'
                )
            )
            == 0
        )
        encoded = connection.scalar(text('SELECT password_hash FROM omnibook."Users" WHERE id=3'))
        assert verify_password(encoded, "RaceReplacement123")
