# LexiGraph AI

LexiGraph reads a PDF contract and shows what deserves a lawyer's attention: which clauses are there, how risky they are, what is missing, what contradicts itself, and the exact words behind every finding. Several specialised agents do the work under a supervisor that records each decision, and a person settles anything uncertain before a report is written.

It is built with LangGraph and LangChain, and with its own clause model trained and tested on [CUAD](https://www.atticusprojectai.org/cuad), a public set of 510 contracts annotated by lawyers.

> AI-generated analysis for a qualified lawyer to review. Not legal advice.

![The contract workspace](docs/images/workspace.png)

## What it does
* **Reads every contract twice.** A model trained on CUAD runs on your computer, and a language model of your choice reads the same text separately. LexiGraph shows who found what.
* **Shows its evidence.** A quote that cannot be found in the document is thrown away, together with the finding.
* **Scores risk with a published rubric**, not a model's opinion. Severity, likelihood and confidence are three separate things, and every score can be taken apart.
* **Stops for a person** when evidence is weak, clauses contradict each other, a risk is critical, or the document tries to give the AI instructions. Reviewers approve, correct, reject and add notes.
* **Shows how it worked.** Each run can be replayed step by step from its event log.
* **Compares versions**, handles batches, drafts negotiation wording, and exports PDF, Word and JSON.

## Quick start
You need Python 3.12 or 3.13. Tesseract is optional, for scanned pages.
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py                                          # http://127.0.0.1:8000
```
On Windows, double-clicking `run_windows.bat` does all of this and runs the tests. With Docker: `docker compose up --build`; `docker_windows.bat` builds the image and checks it end to end.

Try it with the three synthetic contracts in `samples/`. No key is needed: without one, a small **offline rules engine** stands in for the language model and is labelled everywhere. The CUAD model works either way.

### Connect a language model
```bash
cp .env.example .env          # then edit it; never commit .env
```
| To use | Set |
|---|---|
| Ollama, free and local | `LLM_PROVIDER=ollama`, `LLM_MODEL=<a model you pulled>`, and `pip install langchain-ollama` |
| Groq, OpenAI, vLLM, LM Studio or anything OpenAI-compatible | `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` |

Contract text is sent only to the address you configure. Settings shows which one. Every option is described in [.env.example](.env.example).

## How it works
```mermaid
flowchart LR
  U[PDF] --> R[Read and screen] --> X{{Two readers}}
  X --> C[CUAD model] --> M[Reconcile]
  X --> L[Language model] --> M
  M --> A[Risk, gaps, contradictions<br/>and research in parallel] --> V[Verify evidence<br/>and claims] --> N[Negotiation drafts] --> H{Person needed?}
  H -- yes --> P[Review] --> W
  H -- no --> W[Report] --> Q[Quality check]
```
Ten roles, five LangGraph subgraphs, checkpoints after every step, bounded loops, cancellation and resume. See [Architecture](docs/ARCHITECTURE.md).

![A run, step by step](docs/images/run.png)

## How well it finds clauses
Measured on CUAD's 102 held-out test contracts, each model scored once:

| Model | Precision | Recall | F1 | Per contract |
|---|---|---|---|---|
| Linear model, included and used by default | 68.7% | 58.6% | 63.2% | 0.06 s |
| RoBERTa, fine-tuned for this project | 69.5% | 66.6% | 68.0% | 1.9 s |
| Both together, used when RoBERTa is installed | 74.0% | 64.2% | 68.8% | 2.0 s |

So it misses about a third of the passages lawyers marked. That is why a language model reads alongside it and a person decides. The method, the weak categories and the comparison with the published results are in [Evaluation](docs/EVALUATION.md). The RoBERTa weights are too large for GitHub; the same page explains how to add or train them.

![Model evaluation](docs/images/models.png)

## Dataset
CUAD v1, The Atticus Project, CC BY 4.0. `python -m cuad all` rebuilds everything from the official download, with checksums. The dataset page shows the 41 categories, real examples, how contracts are split and what was checked. Your contracts are never added to it. See [Dataset](docs/DATASET.md).

## Tests
```bash
pip install -r requirements-dev.txt
ruff check . && pytest tests -q
cd frontend && npm install && npm test
```
The backend tests cover the graph, agents, tools, dataset pipeline, retrieval, API, reports, security, cancellation, concurrency and provider failures, all without a network. GitHub Actions runs them on Python 3.12 and 3.13, builds the interface and starts the container.

## API and MCP
Interactive API documentation is at `/docs`. The main calls are `POST /api/workflows` (upload), `GET /api/workflows/{id}/report`, `/events`, `/review`, `POST /api/workflows/{id}/cancel`, `GET /api/compare`, `/api/dataset`, `/api/evaluation`, `/api/observability` and `/api/audit`.

`python mcp_server.py` lets an MCP client such as Claude Desktop search and compare finished reviews, read-only (`pip install -r requirements-mcp.txt`).

## Security
Uploads are validated and stored under random names, contract text is treated as untrusted data, access keys give each user a private space, requests are limited, and actions are recorded. See [Security](SECURITY.md) for what is covered and what is not.

## Limits
* **No hosted language model has been run end to end in this repository.** The figures above are for the local model. `python -m evaluation.llm_benchmark` measures yours.
* English, American commercial contracts. Rare clause types are found poorly; the Models page shows which.
* No law is bundled. Research cites legal sources only if you add them to `knowledge/jurisdictions/`.
* The risk rubric and contradiction rules work on wording. They support a review; they do not replace one.
* One server process, SQLite. See [Technical debt](docs/TECHNICAL_DEBT.md).

## Project layout
| Folder | Contents |
|---|---|
| `agents/`, `graph/`, `tools/`, `rag/` | Specialists, LangGraph workflow, tool registry, search |
| `cuad/`, `models/`, `data/`, `evaluation/` | Dataset pipeline, trained model, dataset records, benchmarks |
| `api/`, `core/`, `database/`, `reports/`, `schemas/` | Endpoints, settings and security, storage, PDF and Word, typed contracts between agents |
| `frontend/` | React interface: `src/`, and `dist/` ready to serve |
| `knowledge/`, `samples/`, `docs/`, `tests/` | Search library, synthetic contracts, guides, tests |

[Roadmap](docs/IMPLEMENTATION_ROADMAP.md) | [Audit](docs/PROJECT_AUDIT.md) | [Contributing](CONTRIBUTING.md) | [Design notes](docs/DESIGN_SOURCES.md)

## Licence and credit
MIT, see [LICENSE](LICENSE). CUAD data and the models trained on it: The Atticus Project, CC BY 4.0. Cite Hendrycks, Burns, Chen and Ball, *CUAD: An Expert-Annotated NLP Dataset for Legal Contract Review*, 2021.
