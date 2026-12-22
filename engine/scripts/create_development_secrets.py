"""Compatibility wrapper for the packaged disposable development secret generator."""

import argparse
from pathlib import Path

from omnibook.development_secrets import certificate, generate, pem, private_key

__all__ = ["certificate", "generate", "main", "pem", "private_key"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="New or empty directory under an existing private parent"
    )
    parser.add_argument(
        "--env-secret-dir",
        type=Path,
        help="Host path written to OMNIBOOK_SECRET_FILES in .env (defaults to directory)",
    )
    args = parser.parse_args()
    try:
        generate(args.directory, args.env_secret_dir)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
