import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp(prefix="bldcad_")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.sqlite3"     # never touch the real database
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(scope="session", autouse=True)
def _cleanup_generated_files():
    """Outputs live under app/static; remove whatever the tests created."""
    from app.config import settings
    before = {p for d in (settings.OUTPUT_DIR, settings.UPLOAD_DIR) for p in d.glob("project_*")}
    yield
    for d in (settings.OUTPUT_DIR, settings.UPLOAD_DIR):
        for p in d.glob("project_*"):
            if p not in before:
                shutil.rmtree(p, ignore_errors=True)
    shutil.rmtree(_tmp, ignore_errors=True)
