"""Relabel existing Step 7 clusters with distinctive title keywords. Cluster IDs stay fixed."""

from __future__ import annotations

import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

from src.arxivlens.config import (
    CHOSEN_CATEGORIES,
    PAPERS_CLEAN,
    PROCESSED_DIR,
    SUBTOPIC_META,
    SUBTOPICS,
    UMAP_SAMPLE,
    VALIDATION_DIR,
)
from src.arxivlens.subtopics import assign_names, ctfidf_keywords

DOCKER_PROCESSED = Path("/Users/MAC/arxivlens-data/processed")


def load_titles(category: str) -> pd.DataFrame:
    table = ds.dataset(str(PAPERS_CLEAN), format="parquet").to_table(
        filter=ds.field("primary_category") == category,
        columns=["id", "title", "title_clean"],
    )
    return table.to_pandas()


def copy_if_needed(src: Path, dest_dir: Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    if src.resolve() != dest.resolve():
        shutil.copy2(src, dest)


def main() -> None:
    started = time.time()
    meta = json.loads(SUBTOPIC_META.read_text(encoding="utf-8"))
    assigned = pd.read_parquet(SUBTOPICS)
    umap = pd.read_parquet(UMAP_SAMPLE) if UMAP_SAMPLE.exists() else pd.DataFrame()

    relabel_summary = []
    for category in CHOSEN_CATEGORIES:
        print(f"relabeling {category}", flush=True)
        part = assigned[assigned["primary_category"] == category].copy()
        if part.empty or category not in meta.get("categories", {}):
            continue
        titles = load_titles(category)
        merged = part.merge(titles, on="id", how="left")
        labels = merged["subtopic_id"].to_numpy().astype(int)
        title_texts = merged["title_clean"].fillna(merged["title"]).fillna("").tolist()
        keywords = ctfidf_keywords(title_texts, labels)
        representatives = {
            int(item["subtopic_id"]): item.get("representatives") or []
            for item in meta["categories"][category].get("subtopics", [])
        }
        names = assign_names(keywords, representatives)

        mask = assigned["primary_category"] == category
        assigned.loc[mask, "subtopic_label"] = assigned.loc[mask, "subtopic_id"].map(lambda lab: names[int(lab)])
        assigned.loc[mask, "subtopic_keywords"] = assigned.loc[mask, "subtopic_id"].map(lambda lab: keywords.get(int(lab), []))

        if not umap.empty:
            umap_mask = umap["primary_category"] == category
            umap.loc[umap_mask, "subtopic_label"] = umap.loc[umap_mask, "subtopic_id"].map(lambda lab: names[int(lab)])

        category_meta = meta["categories"][category]
        for item in category_meta.get("subtopics", []):
            lab = int(item["subtopic_id"])
            item["name"] = names[lab]
            item["keywords"] = keywords.get(lab, [])
        for item in category_meta.get("trends", []):
            item["subtopic_label"] = names[int(item["subtopic_id"])]
        relabel_summary.append(
            {
                "category": category,
                "k": category_meta.get("k"),
                "names": {str(lab): names[lab] for lab in sorted(names)},
            }
        )
        print(json.dumps({"category": category, "names": names}, ensure_ascii=False), flush=True)

    assigned.to_parquet(SUBTOPICS, index=False)
    if not umap.empty:
        umap.to_parquet(UMAP_SAMPLE, index=False)
    meta["generated_at"] = datetime.now(timezone.utc).isoformat()
    meta["labeling"] = "title c-TF-IDF with academic stopwords"
    SUBTOPIC_META.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    VALIDATION_DIR.mkdir(parents=True, exist_ok=True)
    (VALIDATION_DIR / "subtopic_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report_path = VALIDATION_DIR / "subtopics_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    report.update(
        {
            "relabeled_at": datetime.now(timezone.utc).isoformat(),
            "labeling": "title c-TF-IDF with academic stopwords",
            "gemini_names": bool(os.getenv("GEMINI_API_KEY")),
            "relabel_runtime_seconds": round(time.time() - started, 2),
            "relabel_names": relabel_summary,
        }
    )
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if DOCKER_PROCESSED.exists():
        for path in (SUBTOPICS, UMAP_SAMPLE, SUBTOPIC_META):
            copy_if_needed(path, DOCKER_PROCESSED)
    local_processed = Path(__file__).resolve().parents[1] / "data" / "processed"
    if local_processed.exists():
        for path in (SUBTOPICS, UMAP_SAMPLE, SUBTOPIC_META):
            copy_if_needed(path, local_processed)

    print(json.dumps({"relabeled_categories": len(relabel_summary), "runtime_seconds": report["relabel_runtime_seconds"]}))


if __name__ == "__main__":
    main()
