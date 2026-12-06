# arXivLens

Local search, near-duplicate, and subtopic demo for arXiv metadata.

The website searches the **clustered set**: **560,865** papers in `cs.CV`, `cs.LG`, `cs.CL`, `cs.AI`, `cs.CR`, `stat.ME`, `stat.ML`, and `cs.DS`.

Public demo: https://main.d308dqxb724cr5.amplifyapp.com/

That public site is Amplify plus Lambda. It charges when a visitor opens or searches. Idle compute does not bill by the hour. The first request after idle can take about a minute while Lambda loads the index. The AWS VM stays stopped. Details: [`deploy/public.md`](deploy/public.md).

Methodology: [`doc/report.md`](doc/report.md). Slides: [`doc/final-slides.html`](doc/final-slides.html). Validation: [`doc/validation/README.md`](doc/validation/README.md).

## What you need

- Docker Desktop, with enough memory for Elasticsearch, FastAPI, and Streamlit. Give Docker at least **8 GB**.
- The processed Parquet files listed below.
- Optional: a Gemini Developer API free-tier key for Ask answers.

Host Python and Java are unused. The containers already include the runtime.

## Processed data

Put these files in `data/processed/`:

| Path | Needed for |
|---|---|
| `papers_clean.parquet` | indexing and paper fallback |
| `embeddings.parquet` | indexing |
| `dup_pairs.parquet` and `dup_groups.parquet` | near-duplicate lookup |
| `subtopics.parquet` | clustered-set membership and subtopic labels |
| `subtopic_meta.json` | Subtopics page |
| `umap_sample.parquet` | Subtopics map |

`data/processed` may be a real directory. If the files live in another folder, set `ARXIVLENS_PROCESSED` in `.env` to that folder.

If the Elasticsearch volume already contains index `arxivlens-papers`, the website can start without rebuilding.

## Start the local website

```bash
cp .env.example .env
```

Edit `.env` and set `GEMINI_API_KEY` if you want Gemini answers. Leave it empty to show retrieved citations only.

```bash
docker compose up --build -d elasticsearch api web
```

| Service | URL |
|---|---|
| Streamlit website | http://localhost:8501 |
| FastAPI docs | http://localhost:8000/docs |
| Elasticsearch | http://localhost:9200 |

Wait until the three containers are healthy:

```bash
docker compose ps
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8000/stats
```

`/stats` should report **560865** clustered papers.

Open http://localhost:8501 and use:

1. **About** — API status and category counts  
2. **Search** — try `machine unlearning`, category `Machine Learning (cs.LG)`  
3. **Search** — try `secure aggregation protocol wireless sensor`, category `Cryptography and Security (cs.CR)`, then open `1012.2528`  
4. **Subtopics** — `Computer Vision and Pattern Recognition (cs.CV)` or `Machine Learning (cs.LG)`  
5. **Ask** — `What is machine unlearning?`

Stop the website with `docker compose down`. Add `-v` only if you also want to delete the Elasticsearch volume.

## Rebuild the search index

Run this when the index is missing or the processed files changed:

```bash
docker compose up --build -d elasticsearch api
docker compose exec api python jobs/06_index_elasticsearch.py
```

Resume a partial index with `--resume`. A small smoke index uses `--limit 2000`.

The indexer writes every cleaned paper. The website then keeps the papers that have a subtopic assignment.

## Rebuild processed files from the raw snapshot

Use this only if `data/processed` is missing and you need to recreate it.

1. Download the raw Parquet snapshot:

```bash
python3 scripts/download_data.py
```

This writes `data/raw/arxiv-metadata-snapshot/`.

2. Start Spark and run the jobs in order:

```bash
docker compose up --build -d spark-master spark-worker
docker compose exec spark-master python3.11 jobs/01_ingest_clean.py
docker compose exec spark-master python3.11 jobs/02_shingle_minhash.py
docker compose exec spark-master python3.11 jobs/03_lsh_duplicates.py
```

3. Build embeddings. `jobs/04_embed.py` writes `data/processed/embeddings.parquet`. The API image already contains MiniLM:

```bash
docker compose up --build -d api
docker compose exec api python jobs/04_embed.py --limit 2000 --sample-out /app/data/processed/embeddings.sample.parquet
docker compose exec api python jobs/04_embed.py
```

The sample command checks that embedding works. The full job is long on CPU.

4. Cluster the eight categories:

```bash
docker compose exec spark-master python3.11 jobs/05_cluster_subtopics.py
docker compose exec spark-master python3.11 jobs/05b_relabel_subtopics.py
docker compose exec api python jobs/05c_reproject_umap.py
```

5. Index and start the website as above.

Spark master UI: http://localhost:8080

## Gemini

Ask uses `GEMINI_API_KEY` and `GEMINI_MODEL` from `.env`. After editing `.env`, recreate the API container:

```bash
docker compose up -d --force-recreate api
```

The default model in `.env.example` is `gemini-2.5-flash`. Keep the key on the free tier.

## Memory notes

- Elasticsearch heap is 2 GB; the container limit is 5 GB.
- FastAPI is limited to 4 GB because it loads MiniLM and duplicate lookups.
- Streamlit is limited to 768 MB. It only calls FastAPI.

If search fails after `docker compose up`, check `docker compose logs api` and confirm `data/processed` is mounted.

## Layout

```text
jobs/                 Spark and index jobs
src/arxivlens/        search, LSH helpers, RAG, config
web/                  Streamlit pages
public_app/           public static site and Lambda API
docker-compose.yml    local services
doc/report.md         methodology report
doc/final-slides.html presentation
deploy/public.md      public AWS URL and billing notes
```
