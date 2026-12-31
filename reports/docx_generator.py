from pathlib import Path
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn

# Apply background shading to a table cell
def _set_cell_shading(cell, color_hex: str):
    shading = cell._element.get_or_add_tcPr()
    shading_elem = shading.makeelement(qn('w:shd'), {
        qn('w:fill'): color_hex,
        qn('w:val'): 'clear',
    })
    shading.append(shading_elem)

# Add a heading with custom styling
def _add_styled_heading(doc, text: str, level: int = 1):
    heading = doc.add_heading(text, level=level)
    for run in heading.runs:
        run.font.color.rgb = RGBColor(30, 41, 59)
    return heading

# Return color based on risk level
def _risk_color(level: str) -> RGBColor:
    level = level.upper()
    if level == "HIGH":
        return RGBColor(220, 38, 38)
    elif level == "MEDIUM":
        return RGBColor(217, 119, 6)
    return RGBColor(5, 150, 105)

# Generate a formatted Word document from a contract analysis report dict
def generate_docx_report(report: dict, output_path: Path) -> Path:
    doc = Document()

    # Set page margins
    for section in doc.sections:
        section.top_margin = Cm(2)
        section.bottom_margin = Cm(2)
        section.left_margin = Cm(2.5)
        section.right_margin = Cm(2.5)

    # Set default font
    style = doc.styles['Normal']
    font = style.font
    font.name = 'Calibri'
    font.size = Pt(11)
    font.color.rgb = RGBColor(30, 41, 59)

    doc.add_paragraph()
    doc.add_paragraph()

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("CONTRACT ANALYSIS REPORT")
    run.font.size = Pt(28)
    run.font.bold = True
    run.font.color.rgb = RGBColor(99, 102, 241)

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = subtitle.add_run("Multi-Agent Legal Contract Review System")
    run.font.size = Pt(14)
    run.font.color.rgb = RGBColor(100, 116, 139)

    doc.add_paragraph()

    doc_name = doc.add_paragraph()
    doc_name.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = doc_name.add_run(report.get("document_name", "Unknown Contract"))
    run.font.size = Pt(18)
    run.font.bold = True

    doc.add_paragraph()

    # Build meta line summaries
    meta_lines = []
    if report.get("parties"):
        meta_lines.append(f"Parties: {', '.join(report['parties'])}")
    if report.get("agreement_date"):
        meta_lines.append(f"Agreement Date: {report['agreement_date']}")
    if report.get("governing_law"):
        meta_lines.append(f"Governing Law: {report['governing_law']}")
    if report.get("analysis_timestamp"):
        meta_lines.append(f"Analysis Date: {report['analysis_timestamp'][:10]}")

    for line in meta_lines:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(line)
        run.font.size = Pt(11)
        run.font.color.rgb = RGBColor(100, 116, 139)

    doc.add_page_break()

    # Render risk overview section
    _add_styled_heading(doc, "1. Risk Overview", level=1)

    score = report.get("overall_risk_score", 0)
    risk_level = "HIGH" if score >= 7 else "MEDIUM" if score >= 4 else "LOW"

    # Create risk score summary table
    table = doc.add_table(rows=2, cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = 'Light Grid Accent 1'

    headers = ["Overall Score", "High Risk", "Medium Risk", "Low Risk"]
    values = [
        f"{score}/10 ({risk_level})",
        str(report.get("high_risk_count", 0)),
        str(report.get("medium_risk_count", 0)),
        str(report.get("low_risk_count", 0)),
    ]

    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = h
        for p in cell.paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in p.runs:
                run.font.bold = True
                run.font.size = Pt(10)

    for i, v in enumerate(values):
        cell = table.rows[1].cells[i]
        cell.text = v
        for p in cell.paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in p.runs:
                run.font.size = Pt(11)
                if i == 0:
                    run.font.bold = True
                    run.font.color.rgb = _risk_color(risk_level)

    doc.add_paragraph()

    if report.get("risk_summary"):
        p = doc.add_paragraph()
        run = p.add_run("Risk Verdict: ")
        run.font.bold = True
        run.font.color.rgb = _risk_color(risk_level)
        run2 = p.add_run(report["risk_summary"])
        run2.font.color.rgb = RGBColor(71, 85, 105)

    doc.add_paragraph()

    # Render executive summary
    _add_styled_heading(doc, "2. Executive Summary", level=1)

    p = doc.add_paragraph(report.get("executive_summary", "No summary available."))
    p.paragraph_format.line_spacing = Pt(18)
    for run in p.runs:
        run.font.color.rgb = RGBColor(71, 85, 105)

    doc.add_paragraph()

    # Render risk assessments list
    risks = report.get("risk_assessments", [])
    if risks:
        _add_styled_heading(doc, "3. Risk Assessments", level=1)

        sorted_risks = sorted(risks, key=lambda r: r.get("risk_score", 0), reverse=True)

        for i, r in enumerate(sorted_risks, 1):
            rl = r.get("risk_level", "LOW")
            heading = doc.add_heading(level=2)
            run = heading.add_run(f"3.{i}  {r.get('clause_type', 'Unknown')}")
            run.font.color.rgb = _risk_color(rl)

            p = doc.add_paragraph()
            run = p.add_run(f"Risk Score: {r.get('risk_score', 0)}/10  •  Level: {rl}")
            run.font.bold = True
            run.font.color.rgb = _risk_color(rl)
            run.font.size = Pt(11)

            if r.get("risk_rationale"):
                p = doc.add_paragraph()
                run = p.add_run("Rationale: ")
                run.font.bold = True
                p.add_run(r["risk_rationale"])
                p.paragraph_format.line_spacing = Pt(18)

            if r.get("source_text"):
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Cm(1)
                run = p.add_run(f'"{r["source_text"][:400]}"')
                run.font.italic = True
                run.font.size = Pt(10)
                run.font.color.rgb = RGBColor(100, 116, 139)

            if r.get("negotiation_tip"):
                p = doc.add_paragraph()
                run = p.add_run("💡 Negotiation Tip: ")
                run.font.bold = True
                run.font.color.rgb = RGBColor(99, 102, 241)
                p.add_run(r["negotiation_tip"])

            doc.add_paragraph()

    # Render identified clauses table
    clauses = report.get("identified_clauses", [])
    if clauses:
        _add_styled_heading(doc, "4. Identified Clauses", level=1)

        p = doc.add_paragraph(f"Total clauses identified: {len(clauses)}")
        p.runs[0].font.color.rgb = RGBColor(71, 85, 105)

        table = doc.add_table(rows=1, cols=4)
        table.style = 'Light Grid Accent 1'
        table.alignment = WD_TABLE_ALIGNMENT.CENTER

        headers = ["Clause Type", "Text Excerpt", "Page", "Confidence"]
        for i, h in enumerate(headers):
            cell = table.rows[0].cells[i]
            cell.text = h
            for run in cell.paragraphs[0].runs:
                run.font.bold = True
                run.font.size = Pt(9)

        for cl in clauses:
            row = table.add_row()
            row.cells[0].text = cl.get("clause_type", "")
            excerpt = cl.get("text_excerpt", "")
            row.cells[1].text = excerpt[:200] + ("..." if len(excerpt) > 200 else "")
            row.cells[2].text = str(cl.get("page_number", ""))
            row.cells[3].text = f"{cl.get('confidence', 0) * 100:.0f}%"

            for cell in row.cells:
                for p in cell.paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(9)

        doc.add_paragraph()

    # Render recommendations
    recs = report.get("recommendations", [])
    if recs:
        _add_styled_heading(doc, "5. Recommendations", level=1)

        for rec in recs:
            p = doc.add_paragraph(style='List Number')
            p.text = rec
            p.paragraph_format.line_spacing = Pt(18)

    doc.add_paragraph()

    # Render clause completeness section
    missing_analysis = report.get("missing_clause_analysis", [])
    completeness = report.get("completeness_score", 0.0)
    contract_type = report.get("contract_type", "Unknown")

    _add_styled_heading(doc, "6. Clause Completeness", level=1)

    # Contract type label
    p = doc.add_paragraph()
    run = p.add_run("Detected Contract Type: ")
    run.font.bold = True
    run.font.color.rgb = RGBColor(30, 41, 59)
    run2 = p.add_run(contract_type)
    run2.font.color.rgb = RGBColor(99, 102, 241)
    run2.font.bold = True
    run2.font.size = Pt(12)

    doc.add_paragraph()

    # Completeness score display
    comp_color = RGBColor(5, 150, 105) if completeness >= 80 else RGBColor(217, 119, 6) if completeness >= 50 else RGBColor(220, 38, 38)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(f"Completeness Score: {completeness:.1f}%")
    run.font.bold = True
    run.font.size = Pt(18)
    run.font.color.rgb = comp_color

    comp_level = "Excellent" if completeness >= 80 else "Moderate — review recommended" if completeness >= 50 else "Low — significant gaps detected"
    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p2.add_run(comp_level)
    run.font.size = Pt(11)
    run.font.color.rgb = comp_color

    doc.add_paragraph()

    # Clause coverage summary table
    missing_count = sum(1 for m in missing_analysis if m.get("status") == "missing")
    weak_count = sum(1 for m in missing_analysis if m.get("status") == "weakly_defined")
    present_count = report.get("total_clauses_found", 0)

    coverage_table = doc.add_table(rows=2, cols=3)
    coverage_table.style = 'Light Grid Accent 1'
    coverage_table.alignment = WD_TABLE_ALIGNMENT.CENTER

    cov_headers = ["Present Clauses", "Missing Clauses", "Weakly Defined"]
    cov_values = [str(present_count), str(missing_count), str(weak_count)]

    for i, h in enumerate(cov_headers):
        cell = coverage_table.rows[0].cells[i]
        cell.text = h
        for p in cell.paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in p.runs:
                run.font.bold = True
                run.font.size = Pt(10)

    cov_colors = [RGBColor(5, 150, 105), RGBColor(220, 38, 38), RGBColor(217, 119, 6)]
    for i, v in enumerate(cov_values):
        cell = coverage_table.rows[1].cells[i]
        cell.text = v
        for p in cell.paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in p.runs:
                run.font.size = Pt(14)
                run.font.bold = True
                run.font.color.rgb = cov_colors[i]

    doc.add_paragraph()

    # Render missing and weakly defined clauses detail section
    if missing_analysis:
        _add_styled_heading(doc, "7. Missing & Weakly Defined Clauses", level=1)

        # Group by status
        missing_items = [m for m in missing_analysis if m.get("status") == "missing"]
        weak_items = [m for m in missing_analysis if m.get("status") == "weakly_defined"]

        if missing_items:
            p = doc.add_paragraph()
            run = p.add_run(f"🚫 Missing Clauses ({len(missing_items)})")
            run.font.bold = True
            run.font.size = Pt(13)
            run.font.color.rgb = RGBColor(220, 38, 38)

            for idx, item in enumerate(missing_items, 1):
                heading = doc.add_heading(level=2)
                run = heading.add_run(f"7.{idx}  {item.get('clause_type', 'Unknown')}")
                run.font.color.rgb = RGBColor(220, 38, 38)

                # Status badge
                p = doc.add_paragraph()
                run = p.add_run("STATUS: MISSING")
                run.font.bold = True
                run.font.size = Pt(10)
                run.font.color.rgb = RGBColor(220, 38, 38)

                # Importance
                if item.get("importance"):
                    p = doc.add_paragraph()
                    run = p.add_run("Why It Matters: ")
                    run.font.bold = True
                    run.font.color.rgb = RGBColor(30, 41, 59)
                    p.add_run(item["importance"])
                    p.paragraph_format.line_spacing = Pt(18)

                # Legal risks
                if item.get("legal_risks"):
                    p = doc.add_paragraph()
                    run = p.add_run("⚠ Legal Risks: ")
                    run.font.bold = True
                    run.font.color.rgb = RGBColor(217, 119, 6)
                    p.add_run(item["legal_risks"])
                    p.paragraph_format.line_spacing = Pt(18)

                # Recommended clause
                if item.get("recommended_clause"):
                    p = doc.add_paragraph()
                    run = p.add_run("📝 Recommended Clause: ")
                    run.font.bold = True
                    run.font.color.rgb = RGBColor(99, 102, 241)

                    rec_p = doc.add_paragraph()
                    rec_p.paragraph_format.left_indent = Cm(1)
                    rec_run = rec_p.add_run(item["recommended_clause"])
                    rec_run.font.italic = True
                    rec_run.font.size = Pt(10)
                    rec_run.font.color.rgb = RGBColor(71, 85, 105)

                doc.add_paragraph()

        if weak_items:
            p = doc.add_paragraph()
            run = p.add_run(f"⚡ Weakly Defined Clauses ({len(weak_items)})")
            run.font.bold = True
            run.font.size = Pt(13)
            run.font.color.rgb = RGBColor(217, 119, 6)

            offset = len(missing_items)
            for idx, item in enumerate(weak_items, 1):
                heading = doc.add_heading(level=2)
                run = heading.add_run(f"7.{offset + idx}  {item.get('clause_type', 'Unknown')}")
                run.font.color.rgb = RGBColor(217, 119, 6)

                # Status badge
                p = doc.add_paragraph()
                run = p.add_run("STATUS: WEAKLY DEFINED")
                run.font.bold = True
                run.font.size = Pt(10)
                run.font.color.rgb = RGBColor(217, 119, 6)

                # Importance
                if item.get("importance"):
                    p = doc.add_paragraph()
                    run = p.add_run("Why It Matters: ")
                    run.font.bold = True
                    run.font.color.rgb = RGBColor(30, 41, 59)
                    p.add_run(item["importance"])
                    p.paragraph_format.line_spacing = Pt(18)

                # Legal risks
                if item.get("legal_risks"):
                    p = doc.add_paragraph()
                    run = p.add_run("⚠ Legal Risks: ")
                    run.font.bold = True
                    run.font.color.rgb = RGBColor(217, 119, 6)
                    p.add_run(item["legal_risks"])
                    p.paragraph_format.line_spacing = Pt(18)

                # Recommended clause
                if item.get("recommended_clause"):
                    p = doc.add_paragraph()
                    run = p.add_run("📝 Strengthened Clause: ")
                    run.font.bold = True
                    run.font.color.rgb = RGBColor(99, 102, 241)

                    rec_p = doc.add_paragraph()
                    rec_p.paragraph_format.left_indent = Cm(1)
                    rec_run = rec_p.add_run(item["recommended_clause"])
                    rec_run.font.italic = True
                    rec_run.font.size = Pt(10)
                    rec_run.font.color.rgb = RGBColor(71, 85, 105)

                doc.add_paragraph()

    doc.add_paragraph()

    # 8. Contract Consistency Report
    _add_styled_heading(doc, "8. Contract Consistency Report", level=1)

    score = report.get("consistency_score", 100.0)
    explanation = report.get("consistency_explanation", "")
    conflicts = report.get("conflict_analysis", [])

    # Consistency score display
    comp_color = RGBColor(5, 150, 105) if score >= 80 else RGBColor(217, 119, 6) if score >= 50 else RGBColor(220, 38, 38)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(f"Consistency Score: {score}/100")
    run.font.bold = True
    run.font.size = Pt(18)
    run.font.color.rgb = comp_color

    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run2 = p2.add_run(explanation)
    run2.font.size = Pt(11)
    run2.font.color.rgb = comp_color

    doc.add_paragraph()

    # Render individual conflicts if present
    if conflicts:
        for idx, c in enumerate(conflicts, 1):
            severity = c.get("severity", "Medium").upper()
            sev_color = RGBColor(220, 38, 38) if severity in ["HIGH", "CRITICAL"] else RGBColor(217, 119, 6) if severity == "MEDIUM" else RGBColor(5, 150, 105)

            heading = doc.add_heading(level=2)
            run = heading.add_run(f"8.{idx} Conflict: {c.get('conflict_category', 'General')} (Severity: {c.get('severity', 'Medium')})")
            run.font.color.rgb = sev_color

            p = doc.add_paragraph()
            run = p.add_run(f"Conflict ID: {c.get('conflict_id', 'CONF')}  •  Clauses Involved: " + ", ".join(f"Clause {num}" for num in c.get("clause_numbers", [])))
            run.font.bold = True
            run.font.size = Pt(10)
            run.font.color.rgb = RGBColor(100, 116, 139)

            # Original Excerpts
            excerpts = c.get("original_clauses", [])
            for ex_idx, excerpt in enumerate(excerpts):
                p_ex = doc.add_paragraph()
                p_ex.paragraph_format.left_indent = Cm(1)
                run_ex = p_ex.add_run(f'Excerpt {ex_idx + 1}: "{excerpt}"')
                run_ex.font.italic = True
                run_ex.font.size = Pt(9.5)
                run_ex.font.color.rgb = RGBColor(100, 116, 139)

            # Rationale
            p_rat = doc.add_paragraph()
            run_lbl = p_rat.add_run("Why They Conflict: ")
            run_lbl.font.bold = True
            p_rat.add_run(c.get("why_conflict", ""))
            p_rat.paragraph_format.line_spacing = Pt(18)

            # Stronger clause
            p_str = doc.add_paragraph()
            run_lbl = p_str.add_run("Which Clause is Legally Stronger: ")
            run_lbl.font.bold = True
            p_str.add_run(c.get("stronger_clause", ""))
            p_str.paragraph_format.line_spacing = Pt(18)

            # Legal Consequences
            p_con = doc.add_paragraph()
            run_lbl = p_con.add_run("Potential Legal Consequences: ")
            run_lbl.font.bold = True
            run_lbl.font.color.rgb = RGBColor(220, 38, 38)
            p_con.add_run(c.get("consequences", ""))
            p_con.paragraph_format.line_spacing = Pt(18)

            # Suggested Harmonized Clause
            p_har = doc.add_paragraph()
            run_lbl = p_har.add_run("Suggested Harmonized Clause: ")
            run_lbl.font.bold = True
            run_lbl.font.color.rgb = RGBColor(5, 150, 105)

            p_har_text = doc.add_paragraph()
            p_har_text.paragraph_format.left_indent = Cm(1)
            run_har = p_har_text.add_run(c.get("harmonized_clause", ""))
            run_har.font.italic = True
            run_har.font.size = Pt(10)
            run_har.font.color.rgb = RGBColor(71, 85, 105)

            doc.add_paragraph()
    else:
        p_no = doc.add_paragraph("No conflicting obligations or logical contradictions were identified in the contract.")
        p_no.runs[0].font.color.rgb = RGBColor(71, 85, 105)
        p_no.runs[0].font.italic = True

    doc.add_paragraph()

    # Confidence Score definition box
    _add_styled_heading(doc, "9. Understanding the Confidence Score", level=1)

    conf_intro = doc.add_paragraph()
    run = conf_intro.add_run("What is the Confidence Score?")
    run.font.bold = True
    run.font.size = Pt(12)
    run.font.color.rgb = RGBColor(30, 41, 59)

    conf_def = doc.add_paragraph(
        "The Confidence Score is a numerical value between 0% and 100% assigned to each identified clause. "
        "It represents the AI classifier's degree of certainty that a given text excerpt correctly matches "
        "the stated CUAD clause type. The score is derived from verbatim text-matching validation against "
        "the source document and the model's internal probability estimate."
    )
    conf_def.paragraph_format.line_spacing = Pt(18)
    for run in conf_def.runs:
        run.font.color.rgb = RGBColor(71, 85, 105)

    doc.add_paragraph()

    # Confidence score scale table
    scale_table = doc.add_table(rows=4, cols=2)
    scale_table.style = 'Light Grid Accent 1'
    scale_table.alignment = WD_TABLE_ALIGNMENT.CENTER

    scale_data = [
        ("Score Range", "Interpretation"),
        ("75% – 100%", "High confidence — excerpt strongly matches the clause type with direct verbatim alignment."),
        ("50% – 74%", "Moderate confidence — partial text match; manual review recommended."),
        ("0% – 49%",  "Low confidence — weak match; treat as a flag for human verification rather than a definitive finding."),
    ]

    for row_idx, (col1, col2) in enumerate(scale_data):
        row = scale_table.rows[row_idx]
        row.cells[0].text = col1
        row.cells[1].text = col2
        for cell in row.cells:
            for p in cell.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(9)
                    if row_idx == 0:
                        run.font.bold = True

    doc.add_paragraph()

    conf_note = doc.add_paragraph()
    run = conf_note.add_run("Note: ")
    run.font.bold = True
    run.font.color.rgb = RGBColor(99, 102, 241)
    conf_note.add_run(
        "Confidence scores are provided as guidance only. A low score does not necessarily mean "
        "the clause is absent — it may indicate ambiguous phrasing or formatting in the source document. "
        "All findings should be reviewed by a qualified legal professional."
    )
    conf_note.paragraph_format.line_spacing = Pt(18)

    doc.add_paragraph()

    # Disclaimer page
    doc.add_page_break()

    _add_styled_heading(doc, "DISCLAIMER", level=1)

    disclaimer_box = doc.add_paragraph()
    disclaimer_box.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = disclaimer_box.add_run("⚠  IMPORTANT — PLEASE READ CAREFULLY")
    run.font.bold = True
    run.font.size = Pt(13)
    run.font.color.rgb = RGBColor(220, 38, 38)

    doc.add_paragraph()

    disclaimer_paras = [
        (
            "Not Legal Advice",
            "This report has been generated automatically by the LexiGraph AI Multi-Agent Contract Review System, "
            "an artificial intelligence platform. The content of this report does not constitute legal advice, "
            "legal opinion, or a substitute for consultation with a qualified and licensed attorney. No "
            "attorney-client relationship is created or implied by the use of this system or the receipt of "
            "this report."
        ),
        (
            "AI-Generated Analysis",
            "The clause identifications, risk assessments, negotiation tips, and executive summary contained "
            "herein are produced by large language models trained on publicly available legal datasets (including "
            "the CUAD dataset). These outputs may contain errors, omissions, hallucinations, or misclassifications. "
            "The system may fail to identify clauses that are present in the document, or may incorrectly "
            "identify clauses that are absent."
        ),
        (
            "Accuracy & Completeness",
            "LexiGraph AI does not warrant the accuracy, completeness, timeliness, or fitness for purpose of any "
            "information contained in this report. Risk scores are indicative estimates and should not be relied "
            "upon as definitive assessments of legal risk. Confidence scores reflect model certainty, not "
            "absolute correctness."
        ),
        (
            "Jurisdiction & Applicability",
            "The analysis may not account for jurisdiction-specific laws, regulations, or local legal standards "
            "that govern the interpretation and enforceability of the contract provisions identified. Laws vary "
            "significantly across jurisdictions and over time."
        ),
        (
            "User Responsibility",
            "The user of this report is solely responsible for any decisions made or actions taken in reliance "
            "on its contents. LexiGraph AI, its developers, and its operators accept no liability for any loss, "
            "damage, or legal consequence — direct or indirect — arising from reliance on this report."
        ),
        (
            "Professional Review Required",
            "Before signing, executing, or taking action on any contract reviewed by this system, users are "
            "strongly advised to seek independent review from a qualified legal professional who is licensed "
            "to practise in the relevant jurisdiction."
        ),
    ]

    for heading_text, body_text in disclaimer_paras:
        p = doc.add_paragraph()
        run = p.add_run(heading_text + ":  ")
        run.font.bold = True
        run.font.color.rgb = RGBColor(30, 41, 59)
        run.font.size = Pt(11)
        body_run = p.add_run(body_text)
        body_run.font.color.rgb = RGBColor(71, 85, 105)
        body_run.font.size = Pt(10)
        p.paragraph_format.line_spacing = Pt(18)
        p.paragraph_format.space_after = Pt(8)

    doc.add_paragraph()

    disc_footer = doc.add_paragraph()
    disc_footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = disc_footer.add_run(
        "By using the output of this system, you acknowledge and accept all terms stated in this disclaimer."
    )
    run.font.bold = True
    run.font.size = Pt(10)
    run.font.color.rgb = RGBColor(100, 116, 139)
    run.font.italic = True

    doc.add_paragraph()

    # Footer information block
    doc.add_paragraph()
    footer_p = doc.add_paragraph()
    footer_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = footer_p.add_run("Generated by LexiGraph AI — Multi-Agent Contract Review System")
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(148, 163, 184)
    run.font.italic = True

    run2 = footer_p.add_run("\nPowered by CUAD Dataset • LangGraph • Claude Opus 4.8 via unlimited.surf")
    run2.font.size = Pt(8)
    run2.font.color.rgb = RGBColor(148, 163, 184)

    # Save generated document
    doc.save(str(output_path))
    print(f"  [DOCX] Report saved to {output_path}")
    return output_path
