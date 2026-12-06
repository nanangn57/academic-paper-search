"""MinHash signatures for near-duplicate detection."""

from __future__ import annotations

import numpy as np

NUM_HASHES = 128
PRIME = 4294967311  # smallest prime above 2^32
SEED = 42


def hash_params(num_hashes: int = NUM_HASHES, seed: int = SEED) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    a = rng.integers(1, PRIME, size=num_hashes, dtype=np.int64)
    b = rng.integers(0, PRIME, size=num_hashes, dtype=np.int64)
    return a, b


A_PARAMS, B_PARAMS = hash_params()


def minhash_signature(shingles: list[int] | np.ndarray, a: np.ndarray | None = None, b: np.ndarray | None = None) -> list[int]:
    a = A_PARAMS if a is None else a
    b = B_PARAMS if b is None else b
    if shingles is None or len(shingles) == 0:
        return [int(PRIME)] * int(a.shape[0])
    values = np.asarray(shingles, dtype=np.int64)
    hashed = (a[:, None] * values[None, :] + b[:, None]) % PRIME
    return hashed.min(axis=1).astype(np.int64).tolist()


def jaccard(left: list[int], right: list[int]) -> float:
    set_left = set(left or [])
    set_right = set(right or [])
    if not set_left and not set_right:
        return 1.0
    union = len(set_left | set_right)
    if union == 0:
        return 0.0
    return len(set_left & set_right) / union
