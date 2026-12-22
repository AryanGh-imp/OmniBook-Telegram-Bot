"""Administrative provisioning with SQLAlchemy ORM and a separate owner login."""

from sqlalchemy import func, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from .auth import hash_password, username
from .db import models as m
from .db.session import valid_identity
from .domain import DomainError


def provision_tenant(
    engine: Engine,
    *,
    name: str,
    timezone: str,
    industry_key: str,
    admin_username: str,
    admin_password: str,
) -> int:
    """Create an active tenant and its first administrator in one transaction."""
    login = username(admin_username)
    encoded = hash_password(admin_password)
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE omnibook_owner"))
        connection.execute(text("SELECT pg_advisory_xact_lock(1749001, 1)"))
        with Session(bind=connection) as session:
            if session.scalar(select(m.Users.id).where(m.Users.username == login)):
                raise DomainError("Username is already registered")
            role = session.scalar(select(m.Roles).where(m.Roles.code == "ADMIN"))
            if role is None:
                raise DomainError("Database migrations must be applied first")
            tenant = m.Tenants(name=name, timezone=timezone, status="ACTIVE")
            user = m.Users(username=login, password_hash=encoded, status="ACTIVE")
            session.add_all([tenant, user])
            session.flush()
            session.add(
                m.TenantConfig(
                    id=tenant.id,
                    industry_key=industry_key,
                    enabled_modules={},
                    branding={},
                    terminology={},
                    booking_policy={"active_booking_limit": 3, "cancellation_hours": 24},
                    form_selection={},
                )
            )
            membership = m.TenantMemberships(tenant_id=tenant.id, user_id=user.id, status="ACTIVE")
            session.add(membership)
            session.flush()
            session.add(
                m.MembershipRoles(tenant_id=tenant.id, membership_id=membership.id, role_id=role.id)
            )
            session.flush()
            return tenant.id


def provision_admin(engine: Engine, *, tenant_id: int, login: str, password: str) -> int:
    """Add a new administrator without changing an existing account's password."""
    if not valid_identity(tenant_id):
        raise DomainError("Invalid tenant identifier")
    normalized = username(login)
    encoded = hash_password(password)
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE omnibook_owner"))
        connection.execute(text("SELECT pg_advisory_xact_lock(1749001, 1)"))
        with Session(bind=connection) as session:
            if session.get(m.Tenants, tenant_id) is None:
                raise DomainError("Tenant does not exist")
            if session.scalar(select(m.Users.id).where(m.Users.username == normalized)):
                raise DomainError("Username is already registered")
            role = session.scalar(select(m.Roles).where(m.Roles.code == "ADMIN"))
            user = m.Users(username=normalized, password_hash=encoded, status="ACTIVE")
            if role is None:
                raise DomainError("Database migrations must be applied first")
            session.add(user)
            session.flush()
            member = m.TenantMemberships(tenant_id=tenant_id, user_id=user.id)
            session.add(member)
            session.flush()
            session.add(
                m.MembershipRoles(tenant_id=tenant_id, membership_id=member.id, role_id=role.id)
            )
            session.flush()
            return user.id


def reset_password(engine: Engine, *, login: str, password: str) -> int:
    """Operator-only recovery of a global account, revoking every tenant session."""
    normalized, encoded = username(login), hash_password(password)
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE omnibook_owner"))
        connection.execute(text("SELECT pg_advisory_xact_lock(1749001,1)"))
        connection.execute(text('SELECT id FROM omnibook."Tenants" ORDER BY id FOR UPDATE'))
        with Session(bind=connection) as session:
            user = session.scalar(
                select(m.Users).where(m.Users.username == normalized).with_for_update()
            )
            if user is None:
                raise DomainError("Account does not exist")
            user.password_hash = encoded
            session.execute(
                update(m.AuthSessions)
                .where(m.AuthSessions.user_id == user.id)
                .values(revoked_at=func.now())
            )
            session.flush()
            return user.id
