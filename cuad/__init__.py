"""CUAD dataset pipeline and the local clause extractor trained on it.

    python -m cuad download     fetch the official release (pinned commit, checksums verified)
    python -m cuad prepare      parse, validate, de-duplicate and index the annotations
    python -m cuad split        contract-level train / validation / test (official test set kept)
    python -m cuad stats        dataset statistics
    python -m cuad train        train the local extractor on the training split
    python -m cuad evaluate     score it on validation (default) or the held-out test split
    python -m cuad all          everything above, in order

CUAD: Hendrycks, Burns, Chen and Ball (2021), The Atticus Project, CC BY 4.0.
"""
