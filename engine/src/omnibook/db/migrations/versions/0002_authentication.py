"""Add administrator invitations and revocable rotating authentication sessions."""

from pathlib import Path

from alembic import op
from sqlalchemy import text

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    source = Path(__file__).resolve().parents[1] / "sql/authentication.sql"
    op.execute(text(source.read_text(encoding="utf8")))


def downgrade() -> None:
    raise RuntimeError(
        "Authentication state requires an explicit forward migration or verified restore"
    )
