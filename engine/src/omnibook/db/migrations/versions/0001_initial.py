"""Create the tenant-aware booking schema and database-level protections."""

from pathlib import Path

from alembic import op
from sqlalchemy import text

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SQL_FILES = (
    "schema.sql",
    "registry.sql",
    "invariants.sql",
    "domain_checks.sql",
    "commands.sql",
    "security.sql",
)


def upgrade() -> None:
    folder = Path(__file__).resolve().parents[1] / "sql"
    for name in SQL_FILES:
        op.execute(text((folder / name).read_text(encoding="utf-8")))
    # Required system configuration, not demo accounts or customer records.
    op.execute(
        text(
            "INSERT INTO omnibook.\"Roles\"(code, name) VALUES ('ADMIN', 'Administrator'), ('RECEPTIONIST', 'Receptionist'), ('PROVIDER', 'Provider'), ('CUSTOMER', 'Customer')"
        )
    )


def downgrade() -> None:
    raise RuntimeError(
        "The initial schema contains persistent booking history. Restore a verified backup or create an explicit forward migration."
    )
