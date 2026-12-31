from pypdf.errors import PdfReadError
import pytest

from agents.document_agent import analyze_pdf, tesseract_available
from agents.grounding import locate_quote


def test_normal_pdf_has_pages_paragraphs_headings(pdfs):
    d = analyze_pdf(pdfs["services_agreement.pdf"])
    assert d.quality.page_count == 2 and len(d.paragraphs) > 8
    assert all(p.id.startswith("p") for p in d.paragraphs)
    assert d.quality.score > 0.5 and not d.quality.needs_ocr and d.quality.grade in {"good", "fair"}
    assert any(p.section for p in d.paragraphs)


def test_empty_pdf_is_flagged_not_crashed(pdfs):
    d = analyze_pdf(pdfs["empty.pdf"], allow_ocr=False)
    assert d.quality.pages_with_text == 0 and d.quality.grade in {"poor", "unreadable"} and d.quality.issues


@pytest.mark.skipif(not tesseract_available(), reason="tesseract not installed")
def test_scanned_pdf_uses_ocr(pdfs):
    d = analyze_pdf(pdfs["scanned.pdf"])
    assert d.quality.ocr_used and "indemnify" in " ".join(p.text for p in d.pages).lower()


def test_scanned_pdf_without_ocr_warns(pdfs):
    d = analyze_pdf(pdfs["scanned.pdf"], allow_ocr=False)
    assert d.quality.needs_ocr and d.quality.issues and not d.quality.ocr_used


def test_table_extracted(pdfs):
    d = analyze_pdf(pdfs["table_schedule.pdf"])
    assert len(d.tables) >= 1


def test_malformed_pdf_raises(pdfs):
    with pytest.raises((ValueError, OSError, PdfReadError)) as e:
        analyze_pdf(pdfs["malformed.pdf"])
    assert e.value is not None


def test_exact_quote():
    status, ratio, s, e = locate_quote("Payment is due within thirty (30) days of receipt of invoice.", "due within thirty (30) days")
    assert status == "exact" and ratio == 1.0


def test_whitespace_and_ligature_robust():
    status, *_ = locate_quote("The  Client shall\npay all  fees", "The Client shall pay all fees")
    assert status == "exact"


def test_fuzzy_quote_slightly_altered():
    page = "The Provider may terminate this Agreement for convenience at any time upon ten (10) days prior written notice."
    status, ratio, *_ = locate_quote(page, "The Provider may terminate this Agreement for convenience at any time upon ten (10) days' prior written notice to Client.")
    assert status in {"fuzzy", "missing"}


def test_fabricated_quote_is_missing():
    status, _, s, e = locate_quote("Payment is due in thirty days.", "The Supplier shall indemnify the Buyer for all consequential damages without limit.")
    assert status == "missing" and s is None


def test_short_quote_rejected():
    assert locate_quote("some text here", "text")[0] == "missing"


def test_wrapped_figure_is_not_a_list_item():
    from agents.document_agent import segment_paragraphs
    text, paras, _ = segment_paragraphs(1, "Services continue for a period of thirty\n(30) days at the then-current rates.\n(a) First item", None)
    assert [p.text for p in paras] == ["Services continue for a period of thirty (30) days at the then-current rates.", "(a) First item"]


def test_parallel_page_renders_are_identical(pdfs):
    from concurrent.futures import ThreadPoolExecutor
    from api.pages import render_page_png
    f = pdfs["services_agreement.pdf"]
    want = render_page_png(f, 1, 2)
    with ThreadPoolExecutor(8) as ex:
        assert all(p == want for p in ex.map(lambda _: render_page_png(f, 1, 2), range(24)))
