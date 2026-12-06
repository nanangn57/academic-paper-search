const CATEGORY_NAMES = {
  "cs.CV": "Computer Vision and Pattern Recognition",
  "cs.LG": "Machine Learning",
  "cs.CL": "Computation and Language",
  "cs.AI": "Artificial Intelligence",
  "cs.CR": "Cryptography and Security",
  "stat.ME": "Statistics Methodology",
  "stat.ML": "Statistics Machine Learning",
  "cs.DS": "Data Structures and Algorithms",
};
const FILTER_CATEGORIES = ["", ...Object.keys(CATEGORY_NAMES)];
const API = window.ARXIVLENS_API;

const state = {
  search: null,
  selectedId: null,
  ask: null,
  askSelectedId: null,
  searchForm: {
    q: "machine unlearning",
    category: "",
    subtopic: "",
    year_from: "1991",
    year_to: "2026",
    size: "10",
  },
  askForm: {
    question: "What is machine unlearning?",
    category: "",
  },
};

function categoryLabel(code, empty = "All clustered categories") {
  if (!code) return empty;
  return CATEGORY_NAMES[code] ? `${CATEGORY_NAMES[code]} (${code})` : code;
}

function arxivUrl(id) {
  return `https://arxiv.org/abs/${id}`;
}

async function api(path, options) {
  const response = await fetch(`${API}${path}`, options);
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.detail || `Request failed (${response.status})`);
  }
  return payload;
}

function page() {
  const hash = (location.hash || "#about").replace("#", "");
  return ["about", "search", "subtopics", "ask"].includes(hash) ? hash : "about";
}

function setActiveNav() {
  document.querySelectorAll("nav a").forEach((link) => {
    link.classList.toggle("active", link.dataset.page === page());
  });
}

function optionsHtml(values, selected, emptyLabel) {
  return values
    .map((value) => {
      const label = value ? categoryLabel(value, "") : emptyLabel;
      return `<option value="${value}" ${value === selected ? "selected" : ""}>${label}</option>`;
    })
    .join("");
}

function paperCard(paper, selectedId, openAttr) {
  const selected = paper.id === selectedId;
  return `<article class="card result ${selected ? "selected" : ""}">
    ${selected ? '<div class="caption">Now viewing</div>' : ""}
    <strong>${paper.title || paper.id}</strong>
    <div>${paper.id} · ${paper.year || ""} · ${categoryLabel(paper.primary_category, "")}${paper.rrf_score != null ? ` · RRF ${Number(paper.rrf_score).toFixed(4)}` : ""}</div>
    ${paper.subtopic_label ? `<div class="caption">Subtopic: ${paper.subtopic_label}</div>` : ""}
    <p>${(paper.abstract || "").slice(0, 280)}${(paper.abstract || "").length > 280 ? "..." : ""}</p>
    <button ${selected ? "disabled" : ""} data-open="${paper.id}" ${openAttr || ""}>${selected ? "Viewing" : "Open paper"}</button>
  </article>`;
}

function escapeHtml(text) {
  return String(text || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function relatedRow(id, text, label) {
  return `<div class="related-row">
    <div class="related-text"><a href="${arxivUrl(id)}" target="_blank" rel="noreferrer">${escapeHtml(id)}</a>${text ? ` · ${escapeHtml(text)}` : ""}</div>
    <button data-open="${escapeHtml(id)}">${label}</button>
  </div>`;
}

function detailHtml(paper) {
  if (!paper) {
    return `<div class="empty">Open a paper from the results. The abstract, duplicates, and related papers appear here.</div>`;
  }
  const dups = paper.duplicates || [];
  const related = paper.related || [];
  return `<div class="card">
    <button class="secondary" data-close="1">Close paper</button>
    <h2>${escapeHtml(paper.title || paper.id)}</h2>
    <div>${escapeHtml(paper.id)} · ${paper.year} · ${categoryLabel(paper.primary_category, "")}</div>
    ${paper.subtopic_label ? `<div class="caption">Subtopic: ${escapeHtml(paper.subtopic_label)}</div>` : ""}
    <p>${escapeHtml(paper.authors || "")}</p>
    <p>${escapeHtml(paper.abstract || "")}</p>
    <p><a href="${arxivUrl(paper.id)}" target="_blank" rel="noreferrer">Open on arXiv</a></p>
    <h3>Possible duplicates</h3>
    ${dups.length ? `<div class="related-list">${dups.map((dup) => relatedRow(dup.id, `Jaccard ${Number(dup.jaccard).toFixed(3)}`, "Open duplicate")).join("")}</div>` : '<div class="caption">No near-duplicate with Jaccard ≥ 0.8 inside the clustered set.</div>'}
    <h3>Related papers</h3>
    ${related.length ? `<div class="related-list">${related.map((item) => relatedRow(item.id, item.title || "", "Open related")).join("")}</div>` : '<div class="caption">No related papers returned.</div>'}
  </div>`;
}

async function renderAbout() {
  const app = document.getElementById("app");
  app.innerHTML = `<h1>About</h1>
    <p>arXivLens helps you find and read a selected set of arXiv papers. The site covers <strong>560,865</strong> papers in computer vision, machine learning, language, AI, security, statistics, and algorithms.</p>
    <p>Use Search to look up papers, Subtopics to see how each category is grouped, and Ask to get a short answer with the papers that support it.</p>
    <h2>What you can do</h2>
    <ul>
      <li><strong>Search</strong> finds papers by keywords and meaning. Open a result to read the abstract, near-duplicates, and related papers.</li>
      <li><strong>Subtopics</strong> groups similar papers inside one category, with a treemap, a map of nearby papers, and yearly trends.</li>
      <li><strong>Ask</strong> retrieves the closest papers, then writes a cited answer from those papers only.</li>
    </ul>
    <h2>How it works</h2>
    <ul>
      <li>Keyword search uses BM25. Meaning search uses paper embeddings, then the two rankings are combined.</li>
      <li>Near-duplicates come from MinHash and LSH. Related papers are nearby papers in the same embedding space.</li>
      <li>Subtopics use Bisecting K-Means clustering. The map is a UMAP projection of the paper embeddings.</li>
    </ul>
    <div id="about-status" class="caption">Checking API…</div>`;
  try {
    const health = await api("/health");
    const stats = await api("/stats");
    document.getElementById("about-status").innerHTML = `
      <div class="metrics">
        <div class="metric"><span>API status</span><strong>${health.status}</strong></div>
        <div class="metric"><span>Clustered papers</span><strong>${Number(stats.papers || 0).toLocaleString()}</strong></div>
        <div class="metric"><span>Years</span><strong>${stats.year_min}–${stats.year_max}</strong></div>
      </div>
      <table><thead><tr><th>Category</th><th>Papers</th><th>k</th><th>Silhouette</th></tr></thead>
      <tbody>${(stats.categories || []).map((row) => `<tr><td>${categoryLabel(row.category, "")}</td><td>${row.papers}</td><td>${row.k ?? ""}</td><td>${row.silhouette ?? ""}</td></tr>`).join("")}</tbody></table>`;
  } catch (error) {
    document.getElementById("about-status").innerHTML = `<div class="empty">API is not reachable: ${error.message}</div>`;
  }
}

async function renderSearch() {
  const app = document.getElementById("app");
  const payload = state.search;
  const formState = state.searchForm;
  app.innerHTML = `<h1>Search</h1>
    <p class="caption">Results stay inside the 560,865 clustered papers. Near-duplicates remain visible.</p>
    <form id="search-form" class="panel stack">
      <label>Query <input name="q" value="${formState.q}" /></label>
      <label>Primary category <select name="category">${optionsHtml(FILTER_CATEGORIES, formState.category, "All clustered categories")}</select></label>
      <div class="row">
        <label>Subtopic label <input name="subtopic" value="${formState.subtopic}" /></label>
        <label>Year from <input name="year_from" type="number" min="1991" max="2026" value="${formState.year_from}" /></label>
        <label>Year to <input name="year_to" type="number" min="1991" max="2026" value="${formState.year_to}" /></label>
      </div>
      <label>Results <input name="size" type="range" min="5" max="20" value="${formState.size}" /></label>
      <button type="submit">Search</button>
    </form>
    <div id="search-error"></div>
    ${payload ? `<p class="caption">${payload.count} results. Open a paper to inspect it beside the list.</p>
      <div class="split">
        <div class="stack">${(payload.results || []).map((item) => paperCard(item, state.selectedId)).join("")}</div>
        <div class="detail" id="search-detail">${detailHtml(null)}</div>
      </div>` : ""}`;
  document.getElementById("search-form").onsubmit = async (event) => {
    event.preventDefault();
    const form = new FormData(event.target);
    state.searchForm = {
      q: form.get("q"),
      category: form.get("category") || "",
      subtopic: form.get("subtopic") || "",
      year_from: form.get("year_from"),
      year_to: form.get("year_to"),
      size: form.get("size"),
    };
    const params = new URLSearchParams({
      q: form.get("q"),
      size: form.get("size"),
      year_from: form.get("year_from"),
      year_to: form.get("year_to"),
    });
    if (form.get("category")) params.set("category", form.get("category"));
    if ((form.get("subtopic") || "").trim()) params.set("subtopic", form.get("subtopic").trim());
    try {
      state.search = await api(`/search?${params.toString()}`);
      state.selectedId = null;
      await renderSearch();
    } catch (error) {
      document.getElementById("search-error").innerHTML = `<div class="empty">Search failed: ${error.message}</div>`;
    }
  };
  if (state.selectedId) {
    try {
      document.getElementById("search-detail").innerHTML = detailHtml(await api(`/paper/${encodeURIComponent(state.selectedId)}`));
    } catch (error) {
      document.getElementById("search-detail").innerHTML = `<div class="empty">${error.message}</div>`;
    }
  }
}

async function renderSubtopics() {
  const app = document.getElementById("app");
  const category = state.subtopicCategory || "cs.CV";
  app.innerHTML = `<h1>Subtopics</h1>
    <p class="caption">Bisecting K-Means subtopics for the eight clustered categories.</p>
    <div class="panel stack">
      <label>Category <select id="subtopic-category">${optionsHtml(Object.keys(CATEGORY_NAMES), category, "")}</select></label>
    </div>
    <div id="subtopic-body" class="caption">Loading…</div>`;
  document.getElementById("subtopic-category").onchange = async (event) => {
    state.subtopicCategory = event.target.value;
    await renderSubtopics();
  };
  try {
    const payload = await api(`/subtopics/${encodeURIComponent(category)}`);
    const total = (payload.subtopics || []).reduce((sum, item) => sum + Number(item.papers || 0), 0) || 1;
    document.getElementById("subtopic-body").innerHTML = `
      <p class="caption">${payload.papers} papers · k=${payload.k} · silhouette=${payload.best_silhouette}</p>
      <div class="panel chart-panel"><div id="treemap" class="chart"></div></div>
      <div class="panel stack chart-panel">
        <label>Show papers up to year <input id="year-cut" type="range" /></label>
        <div id="umap" class="chart"></div>
      </div>
      <div class="panel chart-panel"><div id="trends" class="chart"></div></div>
      <div class="stack">
        ${(payload.subtopics || []).map((item) => `<details class="card"><summary>${item.name} · ${item.papers} papers</summary>
          <p>Keywords: ${(item.keywords || []).join(", ")}</p>
          ${(item.representatives || []).map((paper) => `<div>${paper.id} · ${paper.title}</div>`).join("")}
        </details>`).join("")}
      </div>`;
    Plotly.newPlot("treemap", [{
      type: "treemap",
      labels: (payload.subtopics || []).map((item) => `${item.name}, ${(100 * Number(item.papers || 0) / total).toFixed(2)}%`),
      parents: (payload.subtopics || []).map(() => ""),
      values: (payload.subtopics || []).map((item) => item.papers),
      textinfo: "label",
    }], { title: `${categoryLabel(category, "")} papers by subtopic`, margin: { t: 48, l: 0, r: 0, b: 0 } }, { responsive: true });
    const umap = payload.umap || [];
    if (umap.length) {
      const years = umap.map((row) => Number(row.year));
      const minYear = Math.min(...years);
      const maxYear = Math.max(...years);
      const slider = document.getElementById("year-cut");
      slider.min = minYear;
      slider.max = maxYear;
      slider.value = maxYear;
      const draw = () => {
        const shown = umap.filter((row) => Number(row.year) <= Number(slider.value));
        const labels = [...new Set(shown.map((row) => row.subtopic_label))];
        Plotly.newPlot("umap", labels.map((label) => ({
          type: "scatter",
          mode: "markers",
          name: label,
          x: shown.filter((row) => row.subtopic_label === label).map((row) => row.x),
          y: shown.filter((row) => row.subtopic_label === label).map((row) => row.y),
          text: shown.filter((row) => row.subtopic_label === label).map((row) => `${row.id} · ${row.year}`),
          marker: { size: 6 },
        })), { title: `${categoryLabel(category, "")} subtopic map` }, { responsive: true });
      };
      slider.oninput = draw;
      draw();
    }
    const trends = payload.trends || [];
    if (trends.length) {
      const labels = [...new Set(trends.map((row) => row.subtopic_label))];
      Plotly.newPlot("trends", labels.map((label) => ({
        type: "scatter",
        mode: "lines",
        name: label,
        x: trends.filter((row) => row.subtopic_label === label).map((row) => row.year),
        y: trends.filter((row) => row.subtopic_label === label).map((row) => row.papers),
      })), { title: "Papers per subtopic per year" }, { responsive: true });
    }
  } catch (error) {
    document.getElementById("subtopic-body").innerHTML = `<div class="empty">${error.message}</div>`;
  }
}

function linkify(text) {
  return escapeHtml(text).replace(/\b(\d{4}\.\d{4,5}(?:v\d+)?|[a-z\-]+(?:\.[A-Za-z]{2})?\/\d{7})\b/g, (id) => `<a href="${arxivUrl(id)}" target="_blank" rel="noreferrer">${id}</a>`);
}

function answerHtml(text) {
  const raw = String(text || "").trim();
  if (!raw) return "";
  const lines = raw.split(/\n+/).map((line) => line.trim()).filter(Boolean);
  const bullet = /^([-*•]|\d+[.)])\s+/;
  if (lines.length > 1 && lines.every((line) => bullet.test(line) || lines.filter((item) => bullet.test(item)).length >= 2)) {
    const items = lines.map((line) => line.replace(bullet, "")).filter(Boolean);
    return `<ul class="answer-list">${items.map((item) => `<li>${linkify(item)}</li>`).join("")}</ul>`;
  }
  if (/\s+[*-]\s+/.test(raw)) {
    const parts = raw.split(/\s+[*-]\s+/).map((part) => part.trim()).filter(Boolean);
    const lead = parts.length > 1 && !bullet.test(raw) ? parts.shift() : "";
    return `${lead ? `<p>${linkify(lead)}</p>` : ""}<ul class="answer-list">${parts.map((item) => `<li>${linkify(item)}</li>`).join("")}</ul>`;
  }
  return `<ul class="answer-list"><li>${linkify(raw)}</li></ul>`;
}

function rememberAskForm() {
  const question = document.getElementById("ask-question");
  const category = document.getElementById("ask-category");
  if (!question || !category) return;
  state.askForm = {
    question: question.value,
    category: category.value || "",
  };
}

async function renderAsk() {
  const app = document.getElementById("app");
  const payload = state.ask;
  const formState = state.askForm;
  app.innerHTML = `<h1>Ask</h1>
    <p class="caption">Answers use papers from the clustered set only.</p>
    <div class="panel stack">
      <label>Question <textarea id="ask-question" rows="4">${escapeHtml(formState.question)}</textarea></label>
      <label>Optional primary category <select id="ask-category">${optionsHtml(FILTER_CATEGORIES, formState.category, "All clustered categories")}</select></label>
      <button id="ask-button">Ask</button>
    </div>
    <div id="ask-error"></div>
    ${payload ? `<h2>Answer</h2><div class="card">${answerHtml(payload.answer)}</div>
      ${payload.used_gemini ? "" : '<p class="caption">Gemini free-tier key is not configured, so only retrieved papers are shown.</p>'}
      <h2>Citations</h2>
      <div class="split">
        <div class="stack">${(payload.citations || []).map((item) => `<article class="card result ${item.id === state.askSelectedId ? "selected" : ""}">
          ${item.id === state.askSelectedId ? '<div class="caption">Now viewing</div>' : ""}
          <strong>${item.title || item.id}</strong>
          <div><a href="${arxivUrl(item.id)}" target="_blank" rel="noreferrer">${item.id}</a> · ${item.year || ""} · ${categoryLabel(item.primary_category, "")}</div>
          <button data-ask-open="${item.id}" ${item.id === state.askSelectedId ? "disabled" : ""}>${item.id === state.askSelectedId ? "Viewing" : "Open paper"}</button>
        </article>`).join("")}</div>
        <div class="detail" id="ask-detail">${detailHtml(null).replace("from the results", "from the citations")}</div>
      </div>` : ""}`;
  document.getElementById("ask-question").oninput = rememberAskForm;
  document.getElementById("ask-category").onchange = rememberAskForm;
  document.getElementById("ask-button").onclick = async () => {
    rememberAskForm();
    const body = { question: state.askForm.question, top_k: 6 };
    if (state.askForm.category) body.category = state.askForm.category;
    try {
      state.ask = await api("/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      state.askSelectedId = null;
      await renderAsk();
    } catch (error) {
      document.getElementById("ask-error").innerHTML = `<div class="empty">Ask failed: ${error.message}</div>`;
    }
  };
  if (state.askSelectedId) {
    try {
      document.getElementById("ask-detail").innerHTML = detailHtml(await api(`/paper/${encodeURIComponent(state.askSelectedId)}`));
    } catch (error) {
      document.getElementById("ask-detail").innerHTML = `<div class="empty">${error.message}</div>`;
    }
  }
}

async function render() {
  setActiveNav();
  const current = page();
  if (current === "about") await renderAbout();
  if (current === "search") await renderSearch();
  if (current === "subtopics") await renderSubtopics();
  if (current === "ask") await renderAsk();
}

document.addEventListener("click", async (event) => {
  const open = event.target.closest("[data-open]");
  const askOpen = event.target.closest("[data-ask-open]");
  const close = event.target.closest("[data-close]");
  if (open) {
    if (page() === "ask") {
      rememberAskForm();
      state.askSelectedId = open.dataset.open;
    } else {
      state.selectedId = open.dataset.open;
    }
    await render();
  }
  if (askOpen) {
    rememberAskForm();
    state.askSelectedId = askOpen.dataset.askOpen;
    await render();
  }
  if (close) {
    if (page() === "ask") {
      rememberAskForm();
      state.askSelectedId = null;
    } else {
      state.selectedId = null;
    }
    await render();
  }
});

window.addEventListener("hashchange", () => {
  rememberAskForm();
  render();
});
render();
