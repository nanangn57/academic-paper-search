"""Build the LSH banding diagram and S-curve analysis figures for doc/report.md.

Writes SVG + PNG (via rsvg-convert, 1600 px wide) into doc/figures and prints the
b x r comparison table used in the report.
"""
import subprocess
from pathlib import Path

import numpy as np

FIG = Path(__file__).resolve().parents[1] / "doc" / "figures"
B, R, TARGET = 16, 8, 0.8
BLUE, INK, GREY, RED, GREEN, MAGENTA, AMBER = "#0b4f8a", "#334155", "#475569", "#dc2626", "#0f766e", "#c026d3", "#d97706"

HEAD = f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{{w}}" height="{{h}}" viewBox="0 0 {{w}} {{h}}">
  <rect width="100%" height="100%" fill="#ffffff"/>
  <defs>
    <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="{GREY}"/></marker>
    <marker id="arrM" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="{MAGENTA}"/></marker>
    <marker id="arrG" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="{GREEN}"/></marker>
    <marker id="arrR" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="{RED}"/></marker>
  </defs>
  <style>
    text {{{{ font-family: Arial, Helvetica, sans-serif; fill: {INK}; }}}}
    .title {{{{ font-size: 22px; font-weight: 700; fill: {BLUE}; }}}}
    .box {{{{ font-size: 14px; }}}}
    .small {{{{ font-size: 12px; }}}}
    .axis {{{{ font-size: 13px; }}}}
  </style>
"""


def p_candidate(s, b=B, r=R):
    return 1 - (1 - np.asarray(s) ** r) ** b


def write(name, w, h, body):
    svg = FIG / f"{name}.svg"
    svg.write_text(HEAD.format(w=w, h=h) + body + "\n</svg>\n")
    subprocess.run(["rsvg-convert", "-w", "1600", "-o", str(FIG / f"{name}.png"), str(svg)], check=True)


def t(x, y, s, cls="box", anchor="start", fill=None, weight=None):
    # style= because the stylesheet's text fill would override a fill attribute.
    extra = (f' style="fill:{fill}"' if fill else "") + (f' font-weight="{weight}"' if weight else "")
    return f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}"{extra}>{s}</text>'


def banding_diagram():
    o = [t(30, 36, f"LSH banding on the signature matrix M (b = {B} bands, r = {R} rows)", "title")]
    mx0, mx1 = 140, 520
    # Buckets for band 1.
    bx0, bw, by = 150, 60, 74
    o.append(t(mx0 + (mx1 - mx0) / 2, 64, "Buckets for band 1 (key = BLAKE2b of the 8 values)", "small", "middle"))
    for i in range(6):
        fill = "#ecfdf5" if i == 3 else "#fdf3dc"
        stroke = GREEN if i == 3 else "#b7791f"
        o.append(f'<rect x="{bx0 + i * bw}" y="{by}" width="{bw}" height="44" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
    # Matrix M: band 1 tall and highlighted, then bands 2, 3, ..., 16.
    strips = [("band 1", 230, 290), ("band 2", 290, 325), ("band 3", 325, 360), ("⋮", 360, 395), ("band 16", 395, 430)]
    o.append(f'<rect x="{mx0}" y="230" width="{mx1 - mx0}" height="200" fill="#e8f1fb" stroke="{BLUE}" stroke-width="1.8"/>')
    for name, y0, y1 in strips:
        o.append(f'<line x1="{mx0 - 30}" y1="{y0}" x2="{mx1 + 30}" y2="{y0}" stroke="{GREY}" stroke-width="1"/>')
        o.append(t(mx0 - 36, (y0 + y1) / 2 + 4, name, "small", "end"))
    o.append(f'<line x1="{mx0 - 30}" y1="430" x2="{mx1 + 30}" y2="430" stroke="{GREY}" stroke-width="1"/>')
    # One band-1 slice per paper, hashed to a bucket; P2 and P6 collide.
    cols = [0, 3, 1, 2, 4, 3, 5]
    for c in range(7):
        x = mx0 + 30 + c * 52
        o.append(f'<rect x="{x - 9}" y="236" width="18" height="48" fill="{MAGENTA}" stroke="#86198f" stroke-width="1"/>')
        o.append(t(x, 450, f"P{c + 1}", "small", "middle", weight="700" if c in (1, 5) else None))
        tx = bx0 + cols[c] * bw + 18 + (c % 3) * 12
        cand = c in (1, 5)
        o.append(f'<line x1="{x}" y1="236" x2="{tx}" y2="{by + 46}" stroke="{GREEN if cand else MAGENTA}" '
                 f'stroke-width="{2.6 if cand else 1.4}" marker-end="url(#{"arrG" if cand else "arrM"})"/>')
    o.append(t(mx0 + (mx1 - mx0) / 2, 470, "Matrix M: one column of 128 MinHash values per paper", "small", "middle", BLUE, "700"))
    o.append(t(mx0 + (mx1 - mx0) / 2, 488, "P2 = 1012.2528, P6 = 1101.3076 (identical abstracts)", "small", "middle", GREEN))
    # Right-hand annotations.
    ax = 600
    o.append(f'<line x1="{ax - 10}" y1="96" x2="{bx0 + 6 * bw + 8}" y2="96" stroke="{RED}" stroke-width="1.6" stroke-dasharray="6 4" marker-end="url(#arrR)"/>')
    o += [t(ax, 84, "P2 and P6 land in the same bucket:", "box"),
          t(ax, 103, "all 8 values match, so they become a", "box"),
          t(ax, 122, "candidate pair", "box", fill=GREEN, weight="700")]
    o.append(f'<line x1="{ax - 10}" y1="176" x2="490" y2="176" stroke="{RED}" stroke-width="1.6" stroke-dasharray="6 4" marker-end="url(#arrR)"/>')
    o += [t(ax, 168, "P6 and P7 land in different buckets:", "box"),
          t(ax, 187, "not a candidate from band 1, but any", "box"),
          t(ax, 206, f"of the other {B - 1} bands can still match (OR)", "box")]
    # r rows and b bands brackets.
    o.append(f'<line x1="{mx1 + 46}" y1="232" x2="{mx1 + 46}" y2="288" stroke="{GREY}" stroke-width="1.4" marker-start="url(#arr)" marker-end="url(#arr)"/>')
    o.append(t(mx1 + 56, 265, f"r = {R} rows: AND (all must match)", "box", fill=BLUE, weight="700"))
    o.append(f'<line x1="{mx1 + 46}" y1="296" x2="{mx1 + 46}" y2="428" stroke="{GREY}" stroke-width="1.4" marker-end="url(#arr)"/>')
    o.append(t(mx1 + 56, 365, f"b = {B} bands, {B} × {R} = 128", "box", fill=BLUE, weight="700"))
    o.append(t(mx1 + 56, 384, "each band repeats this hashing", "small"))
    o.append(t(mx1 + 56, 400, "with its own buckets", "small"))
    o.append(t(30, 512, "Buckets holding more than 40 papers are dropped as boilerplate before pairs are formed.", "small"))
    write("lsh-banding", 900, 530, "\n  ".join(o))


def s_curve():
    x0, x1, y0, y1 = 90, 590, 440, 80  # plot box: s in [0,1] -> x, P in [0,1] -> y
    X = lambda s: x0 + s * (x1 - x0)
    Y = lambda p: y0 - p * (y0 - y1)
    pts = lambda ss, ps: " ".join(f"{X(a):.1f},{Y(b):.1f}" for a, b in zip(ss, ps))
    s = np.linspace(0, 1, 401)
    p = p_candidate(s)
    lo, hi = s <= TARGET, s >= TARGET
    o = [t(30, 36, "LSH S-curve vs the ideal threshold at Jaccard 0.8", "title")]
    # False positives: under the curve left of 0.8. False negatives: above it right of 0.8.
    o.append(f'<polygon points="{X(0)},{Y(0)} {pts(s[lo], p[lo])} {X(TARGET)},{Y(0)}" fill="{AMBER}" fill-opacity="0.28"/>')
    o.append(f'<polygon points="{X(TARGET)},{Y(1)} {pts(s[hi], p[hi])} {X(1)},{Y(1)}" fill="{RED}" fill-opacity="0.35"/>')
    for v in np.arange(0, 1.01, 0.1):
        o.append(f'<line x1="{X(v):.1f}" y1="{y0}" x2="{X(v):.1f}" y2="{y1}" stroke="#e2e8f0"/>')
        o.append(f'<line x1="{x0}" y1="{Y(v):.1f}" x2="{x1}" y2="{Y(v):.1f}" stroke="#e2e8f0"/>')
        o.append(t(f"{X(v):.1f}", y0 + 18, f"{v:.1f}", "axis", "middle"))
        o.append(t(x0 - 8, f"{Y(v) + 4:.1f}", f"{v:.1f}", "axis", "end"))
    o.append(f'<rect x="{x0}" y="{y1}" width="{x1 - x0}" height="{y0 - y1}" fill="none" stroke="{GREY}"/>')
    for b, r in [(32, 4), (8, 16)]:
        o.append(f'<polyline points="{pts(s, p_candidate(s, b, r))}" fill="none" stroke="#94a3b8" stroke-width="1.6" stroke-dasharray="5 4"/>')
    o.append(t(X(0.36), Y(0.62), "32 × 4", "small", fill="#64748b"))
    o.append(t(X(0.905), Y(0.42), "8 × 16", "small", fill="#64748b"))
    o.append(f'<polyline points="{X(0)},{Y(0)} {X(TARGET)},{Y(0)} {X(TARGET)},{Y(1)} {X(1)},{Y(1)}" fill="none" stroke="{RED}" stroke-width="2.6"/>')
    o.append(f'<polyline points="{pts(s, p)}" fill="none" stroke="{BLUE}" stroke-width="3"/>')
    th = (1 / B) ** (1 / R)
    o.append(f'<line x1="{X(th):.1f}" y1="{y0}" x2="{X(th):.1f}" y2="{y1}" stroke="{BLUE}" stroke-dasharray="3 3"/>')
    o.append(t(f"{X(th) - 6:.1f}", f"{Y(0.75):.1f}", f"(1/b)^(1/r) ≈ {th:.2f}", "small", "end", BLUE))
    pm = float(p_candidate(TARGET))
    o.append(f'<circle cx="{X(TARGET)}" cy="{Y(pm):.1f}" r="5" fill="{BLUE}"/>')
    o.append(f'<rect x="{X(TARGET) - 140}" y="{Y(pm) - 9:.1f}" width="128" height="18" fill="#ffffff"/>')
    o.append(t(f"{X(TARGET) - 10}", f"{Y(pm) + 4:.1f}", f"s = 0.8 → P = {pm:.3f}", "small", "end", fill=BLUE, weight="700"))
    o.append(t((x0 + x1) / 2, y0 + 42, "Jaccard similarity s of two abstracts", "box", "middle"))
    o.append(f'<text class="box" x="34" y="{(y0 + y1) / 2}" text-anchor="middle" transform="rotate(-90 34 {(y0 + y1) / 2})">Probability of becoming a candidate</text>')
    # Legend.
    lx, ly = 625, 100
    legend = [(f'<line x1="{lx}" y1="{ly}" x2="{lx + 28}" y2="{ly}" stroke="{BLUE}" stroke-width="3"/>', f"Ours: b = {B}, r = {R}", "1 − (1 − s⁸)¹⁶"),
              (f'<line x1="{lx}" y1="{ly + 52}" x2="{lx + 28}" y2="{ly + 52}" stroke="{RED}" stroke-width="2.6"/>', "Ideal step at s = 0.8", "P = 0 below, 1 above"),
              (f'<line x1="{lx}" y1="{ly + 104}" x2="{lx + 28}" y2="{ly + 104}" stroke="#94a3b8" stroke-width="1.6" stroke-dasharray="5 4"/>', "Other splits of 128", "32 × 4 and 8 × 16"),
              (f'<rect x="{lx}" y="{ly + 146}" width="28" height="14" fill="{AMBER}" fill-opacity="0.28"/>', "False positives", "s &lt; 0.8 but candidate; removed by exact Jaccard"),
              (f'<rect x="{lx}" y="{ly + 198}" width="28" height="14" fill="{RED}" fill-opacity="0.35"/>', "False negatives", "s ≥ 0.8 but never a candidate; lost")]
    for i, (mark, a, b) in enumerate(legend):
        o += [mark, t(lx + 38, ly + 5 + i * 52, a, "box", weight="700"), t(lx + 38, ly + 23 + i * 52, b, "small")]
    write("lsh-s-curve", 960, 500, "\n  ".join(o))


def table():
    s = np.linspace(0, 1, 100001)
    print("b x r | threshold | P(0.5) P(0.7) P(0.8) P(0.9) | FP area | FN area")
    for b, r in [(64, 2), (32, 4), (16, 8), (8, 16), (4, 32)]:
        p = p_candidate(s, b, r)
        fp = np.trapezoid(np.where(s < TARGET, p, 0), s)
        fn = np.trapezoid(np.where(s >= TARGET, 1 - p, 0), s)
        probs = " ".join(f"{p_candidate(v, b, r):.3f}" for v in (0.5, 0.7, 0.8, 0.9))
        print(f"{b} x {r} | {(1 / b) ** (1 / r):.2f} | {probs} | {fp:.3f} | {fn:.4f}")


if __name__ == "__main__":
    assert abs(p_candidate(0.8) - 0.947) < 1e-3  # matches the table in report.md 5.2
    banding_diagram()
    s_curve()
    table()
