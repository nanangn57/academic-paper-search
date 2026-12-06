"""LSH banding for candidate near-duplicate pairs."""

from __future__ import annotations

import hashlib

from src.arxivlens.minhash import NUM_HASHES

BANDS = 16
ROWS = 8
BUCKET_CAP = 40

assert BANDS * ROWS == NUM_HASHES


def band_bucket(signature: list[int], band_id: int, rows: int = ROWS) -> str:
    start = band_id * rows
    chunk = signature[start : start + rows]
    payload = ",".join(str(v) for v in chunk).encode("utf-8")
    return hashlib.blake2b(payload, digest_size=8).hexdigest()


def explode_bands(paper_id: str, signature: list[int], bands: int = BANDS, rows: int = ROWS) -> list[tuple[int, str, str]]:
    return [(band_id, band_bucket(signature, band_id, rows=rows), paper_id) for band_id in range(bands)]
