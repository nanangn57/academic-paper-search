"""Build the flow diagrams in doc/figures (Figures 1, 3-7, 10, 11) in one shared style."""
from build_architecture_figure import ORANGE, arrow, box, path
from build_lsh_figures import BLUE, GREEN, GREY, t, write

LB, LG, LO = "#e8f1fb", "#ecfdf5", "#fff7ed"


def snake(o, rows, ys, xs, w, h, fill, stroke):
    """Rows of boxes read left to right; each row wraps to the start of the next."""
    for r, (y, row) in enumerate(zip(ys, rows)):
        for c, (title, lines) in enumerate(row):
            o += box(xs[c], y, w, h, title, lines, fill, stroke)
            if c:
                o.append(arrow(xs[c - 1] + w, y + h / 2, xs[c] - 4, y + h / 2))
        if r + 1 < len(rows):
            mid = (y + h + ys[r + 1]) / 2
            o.append(path([(xs[-1] + w / 2, y + h), (xs[-1] + w / 2, mid), (xs[0] + w / 2, mid), (xs[0] + w / 2, ys[r + 1] - 4)]))


def badge(o, x, y, n, color):
    o.append(f'<circle cx="{x}" cy="{y}" r="12" fill="{color}"/>')
    o.append(t(x, y + 5, str(n), "small", "middle", "#ffffff", "700"))


def overview():
    o = [t(30, 38, "Overview: one batch pipeline, three course techniques, one website", "title")]
    o += box(60, 62, 330, 56, "arXiv metadata snapshot", ["3,224,635 rows, 11 Parquet files"], LB)
    o += box(510, 62, 330, 56, "Spark profile + clean", ["3,224,542 papers"], LB)
    o.append(arrow(390, 90, 506, 90))
    o.append(f'<line x1="675" y1="146" x2="740" y2="146" stroke="{GREY}" stroke-width="1.8"/>')
    o.append(path([(675, 118), (675, 146), (160, 146), (160, 200)]))
    o += [arrow(450, 146, 450, 200), arrow(740, 146, 740, 200)]
    for x, topic in [(160, "Finding similar items"), (450, "Search engine"), (740, "Clustering")]:
        o.append('<rect x="{}" y="160" width="170" height="20" rx="10" fill="#ffffff"/>'.format(x - 85))
        o.append(t(x, 175, topic, "small", "middle", GREY, "700"))
    cards = [("Near-duplicates", ["Shingles → MinHash 128", "LSH 16×8 → Jaccard ≥ 0.8"], "6,309 pairs"),
             ("Embeddings + search", ["MiniLM 384-d vectors", "BM25 + HNSW kNN, fused by RRF"], "3,224,542 vectors"),
             ("Subtopics", ["Bisecting K-Means, 8 categories", "c-TF-IDF names, UMAP"], "48 subtopics")]
    for i, (title, lines, chip) in enumerate(cards):
        o += box(30 + i * 290, 204, 260, 104, title, lines, LG, GREEN, chip)
    o.append(arrow(580, 256, 606, 256))
    feats = [("Duplicate list", ["on every paper page"]), ("Search + Ask", ["hybrid ranking, cited answers"]),
             ("Subtopic explorer", ["map, keywords, yearly trends"])]
    for i, (title, lines) in enumerate(feats):
        x = 30 + i * 290
        o.append(arrow(x + 130, 308, x + 130, 352))
        o += box(x, 356, 260, 56, title, lines, LO, ORANGE)
    o.append(t(450, 440, "Website features cover the 560,865 papers in the eight clustered categories.", "small", "middle", GREY))
    write("overview", 900, 460, "\n  ".join(o))


def batch_pipeline():
    o = [t(30, 38, "Batch jobs and the files they hand over", "title")]
    o += box(30, 62, 200, 76, "Snapshot", ["Hugging Face Parquet"], LB, BLUE, "3.22 M rows")
    o += box(270, 62, 200, 76, "00 profile", ["Spark aggregations"], LB, BLUE, "counts")
    o += box(510, 62, 360, 76, "01 clean", ["Spark: one row per paper"], LB, BLUE, "papers_clean.parquet")
    o += [arrow(230, 100, 266, 100), arrow(470, 100, 506, 100)]
    o.append(path([(690, 138), (690, 166), (127, 166), (127, 196)]))
    o.append(arrow(567, 166, 567, 196))
    o += box(30, 200, 195, 96, "02 MinHash", ["Spark mapPartitions"], LG, GREEN, "shingles, minhash")
    o += box(245, 200, 195, 96, "03 LSH + verify", ["Spark + GraphFrames"], LG, GREEN, "dup_pairs, groups")
    o += box(470, 200, 195, 96, "04 embed", ["MiniLM, PyArrow"], LG, GREEN, "embeddings")
    o += box(685, 200, 185, 96, "05 cluster", ["Spark MLlib, UMAP"], LG, GREEN, "subtopics, umap")
    o += [arrow(225, 248, 241, 248), arrow(665, 248, 681, 248)]
    o += [f'<line x1="{x}" y1="296" x2="{x}" y2="334" stroke="{GREY}" stroke-width="1.8"/>' for x in (342, 567, 777)]
    o.append(f'<line x1="230" y1="334" x2="777" y2="334" stroke="{GREY}" stroke-width="1.8"/>')
    o.append('<rect x="370" y="323" width="170" height="22" rx="11" fill="#ffffff" stroke="#cbd5e1"/>')
    o.append(t(455, 338, "+ papers_clean, joined on id", "small", "middle", GREY, "700"))
    o += [arrow(230, 334, 230, 372), arrow(660, 334, 660, 372)]
    o += box(30, 376, 400, 90, "06 index (methodology)", ["all 3,224,542 papers into Elasticsearch", "BM25 text fields + int8 HNSW vector field"], LB, BLUE, "41.5 GB index")
    o += box(450, 376, 420, 90, "07 export (cloud demo only)", ["keep the 560,865 clustered papers", "papers.sqlite · bm25.npz · embeddings.f16.npy · MiniLM ONNX"], LO, ORANGE, "→ Lambda container image")
    write("batch-pipeline", 900, 480, "\n  ".join(o))

def query_flow():
    o = [t(30, 38, "Cloud demo request flow (public site only)", "title")]
    o += box(30, 62, 250, 56, "Browser", ["pages from Amplify Hosting"], LB)
    o += box(330, 62, 540, 56, "Lambda Function URL · container, 3008 MB", ["loads the exported files into memory on cold start (about 1 min)"], LO, ORANGE)
    o.append(arrow(280, 90, 326, 90))
    for x, head in [(130, "Website page"), (440, "Lambda route"), (750, "Reads from memory")]:
        o.append(t(x, 146, head, "box", "middle", GREY, "700"))
    rows = [
        (("Search", ["query + filters"]), ("/search", ["BM25 + MiniLM cosine", "RRF k = 60, same filters on both"]),
         ("Export files", ["bm25.npz postings", "embeddings.f16.npy, MiniLM ONNX"]), LB, BLUE),
        (("Paper detail", ["one paper"]), ("/paper", ["record, duplicate list,", "related: cosine in same subtopic"]),
         ("Export files", ["papers.sqlite", "duplicates.json, vectors"]), LB, BLUE),
        (("Subtopics", ["one category"]), ("/subtopics/{category}", ["names, keywords, trends, map"]),
         ("Export files", ["subtopics.json", "(meta + UMAP sample)"]), LB, BLUE),
        (("Ask", ["a question"]), ("/ask", ["hybrid search → top 6 papers", "no key: return the papers"]),
         ("Gemini API", ["answers from those 6", "cites arXiv IDs"]), "#ffffff", ORANGE),
    ]
    for i, (page, api, src, fill, stroke) in enumerate(rows):
        y = 160 + i * 92
        o += box(30, y, 200, 76, page[0], page[1], LB)
        o += box(300, y, 280, 76, api[0], api[1], LO, ORANGE)
        o += box(650, y, 220, 76, src[0], src[1], fill, stroke)
        for x1, x2 in [(230, 300), (580, 650)]:
            o += [arrow(x1, y + 32, x2 - 4, y + 32), arrow(x2, y + 46, x1 + 4, y + 46)]
    o.append(t(450, 548, "All routes cover only the 560,865 clustered papers. The Gemini key stays on Lambda.", "small", "middle", GREY))
    write("query-flow", 900, 566, "\n  ".join(o))


def spark_flow():
    o = [t(30, 38, "Spark operators in each batch job", "title")]
    xs, w, h = [30, 202, 374, 546, 718], 152, 56
    rows = [
        (84, "PREPARE · jobs 00–01", LB, BLUE, [("read.parquet", ["11 snapshot files"]), ("Profile", ["groupBy counts"]),
                                                ("Clean", ["withColumn, filter"]), ("Dedup by id", ["window row_number"]), ("write.parquet", ["papers_clean"])]),
        (214, "NEAR-DUPLICATES · jobs 02–03", LG, GREEN, [("mapPartitions", ["shingles + MinHash"]), ("explode", ["16 band rows / paper"]),
                                                          ("groupBy bucket", ["shuffle · cap 40"]), ("join + Jaccard", ["keep J ≥ 0.8"]), ("GraphFrames", ["connected components"])]),
        (344, "SUBTOPICS · job 05 (also reads embeddings.parquet from the MiniLM job)", LO, ORANGE,
         [("join", ["papers + embeddings"]), ("sample", ["≤ 20,000 per category"]), ("MLlib fit", ["Bisecting K-Means"]),
          ("transform", ["assign every paper"]), ("write.parquet", ["subtopics"])]),
    ]
    for label_y, label, fill, stroke, cells in rows:
        o.append(t(30, label_y, label, "small", fill=stroke, weight="700"))
        y = label_y + 12
        for c, (title, lines) in enumerate(cells):
            o += box(xs[c], y, w, h, title, lines, fill, stroke)
            if c:
                o.append(arrow(xs[c - 1] + w, y + h / 2, xs[c] - 4, y + h / 2))
    o.append(f'<polyline points="794,152 794,180 14,180 14,384 26,384" fill="none" stroke="{GREY}" stroke-width="1.8" marker-end="url(#arr)"/>')
    o.append(arrow(14, 254, 26, 254))
    write("spark-flow", 900, 430, "\n  ".join(o))


def near_duplicates():
    o = [t(30, 38, "Near-duplicate methodology", "title")]
    rows = [[("Cleaned abstracts", ["3,224,542 papers"]), ("Word 3-shingles", ["CRC32 → 32-bit IDs"]), ("MinHash signature", ["128 values per paper"])],
            [("16 bands × 8 rows", ["AND inside a band"]), ("Bucket per band", ["OR across bands"]), ("Candidate pairs", ["12,095 (cap 40 per bucket)"])],
            [("Exact Jaccard", ["on shingle sets"]), ("Keep J ≥ 0.8", ["6,309 verified pairs"]), ("GraphFrames", ["4,222 groups, 8,913 papers"])]]
    snake(o, rows, [70, 186, 302], [30, 305, 580], 240, 60, LG, GREEN)
    for y, label in [(100, "1–2"), (216, "3"), (332, "4")]:
        o.append(t(886, y + 4, f"Step {label}", "small", "end", GREY, "700"))
    write("near-duplicates", 900, 390, "\n  ".join(o))


def hybrid_search():
    o = [t(30, 38, "Hybrid search ranking (Elasticsearch, full index)", "title")]
    o += box(330, 62, 240, 50, "User query + filters", [], LB)
    o.append(path([(390, 112), (390, 140), (210, 140), (210, 166)]))
    o.append(path([(510, 112), (510, 140), (690, 140), (690, 166)]))
    o += box(40, 170, 340, 96, "BM25 inverted index", ["title^3, abstract, authors; English stemming", "k1 = 1.2, b = 0.75"], LB, BLUE, "filters: category, subtopic, year")
    o += box(520, 170, 340, 96, "MiniLM kNN on int8 HNSW graph", ["m = 16, ef_construction = 100", "num_candidates = max(100, 5 × k)"], LG, GREEN, "same filters inside kNN")
    o.append(path([(210, 266), (210, 294), (400, 294), (400, 318)]))
    o.append(path([(690, 266), (690, 294), (500, 294), (500, 318)]))
    o.append(t(220, 286, "top max(3× size, 30)", "small", fill=GREY))
    o.append(t(680, 286, "top max(3× size, 30)", "small", "end", GREY))
    o += box(250, 322, 400, 62, "Reciprocal Rank Fusion", ["score(d) = Σ 1 / (60 + rank_i(d))"], LO, ORANGE)
    o.append(arrow(450, 384, 450, 414))
    o += box(330, 418, 240, 56, "Top results", ["size papers in RRF order"], LB)
    write("hybrid-search", 900, 490, "\n  ".join(o))

def subtopics():
    o = [t(30, 38, "Subtopic discovery inside one category", "title")]
    top = [(1, "Papers + vectors", ["primary category only", "MiniLM 384-d"], "8 categories"),
           (2, "Choose k", ["k = 5…30, max silhouette", "sample ≤ 8,000 papers"], "cs.DS → k = 9"),
           (3, "Fit + assign", ["Bisecting K-Means on ≤ 20,000", "then label every paper"], "560,865 papers")]
    bottom = [(4, "Describe", ["c-TF-IDF keywords, name", "5 representative papers"], "48 subtopics"),
              (5, "Map", ["PCA 40 → UMAP 2D", "3,000-paper sample"], "24,000 points"),
              (5, "Trends", ["papers per subtopic", "per year (v1)"], "Subtopics page")]
    for row, y in [(top, 66), (bottom, 236)]:
        for i, (n, title, lines, chip) in enumerate(row):
            x = 30 + i * 290
            o += box(x, y, 260, 100, title, lines, LB, BLUE, chip)
            badge(o, x + 18, y + 18, n, BLUE)
    o += [arrow(290, 116, 316, 116), arrow(580, 116, 606, 116)]
    o.append(path([(740, 166), (740, 200), (160, 200), (160, 232)]))
    o += [arrow(450, 200, 450, 232), arrow(740, 200, 740, 232)]
    o.append(t(450, 362, "Numbers match Steps 1–5 in section 5.4.", "small", "middle", GREY))
    write("subtopics", 900, 380, "\n  ".join(o))


if __name__ == "__main__":
    for build in (overview, batch_pipeline, query_flow, spark_flow, near_duplicates, hybrid_search, subtopics):
        build()
