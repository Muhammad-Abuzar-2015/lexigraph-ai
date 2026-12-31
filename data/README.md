# data/

| Folder | What | In git |
|---|---|---|
| `raw/cuad/` | The official CUAD files exactly as downloaded, checksums verified, read-only | No |
| `processed/` | One JSON line per contract with validated annotations | No |
| `splits/` | Which contract is used for training, validation and test | Yes |
| `metadata/` | Provenance, the 41 categories, validation report, statistics | Yes |
| `evaluation/` | Benchmark results and the log of test runs | Yes |

Rebuild with `python -m cuad all`. The application also keeps its own `checkpoints.sqlite` here; that file is never committed.
Uploaded contracts go to `uploads/`, never here. CUAD v1 is by The Atticus Project, CC BY 4.0.
