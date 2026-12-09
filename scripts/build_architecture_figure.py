"""Build doc/figures/architecture.{svg,png}: batch band -> Parquet hand-off -> local and public serving panels."""
from build_lsh_figures import BLUE, GREEN, GREY, t, write

ORANGE = "#c2410c"


def box(x, y, w, h, title, lines=(), fill="#ffffff", stroke=BLUE, chip=None):
    o = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="1.8"/>',
         t(x + w / 2, y + 22, title, "box", "middle", stroke, "700")]
    o += [t(x + w / 2, y + 41 + i * 17, line, "small", "middle") for i, line in enumerate(lines)]
    if chip:
        cw = 8 * len(chip) + 16
        o.append(f'<rect x="{x + (w - cw) / 2}" y="{y + h - 26}" width="{cw}" height="18" rx="9" fill="#f1f5f9" stroke="#cbd5e1"/>')
        o.append(t(x + w / 2, y + h - 13, chip, "small", "middle", GREY))
    return o


def arrow(x1, y1, x2, y2, dashed=False, color=GREY):
    dash = ' stroke-dasharray="5 4"' if dashed else ""
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="1.8"{dash} marker-end="url(#arr)"/>'


def path(points):
    return f'<polyline points="{" ".join(f"{x},{y}" for x, y in points)}" fill="none" stroke="{GREY}" stroke-width="1.8" marker-end="url(#arr)"/>'


def lane(x, y, w, h, label, fill, stroke, bottom=False):
    return [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{fill}" stroke="{stroke}" stroke-dasharray="6 4"/>',
            t(x + 16, y + h - 12 if bottom else y + 22, label, "small", fill=stroke, weight="700")]


def main():
    o = [t(30, 38, "End-to-end architecture", "title")]

    # Batch band.
    o += lane(20, 58, 860, 262, "BATCH · full corpus (3,224,542 papers) · Spark jobs + MiniLM encoder", "#f5f9fe", BLUE)
    o += box(50, 92, 220, 54, "Hugging Face snapshot", ["11 Parquet files, 3.22 M rows"], "#e8f1fb")
    o += box(340, 92, 200, 54, "Spark profile", ["counts, schema, categories"], "#e8f1fb")
    o += box(610, 92, 240, 54, "Spark clean", ["one row per paper"], "#e8f1fb")
    o += [arrow(270, 119, 336, 119), arrow(540, 119, 606, 119)]
    o.append(path([(730, 146), (730, 172), (170, 172), (170, 196)]))
    o.append(arrow(450, 172, 450, 196))
    o += box(50, 200, 240, 104, "Near-duplicates", ["Shingles → MinHash 128", "LSH 16×8 → Jaccard ≥ 0.8"], "#ecfdf5", GREEN, "dup_pairs · dup_groups")
    o += box(330, 200, 240, 104, "Embeddings", ["MiniLM, 384-d, title + abstract", "encoded outside Spark"], "#ecfdf5", GREEN, "embeddings")
    o += box(610, 200, 240, 104, "Subtopics", ["Bisecting K-Means, 8 categories", "keywords, UMAP, trends"], "#ecfdf5", GREEN, "subtopics · subtopic_meta")
    o.append(arrow(570, 252, 606, 252))

    # Parquet hand-off.
    o += [f'<line x1="{x}" y1="304" x2="{x}" y2="342" stroke="{GREY}" stroke-width="1.8"/>' for x in (170, 450, 730)]
    o.append(f'<line x1="170" y1="342" x2="730" y2="342" stroke="{GREY}" stroke-width="1.8"/>')
    o.append('<rect x="330" y="331" width="240" height="22" rx="11" fill="#ffffff" stroke="#cbd5e1"/>')
    o.append(t(450, 346, "Parquet artifacts, joined on id", "small", "middle", GREY, "700"))

    # Serving panels.
    o += lane(20, 370, 425, 262, "METHODOLOGY · Docker Compose, full index (this report)", "#f5f9fe", BLUE, True)
    o += lane(455, 370, 425, 262, "DEMO ONLY · AWS, 560,865 clustered papers, public site", "#fff7ed", ORANGE, True)
    o += [arrow(235, 342, 235, 404), arrow(665, 342, 665, 404)]
    local = [("Elasticsearch", "BM25 + int8 HNSW, 41.5 GB"), ("FastAPI", "RRF, duplicates, related, Ask"), ("Streamlit", "local website")]
    public = [("Export", "SQLite, BM25 postings, f16 vectors"), ("Lambda", "BM25 + exact cosine, RRF, Ask"), ("Amplify", "static public website")]
    for cx, rows, fill, stroke in [(235, local, "#e8f1fb", BLUE), (665, public, "#ffedd5", ORANGE)]:
        for i, (name, line) in enumerate(rows):
            y = 408 + i * 74
            o += box(cx - 135, y, 270, 52, name, [line], fill, stroke)
            if i:
                o.append(arrow(cx, y - 22, cx, y - 4))

    # Shared external LLM for Ask.
    o.append(f'<rect x="395" y="486" width="110" height="44" rx="22" fill="#ffffff" stroke="{ORANGE}" stroke-width="1.8"/>')
    o += [t(450, 505, "Gemini API", "box", "middle", ORANGE, "700"), t(450, 521, "Ask only", "small", "middle")]
    o += [arrow(370, 508, 391, 508, True), arrow(530, 508, 509, 508, True)]
    write("architecture", 900, 650, "\n  ".join(o))


if __name__ == "__main__":
    main()
