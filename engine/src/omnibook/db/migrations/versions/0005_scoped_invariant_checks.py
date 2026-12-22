"""Scope deferred invariant checks to changed rows and indexed lookups."""

from pathlib import Path

from alembic import op
from sqlalchemy import text

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    source = Path(__file__).resolve().parents[1] / "sql/scoped_invariants.sql"
    op.execute(text(source.read_text(encoding="utf8")))


def downgrade() -> None:
    raise RuntimeError(
        "Scoped invariant checks require an explicit forward migration or verified restore"
    )
