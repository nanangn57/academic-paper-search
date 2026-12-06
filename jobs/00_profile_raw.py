"""Step 3: inspect the raw arXiv snapshot with Spark and write data_profile.json."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from pyspark.sql import SparkSession, functions as F


def project_root() -> Path:
    env_root = os.getenv("ARXIVLENS_ROOT")
    if env_root:
        return Path(env_root)
    docker_root = Path("/opt/arxivlens")
    if docker_root.exists():
        return docker_root
    return Path(__file__).resolve().parents[1]


ROOT = project_root()
RAW_GLOB = str(ROOT / "data" / "raw" / "arxiv-metadata-snapshot" / "*.parquet")
OUT_PATH = ROOT / "outputs" / "validation" / "data_profile.json"
SAMPLE_PATH = ROOT / "outputs" / "validation" / "data_profile_sample.json"

PREFERRED_SUBTOPIC_CATEGORIES = ["cs.LG", "cs.CV", "cs.CL", "cs.AI", "cs.CR", "stat.ME", "stat.ML", "cs.DS"]
MIN_CATEGORY_SIZE = 1000


def spark_session() -> SparkSession:
    return (
        SparkSession.builder.appName("arxivlens-profile-raw")
        .master(os.getenv("SPARK_MASTER_URL", "local[*]"))
        .config("spark.driver.memory", os.getenv("SPARK_DRIVER_MEMORY", "4g"))
        .config("spark.sql.shuffle.partitions", os.getenv("SPARK_SHUFFLE_PARTITIONS", "8"))
        .config("spark.sql.session.timeZone", "UTC")
        .getOrCreate()
    )


def year_from_v1(col):
    created = F.element_at(col, 1).getField("created")
    # arXiv stores "Sun, 23 May 2021 16:06:22 GMT"
    return F.regexp_extract(created, r"\b(\d{4})\b", 1).cast("int")


def primary_category(col):
    return F.split(F.trim(col), r"\s+").getItem(0)


def main() -> None:
    started = time.time()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    spark = spark_session()
    spark.sparkContext.setLogLevel("WARN")

    df = spark.read.parquet(RAW_GLOB)
    schema = {field.name: field.dataType.simpleString() for field in df.schema.fields}

    papers = df.count()
    empty_abstracts = df.filter(
        F.col("abstract").isNull() | (F.length(F.trim(F.col("abstract"))) == 0)
    ).count()
    empty_titles = df.filter(
        F.col("title").isNull() | (F.length(F.trim(F.col("title"))) == 0)
    ).count()
    distinct_ids = df.select("id").distinct().count()
    duplicate_id_rows = papers - distinct_ids

    profiled = (
        df.withColumn("year", year_from_v1(F.col("versions")))
        .withColumn("primary_category", primary_category(F.col("categories")))
    )

    missing_year = profiled.filter(F.col("year").isNull()).count()
    missing_primary = profiled.filter(
        F.col("primary_category").isNull() | (F.col("primary_category") == "")
    ).count()

    by_primary = [
        {"category": row["primary_category"], "papers": int(row["papers"])}
        for row in (
            profiled.groupBy("primary_category")
            .agg(F.count("*").alias("papers"))
            .orderBy(F.desc("papers"), F.asc("primary_category"))
            .collect()
        )
    ]
    by_year = [
        {"year": int(row["year"]) if row["year"] is not None else None, "papers": int(row["papers"])}
        for row in (
            profiled.groupBy("year")
            .agg(F.count("*").alias("papers"))
            .orderBy("year")
            .collect()
        )
    ]

    exploded = profiled.select(
        "id",
        F.explode(F.split(F.trim(F.col("categories")), r"\s+")).alias("category"),
    )
    by_any_category = [
        {"category": row["category"], "papers": int(row["papers"])}
        for row in (
            exploded.groupBy("category")
            .agg(F.countDistinct("id").alias("papers"))
            .orderBy(F.desc("papers"), F.asc("category"))
            .collect()
        )
    ]

    primary_counts = {row["category"]: row["papers"] for row in by_primary}
    large_cs = [
        row
        for row in by_primary
        if str(row["category"]).startswith("cs.") and row["papers"] >= MIN_CATEGORY_SIZE
    ]
    chosen = []
    for name in PREFERRED_SUBTOPIC_CATEGORIES:
        if primary_counts.get(name, 0) >= MIN_CATEGORY_SIZE:
            chosen.append(
                {
                    "category": name,
                    "papers_primary": primary_counts[name],
                    "reason": "Large CS category listed in the proposal, confirmed by the snapshot counts.",
                }
            )
    if len(chosen) < 3:
        for row in large_cs:
            if row["category"] not in {item["category"] for item in chosen}:
                chosen.append(
                    {
                        "category": row["category"],
                        "papers_primary": row["papers"],
                        "reason": "Added because fewer than 3 preferred CS categories met the 1,000-paper floor.",
                    }
                )
            if len(chosen) >= 5:
                break
    chosen = chosen[:5]

    sample_rows = (
        profiled.select(
            "id",
            "title",
            "categories",
            "primary_category",
            "year",
            "abstract",
            "versions",
            "update_date",
        )
        .limit(20)
        .collect()
    )
    sample = []
    year_matches = 0
    primary_matches = 0
    for row in sample_rows:
        versions = [v.asDict() if hasattr(v, "asDict") else dict(v) for v in (row["versions"] or [])]
        v1_created = versions[0]["created"] if versions else None
        expected_year = None
        if v1_created:
            parts = v1_created.replace(",", "").split()
            if len(parts) >= 4 and parts[3].isdigit():
                expected_year = int(parts[3])
        cats = (row["categories"] or "").split()
        expected_primary = cats[0] if cats else None
        year_ok = row["year"] == expected_year
        primary_ok = row["primary_category"] == expected_primary
        year_matches += int(bool(year_ok))
        primary_matches += int(bool(primary_ok))
        abstract = row["abstract"] or ""
        sample.append(
            {
                "id": row["id"],
                "title": (row["title"] or "").replace("\n", " ").strip(),
                "categories": row["categories"],
                "primary_category": row["primary_category"],
                "expected_primary_category": expected_primary,
                "primary_category_ok": primary_ok,
                "v1_created": v1_created,
                "year": int(row["year"]) if row["year"] is not None else None,
                "expected_year": expected_year,
                "year_ok": year_ok,
                "n_versions": len(versions),
                "abstract_preview": " ".join(abstract.split())[:240],
            }
        )

    runtime_s = round(time.time() - started, 2)
    profile = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": {
            "dataset": "librarian-bots/arxiv-metadata-snapshot",
            "format": "parquet",
            "path": str(ROOT / "data" / "raw" / "arxiv-metadata-snapshot"),
            "host": os.getenv("ARXIVLENS_PROFILE_HOST", "unknown"),
            "huggingface_url": "https://huggingface.co/datasets/librarian-bots/arxiv-metadata-snapshot",
        },
        "schema": schema,
        "counts": {
            "papers": papers,
            "distinct_ids": distinct_ids,
            "duplicate_id_rows": duplicate_id_rows,
            "empty_abstracts": empty_abstracts,
            "empty_titles": empty_titles,
            "missing_year": missing_year,
            "missing_primary_category": missing_primary,
        },
        "sample_check": {
            "n": len(sample),
            "v1_year_matches": year_matches,
            "primary_category_matches": primary_matches,
            "assumption": "year comes from versions[0].created; primary_category is the first label in categories.",
        },
        "papers_per_primary_category": by_primary,
        "papers_per_any_category": by_any_category,
        "papers_per_year": by_year,
        "chosen_subtopic_categories": chosen,
        "runtime_seconds": runtime_s,
        "spark": {
            "master": os.getenv("SPARK_MASTER_URL", "local[*]"),
            "driver_memory": os.getenv("SPARK_DRIVER_MEMORY", "4g"),
        },
    }

    OUT_PATH.write_text(json.dumps(profile, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    SAMPLE_PATH.write_text(json.dumps(sample, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_PATH}")
    print(f"Wrote {SAMPLE_PATH}")
    print(json.dumps({"papers": papers, "chosen": chosen, "runtime_seconds": runtime_s}, indent=2))
    spark.stop()


if __name__ == "__main__":
    main()
