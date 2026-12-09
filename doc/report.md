# arXivLens final report

Big Data Course · Search, near-duplicate detection, and subtopic explorer for arXiv papers

| # | Member | Student ID |
|---|---|---|
| 1 | Nguyễn Ngọc Anh | 2470747 |
| 2 | Hồ Vũ Thuận | 2570725 |
| 3 | Lưu Thị Thu | 2570742 |

Date: 7 December 2026

This report explains the built system for assessment. The focus is the data-processing methodology: how each course technique is applied at corpus scale, why that design is chosen, and how the stages connect. The proposal remains in `doc/arxivlens-project.md`. Validation tables are in `doc/validation/README.md`.

Public demo: https://main.d308dqxb724cr5.amplifyapp.com/

![Overview flow](figures/overview.png)

Figure 1. Overview flow. Spark profiles and cleans the metadata snapshot. The clean table feeds near-duplicate detection, MiniLM embeddings, and subtopic clustering. Those outputs are indexed in Elasticsearch (BM25 + HNSW) for Search, Subtopics, and Ask. A compact export also feeds a public cloud demo.

---

## 1. Introduction

arXiv already holds more than three million papers, and the metadata snapshot used in this project contains **3,224,635** rows. Three practical problems follow from that size.

1. **Finding papers.** Keyword search misses papers that use different wording, for example “make a model forget training data” versus **machine unlearning**. Vector search alone can miss exact names and acronyms.
2. **Near-duplicate content.** The same work can appear under a new ID, or two abstracts can reuse almost the same text. Pairwise comparison of 3,224,542 cleaned abstracts needs $\binom{n}{2} =$ **5,198,833,942,611** comparisons, which is not a workable batch job. Appendix A derives that count.
3. **Broad categories.** A label such as `cs.LG` or `cs.CL` covers tens of thousands of papers on different subtopics. Readers cannot see the internal structure of a category or how those subtopics grow.

arXivLens applies three course topics to this corpus:

| Course topic | Method in this project | Need it solves |
|---|---|---|
| Search engine | BM25 + MiniLM kNN on an HNSW graph + Reciprocal Rank Fusion | Find papers by keywords and by meaning |
| Finding similar items | Word 3-shingles → 128 MinHash values → 16×8 LSH banding → exact Jaccard | Find near-duplicate abstracts without all-pairs comparison |
| Clustering and dimensionality reduction | Bisecting K-Means inside eight arXiv categories, class-based TF-IDF, UMAP | Discover and browse subtopics |

The heavy stages are batch jobs over the full metadata set. Interactive queries run on Elasticsearch, which indexes all 3,224,542 papers with BM25 and an HNSW vector graph, behind a FastAPI service. The website searches the **clustered set**: **560,865** papers whose primary category is one of `cs.CV`, `cs.LG`, `cs.CL`, `cs.AI`, `cs.CR`, `stat.ME`, `stat.ML`, or `cs.DS`. Those papers already have a subtopic assignment. A public demo on AWS Lambda serves the same clustered set so it can be tried in a browser; it is a delivery convenience, not part of the methodology.

| Big Data characteristic | In this project |
|---|---|
| Volume | 3.22 million papers; about 2.7 GB of raw Parquet; 5.1 GB of 384-d embeddings |
| Velocity | A new metadata snapshot can be fed through the same batch pipeline |
| Variety / complexity | Unstructured abstracts and titles; similarity between millions of documents; 384-dimensional vectors |

---

## 2. Scope

### In scope

- Spark batch processing: profile, clean, year, primary category, Parquet.
- Near-duplicate pipeline on the full cleaned set.
- MiniLM embeddings of title + abstract for every cleaned paper.
- Subtopics, keywords, representative papers, UMAP maps, and yearly trends inside eight categories.
- Hybrid search, paper detail, related papers, and near-duplicate lookup.
- Question answering that cites retrieved papers.
- Validation of counts, LSH pairs, planted copies, search latency, subtopic names, and Ask retrieval.
- A local website (Streamlit + FastAPI + Elasticsearch, Docker Compose) for the methodology.
- A public cloud demo on AWS (Amplify + Lambda) for the clustered set, so the system can be tried without Docker.

### Out of scope

- Comparison of alternative algorithms or a research benchmark.
- Full-text PDFs. The unit of analysis is metadata: title, abstract, authors, categories, and version dates.
- Model training or fine-tuning. The system uses a pretrained embedding model and an LLM API.
- User accounts and production hardening.

---

## 3. Data

### 3.1 Source and why this snapshot

**Source.** Hugging Face Parquet snapshot `librarian-bots/arxiv-metadata-snapshot`, 11 Parquet files, **2,700,966,734** bytes, **3,224,635** rows.

**Why this source.** The files are already columnar Parquet, so Spark can read selected columns without parsing 3.2 million JSON lines. The snapshot is a complete metadata dump of arXiv, which matches the course requirement to process a large real collection. Metadata is enough for search, near-duplicate detection on abstracts, and subtopic clustering. Full text would add about a terabyte of PDFs and is left as a link from each paper page.

**Unit of analysis.** One cleaned paper: title, abstract, authors, categories, versions, and display fields such as comments, DOI, and submitter.

### 3.2 Fields used

| Field | Role |
|---|---|
| `id` | Primary key and link to `https://arxiv.org/abs/{id}` |
| `title`, `abstract` | Display, search, embeddings, shingles |
| `authors` | Search and result display |
| `categories` | Filters; first label becomes `primary_category` |
| `versions` | Year of the first version, used for trends |
| `comments`, `doi`, `submitter`, `journal-ref`, `license` | Paper detail |

### 3.3 Profile before cleaning

Spark profiled the raw snapshot in **47.28 s** before any transformation.

| Check | Result |
|---|---|
| Raw papers | 3,224,635 |
| Distinct IDs | 3,224,542 |
| Duplicate ID rows | 93 |
| Empty titles / abstracts | 0 / 0 |
| Missing v1 year / primary category | 0 / 0 |
| Year span (v1) | 1986–2026 |
| Papers with v1 in 2024 / 2025 / 2026 | 243,690 / 284,162 / 301,662 |
| Primary categories | 171 |
| CS primary categories with ≥ 1,000 papers | 36, totaling 841,935 papers |

Largest primary categories: `cs.CV` 164,665 · `cs.LG` 149,719 · `hep-ph` 145,723 · `quant-ph` 138,883 · `hep-th` 115,380 · `cs.CL` 90,663.

**Why profile first.** The eight clustering categories were chosen after the counts were known. A category needs enough papers to support several subtopics. The chosen set covers vision, machine learning, language, general AI, security, statistical methodology, statistical machine learning, and algorithms:

| Category | Meaning | Primary papers |
|---|---|---:|
| `cs.CV` | Computer Vision and Pattern Recognition | 164,665 |
| `cs.LG` | Machine Learning | 149,719 |
| `cs.CL` | Computation and Language | 90,663 |
| `cs.AI` | Artificial Intelligence | 49,657 |
| `cs.CR` | Cryptography and Security | 36,882 |
| `stat.ME` | Statistics methodology | 27,641 |
| `stat.ML` | Statistics machine learning | 22,142 |
| `cs.DS` | Data Structures and Algorithms | 19,496 |

### 3.4 Cleaning

Spark reads the raw Parquet as a DataFrame, applies column transformations, and writes `papers_clean.parquet`. Runtime: **834.58 s**. Output: **3,224,542** papers.

The Spark operators used here are:

- `withColumn` for whitespace collapse, LaTeX stripping, `year`, and `primary_category`
- `filter` to drop incomplete rows
- a window `row_number` partitioned by `id` to keep one row per paper
- `write.parquet` so later jobs read a stable table

Steps:

1. Collapse line breaks and repeated whitespace in title and abstract.
2. Keep the original title and abstract for display.
3. Build `title_clean` and `abstract_clean` by removing inline math, `\cite{...}`, and LaTeX commands.
4. Set `year` from the first `versions` entry.
5. Set `primary_category` to the first label in `categories`.
6. Keep a row only when title, abstract, year, and primary category are present.
7. If an ID appears more than once, keep the row with the latest `update_date`. The snapshot had **93** extra ID rows.

**Why keep two copies of the text.** Display text should stay close to the arXiv record. Search embeddings and shingles need a version without math and citation markup, because those tokens add noise and make two copies of the same abstract look less similar.

**Why one row per ID.** Later stages join on `id`. Duplicate IDs would create duplicate search hits and duplicate MinHash signatures for the same paper.

**Why Parquet after cleaning.** Every later job reads this file. Columnar storage lets the MinHash job read `id` and `abstract` without loading authors or version history.

### 3.5 Derived artifacts

Each batch stage writes its own Parquet (or JSON) file. A later stage can be re-run without repeating earlier work.

| Artifact | Content | Produced by |
|---|---|---|
| `papers_clean.parquet` | Cleaned metadata, year, primary category | Spark clean |
| `shingles.parquet` | Sorted unique 32-bit hashes of word 3-shingles of the cleaned abstract | MinHash job |
| `minhash_sig.parquet` | 128 MinHash values per paper | MinHash job |
| `lsh_candidates.parquet` | Candidate pairs from LSH banding | LSH job |
| `dup_pairs.parquet` | Verified pairs with exact Jaccard ≥ 0.8 | LSH job |
| `dup_groups.parquet` | Connected components of verified pairs | LSH job |
| `embeddings.parquet` | 384-d MiniLM vectors of title + abstract | Embedding job |
| `subtopics.parquet` | Subtopic ID, label, keywords, year | Clustering job |
| `subtopic_meta.json` | Names, keywords, representatives, silhouettes, yearly counts | Clustering job |
| `umap_sample.parquet` | 24,000 papers with 2D coordinates | UMAP job |

---

## 4. System design

### 4.1 Design principles

The architecture separates **batch computation** from **interactive query**.

- Spark owns every stage that must touch millions of rows: profile, clean, shingles, MinHash, LSH, duplicate groups, and cluster assignment.
- Embeddings are computed in batches with the MiniLM model. The work is model inference over independent documents, so the job streams Parquet and writes vectors to a Parquet table joined on `id`.
- An index job loads every cleaned paper, its vector, duplicate group, and subtopic into Elasticsearch: an inverted index for BM25 and an int8 HNSW graph for vector search.
- A FastAPI service runs hybrid search, paper detail, related papers, duplicates, subtopics, and Ask over that index. A Streamlit website calls the API.
- For the public demo only, an export job packs the 560,865 clustered papers into compact files that AWS Lambda loads into memory behind a static Amplify site.

**Why this split.** Spark is built for scans, joins, and grouping over large tables. It is a poor fit for a user who types a query and expects a page in seconds. A search index is the opposite: the inverted index and the HNSW graph are built once, so each query touches only a few postings and a small neighbourhood of the graph. Writing Parquet at each batch stage lets a failed job resume from the last complete artifact and lets team members work on later stages while an earlier job is being checked.

### 4.2 End-to-end architecture

![End-to-end architecture](figures/architecture.png)

Figure 2. End-to-end architecture. Spark batch jobs process the full corpus and hand off Parquet artifacts joined on `id`. The methodology path (left) indexes the full corpus in Elasticsearch with BM25 and an int8 HNSW graph, served by FastAPI and Streamlit. The demo path (right) exports the 560,865 clustered papers to Lambda behind a static Amplify site so the system can be tried online. Both call Gemini only for Ask.

The rest of this report describes the methodology path. The cloud demo is summarized in sections 4.4 and 5.3.

Batch flow in words:

1. Download the snapshot and profile it with Spark.
2. Clean to one row per paper and write Parquet.
3. Independently, compute shingles/MinHash/LSH on abstracts, and MiniLM vectors of title + abstract.
4. Cluster the eight chosen categories from the embeddings.
5. Index every paper with its vector, duplicate group, and subtopic in Elasticsearch (BM25 + int8 HNSW).
6. Serve Search, Subtopics, and Ask from FastAPI over that index.
7. For the public demo only, export the clustered papers into compact files and serve them from Lambda.

### 4.3 Batch pipeline stages

![Batch pipeline and Parquet contracts](figures/batch-pipeline.png)

Figure 3. Batch pipeline. Near-duplicate detection and embeddings both start from the clean Parquet. Clustering waits for embeddings. The index job joins papers, vectors, duplicate groups, and subtopics into Elasticsearch. The export job builds the cloud demo files from the same tables.

The clean table is the shared input. Near-duplicate detection and embeddings do not depend on each other, so they can run as separate jobs. Clustering waits for embeddings. The index and export jobs both wait for clean papers, embeddings, duplicate groups, and subtopics.

### 4.4 Cloud demo request flow

The public demo exists so the system can be tried in a browser without running Docker. It reuses the batch outputs and the same ranking rules; it does not change the methodology.

![Cloud demo request flow](figures/query-flow.png)

Figure 4. Cloud demo request flow. The browser loads static pages from Amplify, then calls the Lambda Function URL. Each page uses one Lambda route, which reads the exported files from memory. Ask also calls Gemini.

The Lambda function is a container image with 3,008 MB of memory. On a cold start it loads the exported files: `papers.sqlite`, the BM25 posting list, the float16 MiniLM vectors, the MiniLM query encoder in ONNX format, duplicate pairs, and subtopic metadata. That takes about a minute; later requests on a warm Lambda reuse the loaded data. Every route works only on the 560,865 clustered papers, so Search, Subtopics, and Ask describe the same collection. The Gemini key stays in the Lambda environment and never reaches the browser.

**Why this hosting for the demo.** Idle compute cost is zero: Lambda is billed only while a request runs, and Amplify serves static files. A 41.5 GB Elasticsearch index would need an always-on server, so the demo trades HNSW for exact cosine over the smaller clustered set (section 5.3).

### 4.5 Component responsibilities

| Component | Responsibility | Why this component |
|---|---|---|
| Spark | Profile, clean, MinHash, LSH, group, cluster assignment | Scales to millions of rows; course engine for batch processing |
| GraphFrames | Duplicate groups | Connected components on the verified pair graph |
| MiniLM | Paper vectors in batch; query vectors at search time | Small English sentence model; same space for search and clustering |
| Elasticsearch | BM25 inverted index and int8 HNSW vector graph over 3,224,542 papers | One index serves keyword and vector search with the same filters |
| FastAPI | Hybrid search with RRF, paper detail, related papers, duplicates, subtopics, Ask | Thin API between the index and the website |
| Streamlit | About, Search, Subtopics, and Ask pages | Local website for the methodology |
| Export job, Lambda, Amplify | Cloud demo only: compact files, in-memory search, static pages | Lets the teacher try the system online at zero idle cost |
| Gemini API | Cited answers for Ask | Free-tier LLM; reads only the retrieved papers |

### 4.6 Spark batch engine

**Why Spark.** The corpus has 3.2 million rows. Cleaning, MinHash, LSH grouping, duplicate components, and cluster assignment all scan or join that table. A single-process loop would load the whole collection into one Python heap and would serialize the expensive shuffles. Spark keeps the work as a DataFrame or RDD plan: it reads Parquet by column, partitions the rows, and runs the same transformation on each partition. The course engine is also the right place for the lecture operations: map-style signature computation, grouping by LSH bucket, and distributed clustering.

Spark is used for batch stages only. Interactive search runs on Elasticsearch, because a user query needs a fast index lookup, not a Spark job.

![Spark processing flow](figures/spark-flow.png)

Figure 5. Spark processing flow. Profile and clean produce `papers_clean.parquet`. MinHash runs per partition. LSH uses explode, groupBy, and join. GraphFrames builds duplicate groups. Bisecting K-Means assigns subtopics after the clean table is joined to embeddings.

**Processing flow.**

1. **Read.** `spark.read.parquet` loads the 11 snapshot files as one DataFrame. The schema already contains nested `versions`, so year extraction stays inside Spark SQL.
2. **Profile.** Aggregations count rows, distinct IDs, empty text, missing year, papers per primary category, and papers per year. These counts decide the clustering scope before later jobs run.
3. **Clean.** Column expressions strip markup and derive `year` and `primary_category`. Incomplete rows are filtered. A window over `id` keeps the latest record. The result is written to Parquet.
4. **Shingles and MinHash.** The clean table is repartitioned. `mapPartitions` computes word 3-shingles and the 128-value signature for each paper. This stage is embarrassingly parallel: each paper is independent.
5. **LSH.** Each signature is exploded into 16 `(band_id, bucket, id)` rows. Spark `groupBy(band_id, bucket)` finds collisions. A self-join inside usable buckets emits candidate pairs. This is the shuffle-heavy step: papers that share a band key must meet in the same group.
6. **Verify and group.** Candidate pairs are joined back to shingle sets. A Jaccard function scores each pair. Pairs with Jaccard ≥ 0.8 become graph edges. GraphFrames connected components assign `dup_group_id`.
7. **Cluster.** Spark joins cleaned papers in the eight categories to their embedding vectors. Spark MLlib Bisecting K-Means fits the chosen k and `transform` assigns every paper in the category.

**Why Parquet between Spark jobs.** Each stage writes its own table. A later job reads only the columns it needs. MinHash reads `id` and `abstract`. LSH reads signatures and shingles. Clustering reads IDs, titles, categories, years, and vectors. That keeps each Spark plan smaller than re-reading the raw snapshot.

**Spark result on this corpus.** Profile finished in 47.28 s. Clean produced 3,224,542 papers in 834.58 s. MinHash finished in 1,092.88 s. LSH plus verification finished in 1,324.24 s. Subtopic assignment covered 560,865 papers.

---

## 5. Methodology

Each subsection follows the same pattern: goal, procedure, design choices and why they are reasonable, then the observed result.

### 5.1 Embeddings

**Goal.** Place each paper in a vector space where nearby vectors mean similar research content. Search, related papers, clustering, and UMAP all reuse this space.

**Procedure.**

1. Strip LaTeX from title and abstract and join them into one string.
2. Encode with `sentence-transformers/all-MiniLM-L6-v2`.
3. L2-normalize the 384-dimensional vector so cosine similarity is a dot product.
4. Write `id` and `embedding` to Parquet.

The finished file has **3,224,542** unique IDs, dimension **384**, **0** missing IDs, and size **5,109,751,835** bytes.

**Why MiniLM.**

| Choice | Reason |
|---|---|
| `all-MiniLM-L6-v2` | English sentence embeddings with a small model. A larger model would improve quality and would also multiply encode time and index size. |
| 384 dimensions | Enough for academic abstracts; small enough to store 3.2 million vectors and to keep the int8 HNSW vectors at about 1.24 GB. |
| Title + abstract | The title names the contribution. The abstract supplies the method and the claim. Encoding both gives search and clustering more signal than either field alone. |
| LaTeX stripping | Math and citation commands are not ordinary words. Leaving them in would pull similar papers apart when only the notation differs. |
| L2 normalization | Cosine similarity then depends on direction. MiniLM is trained for that geometry, and search can rank by a plain dot product. |
| One vector per paper | Search, related papers, and clustering share one feature table. |

**Batch encoding.** Papers are read from `papers_clean.parquet` in batches of 64. Each batch is encoded with the same MiniLM model and written to `embeddings.parquet`. The finished table is checked for 3,224,542 unique IDs, dimension 384, and no missing vectors. Search, related papers, clustering, and UMAP all join this table on `id`.

**Real-world fit.** Academic search systems also embed title and abstract so a query can match meaning when the wording differs.

### 5.2 Near-duplicate detection

**Goal.** Find abstract pairs with Jaccard similarity **≥ 0.8** without comparing all $\binom{n}{2} =$ **5,198,833,942,611** pairs. The pair count is derived in Appendix A.

The pipeline is the lecture method: shingling, MinHash, LSH banding, then exact verification.

![Near-duplicate methodology](figures/near-duplicates.png)

Figure 6. Near-duplicate methodology. Shingling and MinHash compress each abstract. LSH produces a short candidate list. Exact Jaccard and GraphFrames produce the reported pairs and groups.

#### Step 1. Shingling

Lowercase the cleaned abstract, keep alphanumeric tokens, and form word 3-shingles. Hash each shingle with CRC32 to a 32-bit integer. Store the sorted unique hashes.

Example: the tokens `secure aggregation protocol wireless` produce the shingles

- `secure aggregation protocol`
- `aggregation protocol wireless`

**Why word 3-shingles.** Abstracts are short prose, typically about 150–250 words. A 3-word window captures reused phrases and stays stable when a few words change. Character shingles of length 5–9, common for web pages, would produce many more shingles per abstract and would treat spelling noise as a larger part of the set. Word shingles match the lecture treatment of documents as sets of tokens or token windows, applied here to short academic abstracts.

**Why hash shingles.** The MinHash step works on integer IDs. A 32-bit hash keeps the shingle table compact. Collision risk is acceptable because the later verification step uses the stored hashes as the set representation and still applies an exact Jaccard test on those sets.

**Implementation.** Spark reads `id` and `abstract` from the clean Parquet, repartitions to 32 partitions, and computes shingles plus the MinHash signature in `mapPartitions`. The job finished in **1,092.88 s** for **3,224,542** papers.

#### Step 2. MinHash

Each paper receives **n = 128** MinHash values. Hash function $i$ is

$$
h_i(x) = (a_i \cdot x + b_i) \bmod p
$$

with $p = 4{,}294{,}967{,}311$, the smallest prime above $2^{32}$, and with $a_i, b_i$ drawn from a generator seeded at 42. An empty shingle set receives the constant signature $p$.

The key property:

$$
P[\mathrm{minhash}_i(A) = \mathrm{minhash}_i(B)] = J(A, B)
$$

The fraction of equal signature values is therefore an unbiased estimate of Jaccard similarity. With 128 hashes the typical error is about

$$
\frac{1}{\sqrt{128}} \approx 0.088
$$

**Why n = 128.**

- The lecture recommendation for MinHash length is on this order: large enough to rank candidate pairs, small enough to store.
- 128 values split evenly into the banding used below: $16 \times 8 = 128$.
- The signature is a shortlist device. The final decision uses exact Jaccard, so MinHash only needs to keep true near-duplicates in the candidate set with high probability.

**Why this hash family.** Linear hashes modulo a prime are the standard MinHash construction from the course. A fixed seed makes the signatures reproducible.

**Implementation.** NumPy computes all 128 hashes of a paper’s shingle array in one matrix operation: `(a[:, None] * values + b[:, None]) % p`, then a minimum over shingles. That vectorized form keeps the Spark partition loop practical at 3.2 million rows.

#### Step 3. LSH banding

Split the 128 values into **b = 16 bands of r = 8 rows**. Hash each band of 8 integers with BLAKE2b to a bucket key. Two papers become a candidate pair when they share a bucket in **at least one** band.

This is the lecture rule:

- **AND inside a band:** all 8 MinHash values of that band must match.
- **OR across bands:** one matching band is enough to create a candidate.

![LSH banding](figures/lsh-banding.png)

Figure 7. LSH banding on the signature matrix M. Each column is one paper's 128 MinHash values, cut into 16 bands of 8 rows. Within one band, each column's 8 values are hashed to a bucket. P2 and P6 (`1012.2528` and `1101.3076`, the identical-abstract pair from the examples below) land in the same bucket and become a candidate pair. P6 and P7 land in different buckets for band 1, but the other 15 bands each give them another chance.

If Jaccard similarity is $s$, the probability that two papers share one band is $s^8$. The probability that they become a candidate is

$$
P(\text{candidate} \mid s) = 1 - (1 - s^8)^{16}
$$

The approximate threshold is $(1/b)^{1/r} = (1/16)^{1/8} \approx 0.71$, just below the target 0.8.

| Jaccard $s$ | $P(\text{candidate})$ | Interpretation |
|---:|---:|---|
| 0.3 | 0.001 | Unrelated abstracts almost never collide |
| 0.5 | 0.061 | Partial overlap is usually filtered out |
| 0.7 | 0.613 | Borderline pairs are only sometimes kept |
| 0.8 | 0.947 | Most true near-duplicates become candidates |
| 0.9 | ≈ 1.000 | Near-identical abstracts are kept |

**S-curve analysis.** The ideal filter is a step: probability 0 for every pair below Jaccard 0.8 and probability 1 for every pair at or above it. Banding can only approximate that step with an S-shaped curve. The gap between the two has two parts:

- **False positives** (amber): pairs below 0.8 that still become candidates. They cost only extra work, because Step 4 recomputes exact Jaccard and drops them.
- **False negatives** (red): pairs at or above 0.8 that never share a band. They are lost for good, because nothing downstream looks at non-candidates.

![LSH S-curve analysis](figures/lsh-s-curve.png)

Figure 8. S-curve of the chosen banding (blue) against the ideal step at Jaccard 0.8 (red). The amber area is the false-positive region and the red area is the false-negative region. The dashed grey curves are two other ways to split 128 values.

Every split of the 128 values with $b \times r = 128$ gives a different curve. The table compares them. The FP and FN areas are the shaded areas in Figure 8 for each split, i.e. averaged over a uniform spread of similarities. They compare splits with each other; they are not counts of real pairs.

| $b \times r$ | Threshold $(1/b)^{1/r}$ | $P$ at 0.5 | $P$ at 0.7 | $P$ at 0.8 | $P$ at 0.9 | FP area | FN area |
|---|---:|---:|---:|---:|---:|---:|---:|
| 64 × 2 | 0.12 | 1.000 | 1.000 | 1.000 | 1.000 | 0.690 | 0.000 |
| 32 × 4 | 0.42 | 0.873 | 1.000 | 1.000 | 1.000 | 0.421 | 0.000 |
| **16 × 8 (used)** | **0.71** | **0.061** | **0.613** | **0.947** | **1.000** | **0.138** | **0.001** |
| 8 × 16 | 0.88 | 0.000 | 0.026 | 0.204 | 0.806 | 0.010 | 0.056 |
| 4 × 32 | 0.96 | 0.000 | 0.000 | 0.003 | 0.130 | 0.000 | 0.138 |

**Why b = 16 and r = 8.** The table shows the trade-off directly:

- **More, shorter bands (32 × 4, 64 × 2)** never miss a true pair, but they flood the candidate set. With 32 × 4, a pair at Jaccard 0.5 becomes a candidate 87% of the time. Over 3.2 million abstracts that means far too many pairs to verify.
- **Fewer, longer bands (8 × 16, 4 × 32)** produce almost no false positives, but they lose true pairs. With 8 × 16, about 80% of pairs at exactly 0.8 and 19% of pairs at 0.9 are never seen.
- **16 × 8** puts the threshold at 0.71, just below the 0.8 target. It keeps 94.7% of pairs at 0.8 and effectively all pairs from 0.9 up, and its false-negative area is about 40 times smaller than 8 × 16's. The false positives it lets through are cheap, because exact Jaccard in Step 4 removes them.

**Why write banding ourselves.** The job implements explode → group by `(band_id, bucket)` → pairs inside the bucket → distinct. That matches the lecture algorithm and makes `b` and `r` explicit. Spark then does the expensive grouping.

**Bucket cap.** Buckets larger than **40** papers are discarded. Those buckets are usually boilerplate, such as withdrawn-paper notices that many IDs share. The cap stopped **48** oversized buckets. **50,120** buckets with 2 to 40 papers remained usable.

**Spark pair generation.** Inside each usable bucket, the job self-joins on `(band_id, bucket)` and keeps `id_a < id_b`, then distinct. Candidate pairs: **12,095**.

**Observed false positives.** Step 4 keeps **6,309** of those 12,095 candidates, so **5,786 (47.8%)** were false positives, i.e. pairs from the amber region of Figure 8. That is the expected price of putting the threshold below 0.8, and it costs only 12,095 exact Jaccard checks instead of $5.2 \times 10^{12}$. False negatives cannot be counted from the pipeline output, because missed pairs never become candidates. The S-curve bounds them instead: at most 5.3% of pairs at exactly 0.8, and almost none from 0.85 up.

#### Step 4. Verify and group

For every candidate pair, compute exact Jaccard on the stored shingle sets:

$$
J(A, B) = \frac{|A \cap B|}{|A \cup B|}
$$

Keep pairs with **J ≥ 0.8**. Verified pairs: **6,309**.

Verified pairs form an undirected graph. GraphFrames connected components assign `dup_group_id`. Result: **4,222** groups covering **8,913** papers. LSH plus verification runtime: **1,324.24 s**.

**Why exact Jaccard after LSH.** MinHash and banding are approximate. A shared band can still join two papers whose true Jaccard is below 0.8. Verification removes those false positives.

**Why groups.** A chain A–B and B–C is one near-duplicate cluster even if A and C were not both generated as a pair. Connected components give the website one group per paper.

**Why this overall method.** Pairwise comparison of 3.2 million abstracts is not feasible. MinHash plus LSH turns the problem into one pass over signatures plus grouping inside buckets. Candidate pairs are only **2.33 × 10⁻⁹** of all pairs.

**App behaviour.** Search keeps near-duplicate papers visible, because a near-duplicate pair is itself a finding. Paper detail lists the matching IDs and Jaccard scores. The website shows a pair only when both papers are in the clustered set: **561** such pairs.

#### Detected near-duplicate papers

The pipeline reported **6,309** verified pairs and **4,222** groups covering **8,913** papers. The examples below are real outputs of that pipeline.

True near-duplicates, where titles also match. **Abstract J** is the verified word 3-shingle Jaccard from the pipeline. **Title J** is the Jaccard of the two titles as lowercase word sets; the pipeline never uses titles, so it is shown only to confirm the match. In six of the eight rows the titles are identical (ignoring capitalisation); the two that differ have the added words in **bold**.

| # | arXiv IDs | Category | Full title | Title J | Abstract J | What differs between the records |
|---:|---|---|---|---:|---:|---|
| 1 | `1012.2528`<br>`1101.3076` | `cs.CR` | A Secure Aggregation Protocol for Wireless Sensor Networks <br><br> vs <br><br> A **Robust and** Secure Aggregation Protocol for Wireless Sensor Networks | 0.80 | 1.000 | Title adds two words. Abstract is word-for-word identical. Same author, two conferences (WPMC 2007, DELTA 2011). |
| 2 | `astro-ph/0108099`<br>`astro-ph/0109037`<br>`astro-ph/0210434` | `astro-ph` | Gamma-Ray Bursts as a Probe of Cosmology *(same for all three)* | 1.00 | 1.000 | Same one-sentence abstract posted three times for three conference proceedings. |
| 3 | `1001.2196`<br>`1005.2919` | `math.RA` | Three-Dimensional Manifolds, Skew-Gorenstein Rings and their Cohomology *(same)* | 1.00 | 1.000 | Same abstract; the second record is the corrected journal version. |
| 4 | `nucl-th/0304080`<br>`nucl-th/0310074` | `nucl-th` | Hadrons in Nuclei *(same)* | 1.00 | 0.949 | One word differs ("virtual photon" vs "photon"). Same talk given at two workshops. |
| 5 | `astro-ph/0204237`<br>`astro-ph/0204263` | `astro-ph` | Discovery of X-rays from Venus with Chandra <br><br> vs <br><br> **The** discovery of X-rays from Venus with Chandra | 0.89 | 0.943 | Title adds "The". Abstract has spelling edits only ("Fluorescent"/"Fluorescence", "CO_2"/"CO2"). Journal paper plus its proceedings companion. |
| 6 | `0907.3934`<br>`0911.4800` | `cond-mat.stat-mech` | Variational Formulation for the KPZ and Related Kinetic Equations *(same)* | 1.00 | 1.000 | Identical title and abstract posted twice with different journal-reference formatting. |
| 7 | `astro-ph/9809295`<br>`astro-ph/9810060` | `astro-ph` | The Ultraviolet Luminosity Density of the Universe from Photometric Redshifts of Galaxies in the Hubble Deep Field *(same)* | 1.00 | 0.930 | Only the last sentence changes (peak "beyond z~>5" vs "beyond z>2"). Proceedings version vs ApJ Letters version. |
| 8 | `1108.2673`<br>`1109.6384` | `astro-ph.SR` | The Incidence of Magnetic Fields in Massive Stars: An Overview of the MiMeS Survey Component *(same, capitalisation differs)* | 1.00 | 0.962 | One word differs ("discovered" vs "detected"). Two conference proceedings. |

Row 1 is the website example: paper detail for `1012.2528` lists `1101.3076` with Jaccard 1.0. Its titles differ, but the abstracts are identical, so the abstract-based method still catches it. Row 2 is the resubmission pattern the method targets: three IDs with one title and identical shingle sets. Rows 4–8 show that small wording edits keep Abstract J above the 0.8 threshold.

Some groups meet Jaccard ≥ 0.8 because the abstracts share boilerplate, even when titles differ:

| Group | Size | Shared abstract pattern |
|---|---:|---|
| withdrawn notices | 7 to 29 | “This paper has been withdrawn by the author...” |
| isotope-discovery series | 14 | same discovery-note template, different element names in the title |
| HL-LHC design-report chapters | 16 | same opening paragraph across chapters |
| climate-proxy discussion notes | 14 | discussion papers for the same target article |

Those groups are still valid under the 0.8 rule. They show that near-duplicate detection on abstracts finds both rewritten copies of one paper and reused abstract templates.

**Real-world fit.** Shingling, MinHash, and LSH are the standard approach to near-duplicate detection at web scale, including crawler deduplication and cleaning of large text collections.

### 5.3 Hybrid search

**Goal.** Rank papers by keywords and by meaning over the full cleaned corpus, then apply category, subtopic, and year filters.

The method runs in Elasticsearch 8.15 over one index of all **3,224,542** cleaned papers. Each search runs two rankings, keyword BM25 and MiniLM nearest-neighbour search on an **HNSW** graph, and fuses them with Reciprocal Rank Fusion.

![Hybrid search ranking](figures/hybrid-search.png)

Figure 9. Hybrid search ranking in Elasticsearch. BM25 over the inverted index and approximate MiniLM kNN over an int8 HNSW graph produce two ranked lists under the same filters. Reciprocal Rank Fusion combines the ranks.

#### Step 1. Build one index for both rankings

Job `06_index_elasticsearch.py` streams `papers_clean.parquet` and `embeddings.parquet` row by row, checks that the IDs match, and adds `dup_group_id` and the subtopic fields. Each paper becomes one document:

| Field | Mapping | Used by |
|---|---|---|
| `title`, `abstract` | `text`, `english` analyzer | BM25 |
| `authors` | `text`, standard analyzer | BM25 |
| `primary_category`, `year`, `subtopic_id`, `subtopic_label` | keyword / integer | filters |
| `dup_group_id` | long | duplicate lookup |
| `embedding` | `dense_vector`, 384 dims, cosine, `int8_hnsw`, `m = 16`, `ef_construction = 100` | kNN |

The bulk load uses one shard, no replicas, and refresh turned off, then turns refresh back on at the end. Result: **3,224,542** documents, **41.5 GB** on disk.

**Why one index.** Both rankings see the same documents, IDs, and filters. RRF can then fuse the two lists by `id` with no join step.

#### Step 2. Keyword ranking with BM25

The query is a `multi_match` of type `best_fields` over `title^3`, `abstract`, and `authors`. Elasticsearch scores each field with BM25 at its default settings **k1 = 1.2** and **b = 0.75**:

$$
\mathrm{score}_f(d) = \sum_{t \in q} \mathrm{IDF}(t) \cdot \frac{tf_{t,d}\,(k_1 + 1)}{tf_{t,d} + k_1\left(1 - b + b\,\frac{|d_f|}{\mathrm{avgdl}_f}\right)}, \qquad \mathrm{IDF}(t) = \ln\left(1 + \frac{N - df_t + 0.5}{df_t + 0.5}\right)
$$

Here $tf_{t,d}$ is how often query term $t$ appears in field $f$ of paper $d$, $df_t$ is the number of papers containing $t$, $N$ is the number of papers, $|d_f|$ is the field length, and $\mathrm{avgdl}_f$ is the average length of that field. $k_1$ limits how much repeated terms add, and $b$ sets how strongly long fields are penalized. `best_fields` keeps the highest field score, and the title score is multiplied by 3 first.

**Why BM25.** BM25 is the standard lexical ranker. It rewards rare query terms and penalizes very long documents. Boosting the title reflects that a title is a short, high-signal field: a match there is usually more precise than the same match buried in an abstract.

**Why the English analyzer.** It lowercases, drops stop words, and stems, so `unlearning` and `unlearned` both reduce to `unlearn` and match each other.

#### Step 3. Vector ranking with HNSW

The query is cleaned the same way as a paper title and encoded with the same MiniLM model. Elasticsearch then searches the HNSW graph for the `k` closest paper vectors by cosine similarity.

**How HNSW works.** HNSW (Hierarchical Navigable Small World) is a layered proximity graph.

1. **Build.** Each vector is inserted as a node and linked to up to `m = 16` close neighbours (twice that on the bottom layer). A random few nodes also appear on higher, sparser layers that hold long-range links. While inserting, the builder keeps `ef_construction = 100` candidates, so each node gets good neighbours.
2. **Search.** The query enters at the top layer and moves greedily to the closest node, then drops one layer and repeats. On the bottom layer it runs a best-first search that keeps `num_candidates` nodes and returns the best `k`.
3. **Compress.** `int8_hnsw` stores each of the 384 dimensions in one byte instead of four. That shrinks the vectors the graph reads from about 4.95 GB (float32) to about 1.24 GB for 3.2 million papers.

The search API asks for `k = max(3 × size, 30)` with `num_candidates = max(100, 5 × k)`. For a 10-result page that is `k = 30` and `num_candidates = 150`.

**Why HNSW instead of exact search.** Exact search compares the query with every vector: 3,224,542 × 384 ≈ 1.24 billion multiply-adds and a scan of the whole vector store for every query. HNSW visits only a small neighbourhood of the graph, and its cost grows roughly with log N instead of N. That is what lets one Elasticsearch container (5 GB memory limit, 2 GB Java heap) answer vector queries over the full corpus. The approximation can miss some true neighbours, so `num_candidates` is set to 5 × k to widen the search, and the BM25 list covers papers the vector list misses.

**Why int8.** Speed depends on the graph's vectors staying in memory. One byte per dimension cuts that footprint by 4× with a small loss in cosine precision, which matters less here because RRF uses only ranks.

**Why filters inside kNN.** The category, subtopic, and year filters are passed into the kNN query, so Elasticsearch applies them during the graph search. All `k` results then satisfy the filters. Filtering afterwards could leave a page with fewer results than requested.

**Why the same MiniLM model.** The query and the documents must live in one vector space. A different query encoder would make neighbour search meaningless.

| Parameter | Value | Reason |
|---|---|---|
| `m` | 16 | Elasticsearch default; enough links per node for 384-d text vectors |
| `ef_construction` | 100 | Elasticsearch default; better graph quality for a one-time build cost |
| Vector type | `int8_hnsw` | 4× smaller vectors so the graph stays in memory |
| Similarity | cosine | Same measure MiniLM was trained for, and the same one used in clustering |
| `k` | max(3 × size, 30) | Same depth as the BM25 list, so RRF fuses lists of equal length |
| `num_candidates` | max(100, 5 × k) | Wider beam to reduce missed neighbours |

#### Step 4. Fuse with RRF

Reciprocal Rank Fusion:

$$
\mathrm{score}(d) = \sum_i \frac{1}{60 + \mathrm{rank}_i(d)}
$$

The FastAPI service takes the top `max(size * 3, 30)` papers from BM25 and from HNSW, fuses the two lists, and returns the top `size` papers. Rank starts at 1. The constant 60 is the standard RRF constant: it down-weights very deep ranks without requiring score calibration.

**Why RRF.** BM25 scores and cosine scores live on different scales. Adding them would need a tuning step that this course project does not treat as a research comparison. RRF uses ranks only, so the two lists can be combined with one fixed formula.

**Why hybrid search.** BM25 keeps exact names, model names, and acronyms. Vector search recovers paraphrases. Each list covers a weakness of the other. Academic search tools also combine lexical matching with learned relevance.

#### Filters, related papers, and duplicates

Filters: primary category, subtopic, and year. They are Elasticsearch `filter` clauses, applied to the BM25 query and inside the kNN query. The website routes also add `subtopic_id exists`, so Search, Subtopics, and Ask describe the same 560,865 clustered papers. The index itself keeps all 3,224,542 papers.

Related papers: an HNSW kNN query with the paper's own stored vector, filtered to the same primary category and subtopic (`k = size + 1`, `num_candidates = 80`), dropping the paper itself. That restriction keeps "related" inside the browse hierarchy the clustering stage already built.

Duplicates: a lookup in the verified pairs and `dup_group_id` from section 5.2, not a second LSH run at query time. Batch detection happens once; search only reads the result.

#### Cloud demo variant

The public demo site runs a lighter copy of the same ranking on AWS Lambda, so the teacher can try the system without Docker. It covers only the 560,865 clustered papers. Because no search server runs there, Lambda replaces the two Elasticsearch rankings with in-memory versions: BM25 over an exported posting list (title words counted three times, no stemming), and exact cosine over float16 vectors with the query encoded by MiniLM in ONNX. RRF, filters, related papers, and duplicates follow the same rules. The demo is a delivery choice for that environment; it does not change the methodology above.

### 5.4 Subtopics

**Goal.** Inside each chosen arXiv category, find subtopics, name them, show representative papers, draw a 2D map, and count papers per year.

The job runs five steps for each category:

1. **Pick the papers and features:** primary-category papers, MiniLM vectors.
2. **Choose k:** silhouette over k = 5…30 on an 8,000-paper sample.
3. **Fit and assign:** Bisecting K-Means on 20,000 papers, then label every paper.
4. **Describe each subtopic:** keywords, a name, five representative papers.
5. **Map and trends:** a UMAP sample for the 2D map, and paper counts per year.

![Subtopic discovery inside one category](figures/subtopics.png)

Figure 10. Subtopic discovery inside one category. The job chooses k, fits Bisecting K-Means, assigns every paper, then writes keywords, names, a UMAP sample, and yearly counts.

#### Step 1. Papers and features

**What.** Cluster each paper only in its primary category. A paper listed as `cs.LG cs.AI` is clustered in `cs.LG` only. Eight categories are used, each with at least 19,000 papers. The features are the same 384-dimensional MiniLM vectors used by search.

**Why inside categories.** arXiv categories are already curated by authors and moderators. Subtopics inside `cs.LG` or `cs.CV` are easier to name and explain than clusters over the whole corpus, where a vision paper and a high-energy physics paper would compete in one model. The website hierarchy then becomes category → subtopic, which matches how readers browse arXiv.

**Why MiniLM vectors.** Two papers on graph neural networks can share few title words and still sit close in embedding space. Bag-of-words clustering would split them by vocabulary. Reusing the search vectors also means the browse view and the search view describe one geometry.

#### Step 2. Choose k

**What.** For each category:

1. Draw a sample of up to **8,000** papers.
2. For each k from **5** to **30**, fit Bisecting K-Means on the sample.
3. Score each k with cosine silhouette.
4. Keep the k with the highest score.

Figure 11 shows this for `cs.DS`: the score rises to a peak at **k = 9**, then declines. Figure 12 is a supporting elbow view on the same 8,000-paper sample.

![Choosing k for cs.DS](figures/k-selection-csds.png)

Figure 11. Cosine silhouette by k for `cs.DS` on an 8,000-paper sample. The score peaks at k = 9, then declines. Production k is this maximum.

![Elbow for cs.DS: WCSS by k](figures/k-selection-csds-wcss.png)

Figure 12. Supporting elbow view: WCSS (inertia) by k for the same 8,000-paper `cs.DS` sample, k = 2…30. The knee is near k = 10, close to the silhouette choice k = 9 (green ring).

**Result for all categories.**

| Category | Papers | Chosen k | Best silhouette |
|---|---:|---:|---:|
| `cs.CV` | 164,665 | 5 | 0.0491 |
| `cs.LG` | 149,719 | 5 | 0.0506 |
| `cs.CL` | 90,663 | 5 | 0.0409 |
| `cs.AI` | 49,657 | 5 | 0.0400 |
| `cs.CR` | 36,882 | 7 | 0.0736 |
| `stat.ME` | 27,641 | 6 | 0.0443 |
| `stat.ML` | 22,142 | 6 | 0.0595 |
| `cs.DS` | 19,496 | 9 | 0.0471 |

**Reading the result.**

- The four large CS categories peak at k = 5, the floor of the search range. MiniLM neighbourhoods in these broad fields overlap, so coarser partitions score better.
- `cs.CR` and `cs.DS` peak higher (7 and 9). That fits security and algorithms having more distinct method families.
- All scores sit around 0.04–0.07, which is low. The clusters are coarse partitions of overlapping research areas, not cleanly separated groups. They are still useful for browsing when the name, keywords, and representative papers are shown together (Step 4).

**Why silhouette instead of an elbow.** The classic elbow plot tracks within-cluster sum of squares (WCSS, or inertia). WCSS always falls as k grows, so someone has to judge where the bend is. Silhouette has a direct rule: take the maximum. It is also computed with cosine distance, which matches the normalized MiniLM vectors, while WCSS is Euclidean squared error.

**Why a sample of 8,000.** Silhouette compares each point with its own cluster and the nearest other cluster, so its cost grows with the square of the number of papers. Running it for 26 values of k on 164,665 papers would dominate the job. 8,000 papers are enough to tell which k separates a category best.

**Why k starts at 5 and stops at 30.** A category with tens of thousands of papers needs several named groups for browsing. k = 2 or 3 would only repeat the coarse split the arXiv category already gives. The upper bound of 30 keeps the search finite.

#### Step 3. Fit and assign with Bisecting K-Means

**What.** Spark MLlib Bisecting K-Means fits the chosen k with seed 42 on up to **20,000** papers of the category. Spark `transform` then assigns every paper in the category to its nearest centre. Bisecting K-Means starts with one cluster and keeps splitting one cluster into two until there are k.

**Result.** **560,865** papers assigned across the eight categories. Runtime, including keywords and maps: **790.35 s**.

**Why Bisecting K-Means.**

- Each split is a 2-way K-Means on one cluster, so the result depends less on the random starting centres than a full k-way K-Means.
- Each step splits only one cluster, so fitting costs less than a full k-way K-Means pass. This matters because k is searched over 5…30.
- Splitting the largest cluster first tends to give more even cluster sizes, which suits browsing.
- It is in Spark MLlib, so assigning 164,665 vectors stays inside the course processing engine.

Only the final leaf clusters are kept. The split tree is not used, so subtopics are a flat partition under each category.

**Why fit on 20,000, then assign everyone.** Fitting on all 164,665 vectors of 384 dimensions is the expensive part. A 20,000-paper fit is enough to place the centres. Assignment is cheap, so every paper in the category still gets a subtopic.

#### Step 4. Describe each subtopic

Each subtopic gets three things so a reader can understand and check it:

**Keywords.** Treat each subtopic as one document made of its cleaned titles. Class-based TF-IDF (c-TF-IDF) ranks 1- to 4-word phrases that are common in this subtopic and rare in the other subtopics of the same category. English stop words and academic filler such as `paper`, `propose`, `method`, and `approach` are removed. Longer phrases get a boost, and a phrase must appear in enough titles of the subtopic to count. The top 8 are stored.

- *Why c-TF-IDF:* ordinary TF-IDF would rank words common in academic titles everywhere, such as `learning`. c-TF-IDF compares the subtopics of one category with each other, so `federated` wins in one `cs.LG` cluster and `graph` in another.
- *Why titles:* titles are shorter and more specific than abstracts, so the keywords stay easy to check.

**Name.** Names are built from the keywords, without an LLM. The job takes the most distinctive keyword phrase, extends it when a longer keyword starts with the same words, and skips generic names such as `Deep Learning`. If two subtopics would get the same name, the next keyword is used instead.

**Representative papers.** The five papers closest to the subtopic centre by cosine similarity. A reader can open them and judge whether the name fits.

**Result: stored names.**

| Category | Subtopic names |
|---|---|
| `cs.CV` | Image Analysis; Object Detection; Multi View; Vision Language Models; Video Generation |
| `cs.LG` | Deep Reinforcement Learning; Federated Learning; Deep Neural Networks; Graph Neural Networks; Anomaly Detection |
| `cs.CL` | Social Media; Word Embeddings; Low Resource; Mathematical Reasoning; Retrieval Augmented Generation |
| `cs.AI` | Bayesian Networks; Monte Carlo; Vision Language Models; Agentic Reinforcement Learning; LLM Agents |
| `cs.CR` | Public Key; Smart Contracts; Differentially Private; Indirect Prompt Injection; Cyber Security; Backdoor Attacks; Network Intrusion Detection |
| `stat.ME` | Treatment Effects; Dynamic Treatment Regimes; Quantile Regression; High Dimensional Time Series; Dimension Reduction; Bayesian Inference |
| `stat.ML` | Bayesian Optimization; Low Rank Matrix; Spectral Clustering; Random Forest; Deep Neural Networks; Convolutional Neural Networks |
| `cs.DS` | Dynamic Graph; Feedback Vertex Set; Disjoint Paths; Maximum Matching; Low Rank Approximation; Online Matching; Submodular Maximization; String Matching; Data Structures |

A short name can hide a broad cluster. For example, the keywords of `cs.LG` / Federated Learning also include bandits and Bayesian optimization.

#### Step 5. Map and trends

**Map.** Running UMAP on all 560,865 papers would be slow and isn't needed for a browse map. The job samples **3,000** papers per category (**24,000** in total) and for each sample:

1. L2-normalizes the MiniLM vectors.
2. Reduces them to **40** dimensions with PCA.
3. Projects to 2D with unsupervised UMAP: `n_neighbors = 40`, `min_dist = 0.25`, `spread = 1.2`, Euclidean metric, seed 42.

- *Why PCA first:* it drops low-variance directions, which makes the UMAP input smaller and the layout more stable.
- *Why UMAP:* it keeps local neighbourhoods in 2D, the usual course tool for viewing high-dimensional points.
- *Why unsupervised:* the layout comes from the embeddings alone. Colours come from the subtopics assigned in Step 3, so the map shows whether nearby points share a label.
- *Why these settings:* `n_neighbors = 40` and `min_dist = 0.25` favour a readable overall layout over tight local packing.

**Trends.** Count papers per subtopic per year, using the year of the first version (v1). The Subtopics page plots these counts so a reader can spot growing areas.

**Real-world fit.** Digital libraries use topic maps and trend views so readers can browse a field and see which areas are growing.

### 5.5 Question answering

**Goal.** Answer a question from retrieved papers, with citations a reader can open.

**Procedure.**

1. Hybrid-search the clustered set and take the top 6 papers.
2. If no Gemini key is set, return those papers as citations.
3. Otherwise send the question, titles, and abstracts to the Gemini Developer API free tier (`gemini-2.5-flash`).
4. The prompt asks for 3 to 6 short bullets that use only those papers, cite IDs in square brackets, and say so when the papers do not support an answer.

**Why retrieve first.** The model is a reader of a short evidence pack. Retrieval keeps the answer tied to papers that the search methodology already ranked. Citations let a reader check the claim.

**Real-world fit.** A research assistant that cites retrieved papers is more useful than an uncited summary.

### 5.6 Website

The website has four pages (Streamlit locally; the same pages as a static Amplify site in the cloud demo):

| Page | What it shows |
|---|---|
| About | What the site does, clustered-set counts, and API status |
| Search | Hybrid results with category, subtopic, and year filters; paper detail with near-duplicates and related papers |
| Subtopics | Treemap of subtopics, UMAP map with a year slider, yearly trends, keywords, representative papers |
| Ask | Gemini answer with clickable citations |

Default search years are **1991–2026**. The snapshot itself starts in 1986.

---

## 6. Why these design choices, in one table

| Decision | Choice | Why it is reasonable for this corpus |
|---|---|---|
| Data unit | Metadata, not PDFs | 3.2 million abstracts already support the three course topics; PDFs would dominate storage and parsing |
| Storage between stages | Parquet | Columnar, compressed, readable by Spark, PyArrow, and the export job |
| Batch engine | Spark | Course tool; scans and joins over millions of rows |
| Near-duplicate method | Shingles → MinHash → LSH → exact Jaccard | Course method; candidate set is tiny compared with all pairs |
| Shingle type | Word 3-grams | Abstracts are short; phrases are the right unit |
| Signature length | 128 | Error about 0.09; splits into 16 × 8 |
| LSH shape | 16 bands × 8 rows | Threshold ≈ 0.71, just below 0.8; P(candidate \| 0.8) ≈ 0.947 |
| Bucket cap | 40 | Stops boilerplate buckets from generating huge pair lists |
| Embedding model | MiniLM 384-d | Feasible at 3.2 million papers; shared by search and clustering |
| Lexical ranker | BM25, title words × 3 | Standard IR ranking; titles are high-signal |
| Vector search | MiniLM kNN on an int8 HNSW graph (m = 16, ef_construction = 100) | Sub-linear search over 3.2 million vectors; int8 keeps the graph in memory |
| Search engine | Elasticsearch, one index for BM25 and HNSW | Same documents and filters for both rankings; fusion by id |
| Fusion | RRF with k = 60 | No shared score scale required |
| Cluster algorithm | Bisecting K-Means per category | Stable, cheaper fits and more even cluster sizes; Spark MLlib; flat subtopics under each category |
| k selection | Cosine silhouette max on $k \in [5, 30]$, 8,000-paper sample | Matches MiniLM cosine geometry; repeatable; browsing floor avoids trivial 2–3 way splits. WCSS knee on `cs.DS` lands near the same k |
| Cluster fit | Sample fit, full assignment | Keeps the job feasible and still labels every paper |
| Keywords | Class-based TF-IDF on titles | Names stay checkable; category-internal contrast |
| 2D map | PCA 40 + UMAP on 3,000 papers/category | Visualization of high-dimensional points without projecting the whole corpus |
| Website scope | 560,865 clustered papers | Search, subtopics, and Ask describe one collection |
| Public demo | Amplify + Lambda, exact cosine on the clustered set | Lets the teacher try the system online; zero idle cost; not part of the methodology |

---

## 7. Validation

These checks show that each component behaves as specified. They are correctness and sanity checks.

### 7.1 Pipeline

| Job | Papers in | Papers out | Runtime |
|---|---:|---:|---:|
| Spark profile | 3,224,635 | 3,224,635 | 47.28 s |
| Spark clean | 3,224,635 | 3,224,542 | 834.58 s |
| MinHash | 3,224,542 | 3,224,542 | 1,092.88 s |
| LSH + Jaccard verify | 3,224,542 | 6,309 pairs | 1,324.24 s |
| Embeddings | 3,224,542 | 3,224,542 | full corpus encoded |
| Subtopics | 560,865 | 560,865 | 790.35 s |

Clean dropped **93** duplicate ID rows. Embeddings: 3,224,542 unique IDs, dimension 384, 0 missing IDs.

### 7.2 LSH

| Check | Result |
|---|---|
| Usable buckets | 50,120 |
| Capped buckets | 48 |
| Candidate pairs | 12,095 |
| Verified pairs, Jaccard ≥ 0.8 | 6,309 |
| Duplicate groups | 4,222, covering 8,913 papers |
| Candidate pairs / all pairs | 2.33 × 10⁻⁹ |
| Planted edited copies found by LSH | 96 / 100 |
| Planted copies with Jaccard ≥ 0.8 | 86 / 100 |
| Clustered-set pairs shown on the website | 561 |

Planted copies were made by editing 100 abstracts: change one token, delete one token, and append a word. LSH recovered 96 of those edited copies as candidates. 86 still had Jaccard ≥ 0.8 after the edit; the other 14 fell below the verification threshold, which is the correct behaviour of the 0.8 rule.

A manual review of 50 groups found true near-duplicates. Section 5.2 lists paper IDs, titles, and Jaccard scores, including `1012.2528` / `1101.3076` with Jaccard **1.0** in `cs.CR`. Some high-Jaccard groups share boilerplate abstracts, especially withdrawn-paper notices. Those groups still meet the 0.8 rule and are recorded as boilerplate.

Review labels on the 50 groups:

| Review label | Groups |
|---|---:|
| Same or near-identical titles | 7 |
| Titles share most tokens | 17 |
| Titles overlap on the same topic | 10 |
| Titles differ; abstracts inspected | 16 |

### 7.3 Search

Twenty realistic queries ran against the Elasticsearch index of all 3,224,542 papers with BM25 + HNSW + RRF. All 20 returned five on-topic top titles, including papers outside the clustered categories such as `astro-ph/0405479` for `dark matter detection`. Median latency was **511 ms** and the maximum **3,105 ms** on the first `transformer attention` pass. Cloud demo latency was not measured; the first demo request after idle takes about a minute while Lambda loads the export. Query `machine unlearning` with category `cs.LG` returns machine-unlearning papers. The near-duplicate pair `1012.2528` / `1101.3076` appears in `cs.CR` search.

### 7.4 Subtopics

Silhouettes and names are listed in section 5.4. The website Subtopics page loads the treemap, UMAP map, year slider, trend chart, and keywords.

### 7.5 Q&A

Twenty retrieval questions each returned supporting papers. With the Gemini free-tier key set, Ask returns a cited answer. Example: “What is machine unlearning?” cites survey papers such as `2306.03558` and `2209.00939`.

### 7.6 Click path

This path uses the public cloud demo so it can be followed in a browser; the same steps work on the local Streamlit site.

1. Open https://main.d308dqxb724cr5.amplifyapp.com/ and check About: API ok and 560,865 papers.
2. Search `machine unlearning` in `cs.LG`.
3. Open a paper, then related papers and duplicates.
4. Search `secure aggregation protocol wireless sensor` in `cs.CR` and open `1012.2528`.
5. Open Subtopics for `cs.CV` or `cs.LG`.
6. Ask `What is machine unlearning?`

---

## 8. What the system covers

**Batch methodology, full corpus.**

- Profile and clean: 3,224,542 papers
- Near-duplicates: 6,309 verified pairs, 4,222 groups
- Embeddings: 3,224,542 MiniLM vectors

**Interactive explorer, clustered set.**

- 560,865 papers
- eight categories with 48 named subtopics
- years 1991–2026
- hybrid search, paper detail, related papers, and clustered near-duplicates
- Gemini Ask with citations

---

## 9. Limits

- Metadata only. Full text is opened on arXiv.
- English MiniLM embeddings.
- LSH can group boilerplate abstracts as well as rewritten copies of the same work.
- The bucket cap drops oversized boilerplate buckets, so some identical withdrawn-paper abstracts are left out of the candidate set.
- MinHash and LSH are approximate. Planted-copy recall was 96 / 100 at the candidate stage.
- Subtopic silhouettes are low. Large CS categories peak at the k = 5 search floor; names should be read with the keywords and representative papers.
- Clustering fits centres on a sample, then assigns every paper.
- The UMAP map is a sample, not a projection of every clustered paper.
- Gemini answers depend on the free-tier key and on the retrieved papers.
- The website covers only the 560,865 clustered papers, not the full cleaned corpus.
- HNSW is approximate: it can miss some true nearest neighbours. `num_candidates = 5 × k` and the BM25 list reduce that risk; recall against exact search was not measured.
- The cloud demo covers only the clustered set, does not stem BM25 tokens, and takes about a minute on the first request after idle while Lambda loads the export.

---

## 10. Conclusion

arXivLens treats 3.2 million arXiv records as a batch data-processing problem and then as an interactive search problem.

The methodology follows the course:

1. Clean and structure the corpus with Spark, and keep each stage as Parquet.
2. Find near-duplicates with shingling, MinHash, and LSH banding, then verify with exact Jaccard.
3. Rank papers with BM25 and MiniLM kNN on an int8 HNSW graph in Elasticsearch, fused by RRF.
4. Cluster inside arXiv categories with Bisecting K-Means, name the clusters with class-based TF-IDF, and show a UMAP sample.

Each major parameter has a scale reason: 128 MinHash values, 16 × 8 banding, Jaccard 0.8, MiniLM 384-d vectors, silhouette-chosen k, and a website restricted to papers that have a subtopic. Validation shows that LSH recovers 96 of 100 planted near-duplicates and that hybrid search returns on-topic papers.

---

## 11. How to rerun

Batch jobs, the Elasticsearch index, and the local website are listed in the project `README.md`. The cloud demo, its AWS resources, and how to redeploy it are documented in `deploy/public.md`.

---

## Appendix A. Number of pairwise comparisons

The near-duplicate stage looks for abstract pairs. A direct method would compute Jaccard similarity for every pair of cleaned papers.

There are **n = 3,224,542** cleaned papers. Paper $i$ can be compared with each of the other $n - 1$ papers, which gives $n(n-1)$ ordered comparisons. The pair $(A, B)$ is the same comparison as $(B, A)$, so each unordered pair is counted twice. The number of distinct pairs is therefore

$$
\binom{n}{2} = \frac{n(n-1)}{2}
$$

Substituting the cleaned corpus size:

$$
\binom{n}{2} = \frac{3{,}224{,}542 \times 3{,}224{,}541}{2} = 5{,}198{,}833{,}942{,}611
$$

That is about $5.20 \times 10^{12}$ Jaccard evaluations. Each evaluation also has to read two shingle sets. This all-pairs scan is the baseline that LSH avoids.

After shingling, MinHash, and 16×8 banding, the pipeline kept **12,095** candidate pairs. Exact Jaccard was then computed only for those candidates. The candidate fraction is

$$
\frac{12{,}095}{\binom{n}{2}} = \frac{12{,}095}{5{,}198{,}833{,}942{,}611} = 2.33 \times 10^{-9}
$$

So LSH reduced the verification work from trillions of pairs to about twelve thousand pairs. The final reported set is the **6,309** candidates whose exact Jaccard is at least 0.8.
