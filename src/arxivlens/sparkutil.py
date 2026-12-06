"""Shared Spark session and project paths."""

from __future__ import annotations

import os
from pathlib import Path

from pyspark.sql import SparkSession

from src.arxivlens.config import (
    CHOSEN_CATEGORIES,
    DUP_GROUPS,
    DUP_PAIRS,
    EMBEDDINGS,
    LSH_CANDIDATES,
    MINHASH_SIG,
    PAPERS_CLEAN,
    PROCESSED_DIR,
    RAW_GLOB,
    ROOT,
    SHINGLES,
    SUBTOPIC_META,
    SUBTOPICS,
    UMAP_SAMPLE,
    VALIDATION_DIR,
)


def graphframes_jar() -> str | None:
    env_jar = os.getenv("GRAPHFRAMES_JAR")
    if env_jar and Path(env_jar).exists():
        return env_jar
    candidates = [
        Path("/opt/spark/jars/graphframes-0.8.3-spark3.5-s_2.12.jar"),
        ROOT / "jars" / "graphframes-0.8.3-spark3.5-s_2.12.jar",
    ]
    pyspark_home = os.getenv("SPARK_HOME")
    if pyspark_home:
        candidates.append(Path(pyspark_home) / "jars" / "graphframes-0.8.3-spark3.5-s_2.12.jar")
    try:
        import pyspark

        candidates.append(Path(pyspark.__file__).resolve().parent / "jars" / "graphframes-0.8.3-spark3.5-s_2.12.jar")
    except Exception:
        pass
    for path in candidates:
        if path.exists():
            return str(path)
    return None


def spark_session(app_name: str, extra: dict[str, str] | None = None) -> SparkSession:
    java_opts = os.getenv("SPARK_DRIVER_EXTRA_JAVA_OPTIONS", "--add-modules jdk.incubator.vector")
    builder = (
        SparkSession.builder.appName(app_name)
        .master(os.getenv("SPARK_MASTER_URL", "local[*]"))
        .config("spark.driver.memory", os.getenv("SPARK_DRIVER_MEMORY", "3g"))
        .config("spark.sql.shuffle.partitions", os.getenv("SPARK_SHUFFLE_PARTITIONS", "8"))
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.execution.arrow.pyspark.enabled", "true")
        .config("spark.driver.maxResultSize", "2g")
        .config("spark.driver.extraJavaOptions", java_opts)
        .config("spark.executor.extraJavaOptions", java_opts)
    )
    jar = graphframes_jar()
    if jar:
        builder = builder.config("spark.jars", jar)
    if extra:
        for key, value in extra.items():
            builder = builder.config(key, value)
    python_bin = os.getenv("PYSPARK_PYTHON") or os.getenv("PYSPARK_DRIVER_PYTHON")
    if python_bin:
        builder = builder.config("spark.pyspark.python", python_bin).config("spark.pyspark.driver.python", python_bin)
    local_dir = os.getenv("SPARK_LOCAL_DIRS") or str(ROOT / "data" / "spark-tmp")
    Path(local_dir).mkdir(parents=True, exist_ok=True)
    builder = builder.config("spark.local.dir", local_dir)
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    checkpoint = ROOT / "data" / "spark-checkpoints" / app_name
    checkpoint.mkdir(parents=True, exist_ok=True)
    spark.sparkContext.setCheckpointDir(str(checkpoint))
    return spark
