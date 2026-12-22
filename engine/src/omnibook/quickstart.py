"""Prepare a disposable Docker-only local trial deployment directory."""

import re
from pathlib import Path

from . import development_secrets

DEFAULT_IMAGE = "aryangh/omnibook-engine:0.1.0"
DEPLOYMENT_FILES = (
    ("deploy/postgres/start.sh", 0o755),
    ("deploy/postgres/pg_hba.conf", 0o644),
    ("deploy/postgres/logins.sql", 0o644),
    ("deploy/nginx/nginx.conf", 0o644),
    ("scripts/bootstrap_roles.sql", 0o644),
)
_IMAGE_REFERENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]*$")
_REPOSITORY_COMPOSE_SERVICES = "    build: .\n    image: ${OMNIBOOK_IMAGE:-omnibook-engine:local}\n"


def _template_root() -> Path:
    candidates = (
        Path(__file__).resolve().parents[2],
        Path("/opt/omnibook/quickstart"),
        Path.cwd(),
    )
    for candidate in candidates:
        if (candidate / "compose.yaml").is_file() and all(
            (candidate / relative).is_file() for relative, _ in DEPLOYMENT_FILES
        ):
            return candidate
    raise ValueError("Quickstart templates are not available in this installation")


def _validate_image(image: str) -> str:
    if not _IMAGE_REFERENCE.fullmatch(image):
        raise ValueError(f"Invalid image reference: {image!r}")
    return image


def _compose_text(template_root: Path, image: str) -> str:
    source = (template_root / "compose.yaml").read_text(encoding="utf8")
    if source.count(_REPOSITORY_COMPOSE_SERVICES) != 2:
        raise ValueError("Unexpected Compose template; cannot create quickstart compose.yaml")
    rendered = source.replace(
        _REPOSITORY_COMPOSE_SERVICES,
        f"    image: ${{OMNIBOOK_IMAGE:-{image}}}\n",
    )
    if "    build:" in rendered:
        raise ValueError("Quickstart compose.yaml must not contain source build directives")
    return rendered


def _ensure_directory(path: Path, mode: int, created_directories: list[Path]) -> None:
    if path.is_symlink():
        raise FileExistsError(f"Refusing to use a symbolic link: {path}")
    if path.exists():
        if not path.is_dir():
            raise FileExistsError(f"Output path is not a directory: {path}")
        return
    path.mkdir(mode=mode)
    created_directories.append(path)


def _remove_partial(created_files: list[Path], created_directories: list[Path]) -> None:
    development_secrets._remove_partial(created_files, None)
    for directory in reversed(created_directories):
        try:
            directory.rmdir()
        except OSError:
            pass


def init_quickstart(output_dir: Path, image: str = DEFAULT_IMAGE) -> None:
    """Create a disposable Docker-only local quickstart deployment in an empty directory."""
    if not _IMAGE_REFERENCE.fullmatch(image):
        raise ValueError(f"Invalid image reference: {image!r}")
    raw_directory = Path(output_dir)
    created_files: list[Path] = []
    created_directories: list[Path] = []
    try:
        if raw_directory.is_symlink():
            raise FileExistsError(f"Refusing to use a symbolic link: {raw_directory}")
        if raw_directory.exists():
            if not raw_directory.is_dir():
                raise FileExistsError(f"Output path is not a directory: {raw_directory}")
            if next(raw_directory.iterdir(), None) is not None:
                raise FileExistsError(f"Output directory is not empty: {raw_directory}")
        else:
            raw_directory.mkdir(mode=0o700, parents=False, exist_ok=False)
            created_directories.append(raw_directory)
        directory = raw_directory.resolve()
        if not created_directories:
            try:
                directory.chmod(0o700)
            except OSError:
                pass
        template_root = _template_root()
        compose_text = _compose_text(template_root, _validate_image(image))
        for relative, mode in (
            ("secrets", 0o700),
            ("deploy", 0o755),
            ("deploy/postgres", 0o755),
            ("deploy/nginx", 0o755),
            ("scripts", 0o755),
        ):
            _ensure_directory(directory / relative, mode, created_directories)
        development_secrets._write_new_file(
            directory / "compose.yaml", compose_text.encode("utf8"), 0o644, created_files
        )
        for relative, mode in DEPLOYMENT_FILES:
            data = (template_root / relative).read_bytes()
            development_secrets._write_new_file(directory / relative, data, mode, created_files)
        development_secrets.generate_secret_files(directory / "secrets", created_files)
        development_secrets.write_environment(directory / ".env", "./secrets", created_files)
    except BaseException:
        _remove_partial(created_files, created_directories)
        raise
    print(
        "Created disposable quickstart deployment, .env and 14-day certificates. "
        "Keep this directory private."
    )
