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

Figure 1. Overview flow. Spark profiles and cleans the metadata snapshot. The clean table feeds near-duplicate detection, MiniLM embeddings, and subtopic clustering. Those outputs are indexed for Search, Subtopics, and Ask.

---

## 1. Introduction

arXiv already holds more than three million papers, and the metadata snapshot used in this project contains **3,224,635** rows. Three practical problems follow from that size.

1. **Finding papers.** Keyword search misses papers that use different wording, for example “make a model forget training data” versus **machine unlearning**. Vector search alone can miss exact names and acronyms.
2. **Near-duplicate content.** The same work can appear under a new ID, or two abstracts can reuse almost the same text. Pairwise comparison of 3,224,542 cleaned abstracts needs \(\binom{n}{2} = \) **5,198,833,942,611** comparisons, which is not a workable batch job. Appendix A derives that count.
3. **Broad categories.** A label such as `cs.LG` or `cs.CL` covers tens of thousands of papers on different subtopics. Readers cannot see the internal structure of a category or how those subtopics grow.

arXivLens applies three course topics to this corpus:

| Course topic | Method in this project | Need it solves |
|---|---|---|
| Search engine | Elasticsearch BM25 + HNSW vectors + Reciprocal Rank Fusion | Find papers by keywords and by meaning |
| Finding similar items | Word 3-shingles → 128 MinHash values → 16×8 LSH banding → exact Jaccard | Find near-duplicate abstracts without all-pairs comparison |
| Clustering and dimensionality reduction | Bisecting K-Means inside eight arXiv categories, class-based TF-IDF, UMAP | Discover and browse subtopics |

The heavy stages are batch jobs over the full metadata set. Interactive queries run on a search index built from those batch outputs. The website searches the **clustered set**: **560,865** papers whose primary category is one of `cs.CV`, `cs.LG`, `cs.CL`, `cs.AI`, `cs.CR`, `stat.ME`, `stat.ML`, or `cs.DS`. Those papers already have a subtopic assignment.

| Big Data characteristic | In this project |
|---|---|
| Volume | 3.22 million papers; about 2.7 GB of raw Parquet; 5.1 GB of 384-d embeddings; a 41.5 GB local search index |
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
- Local Docker demo and a public website on the clustered set.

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

Spark profiled the raw snapshot in **47.28 s** before any transformation. A 20-row sample confirmed that `year` comes from `versions[0].created` and that `primary_category` is the first label in `categories`. Both assumptions held on all 20 rows.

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

After clean: **0** empty titles, **0** empty abstracts, **0** missing year, **0** missing primary category.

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
- Embeddings are computed in batches with the MiniLM model. The work is model inference over independent documents, so the job streams Parquet and writes vectors. The output is still a Parquet table that Spark and Elasticsearch later join on `id`.
- Elasticsearch serves keyword search, vector search, filters, and related-paper retrieval at interactive latency.
- FastAPI holds ranking fusion, duplicate lookup, related papers, subtopic metadata, and Gemini answering.
- Streamlit is the local website. It calls FastAPI and does not load the index itself.

**Why this split.** Spark is built for scans, joins, and grouping over large tables. It is a poor fit for a user who types a query and expects a page in under a second. Elasticsearch is built for that interactive path, including inverted indexes and approximate nearest-neighbour search. Writing Parquet at each stage lets a failed job resume from the last complete artifact and lets team members work on later stages while an earlier job is being checked.

### 4.2 End-to-end architecture

![End-to-end architecture](figures/architecture.png)

Figure 2. End-to-end architecture. Batch jobs produce Parquet artifacts. Elasticsearch and FastAPI serve the local website. The public demo is a separate hosting path over the same clustered set.

Batch flow in words:

1. Download the snapshot and profile it with Spark.
2. Clean to one row per paper and write Parquet.
3. Independently, compute shingles/MinHash/LSH on abstracts, and MiniLM vectors of title + abstract.
4. Cluster the eight chosen categories from the embeddings.
5. Index cleaned papers, vectors, duplicate group IDs, and subtopic fields.
6. Serve Search, Subtopics, and Ask from that index and the cluster metadata.

### 4.3 Batch pipeline stages

![Batch pipeline and Parquet contracts](figures/batch-pipeline.png)

Figure 3. Batch pipeline. Near-duplicate detection and embeddings both start from the clean Parquet. Clustering waits for embeddings. Indexing joins papers, vectors, duplicate groups, and subtopics.

The clean table is the shared input. Near-duplicate detection and embeddings do not depend on each other, so they can run as separate jobs. Clustering waits for embeddings. Indexing waits for clean papers, embeddings, duplicate groups, and subtopics.

### 4.4 Interactive request flow

![Interactive query path](figures/query-flow.png)

Figure 4. Interactive query path. FastAPI encodes the query, runs BM25 and HNSW, fuses the two ranked lists, and optionally sends the retrieved papers to Gemini. Paper detail then loads duplicates and related papers from the same index.

Every website search also requires `subtopic_id`. That filter is exactly the 560,865 clustered papers. The full **3,224,542**-paper index remains available locally; the website path stays inside the clustered set so Search, Subtopics, and Ask describe the same collection.

### 4.5 Component responsibilities

| Component | Responsibility | Why this component |
|---|---|---|
| Spark | Profile, clean, MinHash, LSH, group, cluster assignment | Scales to millions of rows; course engine for batch processing |
| MiniLM | Title + abstract vectors; query vectors | Small English sentence model; same space for search and clustering |
| Elasticsearch 8.15 | BM25, HNSW, filters, document store | One system for lexical search, vector search, and metadata filters |
| FastAPI | RRF, lookups, RAG | Ranking and answering stay in application code, where RRF and prompts are easy to inspect |
| Streamlit | Local pages | Fast to build a course demo over the API |
| GraphFrames | Duplicate groups | Connected components on the verified pair graph |
| Docker Compose | Local Elasticsearch, FastAPI, Streamlit, optional Spark | Same stack on every machine |

### 4.6 Public demo flow

The public website is a thin demonstration layer on the same clustered methodology. Batch processing stays off the public path.

![Public demo flow](figures/public-demo.png)

Figure 5. Public demo flow. The browser loads static pages, then calls Lambda. Lambda searches the exported clustered index and can call Gemini for Ask.

A visitor opens static pages on Amplify. Those pages call a Lambda Function URL. Lambda loads the exported clustered set: SQLite papers, a BM25 posting list, float16 MiniLM vectors, duplicate pairs, and subtopic metadata. Hybrid search still uses BM25, vector cosine ranking, and the same Reciprocal Rank Fusion. Ask still retrieves papers first, then calls Gemini. The Gemini key stays on Lambda.

This hosting choice keeps idle compute cost at zero. The first request after idle can take about a minute while Lambda loads the index. Local Docker remains the full Elasticsearch demo.

### 4.7 Spark batch engine

**Why Spark.** The corpus has 3.2 million rows. Cleaning, MinHash, LSH grouping, duplicate components, and cluster assignment all scan or join that table. A single-process loop would load the whole collection into one Python heap and would serialize the expensive shuffles. Spark keeps the work as a DataFrame or RDD plan: it reads Parquet by column, partitions the rows, and runs the same transformation on each partition. The course engine is also the right place for the lecture operations: map-style signature computation, grouping by LSH bucket, and distributed clustering.

Spark is used for batch stages. Interactive search stays on Elasticsearch, because a user query needs inverted-index and nearest-neighbour lookup, not a full table scan.

![Spark processing flow](figures/spark-flow.png)

Figure 6. Spark processing flow. Profile and clean produce `papers_clean.parquet`. MinHash runs per partition. LSH uses explode, groupBy, and join. GraphFrames builds duplicate groups. Bisecting K-Means assigns subtopics after the clean table is joined to embeddings.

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
| 384 dimensions | Enough for academic abstracts; small enough to store 3.2 million vectors and to index them with HNSW. |
| Title + abstract | The title names the contribution. The abstract supplies the method and the claim. Encoding both gives search and clustering more signal than either field alone. |
| LaTeX stripping | Math and citation commands are not ordinary words. Leaving them in would pull similar papers apart when only the notation differs. |
| L2 normalization | Cosine similarity then depends on direction. MiniLM is trained for that geometry, and Elasticsearch is configured with cosine. |
| One vector per paper | Search, related papers, and clustering share one feature table. |

**Batch encoding.** Papers are read from `papers_clean.parquet` in batches of 64. Each batch is encoded with the same MiniLM model and written to `embeddings.parquet`. The finished table is checked for 3,224,542 unique IDs, dimension 384, and no missing vectors. Search, related papers, clustering, and UMAP all join this table on `id`.

**Real-world fit.** Academic search systems also embed title and abstract so a query can match meaning when the wording differs.

### 5.2 Near-duplicate detection

**Goal.** Find abstract pairs with Jaccard similarity **≥ 0.8** without comparing all \(\binom{n}{2} = \) **5,198,833,942,611** pairs. The pair count is derived in Appendix A.

The pipeline is the lecture method: shingling, MinHash, LSH banding, then exact verification.

![Near-duplicate methodology](figures/near-duplicates.png)

Figure 7. Near-duplicate methodology. Shingling and MinHash compress each abstract. LSH produces a short candidate list. Exact Jaccard and GraphFrames produce the reported pairs and groups.

#### Step 1. Shingling

Lowercase the cleaned abstract, keep alphanumeric tokens, and form word 3-shingles. Hash each shingle with CRC32 to a 32-bit integer. Store the sorted unique hashes.

Example: the tokens `secure aggregation protocol wireless` produce the shingles

- `secure aggregation protocol`
- `aggregation protocol wireless`

**Why word 3-shingles.** Abstracts are short prose, typically about 150–250 words. A 3-word window captures reused phrases and stays stable when a few words change. Character shingles of length 5–9, common for web pages, would produce many more shingles per abstract and would treat spelling noise as a larger part of the set. Word shingles match the lecture treatment of documents as sets of tokens or token windows, applied here to short academic abstracts.

**Why hash shingles.** The MinHash step works on integer IDs. A 32-bit hash keeps the shingle table compact. Collision risk is acceptable because the later verification step uses the stored hashes as the set representation and still applies an exact Jaccard test on those sets.

**Implementation.** Spark reads `id` and `abstract` from the clean Parquet, repartitions to 32 partitions, and computes shingles plus the MinHash signature in `mapPartitions`. The job finished in **1,092.88 s** for **3,224,542** papers.

#### Step 2. MinHash

Each paper receives **n = 128** MinHash values. Hash function \(i\) is

\[
h_i(x) = (a_i \cdot x + b_i) \bmod p
\]

with \(p = 4{,}294{,}967{,}311\), the smallest prime above \(2^{32}\), and with \(a_i, b_i\) drawn from a generator seeded at 42. An empty shingle set receives the constant signature \(p\).

The key property:

\[
P[\mathrm{minhash}_i(A) = \mathrm{minhash}_i(B)] = J(A, B)
\]

The fraction of equal signature values is therefore an unbiased estimate of Jaccard similarity. With 128 hashes the typical error is about

\[
\frac{1}{\sqrt{128}} \approx 0.088
\]

**Why n = 128.**

- The lecture recommendation for MinHash length is on this order: large enough to rank candidate pairs, small enough to store.
- 128 values split evenly into the banding used below: \(16 \times 8 = 128\).
- The signature is a shortlist device. The final decision uses exact Jaccard, so MinHash only needs to keep true near-duplicates in the candidate set with high probability.

**Why this hash family.** Linear hashes modulo a prime are the standard MinHash construction from the course. A fixed seed makes the signatures reproducible.

**Implementation.** NumPy computes all 128 hashes of a paper’s shingle array in one matrix operation: `(a[:, None] * values + b[:, None]) % p`, then a minimum over shingles. That vectorized form keeps the Spark partition loop practical at 3.2 million rows.

#### Step 3. LSH banding

Split the 128 values into **b = 16 bands of r = 8 rows**. Hash each band of 8 integers with BLAKE2b to a bucket key. Two papers become a candidate pair when they share a bucket in **at least one** band.

This is the lecture rule:

- **AND inside a band:** all 8 MinHash values of that band must match.
- **OR across bands:** one matching band is enough to create a candidate.

![LSH banding](figures/lsh-banding.png)

Figure 8. LSH banding. A band matches only when all 8 MinHash values match. One matching band is enough to create a candidate pair.

If Jaccard similarity is \(s\), the probability that two papers share one band is \(s^8\). The probability that they become a candidate is

\[
P(\text{candidate} \mid s) = 1 - (1 - s^8)^{16}
\]

The approximate threshold is \((1/b)^{1/r} = (1/16)^{1/8} \approx 0.71\), just below the target 0.8.

| Jaccard \(s\) | \(P(\text{candidate})\) | Interpretation |
|---:|---:|---|
| 0.3 | 0.001 | Unrelated abstracts almost never collide |
| 0.5 | 0.061 | Partial overlap is usually filtered out |
| 0.7 | 0.613 | Borderline pairs are only sometimes kept |
| 0.8 | 0.947 | Most true near-duplicates become candidates |
| 0.9 | ≈ 1.000 | Near-identical abstracts are kept |

**Why b = 16 and r = 8.** The target is Jaccard 0.8. A threshold near 0.71 sits just below that target, so the candidate filter is strict against unrelated pairs and still recalls most pairs at 0.8. Longer bands would raise the threshold and miss more true pairs. More bands, or shorter bands, would flood the candidate set. 16 × 8 is the pair that matches both the 128-length signature and this threshold.

**Why write banding ourselves.** The job implements explode → group by `(band_id, bucket)` → pairs inside the bucket → distinct. That matches the lecture algorithm and makes `b` and `r` explicit. Spark then does the expensive grouping.

**Bucket cap.** Buckets larger than **40** papers are discarded. Those buckets are usually boilerplate, such as withdrawn-paper notices that many IDs share. The cap stopped **48** oversized buckets. **50,120** buckets with 2 to 40 papers remained usable.

**Spark pair generation.** Inside each usable bucket, the job self-joins on `(band_id, bucket)` and keeps `id_a < id_b`, then distinct. Candidate pairs: **12,095**.

#### Step 4. Verify and group

For every candidate pair, compute exact Jaccard on the stored shingle sets:

\[
J(A, B) = \frac{|A \cap B|}{|A \cup B|}
\]

Keep pairs with **J ≥ 0.8**. Verified pairs: **6,309**. Minimum verified Jaccard: **0.8**.

Verified pairs form an undirected graph. GraphFrames connected components assign `dup_group_id`. Result: **4,222** groups covering **8,913** papers. LSH plus verification runtime: **1,324.24 s**.

**Why exact Jaccard after LSH.** MinHash and banding are approximate. A shared band can still join two papers whose true Jaccard is below 0.8. Verification removes those false positives. The report never lists a pair that fails the 0.8 rule.

**Why groups.** A chain A–B and B–C is one near-duplicate cluster even if A and C were not both generated as a pair. Connected components give the website one group per paper.

**Why this overall method.** Pairwise comparison of 3.2 million abstracts is not feasible. MinHash plus LSH turns the problem into one pass over signatures plus grouping inside buckets. Candidate pairs are only **2.33 × 10⁻⁹** of all pairs.

**App behaviour.** Search keeps near-duplicate papers visible, because a near-duplicate pair is itself a finding. Paper detail lists the matching IDs and Jaccard scores. The website shows a pair only when both papers are in the clustered set: **561** such pairs.

#### Detected near-duplicate papers

The pipeline reported **6,309** verified pairs and **4,222** groups covering **8,913** papers. The examples below are real outputs of that pipeline.

True near-duplicates, where titles also match:

| IDs | Titles | Category | Jaccard |
|---|---|---|---:|
| `1012.2528` / `1101.3076` | A Secure Aggregation Protocol... / A Robust and Secure Aggregation Protocol... | `cs.CR` | 1.000 |
| `astro-ph/0108099` / `astro-ph/0109037` / `astro-ph/0210434` | Gamma-Ray Bursts as a Probe of Cosmology | `astro-ph` | 1.000 |
| `1001.2196` / `1005.2919` | Three-Dimensional Manifolds, Skew-Gorenstein Rings and their Cohomology | `math.RA` | 1.000 |
| `nucl-th/0304080` / `nucl-th/0310074` | Hadrons in Nuclei | `nucl-th` | 0.949 |
| `astro-ph/0204237` / `astro-ph/0204263` | Discovery of X-rays from Venus with Chandra / The discovery of X-rays from Venus with Chandra | `astro-ph` | 0.943 |
| `0907.3934` / `0911.4800` | Variational Formulation for the KPZ and Related Kinetic Equations | `cond-mat.stat-mech` | 1.000 |
| `astro-ph/9809295` / `astro-ph/9810060` | The Ultraviolet Luminosity Density of the Universe from Photometric Redshifts of Galaxies | `astro-ph` | 0.930 |
| `1108.2673` / `1109.6384` | The Incidence of Magnetic Fields in Massive Stars: An Overview of the MiMeS Survey... | `astro-ph.SR` | 0.962 |

The `cs.CR` pair is the website example: paper detail for `1012.2528` lists `1101.3076` with Jaccard 1.0. The three Gamma-Ray Burst records share the same title and identical shingle sets, which is the resubmission pattern the method is meant to catch. The Venus pair shows a small title edit while the abstracts remain almost the same.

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

**Goal.** Rank papers by keywords and by meaning, then apply category, subtopic, and year filters.

![Hybrid search ranking](figures/hybrid-search.png)

Figure 9. Hybrid search ranking. BM25 and HNSW produce two ranked lists. Reciprocal Rank Fusion combines the ranks. Filters restrict both lists before fusion.

#### Keyword ranking

Elasticsearch BM25 over:

- `title` with boost **3** and the English analyzer
- `abstract` with the English analyzer
- `authors`

`multi_match` uses `best_fields`. Filters are Boolean filter clauses, so they restrict the candidate set without changing BM25 scores.

**Why BM25.** BM25 is the standard lexical ranker. It rewards rare query terms and penalizes very long documents. Title boost 3 reflects the fact that a title is a short, high-signal field: a match there is usually more precise than the same match buried in an abstract. The English analyzer stems and drops stop words, which helps queries such as `unlearning` match `unlearned`.

#### Vector ranking

Each paper stores a `dense_vector` of 384 dimensions with:

- similarity **cosine**
- index type **int8 HNSW**
- `m = 16`
- `ef_construction = 100`

The query is cleaned the same way as a paper title, then encoded with the same MiniLM model. kNN uses `num_candidates = max(100, size * 5)`.

**Why HNSW.** Exact nearest-neighbour search over 3.2 million 384-d vectors is too slow for an interactive page. HNSW is the approximate graph index used by Elasticsearch for this task. `m = 16` and `ef_construction = 100` are the usual starting values: a moderate graph degree and a construction beam that is wide enough to build a usable graph without an expensive index build.

**Why int8.** Full float32 vectors for 3.2 million papers need about 4.9 GB before graph overhead. int8 quantization shrinks that storage and memory footprint while cosine ranking on MiniLM vectors remains usable.

**Why the same MiniLM model.** The query and the documents must live in one vector space. A different query encoder would make neighbour search meaningless.

#### Fusion

Reciprocal Rank Fusion:

\[
\mathrm{score}(d) = \sum_i \frac{1}{60 + \mathrm{rank}_i(d)}
\]

The API retrieves `max(size * 3, 30)` hits from BM25 and from kNN, fuses the two ranked lists, and returns the top `size` papers. Rank starts at 1. The constant 60 is the standard RRF constant: it down-weights very deep ranks without requiring score calibration.

**Why RRF.** BM25 scores and cosine scores live on different scales. Adding them would need a tuning step that this course project does not treat as a research comparison. RRF uses ranks only, so the two lists can be combined with one fixed formula.

**Why hybrid search.** BM25 keeps exact names, model names, and acronyms. Vector search recovers paraphrases. Each list covers a weakness of the other. Academic search tools also combine lexical matching with learned relevance.

#### Filters, related papers, and duplicates

Filters: primary category, subtopic label, year, and website membership (`subtopic_id` exists).

Related papers: take the paper’s stored vector, run kNN, and keep neighbours in the same primary category and subtopic. That restriction keeps “related” inside the browse hierarchy the clustering stage already built.

Duplicates: a lookup from `dup_pairs.parquet` / `dup_groups.parquet`, not a second LSH run at query time. Batch detection happens once; the website only reads the result.

**Index mapping, in brief.** One shard, zero replicas, English text fields, keyword fields for category and year, `dup_group_id`, `subtopic_id`, `subtopic_label`, and the HNSW vector. Refresh is disabled during bulk load and restored afterwards. The resume index job wrote **3,224,542** documents with **0** bulk errors in **3,402.25 s**. Store size: **41,543,443,322** bytes.

### 5.4 Subtopics

**Goal.** Inside each chosen arXiv category, find subtopics, name them, show representative papers, draw a 2D map, and count papers per year.

![Subtopic discovery inside one category](figures/subtopics.png)

Figure 10. Subtopic discovery inside one category. The job chooses k, fits Bisecting K-Means, assigns every paper, then writes keywords, names, a UMAP sample, and yearly counts.

#### Scope and features

Cluster only the primary category. A paper with categories `cs.LG cs.AI` is clustered in `cs.LG` only. The eight categories each have at least 19,000 papers, which is enough to support several subtopics.

**Why cluster inside categories.** arXiv categories are already curated by authors and moderators. Subtopics inside `cs.LG` or `cs.CV` are easier to name and to explain than clusters over the whole corpus, where a vision paper and a high-energy physics paper would compete in the same model. The website hierarchy is then category, then subtopic, which matches how readers browse arXiv.

**Why MiniLM embeddings as features.** Two papers on graph neural networks can share few title words and still sit near each other in embedding space. Bag-of-words clustering would split those papers by vocabulary. The same vectors already serve search, so the browse view and the search view describe one geometry.

#### Choosing k

For each category:

1. Draw a sample of up to **8,000** papers.
2. For k from **5** to **30**, fit Bisecting K-Means on that sample.
3. Score each k with cosine silhouette.
4. Keep the k with the highest silhouette.

This is **not** a classic elbow plot. An elbow plot tracks within-cluster sum of squares (WCSS / inertia), which falls as k grows, and asks the reader to pick a bend. Silhouette already has a clear rule: take the maximum. Cosine silhouette also matches the L2-normalized MiniLM geometry used for search and clustering, whereas WCSS is Euclidean squared error to centroids. The project therefore selects k by silhouette maximum on the browsing range \(k \in [5, 30]\). Every chosen category uses the same sample size, k range, and maximum rule. Figures 11 and 12 show the result for `cs.DS`, which has an interior silhouette peak at k = 9.

![Choosing k for cs.DS](figures/k-selection-csds.png)

Figure 11. Cosine silhouette by k for `cs.DS` on an 8,000-paper sample. The score peaks at k = 9, then declines. Production k is this maximum.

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

**Why silhouette on a sample.** Silhouette compares each point with its own cluster and with the nearest other cluster. Computing it for every k on 164,665 papers would dominate the job. An 8,000-paper sample is large enough to estimate which k separates the category, and small enough to try 26 values of k. Cosine silhouette matches the MiniLM geometry.

**Why start at k = 5.** A category with tens of thousands of papers needs several named groups for browsing. k = 2 or 3 would only repeat a coarse split that the arXiv category already provides. The upper bound 30 keeps the search finite. Large CS categories often peak at that floor (k = 5) because overlapping MiniLM neighbourhoods make coarser partitions score better within the searched range.

Observed pattern: the large CS categories peak at k = 5. `cs.CR` and `cs.DS` peak at higher k, which is consistent with more distinct method families in security and algorithms.

**WCSS check on `cs.DS`.** As a sanity check against the lecture elbow view, the same Bisecting K-Means protocol was rerun on an 8,000-paper `cs.DS` sample for \(k = 2\ldots 30\), recording Euclidean inertia (WCSS). The curve falls smoothly. A chord-knee estimate lands near **k ≈ 10**, next to the silhouette choice **k = 9**. The two rules therefore agree on this category even though the production job used silhouette only.

![Elbow for cs.DS: WCSS by k](figures/k-selection-csds-wcss.png)

Figure 12. WCSS elbow for `cs.DS` on an 8,000-paper sample. The chord-knee is near k = 10; the green ring marks the silhouette maximum k = 9 used in the report.

#### Assignment with Bisecting K-Means

Spark MLlib Bisecting K-Means fits the chosen k with seed 42 on up to **20,000** papers of that category, then `transform` assigns every paper in the category. Assigned papers: **560,865**. Clustering runtime including keywords and maps: **790.35 s**.

Bisecting K-Means starts with one cluster and repeatedly splits a cluster into two until k leaves remain.

**Why Bisecting K-Means.**

- The split process builds a hierarchy: category, then subtopic. That matches browsing.
- It is available in Spark MLlib, so assignment of 164,665 vectors stays inside the course processing engine.
- Each step only splits one cluster, so the fit stays cheaper than a full k-way K-Means pass over the same vectors.

**Why fit on a sample, then assign everyone.** Fitting 164,665 vectors of 384 dimensions is the expensive part of clustering. A 20,000-paper fit estimates the cluster centres. Spark `transform` then assigns every paper, so the website still has a subtopic for the full category.

#### Keywords, names, and representatives

**Keywords.** Treat each subtopic as one document made of cleaned titles. Class-based TF-IDF ranks 1- to 4-grams that are common in that subtopic and uncommon in the other subtopics of the same category. English stop words and academic stop words such as `paper`, `propose`, `method`, and `approach` are removed. Phrases receive a length boost. A term must also appear in enough titles of that subtopic to be kept. Each subtopic stores the top 8 keywords.

**Why c-TF-IDF, and why titles.** Ordinary TF-IDF would rank words that are common in academic titles everywhere, such as `learning`. Class-based IDF compares subtopics with each other inside one category, so `federated` can win in one `cs.LG` cluster and `graph` in another. Titles are shorter and more specific than abstracts, which helps the name stay checkable.

**Names.** Prefer a Gemini short name from keywords and representative titles when a free-tier key is present. Otherwise take a distinctive keyword phrase, expand it when a longer keyword starts with the same words, and avoid generic names such as `Deep Learning`. The stored names were produced from keywords because the Gemini key was unset during labeling. Relabeling runtime: **35.04 s**. All **48 / 48** names overlap their keywords.

**Representatives.** The five papers closest to the subtopic centroid, using cosine similarity. A reader can open those papers and judge whether the name fits.

#### Map and trends

UMAP on all 560,865 papers would be slow and unnecessary for a browse map. The job samples **3,000** papers per category, **24,000** in total.

For each category sample:

1. L2-normalize the MiniLM vectors.
2. PCA to **40** dimensions.
3. Unsupervised UMAP to 2D with `n_neighbors = 40`, `min_dist = 0.25`, `spread = 1.2`, Euclidean metric, seed 42.

**Why PCA then UMAP.** PCA removes low-variance directions and makes the UMAP input smaller and more stable. UMAP then preserves local neighbourhoods in 2D, which is the usual course tool for visualizing high-dimensional points. Unsupervised UMAP means the 2D layout comes from the embeddings themselves. Colour on the website comes from the already assigned subtopic, so the map can show whether nearby points share a label. `n_neighbors = 40` and `min_dist = 0.25` favour a readable global layout over a very tight local packing.

**Trends.** Count papers per subtopic per year, using the v1 year. The Subtopics page plots those counts so a reader can see growing areas.

**Silhouette interpretation.** Scores around 0.04–0.07 are low. MiniLM abstracts form overlapping research areas, so Bisecting K-Means produces coarse partitions and silhouette often favours smaller k. With the browsing floor at 5, that shows up as left-edge maxima for the largest CS categories. The partitions remain useful for browsing when the name, keywords, and representative papers are shown together. Keywords make each name checkable.

**Real-world fit.** Digital libraries use topic maps and trend views so readers can browse a field and see growing areas.

Stored names:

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

`cs.LG` / Federated Learning keywords also include bandits and Bayesian optimization, so that cluster is broader than the short name.

### 5.5 Question answering

**Goal.** Answer a question from retrieved papers, with citations a reader can open.

**Procedure.**

1. Hybrid-search the clustered set and take the top 6 papers.
2. If no Gemini key is set, return those papers as citations.
3. Otherwise send the question, titles, and abstracts to the Gemini Developer API free tier.
4. The prompt asks the model to answer only from those papers, to cite IDs in square brackets, and to say so when the papers do not support an answer.
5. Cache the result by question, category, and model.

**Why retrieve first.** The model is a reader of a short evidence pack. Retrieval keeps the answer tied to papers that the search methodology already ranked. Citations let a reader check the claim. Caching avoids repeating free-tier calls for the same demo question.

**Real-world fit.** A research assistant that cites retrieved papers is more useful than an uncited summary.

### 5.6 Local website

Docker Compose starts Elasticsearch, FastAPI, and Streamlit.

| Page | What it shows |
|---|---|
| Home / About | Clustered-set counts and API health |
| Search | Hybrid results, category and year filters, paper detail, near-duplicates, related papers |
| Subtopics | Category view, UMAP map with year slider, yearly trends, keywords, representatives |
| Ask | Gemini answer and citations |

Default search years are **1991–2026**, the year range used by the clustered website. Full arXiv metadata in this snapshot starts in 1986; the website range is the range configured for the clustered explorer.

---

## 6. Why these design choices, in one table

| Decision | Choice | Why it is reasonable for this corpus |
|---|---|---|
| Data unit | Metadata, not PDFs | 3.2 million abstracts already support the three course topics; PDFs would dominate storage and parsing |
| Storage between stages | Parquet | Columnar, compressed, readable by Spark, PyArrow, and the indexer |
| Batch engine | Spark | Course tool; scans and joins over millions of rows |
| Near-duplicate method | Shingles → MinHash → LSH → exact Jaccard | Course method; candidate set is tiny compared with all pairs |
| Shingle type | Word 3-grams | Abstracts are short; phrases are the right unit |
| Signature length | 128 | Error about 0.09; splits into 16 × 8 |
| LSH shape | 16 bands × 8 rows | Threshold ≈ 0.71, just below 0.8; P(candidate \| 0.8) ≈ 0.947 |
| Bucket cap | 40 | Stops boilerplate buckets from generating huge pair lists |
| Embedding model | MiniLM 384-d | Feasible at 3.2 million papers; shared by search and clustering |
| Lexical ranker | BM25, title boost 3 | Standard IR ranking; titles are high-signal |
| Vector index | int8 HNSW, cosine | Interactive kNN at this scale; smaller memory than float32 |
| Fusion | RRF with k = 60 | No shared score scale required |
| Cluster algorithm | Bisecting K-Means per category | Hierarchy matches browsing; Spark MLlib; interpretable names |
| k selection | Cosine silhouette max on \(k \in [5, 30]\), 8,000-paper sample | Matches MiniLM cosine geometry; repeatable; browsing floor avoids trivial 2–3 way splits. WCSS knee on `cs.DS` lands near the same k |
| Cluster fit | Sample fit, full assignment | Keeps the job feasible and still labels every paper |
| Keywords | Class-based TF-IDF on titles | Names stay checkable; category-internal contrast |
| 2D map | PCA 40 + UMAP on 3,000 papers/category | Visualization of high-dimensional points without projecting the whole corpus |
| Query engine | Elasticsearch locally | BM25 + HNSW + filters in one index |
| Website scope | 560,865 clustered papers | Search, subtopics, and Ask describe one collection |
| Public host | Amplify + Lambda | Shareable demo of the same clustered methodology |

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
| Elasticsearch index resume | 3,224,542 | 3,224,542 | 3,402.25 s |

Clean dropped **93** duplicate ID rows. Embeddings: 3,224,542 unique IDs, dimension 384, 0 missing IDs.

### 7.2 LSH

| Check | Result |
|---|---|
| Usable buckets | 50,120 |
| Capped buckets | 48 |
| Candidate pairs | 12,095 |
| Verified pairs, Jaccard ≥ 0.8 | 6,309 |
| Minimum verified Jaccard | 0.8 |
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

Twenty realistic queries on the full local index all returned on-topic top titles. Median latency was **511 ms**. Maximum was **3,105 ms** on the first `transformer attention` pass. After the website filter, the same hybrid path returns only clustered papers. Query `machine unlearning` with category `cs.LG` returns machine-unlearning papers. The duplicate pair remains visible in `cs.CR` search.

### 7.4 Subtopics

Silhouettes and names are listed in section 5.4. The Streamlit Subtopics page loads the category view, UMAP map, year slider, trend chart, and keyword expanders.

### 7.5 Q&A

Twenty retrieval questions each returned supporting papers. With the Gemini free-tier key set, Ask returns a cited answer. Example: “What is machine unlearning?” cites survey papers such as `2306.03558` and `2209.00939`.

### 7.6 Click path

1. Open Home and confirm API ok and 560,865 papers.
2. Search `machine unlearning` in `cs.LG`.
3. Open a paper, then related papers and duplicates.
4. Search `secure aggregation protocol wireless sensor` in `cs.CR` and open `1012.2528`.
5. Open Subtopics for `cs.CV` or `cs.LG`.
6. Ask `What is machine unlearning?`

The public demo uses the same path at https://main.d308dqxb724cr5.amplifyapp.com/.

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

The local Elasticsearch index still holds the full cleaned set. The website search path uses the clustered subset of that index.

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
- The public Lambda demo uses an in-memory export of the clustered set. The local demo uses Elasticsearch.

---

## 10. Conclusion

arXivLens treats 3.2 million arXiv records as a batch data-processing problem and then as an interactive search problem.

The methodology follows the course:

1. Clean and structure the corpus with Spark, and keep each stage as Parquet.
2. Find near-duplicates with shingling, MinHash, and LSH banding, then verify with exact Jaccard.
3. Rank papers with BM25 and HNSW, fused by RRF.
4. Cluster inside arXiv categories with Bisecting K-Means, name the clusters with class-based TF-IDF, and show a UMAP sample.

Each major parameter has a scale reason: 128 MinHash values, 16 × 8 banding, Jaccard 0.8, MiniLM 384-d vectors, silhouette-chosen k, and a website restricted to papers that have a subtopic. Validation shows that every reported pair meets the Jaccard rule, that planted near-duplicates are mostly recovered, and that hybrid search returns on-topic papers at interactive latency on the local index.

---

## 11. How to rerun

See the project `README.md`. The local website needs Docker, the processed Parquet files, a built Elasticsearch index, and an optional Gemini free-tier key. The public demo is documented in `deploy/public.md`.

---

## Appendix A. Number of pairwise comparisons

The near-duplicate stage looks for abstract pairs. A direct method would compute Jaccard similarity for every pair of cleaned papers.

There are **n = 3,224,542** cleaned papers. Paper \(i\) can be compared with each of the other \(n - 1\) papers, which gives \(n(n-1)\) ordered comparisons. The pair \((A, B)\) is the same comparison as \((B, A)\), so each unordered pair is counted twice. The number of distinct pairs is therefore

\[
\binom{n}{2} = \frac{n(n-1)}{2}
\]

Substituting the cleaned corpus size:

\[
\binom{n}{2} = \frac{3{,}224{,}542 \times 3{,}224{,}541}{2} = 5{,}198{,}833{,}942{,}611
\]

That is about \(5.20 \times 10^{12}\) Jaccard evaluations. Each evaluation also has to read two shingle sets. This all-pairs scan is the baseline that LSH avoids.

After shingling, MinHash, and 16×8 banding, the pipeline kept **12,095** candidate pairs. Exact Jaccard was then computed only for those candidates. The candidate fraction is

\[
\frac{12{,}095}{\binom{n}{2}} = \frac{12{,}095}{5{,}198{,}833{,}942{,}611} = 2.33 \times 10^{-9}
\]

So LSH reduced the verification work from trillions of pairs to about twelve thousand pairs. The final reported set is the **6,309** candidates whose exact Jaccard is at least 0.8.
