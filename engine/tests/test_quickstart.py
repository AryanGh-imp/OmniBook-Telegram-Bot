"""Tests for the Docker-only init-quickstart CLI command."""

import getpass
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from omnibook import development_secrets, quickstart

ROOT = Path(__file__).resolve().parents[1]
SECRET_FILES = {
    "db_password",
    "runtime_password",
    "migration_password",
    "runtime_url",
    "migration_url",
    "jwt_private",
    "jwt_public",
    "ca_cert",
    "db_cert",
    "db_key",
    "proxy_cert",
    "proxy_key",
}
DEPLOYMENT_FILES = {
    "deploy/postgres/start.sh",
    "deploy/postgres/pg_hba.conf",
    "deploy/postgres/logins.sql",
    "deploy/nginx/nginx.conf",
    "scripts/bootstrap_roles.sql",
}


def run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("OMNIBOOK_")
    }
    return subprocess.run(
        [sys.executable, "-m", "omnibook.cli", *arguments],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_initializes_completely_empty_directory(tmp_path: Path) -> None:
    output = tmp_path / "quickstart"
    output.mkdir()
    result = run_cli("init-quickstart", str(output))
    assert result.returncode == 0, result.stderr
    assert "Created disposable quickstart deployment" in result.stdout
    assert (output / "compose.yaml").is_file()
    assert (output / ".env").is_file()
    for relative in DEPLOYMENT_FILES:
        assert (output / relative).is_file()
    assert {path.name for path in (output / "secrets").iterdir()} == SECRET_FILES
    assert not (output / "secrets" / ".env").exists()

    compose_text = (output / "compose.yaml").read_text(encoding="utf8")
    source = (ROOT / "compose.yaml").read_text(encoding="utf8")
    repository_service = "    build: .\n    image: ${OMNIBOOK_IMAGE:-omnibook-engine:local}\n"
    expected = source.replace(
        repository_service,
        "    image: ${OMNIBOOK_IMAGE:-aryangh/omnibook-engine:0.1.0}\n",
    )
    assert compose_text == expected
    assert "build:" not in compose_text

    env_text = (output / ".env").read_text(encoding="utf8")
    assert 'OMNIBOOK_SECRET_FILES="./secrets"' in env_text
    assert "OMNIBOOK_JWT_ISSUER=https://localhost" in env_text
    assert "OMNIBOOK_ENABLE_DOCS=1" in env_text

    if os.name != "nt":
        assert stat.S_IMODE((output / "secrets").stat().st_mode) == 0o700
        assert stat.S_IMODE((output / ".env").stat().st_mode) == 0o600
        assert stat.S_IMODE((output / "secrets" / "db_password").stat().st_mode) == 0o444
        assert stat.S_IMODE((output / "deploy/postgres/start.sh").stat().st_mode) == 0o755
        assert stat.S_IMODE((output / "scripts/bootstrap_roles.sql").stat().st_mode) == 0o644


def test_cli_accepts_image_override_and_new_output_directory(tmp_path: Path) -> None:
    output = tmp_path / "quickstart"
    image = "registry.example/team/omnibook-engine:v2"
    result = run_cli("init-quickstart", str(output), "--image", image)
    assert result.returncode == 0, result.stderr
    compose_text = (output / "compose.yaml").read_text(encoding="utf8")
    assert compose_text.count(f"    image: ${{OMNIBOOK_IMAGE:-{image}}}\n") == 2
    assert "build:" not in compose_text


def test_cli_help_documents_local_trial_and_self_signed_certificates() -> None:
    result = run_cli("init-quickstart", "--help")
    assert result.returncode == 0
    help_text = result.stdout.lower()
    assert "local trial" in help_text
    assert "14-day" in help_text
    assert "self-signed" in help_text
    assert "not for production" in help_text
    assert "empty directory" in help_text
    assert "--image" in help_text


def test_non_empty_directory_with_git_is_rejected_without_overwriting(tmp_path: Path) -> None:
    output = tmp_path / "quickstart"
    (output / ".git").mkdir(parents=True)
    existing = output / "compose.yaml"
    existing.write_text("keep-this-compose-file", encoding="utf8")
    result = run_cli("init-quickstart", str(output))
    assert result.returncode != 0
    assert "Error:" in result.stderr
    assert existing.read_text(encoding="utf8") == "keep-this-compose-file"
    assert {path.name for path in output.iterdir()} == {".git", "compose.yaml"}
    assert not (output / "secrets").exists()
    assert not (output / ".env").exists()


def test_symlink_output_directory_is_rejected_without_following(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    output = tmp_path / "quickstart"
    os.symlink(target, output, target_is_directory=True)
    with pytest.raises(FileExistsError):
        quickstart.init_quickstart(output)
    assert output.is_symlink()
    assert list(target.iterdir()) == []


def test_symlink_entry_in_output_directory_is_rejected_without_following(tmp_path: Path) -> None:
    output = tmp_path / "quickstart"
    output.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("unchanged", encoding="utf8")
    os.symlink(outside, output / "compose.yaml")
    with pytest.raises(FileExistsError):
        quickstart.init_quickstart(output)
    assert outside.read_text(encoding="utf8") == "unchanged"
    assert {path.name for path in output.iterdir()} == {"compose.yaml"}


def test_invalid_image_reference_is_rejected_without_creating_output(tmp_path: Path) -> None:
    output = tmp_path / "quickstart"
    result = run_cli("init-quickstart", str(output), "--image", "bad image\nvalue")
    assert result.returncode != 0
    assert "Invalid image reference" in result.stderr
    assert not output.exists()


def test_initialization_does_not_depend_on_home_or_current_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "quickstart"
    output.mkdir()

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("init-quickstart must not consult /etc/passwd")

    monkeypatch.setattr(Path, "home", forbidden)
    monkeypatch.setattr(getpass, "getuser", forbidden)
    quickstart.init_quickstart(output)
    assert (output / ".env").is_file()
    assert (output / "secrets" / "ca_cert").is_file()


@pytest.mark.parametrize("existing", [True, False])
def test_partial_files_and_directories_are_removed_when_generation_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, existing: bool
) -> None:
    original = development_secrets._write_new_file
    calls = 0

    def failing_write(path: Path, data: bytes, mode: int, created: list[Path]) -> None:
        nonlocal calls
        calls += 1
        if calls == 4:
            raise OSError("simulated quickstart write failure")
        original(path, data, mode, created)

    monkeypatch.setattr(development_secrets, "_write_new_file", failing_write)
    output = tmp_path / "quickstart"
    if existing:
        output.mkdir()
    with pytest.raises(OSError, match="simulated quickstart write failure"):
        quickstart.init_quickstart(output)
    if existing:
        assert output.is_dir()
        assert list(output.iterdir()) == []
    else:
        assert not output.exists()
