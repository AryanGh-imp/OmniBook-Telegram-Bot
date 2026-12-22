"""Account ownership and persistent revocation boundaries."""

import pytest
from conftest import native, owner_connection, raises_sqlstate
from sqlalchemy import text
from test_account_lifecycle import bearer, login
from test_api import api_settings as api_settings
from test_api import client as client
from test_api import headers

from omnibook import services as svc
from omnibook.auth import hash_password
from omnibook.db import models as m
from omnibook.db.session import transaction
from omnibook.domain import DomainError


def add_global_account(db):
    with owner_connection(db) as connection:
        connection.execute(
            text(
                'INSERT INTO omnibook."Users"(id,username,password_hash,status) '
                "VALUES(6,'unjoined_account',:encoded,'ACTIVE')"
            ),
            {"encoded": hash_password("UnjoinedAccountPassword123")},
        )


def test_membership_creation_requires_invitation_acceptance(db, admin):
    add_global_account(db)
    with pytest.raises(DomainError):
        with transaction(db["engine"], admin) as session:
            membership = svc.create_record(session, m.TenantMemberships, user_id=6)
            svc.assign_role(session, membership.id, "CUSTOMER")


def test_membership_account_cannot_be_reassigned(db, admin):
    add_global_account(db)
    with transaction(db["engine"], admin) as session:
        with pytest.raises(DomainError):
            svc.update_record(session, m.TenantMemberships, 2, user_id=6)
        assert session.get(m.TenantMemberships, (1, 2)).user_id == 2


def test_native_membership_creation_is_not_granted_to_runtime(db):
    add_global_account(db)
    with native(db) as connection:
        with raises_sqlstate("42501"):
            connection.execute(
                text('INSERT INTO omnibook."TenantMemberships"(tenant_id,user_id) VALUES(1,6)')
            )
        connection.rollback()


def test_native_membership_account_update_is_not_granted(db):
    add_global_account(db)
    with native(db) as connection:
        with raises_sqlstate("42501"):
            connection.execute(
                text('UPDATE omnibook."TenantMemberships" SET user_id=6 WHERE tenant_id=1 AND id=2')
            )
        connection.rollback()


@pytest.mark.parametrize(
    "user,model,identifier", [(2, m.Customers, 7), (4, m.Customers, 7), (3, m.Providers, 3)]
)
def test_profile_account_link_requires_administrator(db, user, model, identifier):
    from omnibook.db.session import Principal

    with transaction(db["engine"], Principal(1, user)) as session:
        with pytest.raises(PermissionError):
            svc.update_record(session, model, identifier, membership_id=None)
        assert session.get(model, (1, identifier)).membership_id is not None


def test_native_profile_account_link_requires_administrator(db):
    with native(db, user=4) as connection:
        with raises_sqlstate("42501"):
            connection.execute(
                text(
                    'UPDATE omnibook."Customers" SET membership_id=NULL WHERE tenant_id=1 AND id=7'
                )
            )
        connection.rollback()


@pytest.mark.parametrize("scope", ["membership", "business", "account"])
def test_reactivation_does_not_restore_revoked_session(client, db, scope):
    tokens = login(client, db, user="desk_demo")
    statement = {
        "membership": 'UPDATE omnibook."TenantMemberships" SET status=:status WHERE tenant_id=1 AND id=2',
        "business": 'UPDATE omnibook."Tenants" SET status=:status WHERE id=1',
        "account": 'UPDATE omnibook."Users" SET status=:status WHERE id=2',
    }[scope]
    with owner_connection(db) as connection:
        connection.execute(text(statement), {"status": "INACTIVE"})
    assert client.get("/v1/auth/me", headers=bearer(tokens)).status_code == 403
    with owner_connection(db) as connection:
        connection.execute(text(statement), {"status": "ACTIVE"})
    assert client.get("/v1/auth/me", headers=bearer(tokens)).status_code == 401
    assert (
        client.post("/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code
        == 401
    )


def test_inactive_business_blocks_service_transactions(db, admin):
    with owner_connection(db) as connection:
        connection.execute(
            text('UPDATE omnibook."Tenants" SET status=:status WHERE id=1'),
            {"status": "INACTIVE"},
        )
    try:
        with pytest.raises(PermissionError):
            with transaction(db["engine"], admin):
                pass
    finally:
        with owner_connection(db) as connection:
            connection.execute(
                text('UPDATE omnibook."Tenants" SET status=:status WHERE id=1'),
                {"status": "ACTIVE"},
            )


def test_login_rejects_non_bigint_tenant_before_database(api_settings, db):
    from omnibook.api.sessions import SessionManager
    from omnibook.api.tokens import TokenManager

    manager = SessionManager(db["engine"], TokenManager(api_settings), api_settings)
    with pytest.raises(PermissionError):
        manager.login(True, "admin_demo", "not-a-password")


def test_membership_create_api_reports_invitation_requirement(client):
    response = client.post("/v1/memberships", headers=headers(client), json={"user_id": 3})
    assert response.status_code == 422
    assert "invitation" in response.json()["error"]["message"].lower()


@pytest.mark.parametrize(
    "user,model,identifier", [(1, m.Customers, 7), (4, m.Customers, 7), (3, m.Providers, 3)]
)
def test_unchanged_profile_link_is_a_harmless_patch(db, user, model, identifier):
    from omnibook.db.session import Principal

    with transaction(db["engine"], Principal(1, user)) as session:
        record = session.get(model, (1, identifier))
        updated = svc.update_record(session, model, identifier, membership_id=record.membership_id)
        assert updated.membership_id == record.membership_id


def test_same_membership_account_patch_preserves_identity(db, admin):
    with transaction(db["engine"], admin) as session:
        assert svc.update_record(session, m.TenantMemberships, 2, user_id=2).user_id == 2


def test_runtime_cannot_clear_a_revoked_session(client, db):
    tokens = login(client, db)
    assert client.post("/v1/auth/logout", headers=bearer(tokens)).status_code == 204
    with native(db) as connection:
        with raises_sqlstate("42501"):
            connection.execute(
                text(
                    'UPDATE omnibook."AuthSessions" SET revoked_at=NULL WHERE tenant_id=1 AND user_id=1'
                )
            )
        connection.rollback()


def test_repeated_session_revocation_remains_idempotent(client, db):
    import jwt

    original = login(client, db)
    current = login(client, db)
    claims = jwt.decode(original["access_token"], options={"verify_signature": False})
    with owner_connection(db) as connection:
        identifier = connection.scalar(
            text('SELECT id FROM omnibook."AuthSessions" WHERE access_jti=:jti'),
            {"jti": claims["jti"]},
        )
    path = f"/v1/auth/sessions/{identifier}"
    assert client.delete(path, headers=bearer(current)).status_code == 204
    assert client.delete(path, headers=bearer(current)).status_code == 204
    assert client.get("/v1/auth/me", headers=bearer(original)).status_code == 401
