"""Alembic environment for the application schema and its native constraints."""

import os

from alembic import context
from sqlalchemy import Connection, text

from omnibook.db.models import Base
from omnibook.db.session import make_engine
from omnibook.migration import compare_server_defaults

config = context.config


def include_name(name, type_, _parent_names):
    return name == "omnibook" if type_ == "schema" else True


def run_online(db_connection: Connection) -> None:
    db_connection.execute(text("SET LOCAL ROLE omnibook_owner"))
    db_connection.execute(text("SELECT pg_advisory_xact_lock(1749001, 4)"))
    db_connection.execute(
        text("CREATE SCHEMA IF NOT EXISTS omnibook_migrations AUTHORIZATION omnibook_owner")
    )
    db_connection.execute(text("REVOKE ALL ON SCHEMA omnibook_migrations FROM PUBLIC"))
    context.configure(
        connection=db_connection,
        target_metadata=Base.metadata,
        include_schemas=True,
        include_name=include_name,
        version_table_schema="omnibook_migrations",
        compare_type=True,
        compare_server_default=compare_server_defaults,
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(
        dialect_name="postgresql",
        target_metadata=Base.metadata,
        literal_binds=True,
        version_table_schema="omnibook_migrations",
    )
    with context.begin_transaction():
        context.execute("SET LOCAL ROLE omnibook_owner")
        context.execute(
            "CREATE SCHEMA IF NOT EXISTS omnibook_migrations AUTHORIZATION omnibook_owner"
        )
        context.execute("REVOKE ALL ON SCHEMA omnibook_migrations FROM PUBLIC")
        context.run_migrations()
else:
    supplied = config.attributes.get("connection")
    if supplied is not None:
        run_online(supplied)
    else:
        url = os.environ.get("OMNIBOOK_MIGRATION_URL")
        if not url:
            raise RuntimeError("OMNIBOOK_MIGRATION_URL is required")
        engine = make_engine(
            url, allow_local_insecure=os.environ.get("OMNIBOOK_ALLOW_LOCAL_INSECURE") == "1"
        )
        try:
            with engine.begin() as connection:
                run_online(connection)
        finally:
            engine.dispose()
