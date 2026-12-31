# Technical debt

What is known to be imperfect, why it was left, and when it should be paid.

| Item | Consequence | Pay it when |
|---|---|---|
| No run against a hosted language model has been verified in this repository | Prompts are tested only with the offline engine and simulated failures | First: add a key and run `python -m evaluation.llm_benchmark` |
| SQLite, in-memory rate limits and in-memory cancellation | One server process only | You need several workers: move to PostgreSQL and Redis |
| `Base.metadata.create_all` instead of migrations | New tables appear by themselves, changed columns would not | The first column change: add Alembic |
| Environment variables still start with `LEGALLENS_` | Old name shows | Next major version, with aliases |
| `main.py` holds most routes | Long file | More endpoints: continue the split begun in `api/dataset.py` |
| Risk rubric is wording rules | Blunt on unusual drafting, English only | You have enough reviewer decisions to measure its agreement with lawyers |
| Contradictions rely on fixed rules plus the language model | Offline, only three kinds are found | A labelled set of contradictions exists |
| Two Word report shapes (`reports/docx_generator.py` serves version 1 too) | Extra adapter in `reports/shapes.py` | Version 1 reports are no longer needed |
| Dense one-line JSX in some views | Hard to review in diffs | Add Prettier in one separate commit |
| `clause_examples` table is no longer filled | Unused table in old databases | With the first migration |
| CUAD's rare categories have a handful of examples | Scores near zero there | More labelled data; more training would not fix it |
