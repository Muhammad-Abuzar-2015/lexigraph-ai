# Architecture

## The graph
A supervisor (`graph/supervisor.py`) owns the order of work. `decide(state)` is a pure function: it reads the state, returns the next step and the reason, and both are stored as an event. The specialists are LangGraph subgraphs.

```mermaid
flowchart TD
  S{{Supervisor}}
  S --> ingest
  subgraph ingest[Reading]
    D[Read the text] --> X[Security scan]
  end
  S --> extraction
  subgraph extraction[Clause extraction]
    CM[CUAD model<br/>local] --> R[Reconcile]
    LM[Language model] --> R
  end
  S --> analysis
  subgraph analysis[Analysis, in parallel]
    RS[Risk scoring] --> RR[Risk reasoning] --> SS[Source search] --> RN[Research notes]
    MC[Missing clauses]
    CO[Contradictions]
    PR[Protections outside CUAD]
  end
  S --> verify
  subgraph verify[Verification]
    EC[Evidence check] --> CC[Claims check]
  end
  S --> N[Negotiation]
  S --> H[Human review<br/>interrupt and resume]
  S --> reporting
  subgraph reporting[Report]
    W[Write report] --> Q[Quality check]
  end
  S -. unreadable or failed .-> F[Failure handler]
```

Each subgraph declares what it may read and what it may write (`graph/state.py`). A specialist cannot overwrite another's results.

| Agent | Steps | Uses a language model? |
|---|---|---|
| Supervisor | `supervisor` | No. Rules, so every route can be tested and explained |
| Document intelligence | `document_intelligence`, `security_scan` | No. PDF text, tables, OCR, phrase scan |
| Clause extraction | `cuad_model`, `language_model`, `classification` | One reader does, one does not |
| Risk | `risk_scoring`, `risk`, `missing`, `conflicts`, `protections` | Only to word explanations and look for further contradictions. Scores are a fixed rubric |
| Legal research | `retrieval`, `research` | To choose tools and to summarise what they returned |
| Verification | `evidence_check`, `verification` | No, on purpose: a model checking a model can repeat its mistakes |
| Negotiation | `negotiation` | Yes. Always labelled as a draft |
| Report | `report` | No |
| Quality assurance | `quality_assurance` | No. Seven checks against the event log and the document |
| Human review | `human_review` | No. A person |

**Why two readers.** The CUAD model is fast, private and measured, but misses unusual wording. A language model reads more widely but can invent quotes. They work apart; `classification_agent.reconcile` grounds every quote in the document, merges overlaps and records who found what. A review is stricter than the benchmark: categories the model got wrong more than 65% of the time on validation, and faint second labels on one passage, are left to the other reader. If the language model is down, the local findings still produce a report, with a warning.

**Loops are bounded.** Failed pages are retried once, unsupported findings are sent back at most `MAX_VERIFICATION_LOOPS` times, a reviewer can ask for one re-analysis, and a step that quality assurance finds missing is run once more.

## Reliability
* `graph/nodes.py::instrumented` gives every step a time limit, attempt counting, events and a cancellation check.
* `RetryPolicy` retries transient model errors and timeouts with back-off.
* `SqliteSaver` checkpoints after every step. A paused, cancelled, failed or restarted run continues from the last finished step (`Command(resume=...)` for reviews).
* Cancelling (`core/cancel.py`) takes effect between steps and before each model call.

## Tools
`tools/registry.py` holds 15 tools with typed input and output, a permission, a time limit, a call limit and logging. An agent sees only the tools its permissions cover. In `retrieval` the model picks from that menu; choices outside it are ignored and logged. `as_langchain_tools()` exposes the same tools to LangChain, `mcp_server.py` exposes six read-only functions over MCP. No tool runs code or commands.

## Retrieval
`rag/` keeps three kinds of collection apart: CUAD training passages (`knowledge/cuad`), your own guidance (`knowledge/general`), and your own legal sources per jurisdiction (`knowledge/jurisdictions/<code>`). No law is bundled; without a source the research note says so.

Search fuses BM25 and vector rankings, then reranks by comparing the CUAD model's category profile of the query and of each candidate. Each part is measured in [EVALUATION.md](EVALUATION.md). Files come in through a LangChain loader and splitter, and every collection is also a LangChain retriever. Vectors are local (`lsa`) unless you choose OpenAI or Ollama embeddings.

## Data
| Store | Holds |
|---|---|
| `contract_review.db` (SQLite) | Reviews, reports, events, decisions, notes, audit trail, settings |
| `data/checkpoints.sqlite` | LangGraph state, one thread per attempt |
| `uploads/` | Contracts under random names |
| `data/`, `models/`, `knowledge/cuad/` | The public benchmark, its results and the models trained on it. Never user documents |

## Providers
`core/llm.py` wraps LangChain chat models: any OpenAI-compatible endpoint (Groq, OpenAI, vLLM, LM Studio), Groq, Ollama, or the offline rules engine used when no key is set. Replies are validated against Pydantic schemas, with one repair attempt.

Hosted providers limit and withdraw models. The gateway waits out short rate limits (that time does not count towards a step's timeout), then sends one call at a time; asks for a shorter reply when a request is too large; and stops at once when a daily allowance is gone. If the provider answers that a model no longer exists and its deprecation page names a replacement, the replacement is used and the report says so. `tests/test_llm_gateway.py` checks each case against a local stand-in for the provider.

## Interface
React and TypeScript in `frontend/src`, built to `frontend/dist` and served by FastAPI, so running the app needs no Node. Every figure on the run, performance and model pages is computed from events or benchmark files.

| Screen | Address |
|---|---|
| Landing | `#/` |
| Contracts | `#/dashboard` |
| Contract workspace, risk, run, review | `#/w/<id>`, `/risk`, `/observatory`, `/review` |
| Decisions, reports, compare | `#/review`, `#/reports`, `#/compare` |
| History, performance, audit trail | `#/history` |
| Dataset, models | `#/dataset`, `#/models` |
| Settings | `#/settings` |
