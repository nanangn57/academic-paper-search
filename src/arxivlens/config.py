"""Shared paths and service settings."""

from __future__ import annotations

import os
from pathlib import Path

def project_root() -> Path:
    env_root = os.getenv("ARXIVLENS_ROOT")
    if env_root:
        return Path(env_root)
    docker_root = Path("/opt/arxivlens")
    if docker_root.exists():
        return docker_root
    return Path(__file__).resolve().parents[2]


ROOT = project_root()
DATA_DIR = Path(os.getenv("ARXIVLENS_DATA", ROOT / "data"))
RAW_DIR = DATA_DIR / "raw" / "arxiv-metadata-snapshot"
RAW_GLOB = str(RAW_DIR / "*.parquet")
PROCESSED_DIR = DATA_DIR / "processed"
OUTPUTS_DIR = Path(os.getenv("ARXIVLENS_OUTPUTS", ROOT / "outputs"))
VALIDATION_DIR = OUTPUTS_DIR / "validation"
PAPERS_CLEAN = PROCESSED_DIR / "papers_clean.parquet"
MINHASH_SIG = PROCESSED_DIR / "minhash_sig.parquet"
SHINGLES = PROCESSED_DIR / "shingles.parquet"
LSH_CANDIDATES = PROCESSED_DIR / "lsh_candidates.parquet"
DUP_PAIRS = PROCESSED_DIR / "dup_pairs.parquet"
DUP_GROUPS = PROCESSED_DIR / "dup_groups.parquet"
EMBEDDINGS = PROCESSED_DIR / "embeddings.parquet"
SUBTOPICS = PROCESSED_DIR / "subtopics.parquet"
UMAP_SAMPLE = PROCESSED_DIR / "umap_sample.parquet"
SUBTOPIC_META = PROCESSED_DIR / "subtopic_meta.json"
CHOSEN_CATEGORIES = ["cs.CV", "cs.LG", "cs.CL", "cs.AI", "cs.CR", "stat.ME", "stat.ML", "cs.DS"]

ELASTICSEARCH_URL = os.getenv("ELASTICSEARCH_URL", "http://localhost:9200")
API_URL = os.getenv("API_URL", "http://localhost:8000")
SPARK_MASTER_URL = os.getenv("SPARK_MASTER_URL", "local[*]")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DIM = 384
