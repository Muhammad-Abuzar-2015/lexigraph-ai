"""Pipeline smoke benchmark over the synthetic fixture(s) that have gold labels.

IMPORTANT: this measures how the *pipeline* behaves on tiny synthetic contracts. It is NOT a
measure of legal-AI quality. With the offline mock provider the numbers say nothing about a real
model. For a real evaluation, run it with a real provider on CUAD (see evaluation/README.md) and
report the provider/model that produced the numbers (this script records them).

Usage:  python -m evaluation.smoke_benchmark [--out evaluation/results/smoke.json]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _isolate() -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="legallens-eval-"))
    os.environ.update(
        LEGALLENS_SKIP_DOTENV="1", LEGALLENS_DATA_DIR=str(tmp / "data"), UPLOAD_DIR=str(tmp / "uploads"), REPORTS_DIR=str(tmp / "reports"),
        LEGALLENS_DB=str(tmp / "eval.db"), HUMAN_REVIEW="never", RETENTION_DAYS="0",
    )
    return tmp


def prf(pred: set, gold: set) -> dict:
    tp = len(pred & gold)
    p = tp / len(pred) if pred else 0.0
    r = tp / len(gold) if gold else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3), "tp": tp, "predicted": len(pred), "gold": len(gold)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "evaluation" / "results" / "smoke.json"))
    args = ap.parse_args()
    tmp = _isolate()
    try:
        from core.security import store_upload, validate_pdf_upload
        from core.settings import get_settings
        from database.connection import SessionLocal, init_db
        from database.models import Workflow
        from graph.runner import execute
        from graph.state import ReviewObjective
        from tests.fixtures.make_fixtures import GOLD, build_all

        s = get_settings()
        s.ensure_dirs()
        init_db()
        files = build_all()
        rows = []
        for name, gold in GOLD.items():
            data = files[name]
            up = validate_pdf_upload(name, data)
            wid = str(uuid.uuid4())
            with SessionLocal() as db:
                db.add(Workflow(id=wid, owner="local", filename=up.display_name, file_sha256=up.sha256, stored_path=str(store_upload(data)), status="queued",
                                page_count=up.page_count, objective_json=ReviewObjective(human_review="never").model_dump_json()))
                db.commit()
            status = execute(wid)
            with SessionLocal() as db:
                wf = db.get(Workflow, wid)
                report = json.loads(wf.report_json or "{}")
            pred = {t for c in report.get("clauses", []) for t in c.get("clause_types", [c.get("clause_type")])}
            rows.append({"file": name, "status": status, "classification": prf(pred, gold), "missed": sorted(gold - pred), "extra": sorted(pred - gold),
                         "clauses_in_report": len(report.get("clauses", [])), "overall_risk": report.get("overall_risk_score")})
        out = {
            "kind": "pipeline-smoke-benchmark", "provider": s.resolved_provider, "model": s.llm_model if not s.is_mock else "heuristic-mock",
            "is_mock": s.is_mock, "documents": len(rows), "results": rows,
            "caveat": "Tiny synthetic set; gold labels written by the repo author alongside the fixtures. Not a measure of real-world accuracy.",
        }
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(out, indent=2))
        print(json.dumps(out, indent=2))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
