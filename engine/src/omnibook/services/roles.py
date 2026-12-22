"""Membership role assignment through dedicated tenant commands."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import models as m
from ..db.session import lock_write
from ..domain import DomainError
from ._queries import validate_identifier


def assign_role(session: Session, membership_id: int, role_code: str) -> m.MembershipRoles:
    validate_identifier(m.TenantMemberships, membership_id)
    p = lock_write(session)
    role = session.scalar(select(m.Roles).where(m.Roles.code == role_code))
    if role is None:
        raise DomainError("Unknown role")
    row = m.MembershipRoles(tenant_id=p.tenant_id, membership_id=membership_id, role_id=role.id)
    session.add(row)
    session.flush()
    return row


def revoke_role(session: Session, membership_id: int, role_code: str) -> None:
    validate_identifier(m.TenantMemberships, membership_id)
    p = lock_write(session)
    role = session.scalar(select(m.Roles).where(m.Roles.code == role_code))
    if role is None:
        raise DomainError("Unknown role")
    row = session.get(m.MembershipRoles, (p.tenant_id, membership_id, role.id))
    if row is None:
        raise DomainError("Role assignment missing")
    session.delete(row)
    session.flush()
