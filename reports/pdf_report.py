"""Deterministic PDF rendering of a validated ``ContractReport`` dict (reportlab, no LLM)."""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

SEV = {"critical": "#8E1B3A", "high": "#C2410C", "medium": "#B7791F", "low": "#2F7D5B", "informational": "#64748B"}
INK, MUTED, RULE = colors.HexColor("#1B2230"), colors.HexColor("#5B6475"), colors.HexColor("#D9DEE7")


def _styles():
    ss = getSampleStyleSheet()
    base = ParagraphStyle("base", parent=ss["BodyText"], fontName="Helvetica", fontSize=9.2, leading=13, textColor=INK, alignment=TA_LEFT)
    return {
        "base": base,
        "small": ParagraphStyle("small", parent=base, fontSize=8, leading=11, textColor=MUTED),
        "h1": ParagraphStyle("h1", parent=base, fontName="Helvetica-Bold", fontSize=20, leading=24, spaceAfter=4),
        "h2": ParagraphStyle("h2", parent=base, fontName="Helvetica-Bold", fontSize=12.5, leading=16, spaceBefore=14, spaceAfter=6),
        "h3": ParagraphStyle("h3", parent=base, fontName="Helvetica-Bold", fontSize=10, leading=13, spaceBefore=6),
        "quote": ParagraphStyle("quote", parent=base, fontName="Helvetica-Oblique", fontSize=8.6, leading=12, leftIndent=8, textColor=colors.HexColor("#3A4254")),
        "banner": ParagraphStyle("banner", parent=base, fontSize=8.6, textColor=colors.HexColor("#7A4B00"), backColor=colors.HexColor("#FFF4DB"), borderPadding=6, leading=12),
    }


def _headline(base):
    return ParagraphStyle("headline", parent=base, leading=26)


def _p(text: str, style) -> Paragraph:
    return Paragraph(escape(text or "").replace("\n", "<br/>"), style)


def _badge(sev: str) -> str:
    return f'<font color="{SEV.get(sev, "#64748B")}"><b>{escape(sev.upper())}</b></font>'


def render_pdf(report: dict) -> bytes:
    st = _styles()
    st["headline"] = _headline(st["base"])
    buf = io.BytesIO()

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 10 * mm, "LexiGraph AI - AI-generated analysis, not legal advice. Review with qualified counsel.")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
                            title=f"Contract review - {report['document_name']}", author="LexiGraph AI")
    run = report["run"]
    f = []
    f.append(_p("Contract Review Report", st["h1"]))
    f.append(_p(report["document_name"], st["h3"]))
    meta = report["metadata"]
    line = " | ".join(x for x in [
        f"Type: {report['contract_type']}", f"Pages: {report['quality']['page_count']}",
        f"Parties: {'; '.join(meta.get('parties') or []) or 'not detected'}" if meta.get("parties") else None,
        f"Reviewed: {run['finished_at'][:10] if run.get('finished_at') else '-'}",
    ] if x)
    f.append(_p(line, st["small"]))
    if run["mock"]:
        f.append(Spacer(1, 6))
        f.append(_p("This report was produced by the offline heuristic provider (rule-based, no language model). It is a rule-based preview, not an LLM analysis.", st["banner"]))
    f.append(Spacer(1, 8))

    # headline
    dist = report["risk_distribution"]
    head = Table([[
        Paragraph(f'<font size="22" color="{SEV[report["overall_risk_band"]]}"><b>{report["overall_risk_score"]}</b></font><font size="9" color="#5B6475"> / 10  overall, </font>{_badge(report["overall_risk_band"])}', st["headline"]),
        Paragraph(f'Critical {dist.get("critical", 0)}  |  High {dist.get("high", 0)}  |  Medium {dist.get("medium", 0)}  |  Low {dist.get("low", 0)}<br/>'
                  f'Completeness {report["completeness_score"]}%  |  Consistency {report["consistency_score"]}/100', st["base"]),
    ]], colWidths=[55 * mm, 119 * mm])
    head.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, RULE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    f.append(head)

    f.append(_p("Executive summary", st["h2"]))
    f.append(_p(report["executive_summary"], st["base"]))
    if report["recommendations"]:
        f.append(_p("Priority actions", st["h3"]))
        for r in report["recommendations"]:
            f.append(_p("- " + r, st["base"]))

    # risk matrix
    f.append(_p("Risk matrix", st["h2"]))
    how = {"likely": "Automatic / ongoing", "possible": "If a party acts", "remote": "Unusual event"}
    rows = [["Clause", "Page", "Domain", "Severity", "Score", "Triggered", "Confidence"]]
    for r in sorted(report["risks"], key=lambda x: -x["severity_score"]):
        rows.append([r["clause_type"], str(r["evidence"]["page"]), r["domain"].replace("_", " "), r["severity"].upper(), f'{r["severity_score"]}', how.get(r.get("likelihood") or "", "Not stated"), f'{round(r["confidence"] * 100)}%'])
    if len(rows) == 1:
        rows.append(["No risk-rated clauses", "", "", "", "", "", ""])
    t = Table(rows, colWidths=[50 * mm, 11 * mm, 34 * mm, 21 * mm, 13 * mm, 27 * mm, 18 * mm], repeatRows=1)
    style = [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8), ("FONT", (0, 1), (-1, -1), "Helvetica", 8), ("TEXTCOLOR", (0, 0), (-1, 0), MUTED),
             ("LINEBELOW", (0, 0), (-1, 0), 0.6, RULE), ("LINEBELOW", (0, 1), (-1, -1), 0.25, RULE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    for i, r in enumerate(sorted(report["risks"], key=lambda x: -x["severity_score"]), start=1):
        style.append(("TEXTCOLOR", (3, i), (3, i), colors.HexColor(SEV[r["severity"]])))
        style.append(("FONT", (3, i), (3, i), "Helvetica-Bold", 8))
    t.setStyle(TableStyle(style))
    f.append(t)
    f.append(_p("Severity is a rubric rating (see rubric v" + (report["risks"][0]["rubric_version"] if report["risks"] else "1.0") + "), not a probability. Confidence reflects classification and evidence certainty, and is reported separately. 'Triggered' is read from the clause's own wording.", st["small"]))

    # clause analysis
    f.append(_p("Clause analysis with evidence", st["h2"]))
    risks_by = {}
    for r in report["risks"]:
        risks_by.setdefault(r["clause_id"], []).append(r)
    for c in report["clauses"]:
        block = [_p(f'{", ".join(c["clause_types"])}  -  page {c["evidence"]["page"]}  ({c["id"]})', st["h3"]),
                 _p(f'"{c["evidence"]["quote"]}"', st["quote"])]
        for r in risks_by.get(c["id"], []):
            block.append(Paragraph(f'{_badge(r["severity"])} {r["severity_score"]}/10 - {escape(r["reasoning"])}', st["base"]))
            block.append(_p("Recommended: " + r["recommended_action"], st["small"]))
        block.append(_p(f'Evidence: {c["evidence"]["status"]} match | model confidence {round(c["model_confidence"] * 100)}% | adjusted {round(c["confidence"] * 100)}%'
                        + (" | low confidence - verify manually" if c.get("uncertain") else ""), st["small"]))
        f.append(KeepTogether(block))

    # missing
    if report["missing_clauses"]:
        f.append(_p("Missing and weak clauses", st["h2"]))
        for m in report["missing_clauses"]:
            blk = [Paragraph(f'<b>{escape(m["clause_type"])}</b> - {escape(m["status"].replace("_", " "))}', st["base"]), _p(m["importance"], st["base"]), _p("Risk: " + m["legal_risks"], st["small"])]
            if m.get("suggested_clause"):
                blk.append(_p("Suggested draft: " + m["suggested_clause"], st["quote"]))
                blk.append(_p(m["suggested_clause_label"], st["small"]))
            f.append(KeepTogether(blk))
    # protections CUAD does not label
    if report.get("protections"):
        f.append(_p("Other protections", st["h2"]))
        f.append(_p("CUAD does not cover these. They are located by wording rules, not by a trained model.", st["small"]))
        for x in report["protections"]:
            f.append(_p(f'{x["name"]}: ' + (f'page {x["page"]}, "{x["quote"][:260]}"' if x["found"] else "wording not recognised; check the contract"), st["base"]))
    # conflicts
    if report["conflicts"]:
        f.append(_p("Possible inconsistencies", st["h2"]))
        for x in report["conflicts"]:
            f.append(KeepTogether([Paragraph(f'{_badge(x["severity"])} <b>{escape(x["category"])}</b> ', st["base"]), _p(x["explanation"], st["base"]),
                                   *[_p(f'Page {q["page"]}: "{q["quote"]}"', st["quote"]) for q in x.get("passages", [])], _p("Suggested resolution: " + x["suggested_resolution"], st["small"])]))
    # negotiation
    if report["negotiation"]:
        f.append(PageBreak())
        f.append(_p("Negotiation guidance", st["h2"]))
        f.append(_p("All wording below is an AI-suggested draft that requires qualified legal review.", st["banner"]))
        for n in report["negotiation"]:
            f.append(KeepTogether([
                _p(f'{n["clause_type"]} ({n["clause_id"]}) - priority: {n["priority"].replace("_", " ")}', st["h3"]), _p("Concern: " + n["concern"], st["base"]),
                _p("Consequences: " + n["consequences"], st["base"]), _p("Suggested wording (draft): " + n["alternative_wording"], st["quote"]),
                _p("Trade-offs: " + n["trade_offs"], st["small"]), _p("Fallback: " + n["fallback_position"], st["small"]),
                _p("Ask the counterparty: " + " | ".join(n["questions_for_counterparty"]), st["small"]), Spacer(1, 4)]))
    # verification + provenance
    f.append(_p("Verification and provenance", st["h2"]))
    v = report["verification"]
    f.append(_p(f'Independent verification {"passed" if v["passed"] else "reported unresolved errors"}; checked {sum(v.get("checked", {}).values())} items, {len(v["issues"])} issue(s), '
                f'{len(v.get("dropped_clause_ids", []))} unsupported finding(s) removed.', st["base"]))
    for c in report.get("quality_checks") or []:
        f.append(_p(f'{"Passed" if c["passed"] else "FAILED"}: {c["name"]} ({c["detail"]})', st["small"]))
    if (report.get("extractor") or {}).get("name"):
        f.append(_p(f'Clauses were read by {report["extractor"]["name"]} (trained on CUAD, runs locally) and by the language model below.', st["small"]))
    u = run["usage"]
    f.append(_p(f'Provider: {run["provider"]} / {run["model"]}{" (offline mock)" if run["mock"] else ""} | LLM calls: {u["llm_calls"]} | tokens: {u["prompt_tokens"] + u["completion_tokens"]} ({u["token_source"]}) | '
                f'est. cost: {"n/a (pricing not configured)" if u["estimated_cost_usd"] is None else "$" + str(u["estimated_cost_usd"])} | workflow {run["workflow_id"]}', st["small"]))
    for w in run["warnings"]:
        f.append(_p("Note: " + w, st["small"]))
    f.append(Spacer(1, 6))
    f.append(_p(report["disclaimer"], st["small"]))
    doc.build(f, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
