"""Enforce invitation ownership, administrator profile links and persistent revocation."""

from pathlib import Path

from alembic import op
from sqlalchemy import text

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    source = Path(__file__).resolve().parents[1] / "sql/access_boundaries.sql"
    op.execute(text(source.read_text(encoding="utf8")))


def downgrade() -> None:
    raise RuntimeError(
        "Access protections require an explicit forward migration or verified restore"
    )
