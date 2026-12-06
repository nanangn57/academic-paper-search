"""Step 5b: 16x8 LSH, exact Jaccard >= 0.8, GraphFrames duplicate groups."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone

from pyspark.sql import functions as F
from pyspark.sql.types import IntegerType, StringType, StructField, StructType

from src.arxivlens.lsh import BANDS, BUCKET_CAP, ROWS, band_bucket
from src.arxivlens.minhash import jaccard
from src.arxivlens.sparkutil import (
    DUP_GROUPS,
    DUP_PAIRS,
    LSH_CANDIDATES,
    MINHASH_SIG,
    SHINGLES,
    VALIDATION_DIR,
    spark_session,
)


def explode_signature(iterator):
    for row in iterator:
        signature = list(row["signature"] or [])
        for band_id in range(BANDS):
            yield (row["id"], band_id, band_bucket(signature, band_id, rows=ROWS))


def main() -> None:
    started = time.time()
    VALIDATION_DIR.mkdir(parents=True, exist_ok=True)
    spark = spark_session("arxivlens-lsh-duplicates")

    signatures = spark.read.parquet(str(MINHASH_SIG))
    shingles = spark.read.parquet(str(SHINGLES))
    band_schema = StructType(
        [
            StructField("id", StringType(), False),
            StructField("band_id", IntegerType(), False),
            StructField("bucket", StringType(), False),
        ]
    )
    banded = spark.createDataFrame(signatures.rdd.mapPartitions(explode_signature), schema=band_schema)
    bucket_sizes = banded.groupBy("band_id", "bucket").agg(F.count("*").alias("bucket_size"))
    capped = bucket_sizes.filter(F.col("bucket_size") > BUCKET_CAP)
    usable_buckets = bucket_sizes.filter((F.col("bucket_size") >= 2) & (F.col("bucket_size") <= BUCKET_CAP))
    n_capped = capped.count()
    n_usable = usable_buckets.count()

    kept = banded.join(usable_buckets.select("band_id", "bucket"), on=["band_id", "bucket"], how="inner")
    left = kept.alias("l")
    right = kept.alias("r")
    candidates = (
        left.join(
            right,
            (F.col("l.band_id") == F.col("r.band_id"))
            & (F.col("l.bucket") == F.col("r.bucket"))
            & (F.col("l.id") < F.col("r.id")),
        )
        .select(F.col("l.id").alias("id_a"), F.col("r.id").alias("id_b"))
        .distinct()
    )
    candidates.write.mode("overwrite").parquet(str(LSH_CANDIDATES))
    candidate_count = spark.read.parquet(str(LSH_CANDIDATES)).count()

    left_shingles = shingles.select(F.col("id").alias("id_a"), F.col("shingles").alias("shingles_a"))
    right_shingles = shingles.select(F.col("id").alias("id_b"), F.col("shingles").alias("shingles_b"))
    jaccard_udf = F.udf(lambda a, b: float(jaccard(a, b)), "double")
    scored = (
        spark.read.parquet(str(LSH_CANDIDATES))
        .join(left_shingles, on="id_a")
        .join(right_shingles, on="id_b")
        .withColumn("jaccard", jaccard_udf(F.col("shingles_a"), F.col("shingles_b")))
        .select("id_a", "id_b", "jaccard")
    )
    pairs = scored.filter(F.col("jaccard") >= 0.8)
    pairs.write.mode("overwrite").parquet(str(DUP_PAIRS))
    pair_count = spark.read.parquet(str(DUP_PAIRS)).count()
    min_jaccard = spark.read.parquet(str(DUP_PAIRS)).agg(F.min("jaccard").alias("min_jaccard")).collect()[0]["min_jaccard"]

    from graphframes import GraphFrame

    pair_df = spark.read.parquet(str(DUP_PAIRS))
    vertices = (
        pair_df.select(F.col("id_a").alias("id"))
        .union(pair_df.select(F.col("id_b").alias("id")))
        .distinct()
    )
    edges = pair_df.select(F.col("id_a").alias("src"), F.col("id_b").alias("dst"))
    groups = GraphFrame(vertices, edges).connectedComponents().select("id", F.col("component").alias("dup_group_id"))
    groups.write.mode("overwrite").parquet(str(DUP_GROUPS))
    group_count = spark.read.parquet(str(DUP_GROUPS)).select("dup_group_id").distinct().count()
    grouped_papers = spark.read.parquet(str(DUP_GROUPS)).count()

    runtime = round(time.time() - started, 2)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "bands": BANDS,
        "rows": ROWS,
        "bucket_cap": BUCKET_CAP,
        "usable_buckets": n_usable,
        "capped_buckets": n_capped,
        "candidate_pairs": candidate_count,
        "verified_pairs": pair_count,
        "min_verified_jaccard": float(min_jaccard) if min_jaccard is not None else None,
        "all_pairs_jaccard_ge_0_8": bool(min_jaccard is None or min_jaccard >= 0.8),
        "duplicate_groups": group_count,
        "papers_in_duplicate_groups": grouped_papers,
        "runtime_seconds": runtime,
    }
    (VALIDATION_DIR / "lsh_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    spark.stop()


if __name__ == "__main__":
    main()
