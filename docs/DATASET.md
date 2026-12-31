# The CUAD dataset

The Contract Understanding Atticus Dataset (CUAD) v1 holds 510 commercial contracts filed with the SEC. Lawyers marked every passage relevant to 41 categories: 13,823 marked passages.

* Paper: Hendrycks, Burns, Chen and Ball, [CUAD: An Expert-Annotated NLP Dataset for Legal Contract Review](https://arxiv.org/abs/2103.06268), 2021
* Publisher: [The Atticus Project](https://www.atticusprojectai.org/cuad), licence [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
* Source used here: the official GitHub repository at commit `67faa0e6023b`, every file checked against a recorded SHA-256

## Rebuild
```bash
python -m cuad all          # download (18 MB), validate, split, count, pick examples, train, score on validation
python -m cuad evaluate --split test
```
or one step at a time: `download`, `prepare`, `split`, `stats`, `examples`, `train`, `evaluate`. The application works without the download; the dataset page then shows counts, examples and scores but not the full contracts.

## What happens to it
1. **Download.** Files land in `data/raw/cuad` and are made read-only. Nothing writes there again.
2. **Validate.** The JSON and the category CSV are checked against schemas. Each annotation must have a known category, non-empty text and a position where the contract really says those words. Problems are counted with examples in `data/metadata/validation.json`, never repaired silently. Result: 13,823 of 13,823 are sound.
3. **Find duplicates.** Two contracts that share at least half of the shorter one's 8-word sequences count as near duplicates: 24 pairs.
4. **Split by contract.** Test is the authors' own 102 contracts. Validation is 81 contracts drawn from their training set. Training is 323. Four training contracts that nearly repeat a test contract are set aside, and near duplicates stay on one side.
5. **Count.** `data/metadata/statistics.json`, shown on the dataset page.

Offsets always refer to the untouched text. Normalisation (`cuad/normalize.py`) returns a map back to the original positions.

## Two things to keep in mind
* **No mark is not proof.** If nothing is marked for a category, the annotators found no such wording. That does not show a protection is missing, or that one was needed. In a review, the missing-clause step compares against what is usual for the contract type and says "not found", not "absent".
* **Coverage.** American commercial contracts, in English. CUAD does not label indemnity, confidentiality, payment terms, dispute resolution, force majeure or data protection.

## Kept apart from your contracts
Uploads go to `uploads/` and the application database. Nothing in the application writes them to `data/`, `models/` or `knowledge/cuad/`; `tests/test_platform.py::test_uploaded_contracts_never_reach_the_benchmark` checks it.
