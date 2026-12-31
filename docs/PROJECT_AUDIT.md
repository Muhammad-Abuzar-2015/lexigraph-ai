# Project audit

Two audits: this one of version 2 (December 2026, before the CUAD and platform work), and the earlier one of version 1 below.

## Version 2 to version 3

**Kept as it was, because it worked:** supervisor routing, checkpoints and human interrupt, quote grounding, the risk rubric, contradiction rules, PDF and Word reports, comparison, batches, the review screen, the workspace and the design system.

| Finding in version 2 | Kind | What was done |
|---|---|---|
| `setup_cuad.py` said it downloaded CUAD but only read a file you had to supply; the address in `config.py` did not exist | Broken | Real download at a pinned commit with checksums (`cuad/acquire.py`) |
| CUAD was a list of labels and example quotes. Nothing was trained or measured on it | Incomplete | Full pipeline: validation, contract-level splits, training, held-out benchmark (`cuad/`) |
| Example quotes came from all 510 contracts, test set included | Weak | The search library now holds training contracts only |
| A language-model outage meant no report at all | Weak | A local model reads every contract as well |
| Search was TF-IDF only and never evaluated | Weak | Hybrid search with reranking, each step measured |
| Subgraphs passed their whole state back, so warnings were counted twice and hidden again at the end | Inefficient | Input and output schemas per subgraph |
| Only two subgraphs; verification and reporting were single steps | Incomplete | Five subgraphs with two nested ones |
| Nothing checked the report itself | Missing | Quality assurance step |
| `cancelled` existed as a status that nothing could set | Placeholder | Working cancellation, with resume |
| `likelihood` was always empty | Placeholder | Read from the clause's wording, apart from severity and confidence |
| Indemnity, confidentiality, payment terms and others were invisible because CUAD does not label them | Missing | Wording rules, reported separately |
| No limits on requests, no record of who did what, no reviewer notes | Missing | Rate limits, audit trail, notes |
| LangChain would have sent contracts to LangSmith if one variable was set | Risk | Needs a second, explicit switch |
| No tests for the interface; no container; no CI | Missing | Vitest, Dockerfile, compose, GitHub Actions |
| The offline rules engine claimed 65% confidence | Misleading | Measured on CUAD at 34% precision; shown as that when it stands alone |

## Version 1 to version 2

| # | Finding in v1 | Impact | Resolution in v2 |
|---|---|---|---|
| 1 | LangGraph used only as a **linear chain** (parser → classifier → risk → report). No branching, parallelism, state typing or checkpoints. | "Multi-agent" claim was a pipeline. | Supervisor hub-and-spoke graph, two real subgraphs, parallel analysis fan-out, typed state, SQLite checkpointer (`graph/`). |
| 2 | README and HTML advertised 4–5 agents; only a subset existed. | Documentation did not match the code. | README and docs rewritten from the code; the Observatory shows only agents that actually ran. |
| 3 | LangChain was a dependency but **unused**; the Groq SDK was called directly. | No provider abstraction. | `core/llm.py` gateway over LangChain chat models: OpenAI-compatible (incl. Groq), Ollama, and an offline mock. |
| 4 | **Failures were swallowed**: a failed LLM call produced a "complete" report with 0 clauses. Three stored v1 reports show risk 0.0. | Silent wrong answers. | Failures raise, are retried by policy, then routed to a failure handler; status `completed_with_warnings` / `failed` is explicit. |
| 5 | Risk agent **invented fallback scores** when the model output was unusable. | Fabricated numbers. | Deterministic rubric v1.0 (`docs/RISK_RUBRIC.md`); no fallback invention; confidence kept separate from severity. |
| 6 | Progress came from an **in-memory dict**. | Lost on restart; not real telemetry. | Append-only `workflow_events` table; the UI reads real events only. |
| 7 | No tests; no upload validation. | Regressions and unsafe input. | 68 tests; extension + magic-byte + size + page + encryption checks; uuid storage path. |
| 8 | CORS `*`; no auth option. | Any site could call the API. | CORS from settings; optional API-key principals with per-owner isolation; security headers + CSP. |
| 9 | Clause excerpts not validated against the document. | Hallucinated "quotes". | Quotes must be located in page text (exact, then fuzzy ≥0.9) or the finding is rejected. |
| 10 | UI loaded Google Fonts and had a 7-second warning gate. | Third-party request on every load; friction. | No CDN or fonts; system/serif stack; no gate. |
| 11 | `setup_cuad.py` referenced in docs as `seed_cuad.py`. | Broken install instructions. | Docs use the real name. |
| 12 | `.env` not in the git index, DB/uploads/reports gitignored. | OK. | Kept; `.gitignore` extended (data/, fixtures, caches). `.env` was never read during the rework. |

Kept (working, not removed): the SQLite CUAD library (41 clause types, 13,823 examples), the legacy report viewer and
DOCX generator, the clause library browser.
