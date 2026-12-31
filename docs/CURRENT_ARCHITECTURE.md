# Architecture of the repository as received (v1)

```
Browser (vanilla JS) ──POST /api/upload──▶ FastAPI (main.py)
                                              │  background task
                                              ▼
                          LangGraph linear chain  (orchestrator.py)
              parser_agent ─▶ classifier_agent ─▶ risk_agent ─▶ report ─▶ DOCX
                                              │
                        Groq SDK (direct)     │    SQLite (SQLAlchemy)
                                              ▼    clause_types · clause_examples · analyzed_contracts
                 progress: in-memory dict polled by the UI
```

* State: a plain dict passed along the chain; no typed schema.
* Persistence: only the final report row; no per-step record, no checkpoints.
* Error handling: broad `try/except` returning empty results.
* See `PROJECT_AUDIT.md` for what was wrong with this and `docs/ARCHITECTURE.md` for the v2 design.
