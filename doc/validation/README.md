# arXivLens validation

Proposal section 5.7 checks for the local Docker demo. Generated 6 Dec 2026 from the copied Parquet files, the Elasticsearch index of **3,224,542** papers, and the FastAPI service.

Machine-readable results: [`validation_report.json`](validation_report.json).  
Charts: [`charts/`](charts/).

Gemini free-tier key is unset, so Ask checks cover retrieval citations only.

## 1. Spark pipeline

![Pipeline runtime by job](charts/pipeline_runtime.svg)

| Job | Papers in | Papers out | Runtime |
|---|---:|---:|---:|
| Spark profile | 3,224,635 | 3,224,635 | 47.28 s |
| Spark clean | 3,224,635 | 3,224,542 | 834.58 s |
| MinHash | 3,224,542 | 3,224,542 | 1,092.88 s |
| LSH + Jaccard verify | 3,224,542 | 6,309 pairs | 1,324.24 s |
| Embeddings, Mac GPU remainder | 3,013,022 | 3,224,542 | 7,721.5 s |
| Subtopics | 560,865 | 560,865 | 790.35 s |
| Elasticsearch index resume | 3,224,542 | 3,224,542 | 3,402.25 s |

Clean dropped **93** duplicate ID rows. Empty titles, empty abstracts, missing year, and missing primary category stayed **0**. Embeddings: 3,224,542 unique IDs, dimension 384, 0 missing IDs.

## 2. Shingling, MinHash, and LSH

| Check | Result |
|---|---|
| Candidate pairs | **12,095** |
| Verified pairs with Jaccard ≥ 0.8 | **6,309** |
| All reported pairs Jaccard ≥ 0.8 | **yes**, minimum **0.8** |
| Duplicate groups | **4,222**, covering **8,913** papers |
| Possible pairs among 3,224,542 papers | **5,198,833,942,611** |
| Candidate pairs / possible pairs | **2.33 × 10⁻⁹** |
| Planted edited copies | 100 |
| Planted copies found by LSH | **96 / 100** (96%) |
| Planted copies with Jaccard ≥ 0.8 | **86 / 100** (86%) |
| LSH runtime | 1,324.24 s |

Search keeps near-duplicates visible. Paper `1012.2528` lists `1101.3076` with Jaccard **1.0**.

### Manual inspection of 50 duplicate groups

The sample includes every large group of size ≥ 4 that fitted the quota, 10 size-3 groups, and size-2 groups. Full sample: `validation_report.json` → `lsh.group_examples`.

| Review label | Groups |
|---|---:|
| Same or near-identical titles | 7 |
| Titles share most tokens | 17 |
| Titles overlap on the same topic | 10 |
| Titles differ; abstracts inspected | 16 |

Examples that look like true near-duplicates:

| Group | IDs | Titles | Jaccard |
|---|---|---|---|
| 172 | 3 papers | Gamma-Ray Bursts as a Probe of Cosmology | 1.0 |
| 34359738410 | 2 papers | Three-Dimensional Manifolds, Skew-Gorenstein Rings and... | 1.0 |
| 85899346186 | 2 papers | Hadrons in Nuclei | 0.949 |
| 163208757429 | 2 papers | Discovery of X-rays from Venus with Chandra / The discovery of X-rays from Venus with Chandra | 0.943 |
| 1012.2528 / 1101.3076 | pair | A Secure Aggregation Protocol... / A Robust and Secure Aggregation Protocol... | 1.0 |

Examples where Jaccard is high because the **abstract is boilerplate**, while titles differ:

| Group | Size | Why the abstracts match |
|---|---:|---|
| 177 | 7 | Withdrawn-paper notice: “This paper has been withdrawn by the author...” |
| 248 | 10 | Withdrawn-paper notice: “This paper was withdrawn by the authors.” |
| 268 | 29 | Withdrawn-paper notice: “The paper has been withdrawn.” |
| 20 | 14 | Isotope-discovery series with the same abstract template |
| 96 | 16 | HL-LHC design-report chapters sharing the same opening paragraph |
| 29 | 4 | Les Houches lattice-QCD lecture notes sharing the same lecture banner |
| 50 | 14 | Discussion notes for the same climate-proxy paper |

Those groups still satisfy the Jaccard ≥ 0.8 rule. They are useful to flag in the report: LSH grouped shared boilerplate as well as rewritten copies of the same paper.

## 3. Search engine

20 realistic queries, size 5, local hybrid BM25 + HNSW + RRF.

![Hybrid search latency](charts/search_latency.svg)

| Query | Latency | Top result |
|---|---:|---|
| machine unlearning | 945 ms | 2306.03558 Machine Unlearning: A Survey |
| graph neural networks | 968 ms | 2110.07580 Graph Condensation for Graph Neural Networks |
| transformer attention | 3,105 ms | 2005.00928 Quantifying Attention Flow in Transformers |
| differential privacy | 651 ms | 1603.01887 Concentrated Differential Privacy |
| black hole thermodynamics | 734 ms | gr-qc/9912119 The Thermodynamics of Black Holes |
| single cell RNA sequencing | 522 ms | 1605.04492 Identifying and removing the cell-cycle effect from single-cell RNA-Sequencing data |
| reinforcement learning robotics | 470 ms | 2210.07397 A Concise Introduction to Reinforcement Learning in Robotics |
| quantum error correction | 572 ms | quant-ph/9811005 A Note on Quantum Errors and Their Correction |
| climate model downscaling | 456 ms | 2308.01868 Multi-variable Hard Physical Constraints for Climate Model Downscaling |
| protein structure prediction | 493 ms | 1712.00407 Introduction to Protein Structure Prediction |
| Byzantine fault tolerance | 472 ms | cs/0701134 Byzantine Fault Tolerance for Nondeterministic Applications |
| causal inference observational studies | 813 ms | 2011.08047 Causal inference methods for combining randomized trials and observational studies |
| speech recognition wav2vec | 401 ms | 2107.11414 Brazilian Portuguese Speech Recognition Using Wav2vec 2.0 |
| adversarial examples | 405 ms | 1809.02104 Are adversarial examples inevitable? |
| topological data analysis | 422 ms | 1609.08227 Topological Data Analysis |
| federated learning | 281 ms | 2006.16765 Federated Mutual Learning |
| dark matter detection | 511 ms | astro-ph/0405479 Dark Matter Detection in Space |
| compiler optimization | 434 ms | 1809.02161 Future Directions for Optimizing Compilers |
| recommender systems | 366 ms | 2302.02579 Recommender Systems: A Primer |
| epidemic modeling | 957 ms | 2512.20771 Epidemics models in Networks |

All **20 / 20** queries returned 5 results. Median latency **511 ms**, maximum **3,105 ms**. Every top title is on topic. `transformer attention` was the slowest first pass after other jobs.

Step 8 canned checks still hold: category `cs.LG` and year `2024` filters, and the duplicate pair stays visible.

## 4. Subtopics

![Silhouette by category](charts/silhouette_by_category.svg)

![cs.LG trend chart](charts/cs_lg_trends.svg)

| Category | Papers | k | Silhouette |
|---|---:|---:|---:|
| cs.CV | 164,665 | 5 | 0.0491 |
| cs.LG | 149,719 | 5 | 0.0506 |
| cs.CL | 90,663 | 5 | 0.0409 |
| cs.AI | 49,657 | 5 | 0.0400 |
| cs.CR | 36,882 | 7 | 0.0736 |
| stat.ME | 27,641 | 6 | 0.0443 |
| stat.ML | 22,142 | 6 | 0.0595 |
| cs.DS | 19,496 | 9 | 0.0471 |

Silhouette scores are low, which is expected for MiniLM abstracts clustered with Bisecting K-Means. Names come from title c-TF-IDF keywords because Gemini was unset.

Reviewed names, all **48 / 48** names overlap their keywords:

| Category | Subtopic names |
|---|---|
| cs.CV | Image Analysis; Object Detection; Multi View; Vision Language Models; Video Generation |
| cs.LG | Deep Reinforcement Learning; Federated Learning; Deep Neural Networks; Graph Neural Networks; Anomaly Detection |
| cs.CL | Social Media; Word Embeddings; Low Resource; Mathematical Reasoning; Retrieval Augmented Generation |
| cs.AI | Bayesian Networks; Monte Carlo; Vision Language Models; Agentic Reinforcement Learning; LLM Agents |
| cs.CR | Public Key; Smart Contracts; Differentially Private; Indirect Prompt Injection; Cyber Security; Backdoor Attacks; Network Intrusion Detection |
| stat.ME | Treatment Effects; Dynamic Treatment Regimes; Quantile Regression; High Dimensional Time Series; Dimension Reduction; Bayesian Inference |
| stat.ML | Bayesian Optimization; Low Rank Matrix; Spectral Clustering; Random Forest; Deep Neural Networks; Convolutional Neural Networks |
| cs.DS | Dynamic Graph; Feedback Vertex Set; Disjoint Paths; Maximum Matching; Low Rank Approximation; Online Matching; Submodular Maximization; String Matching; Data Structures |

`cs.LG` / Federated Learning keywords also include bandits and Bayesian optimization, so that cluster is broader than the name. The Streamlit Subtopics page showed the sunburst, UMAP sample, year slider, trend chart, and keyword expanders for `cs.CV` and `cs.LG`.

## 5. Q&A

Gemini answers were not generated. Each of the 20 questions retrieved 6 papers. A question counts as supported when at least 3 citations share topic words with the question.

**20 / 20** questions retrieved supporting papers.

| Question | Supporting citations | Example citation |
|---|---:|---|
| What is machine unlearning? | 6 / 6 | 2209.00939 An Introduction to Machine Unlearning |
| How do graph neural networks work? | 6 / 6 | 2010.05234 A Practical Tutorial on Graph Neural Networks |
| What is transformer attention? | 6 / 6 | 2005.00928 Quantifying Attention Flow in Transformers |
| What is differential privacy? | 6 / 6 | 2006.05609 Learning With Differential Privacy |
| How is black hole thermodynamics studied? | 6 / 6 | 1410.1486 Black Hole Thermodynamics |
| What is single cell RNA sequencing used for? | 6 / 6 | 2509.25884 scUnified: An AI-Ready Standardized Resource for Single-Cell RNA Sequencing Analysis |
| How is reinforcement learning used in robotics? | 6 / 6 | 2210.07397 A Concise Introduction to Reinforcement Learning in Robotics |
| What is quantum error correction? | 6 / 6 | 1910.03672 Quantum Error Correction |
| What is climate model downscaling? | 6 / 6 | 2404.17752 Generative Diffusion-based Downscaling for Climate |
| How is protein structure predicted? | 6 / 6 | 1712.00407 Introduction to Protein Structure Prediction |
| What is Byzantine fault tolerance? | 6 / 6 | 1904.10067 Flexible Byzantine Fault Tolerance |
| What is causal inference from observational studies? | 6 / 6 | 2011.08047 Causal inference methods for combining randomized trials and observational studies |
| How does wav2vec speech recognition work? | 5 / 6 | 1904.05862 wav2vec: Unsupervised Pre-training for Speech Recognition |
| What are adversarial examples? | 6 / 6 | 1905.02175 Adversarial Examples Are Not Bugs, They Are Features |
| What is topological data analysis? | 6 / 6 | 1609.08227 Topological Data Analysis |
| What is federated learning? | 6 / 6 | 2402.00342 Survey of Privacy Threats and Countermeasures in Federated Learning |
| How is dark matter detected? | 6 / 6 | 1709.00688 Current status of direct dark matter detection experiments |
| What is compiler optimization? | 6 / 6 | 1111.4737 Compiler Optimization: A Case for the Transformation Tool Contest |
| How do recommender systems work? | 5 / 6 | 2209.01860 A Brief History of Recommender Systems |
| What is epidemic modeling? | 6 / 6 | 1803.01496 Stochastic Model of SIR Epidemic Modelling |

Notes from the citation review:

- wav2vec retrieval also returned a general speech-recognition paper, `2512.08973`.
- recommender retrieval also returned `2202.06709 How Do Vision Transformers Work?`, which does not support the question.
- With a Gemini free-tier key, `/ask` can write an answer from these retrieved papers. Until then the API returns the citations and `used_gemini: false`.

## 6. FastAPI and Streamlit click-path

OpenAPI docs loaded at `http://localhost:8000/docs`. Endpoints `/`, `/health`, `/search`, `/paper/{id}`, `/duplicates/{id}`, `/related/{id}`, `/subtopics/{category}`, and `/ask` all returned samples. Samples: [`outputs/validation/api_samples.json`](../../outputs/validation/api_samples.json).

Local Streamlit at `http://localhost:8501`:

- Home showed **API status: ok**
- Search returned 10 `cs.LG` machine-unlearning papers, opened paper detail and related papers
- Duplicate search showed both `1012.2528` and `1101.3076`; paper detail listed Jaccard **1.000**
- Subtopics loaded category charts, UMAP, trends, and keyword expanders
- Ask returned retrieval citations and the Gemini-key notice
