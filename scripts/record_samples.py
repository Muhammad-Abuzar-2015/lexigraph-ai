"""Re-record the landing page's sample run from a running server, so the page always shows a real run.

    python main.py                      (offline engine: LLM_PROVIDER=mock)
    python scripts/record_samples.py http://127.0.0.1:8000
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

BASE = Path(__file__).resolve().parent.parent
OUT = BASE / "frontend" / "src" / "sample"


def main(server: str) -> None:
    api = httpx.Client(base_url=server.rstrip("/") + "/api", timeout=60)

    def until(wid: str, *states: str) -> str:
        for _ in range(240):
            s = api.get(f"/workflows/{wid}").json()["status"]
            if s in states or s == "failed":
                return s
            time.sleep(0.5)
        raise SystemExit("the run did not finish in time")

    for name in ("services_agreement", "conflicting_terms"):
        with (BASE / "samples" / f"{name}.pdf").open("rb") as f:
            wid = api.post("/workflows", files={"file": (f"{name}.pdf", f, "application/pdf")}).raise_for_status().json()["id"]
        if until(wid, "awaiting_review", "completed", "completed_with_warnings") == "awaiting_review":
            api.post(f"/workflows/{wid}/review", json={"approve_all_remaining": True}).raise_for_status()
        print(name, until(wid, "completed", "completed_with_warnings"))
        for part in ("report", "events", "evidence", "graph") if name == "services_agreement" else ("report",):
            (OUT / f"{name}.{part}.json").write_text(json.dumps(api.get(f"/workflows/{wid}/{part}").json(), ensure_ascii=False), encoding="utf-8")
    runs = [r for r in api.get("/evaluation").json()["runs"]]
    keep = ("model", "split", "contracts", "annotations", "aupr", "seconds_per_contract")
    (OUT / "benchmark.json").write_text(json.dumps([{**{k: r[k] for k in keep}, **{k: r["spans"]["micro"][k] for k in ("precision", "recall", "f1")},
                                                    "best": [{"category": c["category"], "f1": c["f1"], "annotations": c["annotations"]} for c in sorted(r["per_category"], key=lambda c: -c["f1"])]} for r in runs]), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000")
