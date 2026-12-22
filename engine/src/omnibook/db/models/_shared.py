"""Repeated mapping conventions; table-specific business checks stay in each model."""

from sqlalchemy import BigInteger, ForeignKeyConstraint, Sequence, text
from sqlalchemy.orm import MappedColumn, mapped_column


def sequence_id(sequence_name: str) -> MappedColumn[int]:
    """Allocate a primary key with the existing PostgreSQL sequence and server default."""
    return mapped_column(
        BigInteger,
        Sequence(sequence_name, schema="omnibook"),
        server_default=text(f"nextval('omnibook.{sequence_name}'::regclass)"),
        primary_key=True,
        autoincrement=False,
        nullable=False,
    )


def tenant_key() -> MappedColumn[int]:
    """Declare the tenant component of a composite primary key."""
    return mapped_column(BigInteger, primary_key=True, autoincrement=False, nullable=False)


def deferred_foreign_key(
    columns: list[str], references: list[str], *, name: str
) -> ForeignKeyConstraint:
    """Keep references restrictive and checked at transaction completion."""
    return ForeignKeyConstraint(
        columns,
        references,
        name=name,
        ondelete="RESTRICT",
        deferrable=True,
        initially="DEFERRED",
        use_alter=True,
    )
