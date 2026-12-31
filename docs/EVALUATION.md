# Evaluation

Every figure here was measured by code in this repository. Anything quoted from elsewhere says so.

## Finding clauses
CUAD's own 102 test contracts, 2,643 marked passages. Cut-offs were fixed on the 81 validation contracts first, and each model was scored on the test set once (`data/evaluation/test_runs.jsonl` logs every such run).

| Model | Precision | Recall | F1 | F1, average of 41 categories | Right contract and category, F1 | AUPR | Precision at 80% recall | Time per contract |
|---|---|---|---|---|---|---|---|---|
| Both together | 74.0% | 64.2% | **68.8%** | 58.9% | 85.4% | 71.0% | 48.1% | 2.0 s |
| RoBERTa, fine-tuned here | 69.5% | 66.6% | 68.0% | 57.2% | 85.0% | 67.1% | 43.7% | 1.9 s |
| Linear model (comes with the code) | 68.7% | 58.6% | 63.2% | 53.8% | 82.9% | 63.4% | 18.8% | 0.06 s |

Two processor cores, no graphics card. A prediction is right when its words overlap an annotation's by at least half (Jaccard), the rule used by CUAD's authors. The scoring code was run against their `evaluate.py` on the same predictions and gave the same AUPR and precision at 80% recall. The one difference: when the same text is predicted twice, their script keeps the last score and this one keeps the best.

**Beside the paper.** Hendrycks and others report an AUPR of 42.6% for RoBERTa-base, 48.2% for RoBERTa-large and 47.8% for DeBERTa-xlarge on the same test contracts. Do not read the gap as "a small model beats a large one". Their models answered one question per category and their scores were not calibrated across questions, which this metric punishes.

**Weak spots.** Competitive restriction exceptions, non-disparagement, change of control and unlimited-use licences are found poorly by the linear model. There are no price restrictions in the test set, so nothing is known about them there. The Models page lists every category with examples of its mistakes.

### Which approaches were tried
| Approach | Outcome |
|---|---|
| Linear model on word pairs, with rule-proposed candidates for names and dates | Kept as the default: 8.6 MB, milliseconds, explainable, no extra packages |
| RoBERTa-base tagging every token for all 41 categories in one pass | Trained here: 323 contracts, 2 passes, 87 minutes on two cores. Better on rare categories |
| Average of the two (0.65 to 0.35) | Best on validation and on test. Used automatically when RoBERTa is installed |
| RoBERTa-large, DeBERTa, LoRA or QLoRA on a large language model | Not attempted: no graphics card. Nothing here claims otherwise |

The RoBERTa starting weights came from spaCy's `en_core_web_trf` 3.7.3 (MIT), whose authors had already tuned `roberta-base` for tagging and parsing. The build machine could not reach Hugging Face.

### Reproduce
```bash
python -m cuad all                                  # data, linear model, validation score
python -m cuad evaluate --split test
```

### Add the RoBERTa model
Its weights are 248 MB, over GitHub's file limit, so they are not in the repository. If you have `tagger.safetensors` and `tokenizer.json`, put both in `models/cuad-roberta/` and run `pip install -r requirements-train.txt`. The app then uses both models together. To train it yourself from a folder with `roberta-base` (`model.safetensors` and `tokenizer.json` from Hugging Face):
```bash
pip install -r requirements-train.txt
python -m cuad train-transformer --base path/to/roberta-base
python -m cuad evaluate --model cuad-roberta
python -m cuad evaluate --model cuad-combined
```

## Searching for comparable clauses
761 validation passages searched against 6,428 training passages. A result is relevant when it has the same CUAD category as the query, a stand-in for "does the same legal job".

| Method | Relevant in the first five | MRR | nDCG |
|---|---|---|---|
| Keyword (BM25) | 58.6% | 0.73 | 0.60 |
| Vector (LSA) | 60.2% | 0.72 | 0.61 |
| Hybrid | 59.9% | 0.73 | 0.61 |
| Hybrid, reranked with the CUAD model (used by the app) | **69.6%** | 0.77 | 0.70 |

`python -m evaluation.retrieval_benchmark`. Fusion alone does not help here; the reranker does. The app ships 2,228 of these passages, so its library is smaller than the one measured.

## The language model
**No hosted language model has been measured.** To measure yours on CUAD validation contracts, alone and together with the local model:
```bash
python -m evaluation.llm_benchmark --contracts 10
```
It writes the provider, model, sample size and share of invented quotes beside the scores. For the offline rules engine, on 20 contracts, precision is 34% and recall 30%. That is why a passage only those rules found is shown as 34% sure.

## In use
History, Performance shows figures from your own runs: how often the language model quoted something that is not in the document, how often its reply had to be asked for again, and how often reviewers changed a finding. Reviewer decisions can be exported from Settings. Nothing retrains itself.

## Not measured
* Whether risk ratings agree with lawyers. The rubric is consistent, which is not the same as correct.
* Whether negotiation drafts or explanations are good.
* Contracts in other languages, scans, or kinds CUAD does not hold.
