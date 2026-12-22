"""Create disposable local development secrets, certificates and Compose environment."""

import ipaddress
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from sqlalchemy.engine import URL


def private_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=3072)


def pem(key: rsa.RSAPrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )


def certificate(
    key: rsa.RSAPrivateKey,
    issuer_key: rsa.RSAPrivateKey,
    subject: str,
    issuer: x509.Name,
    names: list[x509.GeneralName],
    *,
    ca: bool = False,
) -> x509.Certificate:
    now = datetime.now(timezone.utc)
    builder = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject)]))
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=14))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=0 if ca else None), critical=True)
    )
    if names:
        builder = builder.add_extension(x509.SubjectAlternativeName(names), critical=False)
    return builder.sign(issuer_key, hashes.SHA256())


def _write_new_file(path: Path, data: bytes, mode: int, created: list[Path]) -> None:
    """Create a new file atomically without following links or overwriting existing paths."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    descriptor = os.open(path, flags, mode)
    created.append(path)
    try:
        view = memoryview(data)
        offset = 0
        while offset < len(view):
            written = os.write(descriptor, view[offset:])
            if written <= 0:
                raise OSError(f"Could not finish writing {path}")
            offset += written
    finally:
        os.close(descriptor)
    os.chmod(path, mode)


def _remove_partial(paths: list[Path], created_directory: Path | None) -> None:
    for path in reversed(paths):
        try:
            if os.name == "nt":
                os.chmod(path, 0o600)
            path.unlink()
        except OSError:
            pass
    if created_directory is not None:
        try:
            created_directory.rmdir()
        except OSError:
            pass


def generate_secret_files(directory: Path, created: list[Path]) -> None:
    """Write disposable secret files and certificates into an existing private directory."""
    ca_key, db_key, proxy_key, jwt_key = [private_key() for _ in range(4)]
    issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Disposable development CA")])
    ca = certificate(ca_key, ca_key, "Disposable development CA", issuer, [], ca=True)
    db = certificate(db_key, ca_key, "db", issuer, [x509.DNSName("db")])
    proxy = certificate(
        proxy_key,
        ca_key,
        "localhost",
        issuer,
        [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))],
    )
    values = {
        "db_password": secrets.token_urlsafe(36).encode(),
        "runtime_password": secrets.token_urlsafe(36).encode(),
        "migration_password": secrets.token_urlsafe(36).encode(),
        "db_key": pem(db_key),
        "proxy_key": pem(proxy_key),
        "jwt_private": pem(jwt_key),
        "jwt_public": jwt_key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        ),
        "ca_cert": ca.public_bytes(serialization.Encoding.PEM),
        "db_cert": db.public_bytes(serialization.Encoding.PEM),
        "proxy_cert": proxy.public_bytes(serialization.Encoding.PEM),
    }
    for name, role, password in [
        ("runtime_url", "omnibook_runtime_login", "runtime_password"),
        ("migration_url", "omnibook_migration_login", "migration_password"),
    ]:
        url = URL.create(
            "postgresql+psycopg",
            username=role,
            password=values[password].decode(),
            host="db",
            database="omnibook",
            query={"sslmode": "verify-full", "sslrootcert": "/run/secrets/ca_cert"},
        )
        values[name] = url.render_as_string(hide_password=False).encode()
    for name, value in values.items():
        # The private parent directory protects host access. Individual Docker secret
        # mounts must be readable by each container's unprivileged account.
        _write_new_file(directory / name, value, 0o444, created)


def write_environment(path: Path, secret_files: str, created: list[Path]) -> None:
    """Write a ready local Compose environment file without overwriting an existing path."""
    env_text = (
        "# Generated disposable development configuration. Keep this directory private.\n"
        f'OMNIBOOK_SECRET_FILES="{secret_files}"\n'
        "OMNIBOOK_JWT_ISSUER=https://localhost\n"
        "OMNIBOOK_JWT_AUDIENCE=omnibook-engine\n"
        'OMNIBOOK_ALLOWED_HOSTS=["localhost"]\n'
        "OMNIBOOK_CORS_ORIGINS=[]\n"
        "OMNIBOOK_ENABLE_DOCS=1\n"
        "OMNIBOOK_BIND_ADDRESS=127.0.0.1\n"
        "OMNIBOOK_HTTPS_PORT=8443\n"
    )
    _write_new_file(path, env_text.encode("utf8"), 0o600, created)


def generate(directory: Path, env_secret_dir: Path | None = None) -> None:
    """Generate disposable secrets and certificates in a new or empty directory."""
    raw_directory = Path(directory)
    created_directory: Path | None = None
    created: list[Path] = []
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
            created_directory = raw_directory
        directory = raw_directory.resolve()
        try:
            directory.chmod(0o700)
        except OSError:
            # Some bind-mount filesystems (for example Docker Desktop) reject directory chmod.
            pass
        generate_secret_files(directory, created)
        secret_files = Path(env_secret_dir) if env_secret_dir is not None else directory
        write_environment(directory / ".env", secret_files.as_posix(), created)
    except BaseException:
        _remove_partial(created, created_directory)
        raise
    print("Created disposable secrets, .env and 14-day certificates. Keep this directory private.")
