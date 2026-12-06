#!/usr/bin/env bash
# Run remaining VM jobs after the data profile review.
set -euo pipefail

ROOT="${ARXIVLENS_ROOT:-$HOME/academic-paper-search}"
cd "$ROOT"
export ARXIVLENS_ROOT="$ROOT"
export PYTHONPATH="$ROOT"
export JAVA_HOME="${JAVA_HOME:-/usr/lib/jvm/java-17-openjdk-amd64}"
export PATH="$JAVA_HOME/bin:$PATH"
export SPARK_DRIVER_MEMORY="${SPARK_DRIVER_MEMORY:-3g}"
export SPARK_SHUFFLE_PARTITIONS="${SPARK_SHUFFLE_PARTITIONS:-8}"
export PYSPARK_PYTHON="$ROOT/.venv/bin/python"
export PYSPARK_DRIVER_PYTHON="$ROOT/.venv/bin/python"
export GRAPHFRAMES_JAR="$ROOT/jars/graphframes-0.8.3-spark3.5-s_2.12.jar"
export SPARK_LOCAL_DIRS="$ROOT/data/spark-tmp"
export OPENBLAS_NUM_THREADS="${OPENBLAS_NUM_THREADS:-1}"
mkdir -p "$SPARK_LOCAL_DIRS"
PY="$ROOT/.venv/bin/python"
LOGDIR="$ROOT/outputs/validation"
mkdir -p "$LOGDIR" "$ROOT/data/processed"

run() {
  local name="$1"
  shift
  echo "=== START $name $(date -u +%FT%TZ) ==="
  "$PY" "$@"
  echo "=== DONE $name $(date -u +%FT%TZ) ==="
}

if [[ ! -f "$ROOT/outputs/validation/clean_report.json" ]]; then
  run step4 jobs/01_ingest_clean.py
fi
run step5a jobs/02_shingle_minhash.py
run step5b jobs/03_lsh_duplicates.py
if [[ ! -f "$ROOT/outputs/validation/embed_sample_report.json" ]]; then
  run step6_sample jobs/04_embed.py --limit 20000 --sample-out "$ROOT/data/processed/embeddings_sample20k.parquet"
fi
if [[ ! -f "$ROOT/outputs/validation/embed_report.json" ]]; then
  run step6_full jobs/04_embed.py
fi
run step7 jobs/05_cluster_subtopics.py
run planted scripts/plant_near_duplicates.py
echo PIPELINE_VM_DONE
