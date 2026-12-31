from __future__ import annotations

import argparse
import json
from pathlib import Path

from cuad import paths


def _train_linear() -> None:
    import warnings

    warnings.filterwarnings("ignore", category=FutureWarning)  # the liblinear notice; see the pin in requirements.txt
    from cuad import linear
    from cuad.prepare import load
    from cuad.splits import read_splits

    info = linear.train(list(load(set(read_splits()["train"]))), paths.LINEAR_MODEL)
    (paths.LINEAR_MODEL / "training.json").write_text(json.dumps(info, indent=1), encoding="utf-8")


def _evaluate(name: str, split: str) -> None:
    from cuad import benchmark
    from cuad.taxonomy import CATEGORIES

    folder = paths.MODELS / name
    if name == "cuad-linear":
        from cuad.linear import LinearExtractor

        model = LinearExtractor(folder)
    else:
        from cuad.decode import CombinedExtractor, TransformerExtractor

        folder.mkdir(parents=True, exist_ok=True)
        model = TransformerExtractor(folder) if name == "cuad-roberta" else CombinedExtractor(paths.MODELS / "cuad-roberta", paths.LINEAR_MODEL)
    if split == "test" and not (folder / "thresholds.json").exists():
        raise SystemExit("Evaluate on validation first: the cut-offs must be fixed before the test split is touched.")
    t = folder / "training.json"
    training = {k: v for k, v in (json.loads(t.read_text(encoding="utf-8")) if t.exists() else {}).items() if k != "categories"}
    r = benchmark.run(model, split, folder, training)
    if split == "validation":
        # shipped with the model, so the app can say how often each category is right
        by = {c["category"]: {"precision": c["precision"], "recall": c["recall"], "annotations": c["annotations"]} for c in r["per_category"]}
        (folder / "validation_summary.json").write_text(json.dumps({c: by[c] for c in CATEGORIES}, indent=1), encoding="utf-8")
    m = r["spans"]["micro"]
    print(f"{name} on {split}: precision {m['precision']:.3f}, recall {m['recall']:.3f}, F1 {m['f1']:.3f}, AUPR {r['aupr']:.3f}")


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m cuad", description="CUAD dataset pipeline and local clause extractor")
    ap.add_argument("command", choices=["download", "prepare", "split", "stats", "examples", "train", "train-transformer", "evaluate", "all"])
    ap.add_argument("--force", action="store_true", help="download again even if the files are present")
    ap.add_argument("--model", default="cuad-linear", choices=["cuad-linear", "cuad-roberta", "cuad-combined"])
    ap.add_argument("--split", default="validation", choices=["validation", "test"])
    ap.add_argument("--base", help="folder with roberta-base weights (train-transformer)")
    ap.add_argument("--epochs", type=int, default=2)
    a = ap.parse_args()
    steps = ["download", "prepare", "split", "stats", "examples", "train", "evaluate"] if a.command == "all" else [a.command]
    for step in steps:
        print(f"[{step}]")
        if step == "download":
            from cuad.acquire import download

            p = download(a.force)
            print(f"  {len(p['files'])} files verified against their checksums (commit {p['commit'][:12]})")
        elif step == "prepare":
            from cuad.prepare import prepare

            r = prepare()
            print(f"  {r['contracts']} contracts, {r['annotations_kept']} of {r['annotations_read']} annotations kept, problems: {r['problems'] or 'none'}")
        elif step == "split":
            from cuad.splits import split

            print("  " + ", ".join(f"{k} {len(v)}" for k, v in split().items() if k != "meta"))
        elif step == "stats":
            from cuad.stats import compute

            print(f"  written to {(paths.METADATA / 'statistics.json').relative_to(paths.BASE) if paths.METADATA.is_relative_to(paths.BASE) else paths.METADATA}; {compute()['words']:,} words")
        elif step == "examples":
            from cuad.examples import export

            print(f"  {export()} passages")
        elif step == "train":
            _train_linear()
        elif step == "train-transformer":
            from cuad.finetune import run

            if not a.base or not Path(a.base).is_dir():
                raise SystemExit("--base must point to a folder with roberta-base (model.safetensors and tokenizer.json). See docs/EVALUATION.md.")
            run(a.base, a.epochs)
        else:
            _evaluate(a.model, a.split)


if __name__ == "__main__":
    main()
