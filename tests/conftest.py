"""Test isolation: every test session gets its own data dir, DB, uploads and checkpoint file.

The offline mock provider is forced, so tests never call a network LLM. Quality numbers from the
mock are NOT model-quality metrics; tests assert pipeline behaviour (grounding, schemas, routing).
"""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_TMP = Path(tempfile.mkdtemp(prefix="legallens-test-"))
os.environ.update(
    LEGALLENS_SKIP_DOTENV="1", LEGALLENS_DATA_DIR=str(_TMP / "data"), UPLOAD_DIR=str(_TMP / "uploads"), REPORTS_DIR=str(_TMP / "reports"),
    LEGALLENS_DB=str(_TMP / "test.db"), LLM_PROVIDER="mock", HUMAN_REVIEW="never", LLM_API_KEY="", LEGALLENS_API_KEYS="", RETENTION_DAYS="0",
)
os.environ.pop("LLM_API_KEY", None)

import pytest  # noqa: E402

from tests.fixtures.make_fixtures import build_all  # noqa: E402


@pytest.fixture(scope="session")
def pdfs() -> dict[str, Path]:
    out = _TMP / "pdfs"
    out.mkdir()
    paths = {}
    for name, data in build_all().items():
        p = out / name
        p.write_bytes(data)
        paths[name] = p
    return paths


@pytest.fixture(scope="session", autouse=True)
def _db():
    from database.connection import init_db
    from core.settings import get_settings

    get_settings().ensure_dirs()
    init_db()
    yield
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture()
def run_workflow(pdfs):
    """Create a Workflow row for a fixture PDF and run it synchronously. Returns (workflow_id, status)."""
    import uuid

    from core.security import store_upload, validate_pdf_upload
    from database.connection import SessionLocal
    from database.models import Workflow
    from graph.runner import execute
    from graph.state import ReviewObjective

    def _run(name: str, review: str = "never", **obj):
        data = pdfs[name].read_bytes()
        up = validate_pdf_upload(name, data)
        path = store_upload(data)
        wid = str(uuid.uuid4())
        objective = ReviewObjective(human_review=review, **obj)
        with SessionLocal() as db:
            db.add(Workflow(id=wid, owner="local", filename=up.display_name, file_sha256=up.sha256, stored_path=str(path), status="queued",
                            page_count=up.page_count, objective_json=objective.model_dump_json()))
            db.commit()
        return wid, execute(wid)

    return _run


def wait_for(fn, timeout=30, interval=0.2):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(interval)
    raise AssertionError("condition not met in time")
