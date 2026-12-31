# Roadmap

## Done in version 3
| Phase | State |
|---|---|
| 1 Audit | This folder |
| 2 CUAD acquisition, validation, splits, statistics, training, benchmark | Done, see [EVALUATION.md](EVALUATION.md) |
| 3 Agents | Ten roles, see [ARCHITECTURE.md](ARCHITECTURE.md) |
| 4 LangGraph | Subgraphs, parallel steps, checkpoints, interrupt, retry, timeout, cancellation, bounded loops |
| 5 LangChain | Models, structured output, loaders, splitters, embeddings, retrievers, tools |
| 6 Tools | 15 in the registry, optional MCP server |
| 7 Features | Batches with retry, comparison, review with notes, observatory, decision export |
| 8 and 9 Interface | Twelve screens, original illustrations |
| 10 Dataset and model pages | Done |
| 11 Observability | Performance page and audit trail, from recorded events |
| 12 Security | See [SECURITY.md](../SECURITY.md) |
| 13 Tests | Backend, interface, browser |
| 14 GitHub delivery | Docker, compose, CI, guides |

## Next, in order
1. Run a hosted or Ollama model on CUAD with `evaluation/llm_benchmark.py` and publish the figures with provider, model and sample size.
2. Decide from those figures how much to trust a passage only the language model found.
3. Add checked legal sources for one jurisdiction and measure retrieval on them.
4. Collect reviewer decisions, then measure how often the rubric agrees with lawyers.
5. PostgreSQL and a job queue, if more than one server is needed.
