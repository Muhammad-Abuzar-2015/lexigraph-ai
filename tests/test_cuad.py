"""Dataset pipeline, metrics and the local extractor. These run without the downloaded dataset: they build small contracts of their own."""
import json
import zipfile

import pytest

from cuad import acquire, paths
from cuad.decode import field_runs
from cuad.linear import LinearExtractor, candidates, segment_labels
from cuad.metrics import Prediction, best_threshold, curve, full_report, is_match, match, summary, words
from cuad.normalize import normalize, original_span
from cuad.prepare import Annotation, Contract, category_of, check_annotation, near_duplicates
from cuad.segment import segments
from cuad.splits import make_splits
from cuad.taxonomy import CATEGORIES, canonical


def contract(title: str, text: str, marks: list[tuple[str, str]]) -> Contract:
    anns = [Annotation(category=c, start=text.index(t), end=text.index(t) + len(t), text=t) for c, t in marks]
    return Contract(title=title, sha256="", official_split="train", text=text, annotations=anns)


TEXT = 'SUPPLY AGREEMENT\n\nThis Agreement is made on March 3, 2020 by Acme Corp. ("Seller").\n\n1. Term. Neither party may assign this Agreement without consent. The fees are due net 30; late sums bear interest.\n\nGoverned by the laws of Ohio.'


# ---- offsets and segmentation
def test_segments_are_verbatim_ordered_and_lose_no_words():
    segs = segments(TEXT)
    assert all(s < e for s, e in segs) and all(a[1] <= b[0] for a, b in zip(segs, segs[1:], strict=False))
    assert "".join(TEXT.split()) == "".join("".join(TEXT[s:e].split()) for s, e in segs)


def test_segments_do_not_break_after_abbreviations():
    assert any('Acme Corp. ("Seller")' in TEXT[s:e] for s, e in segments(TEXT))


def test_long_unpunctuated_text_is_split_without_losing_characters():
    t = "word " * 2000
    segs = segments(t)
    assert max(e - s for s, e in segs) <= 1500 and sum(len(t[s:e].split()) for s, e in segs) == 2000


def test_normalisation_keeps_a_way_back_to_the_original_offsets():
    raw = "The  “Fee”\n is\u00a0due"
    norm, off = normalize(raw)
    assert norm == 'The "Fee" is due'
    i = norm.index('"Fee"')
    s, e = original_span(off, i, i + 5)
    assert raw[s:e] == "“Fee”"


# ---- validation of annotations
@pytest.mark.parametrize("cat,start,text,why", [
    ("Governing Law", 0, "SUPPLY", None), (None, 0, "SUPPLY", "unknown_category"), ("Governing Law", 0, "  ", "empty_text"),
    ("Governing Law", 10**6, "SUPPLY", "offset_out_of_range"), ("Governing Law", 3, "SUPPLY", "offset_text_mismatch")])
def test_incorrect_annotations_are_named_not_repaired(cat, start, text, why):
    assert check_annotation(TEXT, cat, start, text) == why


def test_category_names_map_to_the_canonical_41():
    assert len(CATEGORIES) == 41
    assert canonical("ROFR/ROFO/ROFN") == "Rofr/Rofo/Rofn" and canonical("nonsense") is None
    assert category_of("X__Cap On Liability") == "Cap On Liability" and category_of("X__Cap On Liability_3") == "Cap On Liability"


# ---- splits
def test_splits_never_share_contracts_or_near_duplicates():
    train, test = [f"t{i}" for i in range(50)], ["x1", "x2"]
    pairs = [("t0", "x1"), ("t1", "t2"), ("t2", "t3")]
    s = make_splits(train, test, pairs)
    assert s["excluded"] == ["t0"] and s["test"] == ["x1", "x2"]
    assert not set(s["train"]) & set(s["validation"]) and not (set(s["train"]) | set(s["validation"])) & {"t0", "x1", "x2"}
    home = {t: k for k in ("train", "validation") for t in s[k]}
    assert home["t1"] == home["t2"] == home["t3"]
    assert make_splits(train, test, pairs) == s, "the same seed must give the same split"


def test_near_duplicates_are_found():
    a = " ".join(f"alpha{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(300))
    cs = [contract("a", a, []), contract("b", a + " with one more closing sentence here at the end", []), contract("c", "entirely different words " * 3, [])]
    assert [(p["a"], p["b"]) for p in near_duplicates(cs)] == [("a", "b")]


@pytest.mark.skipif(not (paths.SPLITS / "splits.json").exists(), reason="splits not present")
def test_shipped_splits_are_clean():
    s = json.loads((paths.SPLITS / "splits.json").read_text(encoding="utf-8"))
    parts = [set(s[k]) for k in ("train", "validation", "test", "excluded")]
    assert sum(map(len, parts)) == len(set().union(*parts)) == 510 and len(parts[2]) == 102


def test_shipped_examples_come_from_training_contracts_only():
    s = json.loads((paths.SPLITS / "splits.json").read_text(encoding="utf-8"))
    rows = [json.loads(x) for x in (paths.BASE / "knowledge" / "cuad" / "examples.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows and {r["contract"] for r in rows} <= set(s["train"])


# ---- metrics
def test_matching_rule_follows_the_paper():
    assert words("Net-30, days; due.") == {"net-30", "days", "due"}
    assert is_match("Insurance", "a b c d", "a b") and not is_match("Insurance", "a b c d e", "a b")
    assert is_match("Parties", "Acme", "Acme Corp a Delaware corporation") and not is_match("Insurance", "Acme", "Acme Corp a Delaware corporation")


def test_scores_on_a_worked_example():
    c = contract("a", TEXT, [("Governing Law", "Governed by the laws of Ohio."), ("Anti-Assignment", "Neither party may assign this Agreement without consent.")])
    p = [Prediction("Governing Law", TEXT.index("Governed"), len(TEXT), "Governed by the laws of Ohio.", 0.9), Prediction("Insurance", 0, 16, "SUPPLY AGREEMENT", 0.8)]
    r = full_report(match([c], {"a": p}), {k: 0.5 for k in CATEGORIES})
    assert r["spans"]["micro"] == {"precision": 0.5, "recall": 0.5, "f1": 0.5, "tp": 1, "fp": 1, "fn": 1}
    by = {x["category"]: x for x in r["per_category"]}
    assert by["Governing Law"]["exact"]["f1"] == 1.0 and by["Insurance"]["presence"]["fp"] == 1 and by["Anti-Assignment"]["presence"]["fn"] == 1


def test_perfect_and_empty_predictions():
    c = contract("a", TEXT, [("Governing Law", "Governed by the laws of Ohio.")])
    good = match([c], {"a": [Prediction("Governing Law", c.annotations[0].start, c.annotations[0].end, c.annotations[0].text, 0.95)]})
    assert summary(curve(good))["aupr"] > 0.99 and best_threshold(good, "Governing Law") == 0.95
    assert summary(curve(match([c], {})))["aupr"] == 0.0


# ---- extraction
def test_segments_get_the_labels_of_the_annotations_they_carry():
    c = contract("a", TEXT, [("Anti-Assignment", "Neither party may assign this Agreement without consent.")])
    segs = segments(TEXT)
    lab = segment_labels(c, segs)
    assert len(lab) == 1 and "assign" in TEXT[slice(*segs[next(iter(lab))])]


def test_field_candidates_cover_the_obvious_ones():
    got = {k: {TEXT[s:e] for s, e in candidates(k, TEXT)} for k in ("Document Name", "Agreement Date", "Parties")}
    assert "SUPPLY AGREEMENT" in got["Document Name"] and "March 3, 2020" in got["Agreement Date"] and "Acme Corp." in got["Parties"] and "Seller" in got["Parties"]


def test_token_runs_are_trimmed_to_their_core():
    import numpy as np

    p, off = np.array([0, 0.1, 0.9, 0.8, 0.2, 0, 0.7]), np.array([[i * 4, i * 4 + 3] for i in range(7)])
    assert [(s, e) for s, e, _ in field_runs(p, off, 0.05)] == [(8, 15), (24, 27)]


def test_shipped_model_reads_an_unseen_contract(pdfs):
    from agents.document_agent import analyze_pdf
    from cuad.extractor import get_extractor

    ex = get_extractor("cuad-linear")
    assert ex, "the linear model ships with the repository"
    text = "\n\n".join(p.text for p in analyze_pdf(pdfs["services_agreement.pdf"]).pages)
    found = ex.findings(text)
    assert all(text[p.start:p.end] == p.text for p in found), "every finding is verbatim"
    assert {"Governing Law", "Anti-Assignment", "Cap On Liability", "Renewal Term"} <= {p.category for p in found}


def test_explanations_add_up_to_real_words():
    m = LinearExtractor(paths.LINEAR_MODEL)
    top = m.explain("Governing Law", "This Agreement shall be governed by the laws of the State of New York.")
    assert top and top[0]["weight"] >= top[-1]["weight"] > 0 and any("govern" in t["words"] or "laws" in t["words"] for t in top)


# ---- acquisition
def test_a_tampered_download_is_refused(tmp_path):
    f = tmp_path / "data.zip"
    f.write_bytes(b"not the dataset")
    with pytest.raises(acquire.IntegrityError):
        acquire._check(f, acquire.FILES["data.zip"])


def test_archive_members_cannot_choose_their_own_path(tmp_path):
    z = tmp_path / "a.zip"
    with zipfile.ZipFile(z, "w") as a:
        a.writestr("../evil.json", "{}")
        a.writestr("test.json", "{}")
    acquire._extract(z, "test.json", tmp_path / "out.json")
    assert (tmp_path / "out.json").exists() and not (tmp_path.parent / "evil.json").exists()


def test_benchmark_pages_keep_the_original_offsets():
    from agents.cuad_agent import join_pages
    from evaluation.llm_benchmark import pages_of

    text = "\n\n".join(f"Clause {i}. " + "word " * 90 for i in range(40)) + "x" * 7000
    pages = pages_of(text)
    assert all(text[p["offset"]:p["offset"] + len(p["text"])] == p["text"] for p in pages) and sum(len(p["text"].split()) for p in pages) >= len(text.split())
    assert join_pages(pages)[1][1][1] == 2


def test_weak_echoes_and_unreliable_categories_are_not_reported():
    from agents.cuad_agent import worth_reporting

    f = lambda c, score, prec, at=0: {"category": c, "start": at, "end": at + 10, "score": score, "validation_precision": prec}  # noqa: E731
    out = worth_reporting([f("Non-Compete", 0.86, 0.65), f("No-Solicit Of Employees", 0.05, 0.92), f("No-Solicit Of Customers", 0.9, 0.06, 50), f("No-Solicit Of Employees", 0.05, 0.92, 99)])
    assert [(x["category"], x["start"]) for x in out] == [("Non-Compete", 0), ("No-Solicit Of Employees", 99)]
