from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import load_config  # noqa: E402


@pytest.fixture
def config(tmp_path: Path):
    """Use the real configuration but isolate data and generated site per test."""
    return load_config(
        root=ROOT,
        data_dir=tmp_path / "data",
        site_dir=tmp_path / "site",
    )
