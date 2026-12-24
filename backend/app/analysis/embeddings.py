"""Local embeddings: text never leaves the machine for this step. English only."""

from functools import lru_cache

import numpy as np

MODEL = "BAAI/bge-small-en-v1.5"
DIMENSIONS = 384


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding

    return TextEmbedding(MODEL)


def embed(texts: list[str]) -> np.ndarray:
    """Unit-length vectors, one row per text."""
    if not texts:
        return np.empty((0, DIMENSIONS))
    vectors = np.array(list(_model().embed(texts)), dtype=float)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
