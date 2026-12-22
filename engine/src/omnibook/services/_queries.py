"""Tenant-scoped record access and PostgreSQL booking coordination."""

from collections.abc import Iterable
from typing import TypeVar

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..db import models as m
from ..db.session import Principal, valid_identity
from ..domain import DomainError, RecordNotFoundError

Model = TypeVar("Model", bound=m.Base)


def validate_identifier(cls: type[m.Base], identifier: object) -> None:
    if cls is m.FormDefinitions:
        if isinstance(identifier, str) and identifier.strip() and len(identifier) <= 2048:
            return
    elif valid_identity(identifier):
        return
    raise DomainError("Invalid record identifier")


def get_record(session: Session, cls: type[Model], identifier: int | str) -> Model:
    validate_identifier(cls, identifier)
    principal = session.info.get("principal")
    if not isinstance(principal, Principal):
        raise PermissionError("Use a verified tenant transaction")
    row = session.get(
        cls, (session.info["principal"].tenant_id, identifier), populate_existing=True
    )
    if row is None:
        raise RecordNotFoundError("Record missing or access denied")
    return row


def _tenant_record(session: Session, cls: type[Model]) -> Model:
    row = session.get(cls, session.info["principal"].tenant_id, populate_existing=True)
    if row is None:
        raise DomainError("Record missing or access denied")
    return row


def _lock_booking(
    session: Session,
    customer_id: int,
    resources: Iterable[int],
    appointments: Iterable[int] = (),
) -> None:
    session.execute(
        text("SELECT omnibook.lock_booking_rows(:t,:c,CAST(:r AS bigint[]),CAST(:a AS bigint[]))"),
        {
            "t": session.info["principal"].tenant_id,
            "c": customer_id,
            "r": sorted(set(resources)),
            "a": sorted(set(appointments)),
        },
    )
