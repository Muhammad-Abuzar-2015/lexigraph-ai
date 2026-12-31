"""End-to-end smoke test against a RUNNING server using only the standard library.

Usage: python scripts/e2e_smoke.py [base_url] [sample.pdf]
Uploads a synthetic sample, waits for the workflow, and checks report/PDF/DOCX endpoints.
Exit code 0 = all checks passed. Prints which provider produced the result (mock or real).
"""
import json
import sys
import time
import urllib.request
import uuid
from pathlib import Path

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
SAMPLE = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / "samples" / "services_agreement.pdf"


def get(path, raw=False):
    with urllib.request.urlopen(BASE + path, timeout=60) as r:
        data = r.read()
        return data if raw else json.loads(data)


def upload(path: Path):
    b = uuid.uuid4().hex
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{path.name}\"\r\nContent-Type: application/pdf\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(BASE + "/api/workflows", data=body, headers={"Content-Type": f"multipart/form-data; boundary={b}"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def main() -> int:
    fails = []
    health = get("/api/health")
    print("health:", health)
    wid = upload(SAMPLE)["id"]
    status = ""
    for _ in range(900):  # free plans make a review wait for its token allowance
        status = get(f"/api/workflows/{wid}")["status"]
        if status.startswith("completed") or status in {"failed", "awaiting_review"}:
            break
        time.sleep(2)
    if status == "awaiting_review":  # by design: the sample caps one side's liability and not the other's
        print("paused for review:", (get(f"/api/workflows/{wid}/review").get("request") or {}).get("reasons"))
        req = urllib.request.Request(BASE + f"/api/workflows/{wid}/review", data=b'{"reviewer": "smoke-test", "approve_all_remaining": true}',
                                     headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=60).read()
        for _ in range(150):
            status = get(f"/api/workflows/{wid}")["status"]
            if status.startswith("completed") or status == "failed":
                break
            time.sleep(2)
    print("workflow status:", status)
    if status not in {"completed", "completed_with_warnings"}:
        fails.append(f"unexpected status {status}")
    else:
        rep = get(f"/api/workflows/{wid}/report")
        print("clauses:", len(rep["clauses"]), "overall risk:", rep["overall_risk_score"])
        run = rep["run"]
        print("model:", run["model"], "calls:", run["usage"]["llm_calls"], "tokens in/out:", run["usage"]["prompt_tokens"], run["usage"]["completion_tokens"],
              "(" + str(run["usage"]["token_source"]) + ")", "seconds:", round(run["duration_s"] or 0))
        for w in run["warnings"]:
            print("note:", w)
        if not run["mock"] and not run["usage"]["llm_calls"]:
            print("LANGUAGE MODEL: no call succeeded; this review came from the local CUAD model only")
        if not rep["clauses"]:
            fails.append("no clauses")
        if not get(f"/api/workflows/{wid}/report.pdf", raw=True).startswith(b"%PDF"):
            fails.append("pdf export")
        if not get(f"/api/workflows/{wid}/report.docx", raw=True).startswith(b"PK"):
            fails.append("docx export")
        ev = get(f"/api/workflows/{wid}/events")
        print("events recorded:", len(ev) if isinstance(ev, list) else len(ev.get("events", ev.get("data", []))))
    print("RESULT:", "PASS" if not fails else "FAIL " + "; ".join(fails))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
