"""Document Intelligence agent: PDF -> pages, paragraphs, headings, tables, metadata, quality.

Deterministic (no LLM). Every paragraph gets a stable id (``p<page>-<n>``) and character
offsets into the page's normalised text so later stages can cite exact evidence locations.
"""
from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from pypdf import PdfReader

from core.pdfium import PDFIUM_LOCK
from core.logging import get_logger
from core.settings import Settings, get_settings
from schemas.report import DocumentMetadata, DocumentQuality, PageText, Paragraph, TableRef

log = get_logger("legallens.document")

_HEADING_NUM = re.compile(r"^(ARTICLE|SECTION|SCHEDULE|EXHIBIT|APPENDIX)\s+[IVXLC\d]+[.:]?(\s|$)", re.I)
_HEADING_DEC = re.compile(r"^\d+(\.\d+)*\.?\s+[A-Z][A-Za-z ,&/\-]{2,70}$")
_ENUM_START = re.compile(r"^(\(?[0-9]{1,2}[.)]|\(?[a-z][.)]|\(?[ivx]{1,4}[.)]|[•\-–])\s+")
# "... a period of thirty" / "(30) days": a figure wrapped onto the next line is not a list item
_FIGURE_WRAP = re.compile(r"^\(\d{1,3}\)\s")
_SPELLED_END = re.compile(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fourteen|fifteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)$", re.I)
_PAGE_NO = re.compile(r"^\s*(page\s+)?\d+(\s+of\s+\d+)?\s*$", re.I)


def normalize_text(raw: str) -> str:
    text = raw.replace("\x00", "").replace("\x0c", "\n")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # de-hyphenate across line breaks
    text = text.replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    lines = [ln.strip() for ln in text.split("\n")]
    lines = [ln for ln in lines if not _PAGE_NO.match(ln)] if lines else lines
    return "\n".join(lines)


def is_heading(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 90:
        return False
    if _HEADING_NUM.match(s) or _HEADING_DEC.match(s):
        return True
    letters = [c for c in s if c.isalpha()]
    return len(letters) >= 4 and sum(c.isupper() for c in letters) / len(letters) > 0.9 and not s.endswith((".", ";", ","))


def segment_paragraphs(page: int, text: str, carry_section: str | None) -> tuple[str, list[Paragraph], str | None]:
    """Return (page_text, paragraphs, last_section). page_text = paragraphs joined by blank lines."""
    lines = [ln for ln in text.split("\n")]
    blocks: list[tuple[str, bool]] = []  # (text, is_heading)
    buf: list[str] = []

    def flush():
        if buf:
            blocks.append((" ".join(buf).strip(), False))
            buf.clear()

    for ln in lines:
        if not ln:
            flush()
            continue
        if is_heading(ln):
            flush()
            blocks.append((ln, True))
            continue
        starts_new = bool(_ENUM_START.match(ln)) and not (buf and _FIGURE_WRAP.match(ln) and _SPELLED_END.search(buf[-1]))
        prev_ends = bool(buf) and buf[-1].rstrip().endswith((".", ":", ";"))
        starts_upper = ln[:1].isupper()
        if buf and (starts_new or (prev_ends and starts_upper)):
            flush()
        buf.append(ln)
    flush()

    paragraphs: list[Paragraph] = []
    section = carry_section
    cursor = 0
    parts: list[str] = []
    for idx, (t, head) in enumerate(blocks, start=1):
        if not t:
            continue
        if head:
            section = t
        start = cursor
        parts.append(t)
        cursor += len(t)
        paragraphs.append(Paragraph(id=f"p{page}-{idx:02d}", page=page, index=idx, text=t, char_start=start,
                                    char_end=cursor, section=section, is_heading=head))
        cursor += 2  # the "\n\n" separator
    return "\n\n".join(parts), paragraphs, section


def _garble_ratio(text: str) -> float:
    if not text:
        return 1.0
    odd = sum(1 for c in text if not (c.isalnum() or c.isspace() or c in ".,;:()'\"-–—$%&/§[]_*@#"))
    return odd / max(1, len(text))


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def ocr_page(pdf_path: str, page_index: int) -> str:
    """OCR one page via pypdfium2 + the tesseract CLI. Returns '' if unavailable."""
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return ""
    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(pdf_path)
        try:
            image = pdf[page_index].render(scale=2.5).to_pil().convert("L")
        finally:
            pdf.close()
    with tempfile.TemporaryDirectory() as tmp:
        img_path = Path(tmp) / "page.png"
        image.save(img_path)
        proc = subprocess.run(["tesseract", str(img_path), "stdout", "-l", "eng", "--psm", "6"],
                              capture_output=True, text=True, timeout=120, check=False)
        return proc.stdout if proc.returncode == 0 else ""


def extract_tables(pdf_path: str, max_pages: int = 80) -> list[TableRef]:
    try:
        import pdfplumber
    except ImportError:
        return []
    out: list[TableRef] = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for pno, page in enumerate(pdf.pages[:max_pages], start=1):
                for ti, tbl in enumerate(page.extract_tables()[:5], start=1):
                    rows = [[(c or "").strip() for c in row] for row in tbl if row and any(c for c in row)]
                    if len(rows) >= 2 and max(len(r) for r in rows) >= 2:
                        out.append(TableRef(page=pno, index=ti, rows=rows))
    except Exception as exc:  # table extraction is best-effort
        log.warning("table extraction failed: %s", type(exc).__name__)
    return out


_PARTIES = re.compile(r"\bbetween\s+(.{3,120}?)\s+(?:and)\s+(.{3,120}?)(?:[,.(;]|\s+\()", re.I | re.S)
_DATE = re.compile(r"\b(?:dated|made|entered into)[^.\n]{0,40}?((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})", re.I)
_LAW = re.compile(r"governed by (?:and construed in accordance with )?(?:the )?laws? of (?:the )?(?:State of |Commonwealth of |Republic of |Kingdom of )?([A-Z][A-Za-z .]{2,40}?)(?:[,.;]|\s+without|\s+and\b)")


def extract_basic_metadata(pages: list[PageText]) -> dict:
    """Best-effort regex extraction of title / parties / date / governing law (heuristic, labelled as such)."""
    first = pages[0].text if pages else ""
    full = "\n".join(p.text for p in pages)
    title = None
    for line in first.split("\n"):
        if re.search(r"\bagreement\b|\bcontract\b", line, re.I) and len(line) < 100 and line.isupper():
            title = line.strip()
            break
    parties: list[str] = []
    m = _PARTIES.search(re.sub(r"\s+", " ", first))
    if m:
        parties = [re.sub(r"\s+", " ", g).strip(" ,") for g in m.groups()]
    d = _DATE.search(first)
    law = _LAW.search(re.sub(r"\s+", " ", full))
    return {"detected_title": title, "parties": parties, "agreement_date": d.group(1) if d else None,
            "governing_law": law.group(1).strip() if law else None}


class DocumentResult:
    def __init__(self, pages, paragraphs, tables, quality, metadata):
        self.pages: list[PageText] = pages
        self.paragraphs: list[Paragraph] = paragraphs
        self.tables: list[TableRef] = tables
        self.quality: DocumentQuality = quality
        self.metadata: DocumentMetadata = metadata

    def dump(self) -> dict:
        return {
            "pages": [p.model_dump() for p in self.pages],
            "paragraphs": [p.model_dump() for p in self.paragraphs],
            "tables": [t.model_dump() for t in self.tables],
            "quality": self.quality.model_dump(),
            "metadata": self.metadata.model_dump(),
        }


def analyze_pdf(path: str | Path, settings: Settings | None = None, allow_ocr: bool = True) -> DocumentResult:
    settings = settings or get_settings()
    path = str(path)
    data = Path(path).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    reader = PdfReader(path)
    if reader.is_encrypted:
        try:
            if not reader.decrypt(""):
                raise ValueError("PDF is password protected")
        except Exception as exc:
            raise ValueError("PDF is encrypted and cannot be read") from exc
    n_pages = len(reader.pages)
    if n_pages > settings.max_pages:
        raise ValueError(f"PDF has {n_pages} pages; the limit is {settings.max_pages}")

    raw_pages: list[tuple[str, str]] = []
    issues: list[str] = []
    ocr_used = False
    needs_ocr = False
    for i, page in enumerate(reader.pages):
        try:
            raw = page.extract_text() or ""
        except Exception as exc:
            raw = ""
            issues.append(f"page {i + 1}: text extraction failed ({type(exc).__name__})")
        source = "text_layer"
        if len(raw.strip()) < 40:
            needs_ocr = True
            if allow_ocr and settings.ocr_enabled and tesseract_available():
                try:
                    ocr_text = ocr_page(path, i)
                except Exception as exc:  # pragma: no cover - environment dependent
                    ocr_text = ""
                    issues.append(f"page {i + 1}: OCR failed ({type(exc).__name__})")
                if len(ocr_text.strip()) >= 40:
                    raw, source, ocr_used = ocr_text, "ocr", True
        raw_pages.append((raw, source))

    pages: list[PageText] = []
    paragraphs: list[Paragraph] = []
    section: str | None = None
    for i, (raw, source) in enumerate(raw_pages, start=1):
        norm = normalize_text(raw)
        page_text, paras, section = segment_paragraphs(i, norm, section)
        pages.append(PageText(page=i, text=page_text, char_count=len(page_text), source=source))  # type: ignore[arg-type]
        paragraphs.extend(paras)

    tables = extract_tables(path) if n_pages <= 80 else []
    with_text = sum(1 for p in pages if p.char_count >= 40)
    avg = sum(p.char_count for p in pages) / max(1, n_pages)
    garble = _garble_ratio("".join(p.text for p in pages)[:20000])
    score = (with_text / max(1, n_pages)) * min(1.0, avg / 900.0) * (1 - min(0.8, garble * 4))
    if with_text == 0:
        grade = "unreadable"
        issues.append("No extractable text. The PDF looks scanned and OCR was unavailable or found nothing.")
    elif score >= 0.6:
        grade = "good"
    elif score >= 0.3:
        grade = "fair"
    else:
        grade = "poor"
    if ocr_used:
        issues.append("Some pages were read with OCR; wording and offsets may be less precise.")
    if needs_ocr and not ocr_used and with_text > 0:
        issues.append("Some pages have no text layer and were skipped.")
    if garble > 0.08:
        issues.append("High proportion of unusual characters; extraction may be garbled.")
    quality = DocumentQuality(page_count=n_pages, pages_with_text=with_text, avg_chars_per_page=round(avg, 1),
                              ocr_used=ocr_used, needs_ocr=needs_ocr and not ocr_used, score=round(max(0.0, min(1.0, score)), 3),
                              grade=grade, issues=issues)  # type: ignore[arg-type]

    info = reader.metadata or {}
    heur = extract_basic_metadata(pages)
    meta = DocumentMetadata(
        title=str(info.get("/Title")) if info and info.get("/Title") else None,
        author=str(info.get("/Author")) if info and info.get("/Author") else None,
        creation_date=str(info.get("/CreationDate")) if info and info.get("/CreationDate") else None,
        page_count=n_pages, file_sha256=sha, **heur,
    )
    return DocumentResult(pages, paragraphs, tables, quality, meta)
