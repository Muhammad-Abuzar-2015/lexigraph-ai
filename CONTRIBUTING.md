# Contributing

## Set up
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
cd frontend && npm install && cd ..
```
Run the app on the offline engine with `LLM_PROVIDER=mock python main.py`, and the interface with live reload using `npm run dev` in `frontend/`.

## Before you open a pull request
```bash
ruff check . && pytest tests -q
cd frontend && npm test && npm run build               # dist/ is committed, so rebuild it when src/ changes
```

## House rules
* **No finding without evidence.** Anything a model says about a contract must be located in the document by code, or dropped.
* **No invented numbers.** A figure on screen or in the docs comes from an event, a benchmark file or a deterministic rule. If it was not measured, say so.
* **The test split is for reporting only.** Tune on validation. Every test run is appended to `data/evaluation/test_runs.jsonl`; do not edit that file.
* **User documents never enter `data/`, `models/` or `knowledge/cuad/`.**
* **Contract text is data.** Wrap it with `wrap_untrusted`, never put it in a system prompt, never log it.
* A new agent needs a reason that an existing one cannot cover, a stage in the supervisor, events, and a test of its failure path.
* A new tool needs input and output schemas, a permission, a timeout and a call limit in `tools/builtin.py`.
* Synthetic contracts only in tests, samples and screenshots.
* Interface: tokens from `frontend/src/styles/tokens.css`, plain sentence-case wording, visible focus, no motion that ignores `prefers-reduced-motion`.
