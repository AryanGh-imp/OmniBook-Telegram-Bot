"""Operational commands; database URLs are supplied only through the environment."""

import argparse
import getpass
import os
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from .db.session import make_engine
from .development_secrets import generate
from .domain import DomainError
from .migration import upgrade
from .provisioning import provision_admin, provision_tenant, reset_password
from .quickstart import DEFAULT_IMAGE, init_quickstart


def _password() -> str:
    first = getpass.getpass("Application password: ")
    if first != getpass.getpass("Repeat application password: "):
        raise SystemExit("Passwords do not match")
    return first


def main() -> None:
    parser = argparse.ArgumentParser(prog="omnibook")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("migrate", help="Apply versioned database migrations")
    tenant = subcommands.add_parser("create-tenant", help="Create a tenant and administrator")
    tenant.add_argument("--name", required=True)
    tenant.add_argument("--timezone", default="UTC")
    tenant.add_argument("--industry", required=True)
    tenant.add_argument("--admin", required=True)
    admin = subcommands.add_parser("create-admin", help="Create an additional administrator")
    admin.add_argument("--tenant-id", type=int, required=True)
    admin.add_argument("--username", required=True)
    recovery = subcommands.add_parser(
        "reset-password", help="Recover a global account and revoke all its sessions"
    )
    recovery.add_argument("--username", required=True)
    development = subcommands.add_parser(
        "create-dev-secrets",
        help="Create local trial setup secrets and 14-day self-signed certificates only",
        description=(
            "Create disposable local trial setup secrets, a ready .env file and 14-day "
            "self-signed certificates for a loopback Compose stack. Not for production."
        ),
    )
    development.add_argument(
        "output_dir", type=Path, help="New or empty directory to receive the secret files"
    )
    development.add_argument(
        "--env-secret-dir",
        type=Path,
        help="Host path written to OMNIBOOK_SECRET_FILES in .env (defaults to output-dir)",
    )
    quickstart = subcommands.add_parser(
        "init-quickstart",
        help="Prepare a Docker-only local trial directory with 14-day self-signed certificates",
        description=(
            "Prepare a completely empty directory for a Docker-only local trial setup: copy "
            "deployment templates, generate a ready compose.yaml for a published image, create "
            "disposable secrets and 14-day self-signed certificates, and write .env beside "
            "compose.yaml with OMNIBOOK_SECRET_FILES=./secrets. Not for production."
        ),
    )
    quickstart.add_argument(
        "output_dir", type=Path, help="Completely empty directory to initialize"
    )
    quickstart.add_argument(
        "--image",
        default=DEFAULT_IMAGE,
        help="Published image reference used as the compose.yaml default (default: %(default)s)",
    )
    args = parser.parse_args()
    if args.command == "create-dev-secrets":
        try:
            generate(args.output_dir, args.env_secret_dir)
        except (OSError, ValueError) as error:
            parser.exit(1, f"Error: {error}\n")
        return
    if args.command == "init-quickstart":
        try:
            init_quickstart(args.output_dir, args.image)
        except (OSError, ValueError) as error:
            parser.exit(1, f"Error: {error}\n")
        return
    url = os.environ.get("OMNIBOOK_MIGRATION_URL")
    url_file = os.environ.get("OMNIBOOK_MIGRATION_URL_FILE")
    if url and url_file:
        parser.error("Configure either the migration URL or its secret file, not both")
    if url_file:
        try:
            path = Path(url_file)
            if path.stat().st_size > 16384:
                raise ValueError
            url = path.read_text(encoding="utf8").strip()
        except (OSError, ValueError):
            parser.error("Cannot read the migration connection secret")
    if not url:
        parser.error("OMNIBOOK_MIGRATION_URL must reference the dedicated migration login")
    try:
        engine = make_engine(
            url,
            allow_local_insecure=os.environ.get("OMNIBOOK_ALLOW_LOCAL_INSECURE") == "1",
        )
    except ValueError as error:
        parser.error(str(error))
    try:
        if args.command == "migrate":
            upgrade(engine)
            print("Database migrations applied.")
        elif args.command == "create-tenant":
            identifier = provision_tenant(
                engine,
                name=args.name,
                timezone=args.timezone,
                industry_key=args.industry,
                admin_username=args.admin,
                admin_password=_password(),
            )
            print(f"Tenant created: {identifier}")
        elif args.command == "create-admin":
            identifier = provision_admin(
                engine, tenant_id=args.tenant_id, login=args.username, password=_password()
            )
            print(f"Administrator created: {identifier}")
        else:
            identifier = reset_password(engine, login=args.username, password=_password())
            print(f"Account password reset; all sessions revoked: {identifier}")
    except (DomainError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")
    except SQLAlchemyError:
        parser.exit(
            1,
            "Database operation failed. Check connection configuration and database permissions.\n",
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
