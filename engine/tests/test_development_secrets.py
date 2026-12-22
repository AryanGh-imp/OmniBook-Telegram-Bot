"""Tests for disposable development secret generation and its CLI command."""

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from omnibook import development_secrets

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
    ".env",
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


def test_cli_accepts_existing_empty_directory_and_env_secret_dir(tmp_path: Path) -> None:
    output = tmp_path / "secrets"
    output.mkdir()
    result = run_cli(
        "create-dev-secrets", str(output), "--env-secret-dir", "/host/omnibook-secrets"
    )
    assert result.returncode == 0, result.stderr
    assert "Created disposable secrets" in result.stdout
    assert {path.name for path in output.iterdir()} == SECRET_FILES
    env_text = (output / ".env").read_text(encoding="utf8")
    assert 'OMNIBOOK_SECRET_FILES="/host/omnibook-secrets"' in env_text
    assert "OMNIBOOK_JWT_ISSUER=https://localhost" in env_text
    if os.name != "nt":
        assert stat.S_IMODE(output.stat().st_mode) == 0o700
        assert stat.S_IMODE((output / ".env").stat().st_mode) == 0o600
        assert stat.S_IMODE((output / "db_password").stat().st_mode) == 0o444


def test_cli_defaults_env_secret_dir_to_output_directory(tmp_path: Path) -> None:
    output = tmp_path / "secrets"
    result = run_cli("create-dev-secrets", str(output))
    assert result.returncode == 0, result.stderr
    env_text = (output / ".env").read_text(encoding="utf8")
    assert f'OMNIBOOK_SECRET_FILES="{output.resolve().as_posix()}"' in env_text


def test_cli_help_documents_local_trial_and_self_signed_certificates() -> None:
    result = run_cli("create-dev-secrets", "--help")
    assert result.returncode == 0
    help_text = result.stdout.lower()
    assert "local trial" in help_text
    assert "14-day" in help_text
    assert "self-signed" in help_text
    assert "not for production" in help_text


def test_existing_target_file_is_rejected_without_overwriting(tmp_path: Path) -> None:
    output = tmp_path / "secrets"
    output.mkdir()
    existing = output / "db_password"
    existing.write_text("keep-this-value", encoding="utf8")
    result = run_cli("create-dev-secrets", str(output))
    assert result.returncode != 0
    assert "Error:" in result.stderr
    assert existing.read_text(encoding="utf8") == "keep-this-value"
    assert {path.name for path in output.iterdir()} == {"db_password"}


def test_non_empty_directory_with_git_is_rejected_without_overwriting(tmp_path: Path) -> None:
    output = tmp_path / "secrets"
    (output / ".git").mkdir(parents=True)
    result = run_cli("create-dev-secrets", str(output))
    assert result.returncode != 0
    assert "Error:" in result.stderr
    assert {path.name for path in output.iterdir()} == {".git"}


def test_symlink_target_is_rejected_without_following(tmp_path: Path) -> None:
    output = tmp_path / "secrets"
    output.mkdir()
    outside = tmp_path / "outside"
    link = output / "db_password"
    os.symlink(outside, link)
    with pytest.raises(FileExistsError):
        development_secrets.generate(output)
    assert link.is_symlink()
    assert not outside.exists()
    assert {path.name for path in output.iterdir()} == {"db_password"}


def test_partial_files_are_removed_when_generation_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = development_secrets._write_new_file
    calls = 0

    def failing_write(path: Path, data: bytes, mode: int, created: list[Path]) -> None:
        nonlocal calls
        calls += 1
        if calls == 3:
            raise OSError("simulated write failure")
        original(path, data, mode, created)

    monkeypatch.setattr(development_secrets, "_write_new_file", failing_write)
    output = tmp_path / "secrets"
    with pytest.raises(OSError, match="simulated write failure"):
        development_secrets.generate(output)
    assert not output.exists()


def test_compatibility_script_wrapper_generates_secrets(tmp_path: Path) -> None:
    output = tmp_path / "secrets"
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("OMNIBOOK_")
    }
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/create_development_secrets.py"), str(output)],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert {path.name for path in output.iterdir()} == SECRET_FILES
