"""Prepare a disposable PostgreSQL CI database and require a run without skipped tests."""

import os
import secrets
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def main() -> None:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("This setup is restricted to the isolated CI service database")
    root = Path(__file__).resolve().parents[1]
    url = make_url(os.environ["OMNIBOOK_CI_ADMIN_URL"])
    if url.host not in ("127.0.0.1", "localhost") or url.database != "omnibook_test_ci":
        raise SystemExit("Use the dedicated loopback omnibook_test_ci database")
    password = secrets.token_urlsafe(36)
    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.begin() as connection:
            connection.execute(
                text((root / "scripts/bootstrap_roles.sql").read_text(encoding="utf8"))
            )
            connection.exec_driver_sql(
                "CREATE ROLE omnibook_ci_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD '"
                + password
                + "'"
            )
            connection.exec_driver_sql("GRANT omnibook_app TO omnibook_ci_runtime")
    finally:
        engine.dispose()
    environment = {
        **os.environ,
        "OMNIBOOK_TEST_MIGRATION_URL": url.render_as_string(hide_password=False),
        "OMNIBOOK_TEST_DATABASE_URL": url.set(
            username="omnibook_ci_runtime", password=password
        ).render_as_string(hide_password=False),
    }
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "coverage",
            "run",
            "--source=omnibook",
            "-m",
            "pytest",
            "-q",
            "--junitxml=test-results.xml",
        ],
        cwd=root,
        env=environment,
    )
    if result.returncode:
        raise SystemExit(result.returncode)
    suites = ET.parse(root / "test-results.xml").getroot()
    if any(int(s.attrib.get("skipped", "0")) for s in suites.iter("testsuite")):
        raise SystemExit("CI must run every PostgreSQL test without skips")
    subprocess.run([sys.executable, "-m", "coverage", "xml"], cwd=root, check=True)


if __name__ == "__main__":
    main()
