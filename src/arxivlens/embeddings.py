"""Embedding helpers for all-MiniLM-L6-v2."""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from src.arxivlens.config import EMBEDDING_DIM, EMBEDDING_MODEL
from src.arxivlens.text import clean_for_embedding


@lru_cache(maxsize=1)
def load_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(EMBEDDING_MODEL)


def encode_texts(texts: list[str], batch_size: int = 64) -> np.ndarray:
    if not texts:
        return np.zeros((0, EMBEDDING_DIM), dtype=np.float32)
    model = load_model()
    vectors = model.encode(
        texts,
        batch_size=batch_size,
        show_progress_bar=False,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    return np.asarray(vectors, dtype=np.float32)


def encode_papers(titles: list[str], abstracts: list[str], batch_size: int = 64) -> np.ndarray:
    texts = [clean_for_embedding(title, abstract) for title, abstract in zip(titles, abstracts)]
    return encode_texts(texts, batch_size=batch_size)
