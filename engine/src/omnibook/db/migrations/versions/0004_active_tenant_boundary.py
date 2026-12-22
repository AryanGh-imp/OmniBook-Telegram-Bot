"""Require an active business for every runtime tenant transaction."""

from pathlib import Path

from alembic import op
from sqlalchemy import text

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    source = Path(__file__).resolve().parents[1] / "sql/active_tenant_boundary.sql"
    op.execute(text(source.read_text(encoding="utf8")))


def downgrade() -> None:
    raise RuntimeError(
        "Active-tenant enforcement requires an explicit forward migration or verified restore"
    )
