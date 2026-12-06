"""Step 4: Spark clean of the raw arXiv snapshot."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone

from pyspark.sql import Window, functions as F

from src.arxivlens.sparkutil import PAPERS_CLEAN, RAW_GLOB, VALIDATION_DIR, spark_session


def collapse_col(col):
    return F.trim(F.regexp_replace(F.regexp_replace(col, r"[\r\n]+", " "), r"\s+", " "))


def strip_latex_col(col):
    value = F.regexp_replace(col, r"\$\$[^$]*\$\$|\$[^$]*\$", " ")
    value = F.regexp_replace(value, r"\\cite[a-zA-Z]*\{[^}]*\}", " ")
    value = F.regexp_replace(value, r"\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^}]*\})?", " ")
    return collapse_col(value)


def main() -> None:
    started = time.time()
    VALIDATION_DIR.mkdir(parents=True, exist_ok=True)
    PAPERS_CLEAN.parent.mkdir(parents=True, exist_ok=True)

    spark = spark_session("arxivlens-ingest-clean")
    raw = spark.read.parquet(RAW_GLOB)
    raw_count = raw.count()

    prepared = (
        raw.withColumn("title", collapse_col(F.col("title")))
        .withColumn("abstract", collapse_col(F.col("abstract")))
        .withColumn("title_clean", strip_latex_col(F.col("title")))
        .withColumn("abstract_clean", strip_latex_col(F.col("abstract")))
        .withColumn("v1_created", F.element_at(F.col("versions"), 1).getField("created"))
        .withColumn("year", F.regexp_extract(F.col("v1_created"), r"\b(\d{4})\b", 1).cast("int"))
        .withColumn("primary_category", F.split(F.trim(F.col("categories")), r"\s+").getItem(0))
    )

    empty_title = prepared.filter(F.col("title").isNull() | (F.length(F.col("title")) == 0)).count()
    empty_abstract = prepared.filter(F.col("abstract").isNull() | (F.length(F.col("abstract")) == 0)).count()
    missing_year = prepared.filter(F.col("year").isNull()).count()
    missing_primary = prepared.filter(F.col("primary_category").isNull() | (F.col("primary_category") == "")).count()

    usable = prepared.filter(
        (F.length(F.col("title")) > 0)
        & (F.length(F.col("abstract")) > 0)
        & F.col("year").isNotNull()
        & F.col("primary_category").isNotNull()
        & (F.col("primary_category") != "")
    )

    window = Window.partitionBy("id").orderBy(F.col("update_date").desc_nulls_last(), F.col("v1_created").desc_nulls_last())
    ranked = usable.withColumn("dup_rank", F.row_number().over(window))
    dropped_duplicate_ids = ranked.filter(F.col("dup_rank") > 1).count()
    clean = ranked.filter(F.col("dup_rank") == 1).drop("dup_rank")

    keep_cols = [
        "id",
        "title",
        "abstract",
        "title_clean",
        "abstract_clean",
        "authors",
        "authors_parsed",
        "categories",
        "primary_category",
        "year",
        "v1_created",
        "comments",
        "journal-ref",
        "doi",
        "submitter",
        "license",
        "report-no",
        "versions",
        "update_date",
    ]
    clean = clean.select(*keep_cols)
    clean_count = clean.count()

    sample_ids = [row["id"] for row in raw.select("id").limit(20).collect()]
    before = {row["id"]: row.asDict(recursive=True) for row in raw.filter(F.col("id").isin(sample_ids)).collect()}
    after_rows = clean.filter(F.col("id").isin(sample_ids)).collect()
    sample = []
    for row in after_rows:
        raw_row = before.get(row["id"], {})
        sample.append(
            {
                "id": row["id"],
                "before": {
                    "title": (raw_row.get("title") or "").replace("\n", " ")[:180],
                    "categories": raw_row.get("categories"),
                    "abstract_preview": (raw_row.get("abstract") or "").replace("\n", " ")[:180],
                },
                "after": {
                    "title": row["title"],
                    "title_clean": row["title_clean"],
                    "primary_category": row["primary_category"],
                    "year": int(row["year"]) if row["year"] is not None else None,
                    "abstract_clean_preview": (row["abstract_clean"] or "")[:180],
                },
            }
        )

    clean.write.mode("overwrite").parquet(str(PAPERS_CLEAN))
    runtime = round(time.time() - started, 2)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "raw_papers": raw_count,
        "clean_papers": clean_count,
        "dropped_empty_title": empty_title,
        "dropped_empty_abstract": empty_abstract,
        "dropped_missing_year": missing_year,
        "dropped_missing_primary_category": missing_primary,
        "dropped_duplicate_id_rows": dropped_duplicate_ids,
        "runtime_seconds": runtime,
        "output": str(PAPERS_CLEAN),
        "spark": {
            "master": spark.sparkContext.master,
            "driver_memory": spark.conf.get("spark.driver.memory"),
        },
    }
    (VALIDATION_DIR / "clean_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (VALIDATION_DIR / "clean_sample.json").write_text(json.dumps(sample, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    spark.stop()


if __name__ == "__main__":
    main()
