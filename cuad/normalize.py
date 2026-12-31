"""Text normalisation for model features. Always returns a map back to the original offsets."""
from __future__ import annotations

_MAP = {"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'", "\u2013": "-", "\u2014": "-", "\u00a0": " ", "\u00ad": "", "\ufeff": ""}


def normalize(text: str) -> tuple[str, list[int]]:
    """Straight quotes, single spaces. ``offsets[i]`` is where normalised character ``i`` sits in ``text``."""
    out: list[str] = []
    offsets: list[int] = []
    for i, ch in enumerate(text):
        ch = _MAP.get(ch, ch)
        if not ch:
            continue
        if ch.isspace():
            if out and out[-1] == " ":
                continue
            ch = " "
        out.append(ch)
        offsets.append(i)
    return "".join(out), offsets


def original_span(offsets: list[int], start: int, end: int) -> tuple[int, int]:
    return offsets[start], offsets[end - 1] + 1
