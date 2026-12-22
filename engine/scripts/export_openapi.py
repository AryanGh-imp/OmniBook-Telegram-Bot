"""Export the API contract using ephemeral signing keys and no database connection."""

import argparse
import json
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from omnibook.api import Settings, create_app


def export(output: Path) -> None:
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private, public = directory / "private", directory / "public"
        private.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        public.write_bytes(
            key.public_key().public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
        )
        settings = Settings(
            database_url="postgresql+psycopg://unused@127.0.0.1/unused",
            allow_local_insecure=True,
            jwt_private_key_file=private,
            jwt_public_key_files={"contract": public},
            jwt_active_kid="contract",
            jwt_issuer="contract",
            jwt_audience="contract",
            allowed_hosts=["localhost"],
        )
        app = create_app(settings)
        try:
            output.write_text(
                json.dumps(app.openapi(), indent=2, ensure_ascii=True) + "\n", encoding="utf8"
            )
        finally:
            app.state.engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    export(parser.parse_args().output)
