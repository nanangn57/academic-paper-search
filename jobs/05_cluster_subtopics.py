"""Step 7: Spark MLlib Bisecting K-Means subtopics, keywords, names, UMAP, trends."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone

import numpy as np
import pyarrow.dataset as ds
from pyspark import StorageLevel
from pyspark.ml.clustering import BisectingKMeans
from pyspark.ml.linalg import VectorUDT, Vectors
from pyspark.sql import functions as F
from pyspark.sql.types import IntegerType
from sklearn.decomposition import PCA
from sklearn.metrics import silhouette_score
from umap import UMAP

from src.arxivlens.subtopics import assign_names, ctfidf_keywords
from src.arxivlens.sparkutil import (
    CHOSEN_CATEGORIES,
    EMBEDDINGS,
    PAPERS_CLEAN,
    PROCESSED_DIR,
    SUBTOPIC_META,
    SUBTOPICS,
    UMAP_SAMPLE,
    VALIDATION_DIR,
    spark_session,
)

FEATURES = PROCESSED_DIR / "subtopic_features.parquet"
PARTIAL_DIR = PROCESSED_DIR / "subtopic_partial"


def to_matrix(rows) -> np.ndarray:
    return np.vstack([np.asarray(row["embedding"], dtype=np.float32) for row in rows])


def embeddings_for_ids(ids: list[str]) -> np.ndarray:
    table = ds.dataset(str(EMBEDDINGS), format="parquet").to_table(
        filter=ds.field("id").isin(ids),
        columns=["id", "embedding"],
    )
    id_to_row = {paper_id: idx for idx, paper_id in enumerate(table.column("id").to_pylist())}
    flat = table.column("embedding").combine_chunks().flatten().to_numpy(zero_copy_only=False)
    matrix = np.asarray(flat, dtype=np.float32).reshape(table.num_rows, -1)
    order = [id_to_row[paper_id] for paper_id in ids]
    return matrix[order]


def matrix_from_embeddings(values) -> np.ndarray:
    return np.asarray(values.tolist(), dtype=np.float32)


def blas_name(spark) -> str:
    blas = spark.sparkContext._jvm.dev.ludovic.netlib.blas.BLAS.getInstance()
    return blas.getClass().getName()


def materialize_features(spark, to_vec):
    success = FEATURES / "_SUCCESS"
    if success.exists():
        loaded = spark.read.parquet(str(FEATURES))
        if "title_clean" in loaded.columns:
            print(f"reusing features {FEATURES}", flush=True)
            return loaded.withColumn("features", to_vec("embedding"))
        print("rebuilding features to include title_clean", flush=True)

    print("materializing chosen-category features", flush=True)
    papers = spark.read.parquet(str(PAPERS_CLEAN)).select(
        "id", "title", "title_clean", "abstract", "abstract_clean", "primary_category", "year"
    )
    chosen = papers.filter(F.col("primary_category").isin(list(CHOSEN_CATEGORIES)))
    embeddings = spark.read.parquet(str(EMBEDDINGS))
    features = chosen.join(embeddings, on="id", how="inner").select(
        "id", "title", "title_clean", "abstract", "abstract_clean", "primary_category", "year", "embedding"
    )
    features.write.mode("overwrite").parquet(str(FEATURES))
    loaded = spark.read.parquet(str(FEATURES)).withColumn("features", to_vec("embedding"))
    print(json.dumps({"features_rows": loaded.count()}), flush=True)
    return loaded


def partial_paths(category: str) -> tuple:
    stem = category.replace(".", "_")
    return (
        PARTIAL_DIR / f"{stem}.assignments.parquet",
        PARTIAL_DIR / f"{stem}.umap.parquet",
        PARTIAL_DIR / f"{stem}.meta.json",
    )


def choose_k(matrix: np.ndarray, k_min: int = 5, k_max: int = 30, seed: int = 42) -> tuple[int, dict[int, float]]:
    from sklearn.cluster import BisectingKMeans as SkBisecting

    n = matrix.shape[0]
    sample_n = min(n, 8000)
    rng = np.random.default_rng(seed)
    idx = rng.choice(n, size=sample_n, replace=False) if n > sample_n else np.arange(n)
    sample = matrix[idx]
    scores: dict[int, float] = {}
    best_k = k_min
    best_score = -1.0
    upper = min(k_max, max(k_min, sample_n // 50))
    for k in range(k_min, upper + 1):
        labels = SkBisecting(n_clusters=k, random_state=seed, n_init=1).fit_predict(sample)
        if len(set(labels.tolist())) < 2:
            continue
        score = float(silhouette_score(sample, labels, metric="cosine"))
        scores[k] = score
        if score > best_score:
            best_score = score
            best_k = k
    return best_k, scores


def representative_papers(ids, titles, matrix, labels, centers, n: int = 5):
    reps = {}
    for lab in sorted(set(int(x) for x in labels)):
        idx = np.where(labels == lab)[0]
        center = np.asarray(centers[lab], dtype=np.float32)
        denom = np.linalg.norm(matrix[idx], axis=1) * (np.linalg.norm(center) + 1e-9) + 1e-9
        sims = matrix[idx] @ center / denom
        top = idx[np.argsort(sims)[::-1][:n]]
        reps[lab] = [{"id": ids[i], "title": titles[i]} for i in top]
    return reps


def main() -> None:
    import pandas as pd

    started = time.time()
    VALIDATION_DIR.mkdir(parents=True, exist_ok=True)
    PARTIAL_DIR.mkdir(parents=True, exist_ok=True)
    spark = spark_session("arxivlens-cluster-subtopics")
    print(json.dumps({"blas": blas_name(spark)}), flush=True)
    to_vec = F.udf(lambda xs: Vectors.dense(xs) if xs is not None else None, VectorUDT())
    features = materialize_features(spark, to_vec)

    assignment_frames = []
    umap_rows = []
    meta = {"generated_at": datetime.now(timezone.utc).isoformat(), "categories": {}, "algorithm": "spark.ml.clustering.BisectingKMeans"}

    for category in CHOSEN_CATEGORIES:
        assign_path, umap_path, meta_path = partial_paths(category)
        if assign_path.exists() and umap_path.exists() and meta_path.exists():
            print(f"reusing checkpoint {category}", flush=True)
            assignment_frames.append(pd.read_parquet(assign_path))
            umap_rows.extend(pd.read_parquet(umap_path).to_dict(orient="records"))
            meta["categories"][category] = json.loads(meta_path.read_text(encoding="utf-8"))
            continue

        print(f"clustering {category}", flush=True)
        cat_df = features.filter(F.col("primary_category") == category).select(
            "id", "title", "title_clean", "abstract_clean", "abstract", "year", "features", "embedding"
        ).persist(StorageLevel.MEMORY_AND_DISK)
        n = cat_df.count()
        if n == 0:
            cat_df.unpersist()
            continue
        sample_df = cat_df.orderBy(F.rand(42)).limit(min(n, 8000))
        sample_rows = sample_df.select("embedding").collect()
        sample_matrix = to_matrix(sample_rows)
        k, scores = choose_k(sample_matrix)

        fit_df = cat_df.orderBy(F.rand(42)).limit(min(n, 20000))
        model = BisectingKMeans(k=k, seed=42, featuresCol="features", predictionCol="subtopic_id").fit(fit_df)
        predicted = model.transform(cat_df).withColumn("subtopic_id", F.col("subtopic_id").cast(IntegerType()))
        local = predicted.select(
            "id", "title", "title_clean", "abstract_clean", "abstract", "year", "subtopic_id", "embedding"
        ).toPandas()
        cat_df.unpersist()
        matrix = matrix_from_embeddings(local["embedding"])
        labels = local["subtopic_id"].to_numpy().astype(int)
        titles = local["title"].fillna("").tolist()
        title_texts = local["title_clean"].fillna(local["title"]).fillna("").tolist()
        keywords = ctfidf_keywords(title_texts, labels)
        ids = local["id"].tolist()
        years = local["year"].tolist()
        centers = {lab: matrix[labels == lab].mean(axis=0) for lab in sorted(set(labels.tolist()))}
        reps = representative_papers(ids, titles, matrix, labels, centers)
        names = assign_names(keywords, reps)

        local = local.copy()
        local["primary_category"] = category
        local["subtopic_label"] = local["subtopic_id"].map(names)
        local["subtopic_keywords"] = local["subtopic_id"].map(lambda lab: keywords.get(int(lab), []))
        assigned_part = local[["id", "primary_category", "subtopic_id", "subtopic_label", "subtopic_keywords", "year"]]
        assignment_frames.append(assigned_part)

        sample_n = min(len(local), 3000)
        rng = np.random.default_rng(42)
        sample_idx = rng.choice(len(local), size=sample_n, replace=False) if len(local) > sample_n else np.arange(len(local))
        sample_matrix = matrix[sample_idx]
        norms = np.linalg.norm(sample_matrix, axis=1, keepdims=True) + 1e-9
        reduced = PCA(n_components=min(40, sample_matrix.shape[1], len(sample_idx) - 1), random_state=42).fit_transform(
            sample_matrix / norms
        )
        coords = UMAP(
            n_components=2,
            n_neighbors=40,
            min_dist=0.25,
            spread=1.2,
            metric="euclidean",
            random_state=42,
        ).fit_transform(reduced)
        category_umap = []
        for local_i, global_i in enumerate(sample_idx):
            category_umap.append(
                {
                    "id": ids[global_i],
                    "primary_category": category,
                    "subtopic_id": int(labels[global_i]),
                    "subtopic_label": names[int(labels[global_i])],
                    "year": int(years[global_i]) if years[global_i] is not None else None,
                    "x": float(coords[local_i, 0]),
                    "y": float(coords[local_i, 1]),
                }
            )
        umap_rows.extend(category_umap)

        trends = {}
        for lab, year in zip(labels, years):
            key = f"{int(lab)}:{int(year) if year is not None else 'na'}"
            trends[key] = trends.get(key, 0) + 1

        category_meta = {
            "papers": int(n),
            "k": int(k),
            "silhouette_by_k": {str(key): value for key, value in scores.items()},
            "best_silhouette": scores.get(k),
            "subtopics": [
                {
                    "subtopic_id": lab,
                    "name": names[lab],
                    "keywords": keywords.get(lab, []),
                    "papers": int((labels == lab).sum()),
                    "representatives": reps.get(lab, []),
                }
                for lab in sorted(names)
            ],
            "trends": [
                {
                    "subtopic_id": int(item.split(":")[0]),
                    "year": None if item.split(":")[1] == "na" else int(item.split(":")[1]),
                    "papers": count,
                    "subtopic_label": names[int(item.split(":")[0])],
                }
                for item, count in sorted(trends.items())
            ],
        }
        meta["categories"][category] = category_meta
        assigned_part.to_parquet(assign_path, index=False)
        pd.DataFrame(category_umap).to_parquet(umap_path, index=False)
        meta_path.write_text(json.dumps(category_meta, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({"category": category, "k": k, "silhouette": scores.get(k), "papers": n}), flush=True)

    assigned = pd.concat(assignment_frames, ignore_index=True) if assignment_frames else pd.DataFrame()
    assigned.to_parquet(SUBTOPICS, index=False)
    pd.DataFrame(umap_rows).to_parquet(UMAP_SAMPLE, index=False)
    SUBTOPIC_META.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    runtime = round(time.time() - started, 2)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "algorithm": "spark.ml.clustering.BisectingKMeans",
        "categories": list(meta["categories"].keys()),
        "assigned_papers": int(len(assigned)),
        "umap_rows": len(umap_rows),
        "runtime_seconds": runtime,
        "gemini_names": bool(os.getenv("GEMINI_API_KEY")),
        "blas": blas_name(spark),
    }
    (VALIDATION_DIR / "subtopics_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (VALIDATION_DIR / "subtopic_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    spark.stop()


if __name__ == "__main__":
    main()
