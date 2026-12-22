"""A fresh model import must register the complete schema before Alembic uses it."""

import subprocess
import sys


def test_direct_base_import_registers_all_models():
    probe = """
from sqlalchemy.orm import configure_mappers
from omnibook.db.models.base import Base
from omnibook.db import models

configure_mappers()
assert models.Base is Base
assert len(Base.metadata.tables) == len(Base.registry.mappers) == 26
exports = {getattr(models, name) for name in models.__all__ if name != 'Base'}
assert exports == {mapper.class_ for mapper in Base.registry.mappers}
assert all(mapper.local_table.metadata is Base.metadata for mapper in Base.registry.mappers)
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", probe], capture_output=True, text=True, timeout=15
    )
    assert result.returncode == 0, result.stderr
