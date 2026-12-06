#!/usr/bin/env bash
# Bootstrap Java 17, Python 3.11, Spark deps, and swap on the processing VM.
set -euo pipefail

ROOT="${ARXIVLENS_ROOT:-$HOME/academic-paper-search}"
SWAPFILE="${ARXIVLENS_SWAPFILE:-/swapfile}"

if [[ ! -f "$SWAPFILE" ]]; then
  sudo fallocate -l 8G "$SWAPFILE" || sudo dd if=/dev/zero of="$SWAPFILE" bs=1M count=8192
  sudo chmod 600 "$SWAPFILE"
  sudo mkswap "$SWAPFILE"
  sudo swapon "$SWAPFILE"
elif ! swapon --show | grep -q "$SWAPFILE"; then
  sudo swapon "$SWAPFILE"
fi

sudo apt-get update
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  openjdk-17-jre-headless \
  curl \
  ca-certificates \
  build-essential

export JAVA_HOME="${JAVA_HOME:-/usr/lib/jvm/java-17-openjdk-amd64}"
export PATH="$JAVA_HOME/bin:$PATH"

if [[ ! -x "$HOME/.local/bin/uv" ]]; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$HOME/.local/bin:$PATH"
uv python install 3.11
mkdir -p "$ROOT"
if [[ ! -x "$ROOT/.venv/bin/python" ]]; then
  uv venv --python 3.11 "$ROOT/.venv"
fi
uv pip install --python "$ROOT/.venv/bin/python" -r "$ROOT/docker/spark/requirements.txt"

echo "JAVA:"
java -version
echo "PYTHON:"
"$ROOT/.venv/bin/python" --version
echo "SPARK:"
"$ROOT/.venv/bin/python" -c "import pyspark; print(pyspark.__version__)"
echo "SWAP:"
swapon --show
echo "BOOTSTRAP_OK"
