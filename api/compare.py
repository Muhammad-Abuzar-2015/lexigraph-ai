"""Contract version comparison on two completed reviews (deterministic)."""
from __future__ import annotations

import difflib
from collections import defaultdict

from tools.builtin import extract_financial_terms


def _by_type(report: dict) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    for c in report["clauses"]:
        if c.get("review_status") == "rejected" or c.get("duplicate_of"):
            continue
        out[c["clause_types"][0]].append(c)
    return out


def _risk_by_type(report: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    for r in report["risks"]:
        out[r["clause_type"]] = max(out.get(r["clause_type"], 0.0), r["severity_score"])
    return out


def _worddiff(a: str, b: str) -> list[dict]:
    wa, wb = a.split(), b.split()
    sm = difflib.SequenceMatcher(None, wa, wb, autojunk=False)
    ops = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal":
            ops.append({"op": tag, "old": " ".join(wa[i1:i2]), "new": " ".join(wb[j1:j2])})
    return ops[:12]


def compare_reports(a: dict, b: dict) -> dict:
    ta, tb = _by_type(a), _by_type(b)
    ra, rb = _risk_by_type(a), _risk_by_type(b)
    added = [{"clause_type": t, "page": tb[t][0]["evidence"]["page"], "quote": tb[t][0]["evidence"]["quote"], "risk": rb.get(t)} for t in tb if t not in ta]
    removed = [{"clause_type": t, "page": ta[t][0]["evidence"]["page"], "quote": ta[t][0]["evidence"]["quote"], "risk": ra.get(t)} for t in ta if t not in tb]
    modified, financial, obligations = [], [], []
    for t in sorted(ta.keys() & tb.keys()):
        qa = " ".join(c["evidence"]["quote"] for c in ta[t])
        qb = " ".join(c["evidence"]["quote"] for c in tb[t])
        ratio = difflib.SequenceMatcher(None, " ".join(qa.lower().split()), " ".join(qb.lower().split()), autojunk=False).ratio()
        if ratio >= 0.985:
            continue
        fa, fb = extract_financial_terms(qa), extract_financial_terms(qb)
        entry = {"clause_type": t, "similarity": round(ratio, 3), "old": qa[:500], "new": qb[:500], "changes": _worddiff(qa, qb),
                 "risk_before": ra.get(t), "risk_after": rb.get(t)}
        modified.append(entry)
        fin = {k: {"removed": sorted(set(fa[k]) - set(fb[k])), "added": sorted(set(fb[k]) - set(fa[k]))} for k in ("amounts", "percentages")}
        if any(v["removed"] or v["added"] for v in fin.values()):
            financial.append({"clause_type": t, **fin})
        dur = {"removed": sorted(set(fa["durations"]) - set(fb["durations"])), "added": sorted(set(fb["durations"]) - set(fa["durations"]))}
        if dur["removed"] or dur["added"]:
            obligations.append({"clause_type": t, "durations": dur})
    inc, dec = [], []
    for t in sorted(ra.keys() & rb.keys()):  # only clauses rated in both; new or removed ones are listed separately
        before, after = ra[t], rb[t]
        if after - before >= 0.5:
            inc.append({"clause_type": t, "before": before, "after": after, "delta": round(after - before, 1)})
        elif before - after >= 0.5:
            dec.append({"clause_type": t, "before": before, "after": after, "delta": round(after - before, 1)})
    return {
        "a": {"name": a["document_name"], "overall_risk_score": a["overall_risk_score"], "band": a["overall_risk_band"]},
        "b": {"name": b["document_name"], "overall_risk_score": b["overall_risk_score"], "band": b["overall_risk_band"]},
        "overall_risk_delta": round(b["overall_risk_score"] - a["overall_risk_score"], 2),
        "added_clauses": added, "removed_clauses": removed, "modified_clauses": modified,
        "changed_financial_terms": financial, "changed_obligations": obligations,
        "increased_risk": sorted(inc, key=lambda x: -x["delta"]), "reduced_risk": sorted(dec, key=lambda x: x["delta"]),
        "method": "Clauses are matched by their primary CUAD type; modified = quote similarity below 0.985. Deterministic; no LLM used.",
    }
