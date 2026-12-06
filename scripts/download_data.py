"""Download the Hugging Face arXiv metadata Parquet snapshot into data/raw/."""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "data" / "raw" / "arxiv-metadata-snapshot"
BASE = "https://huggingface.co/datasets/librarian-bots/arxiv-metadata-snapshot/resolve/main/data"
FILES = [f"train-{i:05d}-of-00011.parquet" for i in range(11)]
EXPECTED = {
    "train-00000-of-00011.parquet": 284033689,
    "train-00001-of-00011.parquet": 280398761,
    "train-00002-of-00011.parquet": 275725802,
    "train-00003-of-00011.parquet": 269293149,
    "train-00004-of-00011.parquet": 262530975,
    "train-00005-of-00011.parquet": 254418986,
    "train-00006-of-00011.parquet": 243101946,
    "train-00007-of-00011.parquet": 233806666,
    "train-00008-of-00011.parquet": 222733408,
    "train-00009-of-00011.parquet": 200637171,
    "train-00010-of-00011.parquet": 174286181,
}


def download(name: str) -> None:
    dest = DEST / name
    expected = EXPECTED[name]
    if dest.exists() and dest.stat().st_size == expected:
        print(f"skip {name} ({expected} bytes)")
        return
    DEST.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".partial")
    url = f"{BASE}/{name}"
    print(f"download {url}")
    urllib.request.urlretrieve(url, tmp)
    size = tmp.stat().st_size
    if size != expected:
        raise SystemExit(f"{name}: expected {expected} bytes, got {size}")
    tmp.replace(dest)
    print(f"saved {name} ({size} bytes)")


def main() -> None:
    DEST.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        download(name)
    print("all files present")


if __name__ == "__main__":
    sys.exit(main())
