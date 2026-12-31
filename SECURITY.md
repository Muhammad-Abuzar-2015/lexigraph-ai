# Security

## Reporting a problem
Please use GitHub's private vulnerability reporting (Security tab, "Report a vulnerability") rather than a public issue. Never attach a real contract.

## What leaves your computer
| Data | Goes to | When |
|---|---|---|
| Contract text | The model provider you configure | Only with `LLM_API_KEY` set. Settings shows the host. With Ollama or the offline engine, nowhere. |
| Prompts and replies | LangSmith | Only with both `LANGSMITH_TRACING=true` and `ALLOW_LANGSMITH=true` |
| Nothing else | | The CUAD model, search, OCR, fonts and scripts are all local |

## What is in place
* **Uploads**: extension, `%PDF` header, size, page count and encryption are checked; files are stored under random names, never the uploaded one.
* **Prompt injection**: contract text is wrapped as untrusted data that cannot close its own block, scanned for instruction-like passages, and a hit pauses the run for a person. Severity scores come from a fixed rubric, so text in a contract cannot talk a score down. Tools chosen by a model are checked against the agent's permitted list.
* **Access**: with `LEGALLENS_API_KEYS` set, every endpoint needs a key and each user sees only their own reviews. Wrong keys get a tight rate limit of their own.
* **Limits**: per-caller limits for uploads, writes and reads; time limits on every step and tool; bounded re-analysis loops.
* **Records**: an append-only audit trail of who did what, without contract text. Logs are redacted.
* **Retention**: `RETENTION_DAYS` deletes old contracts, reports and checkpoints at start-up. Deleting a review removes its file, notes, events and checkpoints.
* **Browser**: no third-party requests, a content security policy, and contract text is only ever rendered as text.
* **Models**: the bundled model is plain arrays and JSON, loaded without pickle. Dataset downloads are checked against pinned SHA-256 values.
* **MCP server**: read-only, cannot be given file paths. It runs as you and sees every review in the local database, so connect it only to assistants you trust.

## Known limits
* Without `LEGALLENS_API_KEYS`, anyone who can reach the port can use the app. It listens on `127.0.0.1` by default for that reason.
* Files and the database are not encrypted at rest. Use disk encryption.
* Rate limits and cancellation live in memory: they suit one server process, not several.
* The injection scan matches known phrasings in English. It is one layer, not a guarantee.
* No TLS. Put a reverse proxy in front before exposing it.
