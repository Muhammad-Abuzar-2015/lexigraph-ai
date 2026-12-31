"""Reproducible download of the official CUAD release.

The files come from the Atticus Project's GitHub repository at one pinned commit. Every file is checked
against a SHA-256 recorded here, so a changed or truncated download is refused rather than used.
"""
from __future__ import annotations

import hashlib
import json
import stat
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from cuad import paths

COMMIT = "67faa0e6023b04fcaae6cc09497ab00e5d63a2a2"
SOURCE = f"https://raw.githubusercontent.com/The-Atticus-Project/cuad/{COMMIT}"
ARCHIVE = "data.zip"
FILES = {
    "data.zip": "f8161d18bea4e9c05e78fa6dda61c19c846fb8087ea969c172753bc2f45b999a",
    "category_descriptions.csv": "7499950ee04d2ed2841c0f8ec2ef96b91be039bc2ea3c4edcc36334a465b1f36",
}
MEMBERS = {
    "CUADv1.json": "ed0b77d85bdf4014d7495800e8e4a70565b48ee6f8a2e5dca9cf8655dbf10eae",
    "train_separate_questions.json": "7de21d2bb741ac939e2a839ef9640634a5e0f9f40ea2b82c6833baf7db33dab4",
    "test.json": "007b6a40b0c65247f881627375c3d2e9b6aeeb5dfa89957494feed0765a1a073",
}
CITATION = {
    "title": "CUAD: An Expert-Annotated NLP Dataset for Legal Contract Review",
    "authors": ["Dan Hendrycks", "Collin Burns", "Anya Chen", "Spencer Ball"],
    "year": 2021, "arxiv": "2103.06268", "publisher": "The Atticus Project",
    "homepage": "https://www.atticusprojectai.org/cuad", "repository": "https://github.com/The-Atticus-Project/cuad",
}


class IntegrityError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _check(path: Path, expected: str) -> str:
    got = sha256(path)
    if expected and got != expected:
        raise IntegrityError(f"{path.name}: checksum {got[:12]}… does not match the recorded {expected[:12]}…. The file was not used.")
    return got


def _fetch(name: str, dest: Path) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(f"{SOURCE}/{name}", timeout=120) as r, tmp.open("wb") as out:  # noqa: S310  (fixed https URL)
        while block := r.read(1 << 20):
            out.write(block)
    tmp.replace(dest)


def _extract(archive: Path, name: str, dest: Path) -> None:
    """Copy one known member out by name. Nothing in the archive chooses its own path."""
    with zipfile.ZipFile(archive) as z, z.open(name) as src, dest.open("wb") as out:
        while block := src.read(1 << 20):
            out.write(block)


def download(force: bool = False) -> dict:
    paths.ensure()
    checks = {}
    for name, digest in FILES.items():
        dest = paths.RAW / name
        if force and dest.exists():
            dest.chmod(stat.S_IWUSR | stat.S_IRUSR)
            dest.unlink()
        if not dest.exists():
            print(f"  downloading {name}")
            _fetch(name, dest)
        checks[name] = {"sha256": _check(dest, digest), "bytes": dest.stat().st_size}
    for name, digest in MEMBERS.items():
        dest = paths.RAW / name
        if not dest.exists():
            _extract(paths.RAW / ARCHIVE, name, dest)
        checks[name] = {"sha256": _check(dest, digest), "bytes": dest.stat().st_size}
    for name in checks:
        (paths.RAW / name).chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)  # raw data is immutable
    provenance = {
        "dataset": "CUAD", "version": "v1", "source": SOURCE, "commit": COMMIT, "commit_date": "2021-10-21",
        "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "license": "CC BY 4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "attribution": "Contains data from CUAD v1 by The Atticus Project, used under CC BY 4.0.",
        "citation": CITATION, "files": checks,
    }
    (paths.METADATA / "provenance.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    return provenance
