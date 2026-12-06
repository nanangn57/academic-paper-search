"""Rebuild the 2D subtopic sample with unsupervised UMAP on PCA-reduced embeddings."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds
from sklearn.decomposition import PCA
from umap import UMAP

from src.arxivlens.config import CHOSEN_CATEGORIES, EMBEDDINGS, SUBTOPIC_META, UMAP_SAMPLE, VALIDATION_DIR

BACKUP = UMAP_SAMPLE.with_name("umap_sample.unsupervised.parquet")


def embeddings_for_ids(ids: list[str]) -> np.ndarray:
    table = ds.dataset(str(EMBEDDINGS), format="parquet").to_table(
        filter=ds.field("id").isin(ids),
        columns=["id", "embedding"],
    )
    id_to_row = {paper_id: idx for idx, paper_id in enumerate(table.column("id").to_pylist())}
    flat = table.column("embedding").combine_chunks().flatten().to_numpy(zero_copy_only=False)
    matrix = np.asarray(flat, dtype=np.float32).reshape(table.num_rows, -1)
    missing = [paper_id for paper_id in ids if paper_id not in id_to_row]
    if missing:
        raise RuntimeError(f"missing embeddings for {len(missing)} sampled papers")
    return matrix[[id_to_row[paper_id] for paper_id in ids]]


def project(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True) + 1e-9
    reduced = PCA(n_components=min(40, matrix.shape[1], matrix.shape[0] - 1), random_state=42).fit_transform(matrix / norms)
    reducer = UMAP(
        n_components=2,
        n_neighbors=40,
        min_dist=0.25,
        spread=1.2,
        metric="euclidean",
        random_state=42,
        n_jobs=1,
    )
    return np.asarray(reducer.fit_transform(reduced), dtype=np.float64)


def main() -> None:
    sample = pd.read_parquet(UMAP_SAMPLE)
    if not BACKUP.exists():
        shutil.copy2(UMAP_SAMPLE, BACKUP)

    frames = []
    summary = []
    for category in CHOSEN_CATEGORIES:
        part = sample[sample["primary_category"] == category].copy()
        if part.empty:
            continue
        print(f"projecting {category} ({len(part)} papers)", flush=True)
        matrix = embeddings_for_ids(part["id"].tolist())
        coords = project(matrix)
        part["x"] = coords[:, 0]
        part["y"] = coords[:, 1]
        frames.append(part)
        summary.append({"category": category, "papers": int(len(part)), "k": int(part["subtopic_id"].nunique())})

    projected = pd.concat(frames, ignore_index=True)
    projected.to_parquet(UMAP_SAMPLE, index=False)

    report_path = VALIDATION_DIR / "subtopics_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    report.update(
        {
            "projection": "unsupervised UMAP after PCA",
            "projection_params": {
                "pca_components": 40,
                "n_neighbors": 40,
                "min_dist": 0.25,
                "spread": 1.2,
                "metric": "euclidean",
                "random_state": 42,
            },
            "projected_at": datetime.now(timezone.utc).isoformat(),
            "umap_rows": int(len(projected)),
            "projection_categories": summary,
        }
    )
    VALIDATION_DIR.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if SUBTOPIC_META.exists():
        meta = json.loads(SUBTOPIC_META.read_text(encoding="utf-8"))
        meta["projection"] = "unsupervised UMAP after PCA"
        SUBTOPIC_META.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        validation_meta = VALIDATION_DIR / "subtopic_meta.json"
        if validation_meta.exists():
            validation_meta.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"umap_rows": len(projected), "categories": summary}, indent=2))


if __name__ == "__main__":
    main()
