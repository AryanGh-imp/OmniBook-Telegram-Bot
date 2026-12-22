"""Build and exercise Compose in an isolated project, preserving logs and volumes."""

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

PROVISION = """
import json, sys
from decimal import Decimal
from pathlib import Path
from sqlalchemy import text
from sqlalchemy.orm import Session
from omnibook.db import models as m
from omnibook.db.session import make_engine
from omnibook.migration import upgrade
from omnibook.provisioning import provision_tenant
engine = make_engine(Path('/run/secrets/migration_url').read_text().strip())
try:
    upgrade(engine, '0001')
    identifier = provision_tenant(engine, **json.load(sys.stdin))
    with engine.begin() as connection:
        connection.execute(text('SET LOCAL ROLE omnibook_owner'))
        with Session(bind=connection) as session:
            service = m.Services(tenant_id=identifier, title='Legacy service',
                duration_minutes=30, buffer_time_minutes=0,
                base_price=Decimal('15.00'), currency='USD')
            session.add(service)
            session.flush()
            service_id = service.id
    print(json.dumps({'tenant_id': identifier, 'legacy_service_id': service_id}))
except Exception as error:
    print(type(error).__name__, file=sys.stderr)
    raise SystemExit(1) from None
finally:
    engine.dispose()
"""

UPGRADE_CHECK = """
import json, sys
from decimal import Decimal
from pathlib import Path
from sqlalchemy import select
from omnibook.auth import authenticate
from omnibook.db import models as m
from omnibook.db.session import make_engine, transaction
data = json.load(sys.stdin)
engine = make_engine(Path('/run/secrets/omnibook_database_url').read_text().strip())
try:
    identity = authenticate(engine, data['tenant_id'], data['username'], data['password'])
    with transaction(engine, identity) as session:
        service = session.get(m.Services, (data['tenant_id'], data['legacy_service_id']))
        assert service.title == 'Legacy service' and service.base_price == Decimal('15.00')
        assert session.get(m.TenantConfig, data['tenant_id']).industry_key == 'general'
        assert list(session.scalars(select(m.AuthSessions))) == []
        assert list(session.scalars(select(m.Invitations))) == []
    print(json.dumps({'legacy_credentials_valid': True, 'legacy_catalog_preserved': True,
                      'legacy_configuration_preserved': True, 'session_tables_ready': True}))
finally:
    engine.dispose()
"""

RUNTIME_CHECK = """
import json, os, uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from sqlalchemy import text
from omnibook.db.session import make_engine, validate_runtime_connection
engine = make_engine(Path('/run/secrets/omnibook_database_url').read_text().strip())
try:
    with engine.connect() as connection:
        validate_runtime_connection(connection)
        tls = connection.execute(text(
            'SELECT ssl, version FROM pg_stat_ssl WHERE pid = pg_backend_pid()'
        )).one()
        assert tls.ssl and tls.version in ('TLSv1.2', 'TLSv1.3')
    assert os.getuid() == 10001
    assert not Path('/run/secrets/migration_url').exists()
    direct = build_opener(ProxyHandler({}))
    statuses = []
    for index in range(40):
        token = (uuid.uuid4().hex + uuid.uuid4().hex)[:51]
        message = Request(
            'http://127.0.0.1:8000/v1/auth/refresh',
            data=json.dumps({'refresh_token': token}).encode(),
            method='POST',
            headers={'Host': 'localhost', 'Content-Type': 'application/json',
                     'X-Forwarded-For': f'198.51.100.{index + 1}'},
        )
        try:
            with direct.open(message, timeout=10) as response:
                statuses.append(response.status)
        except HTTPError as error:
            with error:
                statuses.append(error.code)
    assert set(statuses) <= {401, 429}
    assert 429 in statuses, 'Untrusted forwarded header was trusted'
    print(json.dumps({'uid': os.getuid(), 'database_tls': tls.version,
                      'restricted_runtime': True, 'migration_secret_absent': True,
                      'untrusted_proxy_header_rejected': True}))
finally:
    engine.dispose()
"""

BACKUP_RESTORE = """
set -eu
test ! -e /tmp/omnibook-deployment-check.dump
pg_dump --username postgres --dbname omnibook --format custom --file /tmp/omnibook-deployment-check.dump
createdb --username postgres --template template0 omnibook_restore_check
pg_restore --username postgres --dbname omnibook_restore_check --exit-on-error /tmp/omnibook-deployment-check.dump
"""

RESTORE_CHECK = """
import json, sys
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.engine import make_url
from omnibook.auth import authenticate
from omnibook.db import models as m
from omnibook.db.session import make_engine, transaction, validate_runtime_connection
credentials = json.load(sys.stdin)
url = make_url(Path('/run/secrets/omnibook_database_url').read_text().strip())
def snapshot(database):
    engine = make_engine(url.set(database=database).render_as_string(hide_password=False))
    try:
        with engine.connect() as connection:
            validate_runtime_connection(connection)
        principal = authenticate(engine, **credentials)
        with transaction(engine, principal) as session:
            bookings = list(session.execute(select(
                m.Appointments.id, m.Appointments.tracking_code, m.Appointments.status,
                m.Appointments.start_at, m.Appointments.end_at, m.Appointments.amount_at_booking
            ).order_by(m.Appointments.id)))
            events = list(session.execute(select(
                m.AppointmentLogs.appointment_id, m.AppointmentLogs.sequence_no,
                m.AppointmentLogs.from_status, m.AppointmentLogs.to_status,
                m.AppointmentLogs.changed_at
            ).order_by(m.AppointmentLogs.appointment_id, m.AppointmentLogs.sequence_no)))
            sessions = list(session.execute(select(
                m.AuthSessions.id, m.AuthSessions.access_jti, m.AuthSessions.refresh_hash,
                m.AuthSessions.expires_at, m.AuthSessions.revoked_at
            ).order_by(m.AuthSessions.id)))
            invitations = list(session.execute(select(
                m.Invitations.id, m.Invitations.username, m.Invitations.roles,
                m.Invitations.token_hash, m.Invitations.expires_at, m.Invitations.used_at,
                m.Invitations.revoked_at
            ).order_by(m.Invitations.id)))
            return bookings, events, sessions, invitations
    finally:
        engine.dispose()
original = snapshot('omnibook')
restored = snapshot('omnibook_restore_check')
assert original == restored and len(restored[0]) == 1 and len(restored[1]) == 3
assert restored[0][0].status == 'CANCELLED_BY_PROVIDER'
assert len(restored[2]) == 3 and len(restored[3]) == 1 and restored[3][0].used_at is not None
print(json.dumps({'authenticated_restore': True, 'appointments': len(restored[0]),
                  'audit_events': len(restored[1]), 'sessions': len(restored[2]),
                  'invitations': len(restored[3]), 'snapshots_equal': True}))
"""


HOST_CHECK = """
import json, ssl, sys, time
from urllib.error import URLError
from urllib.request import HTTPSHandler, ProxyHandler, build_opener
client = build_opener(ProxyHandler({}), HTTPSHandler(context=ssl.create_default_context(cafile=sys.argv[1])))
deadline = time.monotonic() + 60
while True:
    try:
        with client.open(sys.argv[2], timeout=15) as response:
            assert response.status == 200 and json.load(response) == {'status': 'ready'}
        break
    except URLError:
        if time.monotonic() >= deadline:
            raise
        time.sleep(1)
print('Published loopback HTTPS endpoint verified with the trusted CA.')
"""


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def check(directory: Path, context: str | None = None, https_port: int | None = None) -> None:
    root = Path(__file__).resolve().parents[1]
    directory.mkdir(mode=0o700, parents=False, exist_ok=False)
    secrets_directory = directory / "secrets"
    env_file = secrets_directory / ".env"
    project = "omnibook-check-" + uuid.uuid4().hex[:12]
    image = "omnibook-engine:" + project
    quickstart_project = "omnibook-quickstart-" + uuid.uuid4().hex[:12]
    quickstart_directory = Path(tempfile.mkdtemp(prefix="omnibook-quickstart-"))
    if quickstart_directory.resolve().is_relative_to(root):
        raise RuntimeError("The zero-clone quickstart directory must be outside the repository")
    quickstart_port = _free_loopback_port()
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("OMNIBOOK_")
    }
    quickstart_environment = {**environment, "OMNIBOOK_HTTPS_PORT": str(quickstart_port)}
    override = directory / "override.yaml"
    ports = (
        "    ports: !reset []\n"
        if https_port is None
        else f'    ports: !override ["127.0.0.1:{https_port}:8443"]\n'
    )
    override.write_text(
        f"services:\n  api:\n    image: {image}\n  migrate:\n    image: {image}\n"
        "  proxy:\n" + ports + f"  probe:\n    image: {image}\n"
        "    profiles: [verification]\n    network_mode: service:proxy\n"
        "    secrets: [ca_cert]\n    read_only: true\n    tmpfs: [/tmp]\n"
        "    cap_drop: [ALL]\n    security_opt: [no-new-privileges:true]\n",
        encoding="utf8",
        newline="\n",
    )
    docker = ["docker"] + (["--context", context] if context else [])
    compose = docker + [
        "compose",
        "--env-file",
        str(env_file),
        "--project-name",
        project,
        "-f",
        str(root / "compose.yaml"),
        "-f",
        str(override),
    ]
    quickstart_compose = docker + ["compose", "--project-name", quickstart_project]
    (directory / "context.json").write_text(
        json.dumps(
            {
                "project": project,
                "image": image,
                "docker_context": context,
                "repository": str(root),
                "override": str(override),
                "secrets_directory": str(secrets_directory),
                "env_file": str(env_file),
                "https_port": https_port,
                "quickstart_project": quickstart_project,
                "quickstart_directory": str(quickstart_directory),
                "quickstart_https_port": quickstart_port,
            },
            indent=2,
        ),
        encoding="utf8",
    )
    results = []

    def run(
        name,
        arguments,
        *,
        input_data=None,
        timeout=180,
        required=True,
        cwd=root,
        env=None,
    ):
        print(f"Running {name}", flush=True)
        started = time.monotonic()
        code = None
        try:
            with (directory / f"{name}.log").open("w", encoding="utf8") as output:
                completed = subprocess.run(
                    arguments,
                    cwd=cwd,
                    env=environment if env is None else env,
                    input=input_data,
                    text=True,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    timeout=timeout,
                )
            code = completed.returncode
        finally:
            results.append(
                {"name": name, "exit_code": code, "seconds": round(time.monotonic() - started, 2)}
            )
            (directory / "results.json").write_text(json.dumps(results, indent=2), encoding="utf8")
        if required and code != 0:
            raise RuntimeError(f"{name} failed; inspect {name}.log in the private output directory")
        return code

    try:
        run(
            "build",
            docker + ["build", "--progress", "plain", "--tag", image, str(root)],
            timeout=1800,
        )
        quickstart_path = quickstart_directory.resolve().as_posix()
        initializer = docker + ["run", "--rm"]
        if os.name != "nt":
            initializer += ["--user", f"{os.getuid()}:{os.getgid()}"]
        initializer += [
            "-v",
            f"{quickstart_path}:/out",
            image,
            "omnibook",
            "init-quickstart",
            "/out",
            "--image",
            image,
        ]
        quickstart_error: BaseException | None = None
        try:
            run("quickstart_init", initializer)
            assert (quickstart_directory / "compose.yaml").is_file()
            assert (quickstart_directory / ".env").is_file()
            assert (quickstart_directory / "secrets/ca_cert").is_file()
            assert (quickstart_directory / "deploy/nginx/nginx.conf").is_file()
            assert (quickstart_directory / "scripts/bootstrap_roles.sql").is_file()
            run(
                "quickstart_config",
                quickstart_compose + ["config", "--quiet"],
                cwd=quickstart_directory,
                env=quickstart_environment,
            )
            run(
                "quickstart_up",
                quickstart_compose + ["up", "-d", "--wait", "--wait-timeout", "180"],
                cwd=quickstart_directory,
                env=quickstart_environment,
                timeout=240,
            )
            quickstart_password = secrets.token_urlsafe(36)
            run(
                "quickstart_tenant",
                quickstart_compose
                + [
                    "run",
                    "--rm",
                    "-T",
                    "migrate",
                    "omnibook",
                    "create-tenant",
                    "--name",
                    "Quickstart verification",
                    "--timezone",
                    "UTC",
                    "--industry",
                    "general",
                    "--admin",
                    "quickstart_admin",
                ],
                cwd=quickstart_directory,
                env=quickstart_environment,
                input_data=f"{quickstart_password}\n{quickstart_password}\n",
            )
            assert "Tenant created:" in (directory / "quickstart_tenant.log").read_text(
                encoding="utf8"
            )
            run(
                "quickstart_health",
                [
                    sys.executable,
                    "-c",
                    HOST_CHECK,
                    str(quickstart_directory / "secrets/ca_cert"),
                    f"https://localhost:{quickstart_port}/health/ready",
                ],
            )
        except BaseException as error:
            quickstart_error = error
            raise
        finally:
            if (quickstart_directory / "compose.yaml").is_file():
                try:
                    run(
                        "quickstart_status",
                        quickstart_compose + ["ps", "-a"],
                        required=False,
                        cwd=quickstart_directory,
                        env=quickstart_environment,
                    )
                    run(
                        "quickstart_logs",
                        quickstart_compose + ["logs", "--no-color", "--tail", "80"],
                        required=False,
                        cwd=quickstart_directory,
                        env=quickstart_environment,
                    )
                    down_code = run(
                        "quickstart_down",
                        quickstart_compose + ["down", "--remove-orphans", "--timeout", "20"],
                        required=False,
                        cwd=quickstart_directory,
                        env=quickstart_environment,
                        timeout=120,
                    )
                    status_code = run(
                        "quickstart_stopped_status",
                        quickstart_compose + ["ps", "--status", "running", "--quiet"],
                        required=False,
                        cwd=quickstart_directory,
                        env=quickstart_environment,
                    )
                    remaining = (
                        (directory / "quickstart_stopped_status.log")
                        .read_text(encoding="utf8")
                        .strip()
                    )
                    if quickstart_error is None and (down_code or status_code or remaining):
                        raise RuntimeError(
                            f"Zero-clone quickstart project {quickstart_project} "
                            "did not shut down cleanly"
                        )
                except (OSError, subprocess.TimeoutExpired) as error:
                    if quickstart_error is None:
                        raise RuntimeError(
                            f"Zero-clone quickstart project {quickstart_project} "
                            "could not be cleaned up"
                        ) from error
        secrets_directory.mkdir(mode=0o700, parents=False, exist_ok=False)
        secrets_path = secrets_directory.resolve().as_posix()
        generator = docker + ["run", "--rm"]
        if os.name != "nt":
            generator += ["--user", f"{os.getuid()}:{os.getgid()}"]
        generator += [
            "-v",
            f"{secrets_path}:/secrets",
            image,
            "omnibook",
            "create-dev-secrets",
            "/secrets",
            "--env-secret-dir",
            secrets_path,
        ]
        run("create_secrets", generator)
        assert env_file.is_file()
        run("config", compose + ["config", "--quiet"])
        run("start_database", compose + ["up", "-d", "--wait", "db"], timeout=180)
        password = secrets.token_urlsafe(36)
        run(
            "provision",
            compose + ["run", "--rm", "--no-deps", "-T", "migrate", "python", "-c", PROVISION],
            input_data=json.dumps(
                {
                    "name": "Deployment verification",
                    "timezone": "UTC",
                    "industry_key": "general",
                    "admin_username": "verification_admin",
                    "admin_password": password,
                }
            ),
        )
        tenant = json.loads((directory / "provision.log").read_text(encoding="utf8"))
        run(
            "start",
            compose + ["up", "--no-build", "-d", "--wait", "--wait-timeout", "180"],
            timeout=240,
        )
        run(
            "upgraded_runtime",
            compose + ["exec", "-T", "api", "python", "-c", UPGRADE_CHECK],
            input_data=json.dumps(
                {**tenant, "username": "verification_admin", "password": password}
            ),
        )
        probe = (root / "scripts/deployment_probe.py").read_text(encoding="utf8")
        run(
            "https",
            compose + ["run", "--rm", "--no-deps", "-T", "probe", "python", "-c", probe],
            input_data=json.dumps(
                {
                    "tenant_id": tenant["tenant_id"],
                    "username": "verification_admin",
                    "password": password,
                }
            ),
        )
        run("runtime", compose + ["exec", "-T", "api", "python", "-c", RUNTIME_CHECK])
        run("nginx", compose + ["exec", "-T", "proxy", "nginx", "-t"])
        if https_port is not None:
            run(
                "host_https",
                [
                    sys.executable,
                    "-c",
                    HOST_CHECK,
                    str(directory / "secrets/ca_cert"),
                    f"https://localhost:{https_port}/health/ready",
                ],
            )
        run(
            "backup_restore",
            compose + ["exec", "-T", "--user", "postgres", "db", "bash", "-ec", BACKUP_RESTORE],
        )
        run(
            "restored_runtime",
            compose + ["exec", "-T", "api", "python", "-c", RESTORE_CHECK],
            input_data=json.dumps(
                {
                    "tenant_id": tenant["tenant_id"],
                    "login": "verification_admin",
                    "password": password + "-Rotated",
                }
            ),
        )
        run(
            "backup_file",
            compose
            + ["cp", "db:/tmp/omnibook-deployment-check.dump", str(directory / "database.dump")],
        )
    finally:
        # Diagnostics cannot prevent the stop attempt or replace the original failure.
        cleanup_failed = False
        for name, arguments in [
            ("status", ["ps", "-a"]),
            ("logs", ["logs", "--no-color", "--tail", "80"]),
            ("stop", ["stop", "--timeout", "20"]),
            ("stopped_status", ["ps", "--status", "running", "--quiet"]),
        ]:
            try:
                code = run(name, compose + arguments, required=False, timeout=120)
                if code:
                    print(f"{name} failed; inspect its private log", flush=True)
                    if name in ("stop", "stopped_status"):
                        cleanup_failed = True
            except (OSError, subprocess.TimeoutExpired):
                if name in ("stop", "stopped_status"):
                    cleanup_failed = True
                print(
                    f"{name} could not finish; inspect the isolated project {project}", flush=True
                )
        # Retain certificates, diagnostics and the stopped database volume for inspection.
    if cleanup_failed or (directory / "stopped_status.log").read_text(encoding="utf8").strip():
        raise RuntimeError(f"Verification finished, but confirm shutdown of {project}")
    print(
        "Compose, verified HTTPS, booking workflow, authenticated backup restore and "
        "zero-clone init-quickstart deployment passed.",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="New directory under an existing private parent"
    )
    parser.add_argument("--context", help="Optional local Docker context")
    parser.add_argument("--https-port", type=int, help="Also check a published loopback HTTPS port")
    args = parser.parse_args()
    if args.https_port is not None and not 1024 <= args.https_port <= 65535:
        parser.error("The loopback HTTPS port must be between 1024 and 65535")
    check(args.directory.resolve(), args.context, args.https_port)
