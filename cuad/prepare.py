"""Parse, validate and index CUAD.

Nothing is repaired silently: every problem found is counted in ``data/metadata/validation.json`` with an example,
and an annotation is only dropped for a reason listed there. Offsets always refer to the untouched contract text.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from typing import Iterator

from pydantic import BaseModel, Field

from cuad import paths
from cuad.taxonomy import CATEGORIES, canonical, write_categories


# ---- schema of the published files (SQuAD 2.0 layout) ------------------------------------------------
class Answer(BaseModel):
    text: str
    answer_start: int = Field(ge=0)


class QA(BaseModel):
    id: str
    question: str
    answers: list[Answer]
    is_impossible: bool = False


class Para(BaseModel):
    context: str
    qas: list[QA]


class RawContract(BaseModel):
    title: str
    paragraphs: list[Para]


# ---- processed form ------------------------------------------------------------------------------------
class Annotation(BaseModel):
    category: str
    start: int
    end: int
    text: str


class Contract(BaseModel):
    title: str
    sha256: str
    official_split: str
    text: str
    annotations: list[Annotation]


def check_annotation(context: str, category: str | None, start: int, text: str) -> str | None:
    """Why an annotation cannot be used, or ``None`` if it is sound."""
    if category is None:
        return "unknown_category"
    if not text.strip():
        return "empty_text"
    if start < 0 or start + len(text) > len(context):
        return "offset_out_of_range"
    if context[start:start + len(text)] != text:
        return "offset_text_mismatch"
    return None


def category_of(qa_id: str) -> str | None:
    tail = qa_id.rsplit("__", 1)[-1]
    return canonical(tail) or canonical(re.sub(r"_\d+$", "", tail))


def _shingles(text: str, n: int = 8) -> set[int]:
    w = re.findall(r"[a-z]+", text.lower())
    return {int.from_bytes(hashlib.blake2b(" ".join(w[i:i + n]).encode(), digest_size=8).digest(), "big") for i in range(0, max(1, len(w) - n), 1)}


def near_duplicates(contracts: list[Contract], threshold: float = 0.5) -> list[dict]:
    """Pairs of contracts that share at least ``threshold`` of the smaller one's 8-word shingles."""
    sets = [_shingles(c.text) for c in contracts]
    index: dict[int, list[int]] = defaultdict(list)
    for i, s in enumerate(sets):
        for h in s:
            index[h].append(i)
    shared: Counter = Counter()
    for owners in index.values():
        if 1 < len(owners) <= 40:  # wording found in more contracts than that is boilerplate
            for a in range(len(owners)):
                for b in range(a + 1, len(owners)):
                    shared[(owners[a], owners[b])] += 1
    pairs = []
    for (a, b), n in shared.items():
        c = n / max(1, min(len(sets[a]), len(sets[b])))
        if c >= threshold:
            pairs.append({"a": contracts[a].title, "b": contracts[b].title, "containment": round(c, 3)})
    return sorted(pairs, key=lambda p: -p["containment"])


def prepare() -> dict:
    paths.ensure()
    write_categories()
    raw = json.loads((paths.RAW / "CUADv1.json").read_text(encoding="utf-8"))
    test_raw = json.loads((paths.RAW / "test.json").read_text(encoding="utf-8"))
    train_raw = json.loads((paths.RAW / "train_separate_questions.json").read_text(encoding="utf-8"))
    test_titles, train_titles = {c["title"] for c in test_raw["data"]}, {c["title"] for c in train_raw["data"]}

    problems: Counter = Counter()
    examples: dict[str, list] = defaultdict(list)
    contracts: list[Contract] = []
    total = 0
    unanswered = 0
    for item in raw["data"]:
        rc = RawContract.model_validate(item)  # raises on any structural surprise
        if len(rc.paragraphs) != 1:
            raise ValueError(f"{rc.title}: expected one paragraph, found {len(rc.paragraphs)}")
        para = rc.paragraphs[0]
        asked = [category_of(q.id) for q in para.qas]
        for missing in set(CATEGORIES) - set(asked):
            problems["category_not_asked"] += 1
            examples["category_not_asked"].append({"contract": rc.title, "category": missing})
        anns, seen = [], set()
        for q in para.qas:
            cat = category_of(q.id)
            unanswered += not q.answers
            if q.is_impossible != (not q.answers):
                problems["impossible_flag_disagrees"] += 1
            for a in q.answers:
                total += 1
                why = check_annotation(para.context, cat, a.answer_start, a.text)
                if why is None and (cat, a.answer_start, len(a.text)) in seen:
                    why = "duplicate_annotation"
                if why:
                    problems[why] += 1
                    if len(examples[why]) < 5:
                        examples[why].append({"contract": rc.title, "category": cat, "start": a.answer_start, "text": a.text[:120]})
                    continue
                seen.add((cat, a.answer_start, len(a.text)))
                anns.append(Annotation(category=cat, start=a.answer_start, end=a.answer_start + len(a.text), text=a.text))
        split = "test" if rc.title in test_titles else "train" if rc.title in train_titles else "none"
        if split == "none":
            problems["contract_in_no_official_split"] += 1
        contracts.append(Contract(title=rc.title, sha256=hashlib.sha256(para.context.encode()).hexdigest(), official_split=split,
                                  text=para.context, annotations=sorted(anns, key=lambda x: (x.start, x.end, x.category))))

    exact = [t for t, n in Counter(c.sha256 for c in contracts).items() if n > 1]
    dup = near_duplicates(contracts)
    with paths.CONTRACTS.open("w", encoding="utf-8") as f:
        for c in contracts:
            f.write(c.model_dump_json() + "\n")
    report = {
        "contracts": len(contracts), "annotations_read": total, "annotations_kept": sum(len(c.annotations) for c in contracts),
        "questions_without_an_answer": unanswered, "problems": dict(problems), "examples": {k: v[:5] for k, v in examples.items()},
        "official_split_overlap": len(test_titles & train_titles), "exact_duplicate_contracts": len(exact),
        "near_duplicate_pairs": len(dup), "near_duplicates": dup,
        "near_duplicate_rule": "The two contracts share at least half of the shorter one's 8-word sequences.",
        "note": "A category with no annotation means the annotators marked nothing for it. It does not prove that a protection is missing.",
    }
    (paths.METADATA / "validation.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    return report


def load(titles: set[str] | None = None) -> Iterator[Contract]:
    if not paths.CONTRACTS.exists():
        raise FileNotFoundError("CUAD has not been prepared. Run: python -m cuad download, then python -m cuad prepare")
    with paths.CONTRACTS.open(encoding="utf-8") as f:
        for line in f:
            c = Contract.model_validate_json(line)
            if titles is None or c.title in titles:
                yield c
