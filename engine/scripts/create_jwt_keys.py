"""Create a local RS256 key pair without overwriting existing files."""

import argparse
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def _write_new(path: Path, data: bytes, mode: int) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_BINARY", 0)
    descriptor = os.open(path, flags, mode)
    try:
        if os.name != "nt":
            os.fchmod(descriptor, mode)
        with os.fdopen(descriptor, "wb") as handle:
            descriptor = -1
            handle.write(data)
    except BaseException:
        if descriptor != -1:
            os.close(descriptor)
        try:
            path.unlink()
        except OSError:
            pass
        raise


def generate(directory: Path) -> tuple[Path, Path]:
    private_path = directory / "private.pem"
    public_path = directory / "public.pem"
    for path in (private_path, public_path):
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"Refusing to overwrite {path}")
    created = not directory.exists()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name != "nt" and created:
        os.chmod(directory, 0o700)
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    private_data = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public_data = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    private_created = False
    try:
        _write_new(private_path, private_data, 0o600)
        private_created = True
        _write_new(public_path, public_data, 0o644)
    except BaseException:
        if private_created:
            try:
                private_path.unlink()
            except OSError:
                pass
        raise
    return private_path, public_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New private directory for the key pair")
    args = parser.parse_args()
    try:
        private, public = generate(args.directory.resolve())
    except (FileExistsError, OSError) as error:
        raise SystemExit(f"Error: {error}") from None
    print(f"Created {private} and {public}. Keep the private key private.")
