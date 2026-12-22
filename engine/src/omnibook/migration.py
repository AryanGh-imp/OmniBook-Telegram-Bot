"""Versioned database migrations through Alembic and SQLAlchemy."""

import re
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Sequence
from sqlalchemy.engine import Engine


def migration_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "db" / "migrations"))
    return config


def upgrade(engine: Engine, revision: str = "head") -> None:
    """Apply pending revisions atomically using a dedicated migration engine."""
    config = migration_config()
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, revision)


def compare_server_defaults(
    context, reflected, model, rendered_reflected, metadata_default, rendered_model
) -> bool | None:
    """Compare sequence identities without executing volatile nextval expressions."""
    if not isinstance(model.default, Sequence):
        return None

    def sequence_name(expression):
        if not isinstance(expression, str):
            return None
        match = re.fullmatch(r"nextval\('([^']+)'(?:::regclass)?\)", expression.strip())
        if match is None:
            return None
        # The mapped sequences use fixed lowercase PostgreSQL identifiers.
        return match.group(1).replace('"', "")

    left, right = sequence_name(rendered_reflected), sequence_name(rendered_model)
    return (
        left != right
        if left is not None and right is not None
        else rendered_reflected != rendered_model
    )
