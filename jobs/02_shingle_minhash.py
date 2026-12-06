"""Step 5a: word 3-shingles and 128-value MinHash signatures."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone

from pyspark.sql.types import ArrayType, LongType, StringType, StructField, StructType

from src.arxivlens.config import MINHASH_SIG, PAPERS_CLEAN, SHINGLES, VALIDATION_DIR
from src.arxivlens.minhash import minhash_signature
from src.arxivlens.sparkutil import spark_session
from src.arxivlens.text import hashed_shingles

OUT_SCHEMA = StructType(
    [
        StructField("id", StringType(), False),
        StructField("shingles", ArrayType(LongType()), False),
        StructField("signature", ArrayType(LongType()), False),
    ]
)


def _rows(iterator):
    for row in iterator:
        shingles = hashed_shingles(row["abstract"] or "")
        yield (row["id"], shingles, minhash_signature(shingles))


def main() -> None:
    started = time.time()
    VALIDATION_DIR.mkdir(parents=True, exist_ok=True)
    spark = spark_session(
        "arxivlens-shingle-minhash",
        extra={"spark.sql.shuffle.partitions": "32", "spark.default.parallelism": "8"},
    )
    papers = spark.read.parquet(str(PAPERS_CLEAN)).select("id", "abstract").repartition(32)
    signed = spark.createDataFrame(papers.rdd.mapPartitions(_rows), schema=OUT_SCHEMA)
    combined = PAPERS_CLEAN.parent / "shingle_minhash.parquet"
    signed.write.mode("overwrite").parquet(str(combined))
    stored = spark.read.parquet(str(combined))
    stored.select("id", "shingles").write.mode("overwrite").parquet(str(SHINGLES))
    stored.select("id", "signature").write.mode("overwrite").parquet(str(MINHASH_SIG))
    n = stored.count()
    runtime = round(time.time() - started, 2)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "papers": n,
        "num_hashes": 128,
        "shingle_k": 3,
        "runtime_seconds": runtime,
        "shingles": str(SHINGLES),
        "minhash_sig": str(MINHASH_SIG),
    }
    (VALIDATION_DIR / "minhash_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    spark.stop()


if __name__ == "__main__":
    main()
