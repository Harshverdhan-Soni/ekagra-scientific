/* ekagra. Scientific — app shell + papers.
   Shares ekagra's settings (/api/settings), interface language (/api/uilang) and theme (/api/theme). */
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  // Maths: $...$, $$...$$, \(...\), \[...\] rendered with KaTeX and marked; everything else escaped.
  const MATH_RE = /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)|(?<![\\$\w])\$(?!\s)([^$\n]+?)(?<!\s)\$(?![\w$])/g;
  function renderMath(text) {
    text = String(text ?? "");
    let out = "", last = 0;
    for (const m of text.matchAll(MATH_RE)) {
      out += esc(text.slice(last, m.index));
      const display = m[1] !== undefined || m[2] !== undefined;
      const tex = (m[1] ?? m[2] ?? m[3] ?? m[4]).trim();
      let html = null;
      try {
        if (window.katex) html = katex.renderToString(tex, { displayMode: display, throwOnError: false, strict: "ignore", output: "html" });
      } catch { html = null; }
      out += html ? `<span class="mth${display ? " disp" : ""}" title="${esc(tex)}">${html}</span>`
                  : `<span class="mth raw">${esc(tex)}</span>`;
      last = m.index + m[0].length;
    }
    return out + esc(text.slice(last));
  }
  window.sciRenderMath = renderMath;   // notes, answers and roadmap use the same renderer
  const vp = { ctrl: null, player: null, token: 0, host: null, spec: null, res: null, cur: "" };
  const state = { lang: (window.SCI && SCI.ui) || "en", settings: null, papers: [], view: "home",
                  paper: null, lastAdd: null, split: 62, pdfHidden: false,
                  absOriginal: false, absTried: {}, absBusy: false, absError: "" };

  const PROVIDER_NAMES = { gemini: "Gemini", groq: "Groq", ollama: "Ollama (local)", anthropic: "Claude" };
  const ARXIV_LIKE = /arxiv\.org\/(abs|pdf|html)\/|^\s*(arxiv:\s*)?(\d{4}\.\d{4,5}(v\d+)?|[a-z-]+(\.[A-Za-z]{2})?\/\d{7}(v\d+)?)\s*$/i;

  // ---------- API ----------
  async function api(url, body, method) {
    const opt = body === undefined ? { method: method || "GET" } :
      { method: method || "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    const r = await fetch(url, opt);
    if (!r.ok) throw new Error(`${r.status}`);
    return r.json();
  }
  // Read an NDJSON event stream, calling onEvent for each line.
  async function readEvents(resp, onEvent) {
    if (!resp.ok || !resp.body) throw new Error(`${resp.status}`);
    const reader = resp.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1);
        if (line) onEvent(JSON.parse(line));
      }
    }
    if (buf.trim()) onEvent(JSON.parse(buf));
  }

  // ---------- i18n ----------
  const t = (key, vars) => {
    let s = (I18N[state.lang] && I18N[state.lang][key]) || I18N.en[key] || key;
    if (vars) for (const k in vars) s = s.split(`{${k}}`).join(vars[k]);
    return s;
  };
  function applyLang(lang) {
    state.lang = lang === "hi" ? "hi" : "en";
    const root = document.documentElement;
    root.lang = state.lang; root.dataset.ui = state.lang;
    $$("[data-i18n]").forEach(el => { el.textContent = t(el.dataset.i18n, { y: el.dataset.year || new Date().getFullYear() }); });
    $$("[data-i18n-ph]").forEach(el => { el.placeholder = t(el.dataset.i18nPh); });
    $$("[data-i18n-title]").forEach(el => { el.title = t(el.dataset.i18nTitle); el.setAttribute("aria-label", el.title); });
    $("#langBtn").textContent = state.lang === "hi" ? "English" : "हिंदी";
    document.title = state.lang === "hi" ? "एकाग्र. वैज्ञानिक" : "ekagra. Scientific";
    applyTheme(root.dataset.theme || "system");
    renderAiChip();
    renderPapers();
    if (state.paper) renderPaperHead();
    if (typeof updatePdfToggle === "function") updatePdfToggle();
    if (state.paper && typeof renderRoadmap === "function" && !rm.busy) renderRoadmap();
    if (state.paper && typeof renderNotes === "function" && !nt.busy) renderNotes();
    if (typeof sr !== "undefined" && sr.domains.length) { const v = $("#domOne").value; loadDomains().then(() => { $("#domOne").value = v; }); if (sr.result) renderResults(); }
    if (state.paper && typeof renderAsk === "function" && !ak.busy) renderAsk(true);
    if (state.paper && typeof renderMyLib === "function") renderMyLib();
    if (state.view === "library" && typeof renderLibrary === "function") renderLibrary();
  }
  $("#langBtn").addEventListener("click", () => {
    applyLang(state.lang === "hi" ? "en" : "hi");
    api("/api/uilang", { ui: state.lang }).catch(() => {});
  });

  // ---------- Theme (same three choices as ekagra) ----------
  const THEMES = ["system", "light", "dark"];
  const THEME_ICON = {
    system: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="12" rx="2"></rect><path d="M8 20h8M12 16v4"></path></svg>',
    light: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"></circle><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"></path></svg>',
    dark: '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"></path></svg>'
  };
  function applyTheme(th) {
    if (!THEMES.includes(th)) th = "system";
    document.documentElement.dataset.theme = th;
    const b = $("#themeBtn");
    b.innerHTML = THEME_ICON[th];
    b.title = t("theme.title", { n: t("theme." + th) });
    b.setAttribute("aria-label", b.title);
  }
  $("#themeBtn").addEventListener("click", () => {
    const cur = document.documentElement.dataset.theme || "system";
    const next = THEMES[(THEMES.indexOf(cur) + 1) % THEMES.length];
    applyTheme(next);
    api("/api/theme", { theme: next }).catch(() => {});
  });

  // ---------- Toast ----------
  let toastTimer;
  function toast(msg, ms = 3400) {
    const el = $("#toast");
    el.textContent = msg; el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, ms);
  }

  // ---------- AI status chip (names the service actually in use) ----------
  function aiReady(s) { return !!s && (s.provider === "ollama" || (s.has && {
    gemini: s.has.gemini_key || s.has.youtube_key, groq: s.has.groq_key, anthropic: s.has.anthropic_key }[s.provider])); }
  function renderAiChip() {
    const s = state.settings, chip = $("#aiChip");
    if (!s) return;
    const name = PROVIDER_NAMES[s.provider] || s.provider;
    const ready = aiReady(s);
    chip.classList.toggle("ready", ready);
    $("#aiChipText").textContent = ready ? t("ai.prefix") + name : t("ai.needsKey", { n: name });
    chip.title = ready ? name : t("toast.noAi");
  }
  async function refreshSettings() {
    try { state.settings = await api("/api/settings"); renderAiChip(); } catch { /* server busy */ }
    return state.settings;
  }
  $("#aiChip").addEventListener("click", openSettings);

  // ---------- Views ----------
  function showView(name) {
    state.view = name;
    const tab = name === "paper" ? "papers" : name === "ptool" ? "library" : name;
    $$(".tab").forEach(b => b.classList.toggle("active", b.dataset.view === tab));
    $$("section.view").forEach(s => { s.hidden = s.dataset.view !== name; });
    if (name === "search" && typeof sr !== "undefined" && sr.result && !sr.busy) renderResults();   // shows papers added since
    if (name === "search" && typeof loadRecent === "function") loadRecent();
    if (name === "library" && typeof loadHistory === "function") { loadHistory(); renderLibrary(); }
    if (typeof refreshCompareUI === "function" && state.cmp) refreshCompareUI();
    if (name !== "paper") {
      $("#pdfFrame").removeAttribute("src");
      if (typeof stopVideo === "function" && vp.host === $("#videoPane")) { stopVideo(); vp.host = null; vp.spec = null; $("#videoPane").innerHTML = ""; }
      try { [rm, nt, ak].forEach(x => x.ctrl && x.ctrl.abort()); } catch { /* not ready yet */ }
      $("#citePop").hidden = true;
    }
    window.scrollTo({ top: 0 });
  }
  $$(".tab").forEach(b => b.addEventListener("click", () => showView(b.dataset.view)));
  $("#seeAll").addEventListener("click", () => showView("papers"));
  $$(".card[data-go]").forEach(c => {          // home feature cards open their page
    const go = () => showView(c.dataset.go);
    c.addEventListener("click", go);
    c.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
  });

  // ---------- Modals ----------
  const scrim = $("#scrim");
  let openModal = null;
  function showModal(m) { if (openModal) openModal.hidden = true; openModal = m; scrim.hidden = false; m.hidden = false; }
  function hideModal() { if (openModal && openModal.id === "vidModal" && typeof stopVideo === "function") { stopVideo(); $("#vidBody").innerHTML = ""; } if (openModal) openModal.hidden = true; openModal = null; scrim.hidden = true; }
  scrim.addEventListener("click", () => { if (openModal && openModal.id !== "addModal") hideModal(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && openModal && !(openModal.id === "addModal" && $("#addFoot").hidden)) hideModal();
  });
  $$("[data-close]").forEach(b => b.addEventListener("click", () => { state.returnTo = null; hideModal(); }));

  // ---------- Papers list ----------
  function authorsShort(a) {
    if (!a || !a.length) return "";
    return a.length > 3 ? `${a.slice(0, 3).join(", ")} ${t("paper.etal")}` : a.join(", ");
  }
  function srcBadge(p) {
    if (p.arxiv_id) return `<span class="src arxiv">arXiv ${esc(p.arxiv_id)}${esc(p.arxiv_version || "")}</span>`;
    if (p.doi) return `<span class="src">DOI</span>`;
    return `<span class="src">PDF</span>`;
  }
  function cardHTML(p) {
    const bits = [p.year, t("paper.nPages", { n: p.pages })].filter(Boolean).join(" · ");
    return `<article class="pcard" tabindex="0" data-id="${p.id}">
      <div class="pc-top">${srcBadge(p)}${p.scanned ? `<span class="src scan">${esc(t("paper.scannedTag"))}</span>` : ""}${stBadge(p.id)}</div>
      <h3>${esc(p.title || t("paper.untitled"))}</h3>
      <p class="au">${esc(authorsShort(p.authors))}</p>
      <p class="pm">${esc(bits)}</p>
      <button class="del" data-del="${p.id}" title="${esc(t("paper.delete"))}" aria-label="${esc(t("paper.delete"))}">×</button>
      <div class="pc-acts">${cmpBtn("p:" + p.id, "lib:" + p.id)}</div>
    </article>`;
  }
  function renderPapers() {
    const ps = state.papers;
    $("#paperGrid").innerHTML = ps.map(cardHTML).join("");
    $("#homePapers").innerHTML = ps.slice(0, 6).map(cardHTML).join("");
    $("#papersEmpty").hidden = ps.length > 0;
    $("#libraryEmpty").hidden = ps.length > 0;
    $("#seeAll").hidden = ps.length <= 6;
    $("#paperCount").textContent = ps.length ? t("papers.count", { n: ps.length }) : "";
    $("#paperCount").hidden = !ps.length;
    if (state.cmp) refreshCompareUI();
  }
  async function loadPapers() {
    try { state.papers = (await api("/api/sci/papers")).papers || []; } catch { state.papers = []; }
    try { setLib(await api("/api/sci/library")); } catch { /* library optional */ }
    renderPapers();
    if (state.view === "library" && typeof renderLibrary === "function") renderLibrary();
  }
  function onGridClick(e) {
    const cb = e.target.closest("[data-cmp]");
    if (cb) { e.stopPropagation(); const p = state.papers.find(x => x.id === cb.dataset.src.slice(4)); if (p) toggleCompare(fromPaper(p)); return; }
    const del = e.target.closest("[data-del]");
    if (del) { e.stopPropagation(); deletePaper(del.dataset.del); return; }
    const card = e.target.closest(".pcard");
    if (card) openPaper(card.dataset.id);
  }
  ["#paperGrid", "#homePapers"].forEach(sel => {
    $(sel).addEventListener("click", onGridClick);
    $(sel).addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.classList.contains("pcard")) openPaper(e.target.dataset.id); });
  });
  async function deletePaper(id) {
    const p = state.papers.find(x => x.id === id) || state.paper;
    if (!confirm(t("paper.confirmDelete", { t: (p && p.title) || "" }))) return;
    try {
      await api(`/api/sci/papers/${id}`, undefined, "DELETE");
      toast(t("paper.deleted"));
      if (state.paper && state.paper.id === id) { state.paper = null; showView("papers"); }
      loadPapers();
    } catch { toast(t("toast.genericFail")); }
  }

  // ---------- One paper: PDF + side panel (About · Roadmap · Notes · Ask) ----------
  async function openPaper(id, opts = {}) {
    let d;
    try { d = await api(`/api/sci/papers/${id}`); } catch { toast(t("toast.genericFail")); return; }
    state.paper = d.paper; state.absOriginal = false; state.absError = "";
    if (vp.host === $("#videoPane")) { stopVideo(); vp.host = null; vp.spec = null; $("#videoPane").innerHTML = ""; }
    renderPaperHead();
    if (opts.openCompare) {
      showPane("roadmap"); showView("paper");
      rm.mode = "compare"; rm.pendingOther = ""; rm.cmpSel = opts.openCompare;
      await loadRoadmap(true);
    } else if (opts.compareWith) {
      showPane("roadmap"); showView("paper");
      rm.mode = "compare"; rm.pendingOther = opts.compareWith; rm.cmpSel = "";
      await loadRoadmap(true); rm.form = true; renderRoadmap();
    } else { state.returnTo = null; showPane("about"); showView("paper"); loadRoadmap(); }
    if (nt.ctrl) nt.ctrl.abort();
    if (ak.ctrl) ak.ctrl.abort();
    nt.busy = false; ak.busy = false;
    loadNotes(); loadChat();
    $("#pdfFrame").src = `/api/sci/papers/${state.paper.id}/pdf`;
  }
  function fmtDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    return isNaN(d) ? iso : d.toLocaleDateString(state.lang === "hi" ? "hi-IN" : "en-IN", { day: "numeric", month: "short", year: "numeric" });
  }
  function renderPaperHead() {
    const p = state.paper;
    $("#pTitle").textContent = p.title || t("paper.untitled");
    const bits = [authorsShort(p.authors), p.venue, p.year].filter(Boolean).map(esc);
    $("#pMeta").innerHTML = srcBadge(p) + bits.join(" · ");
    $("#pScanned").hidden = !p.scanned;
    $("#pOpenPdf").href = `/api/sci/papers/${p.id}/pdf`;
    renderAbout();
  }
  function renderAbout() {
    const p = state.paper, rows = [];
    const row = (k, v) => { if (v) rows.push(`<dt>${esc(t(k))}</dt><dd>${v}</dd>`); };
    const link = (href, text) => `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(text)}</a>`;
    row("about.authors", esc((p.authors || []).join(", ")));
    row("about.published", esc(p.published ? fmtDate(p.published) : (p.year || "")));
    row("about.venue", esc(p.venue));
    if (p.branches && p.branches.length) row("about.branch", branchHTML(p.branches, true));
    if (p.tldr) row("s2.tldr", `${esc(p.tldr)} <a class="s2src" href="https://www.semanticscholar.org/paper/${esc(p.s2)}?utm_source=api" target="_blank" rel="noopener">Semantic Scholar ↗</a>`);
    if (p.infl !== undefined && p.infl !== null) row("s2.inflRow", esc(t("s2.inflOf", { n: fmtN(p.infl), c: fmtN(p.s2_cited || 0) })));
    if (p.arxiv_id) row("about.arxiv", link(`https://arxiv.org/abs/${p.arxiv_id}${p.arxiv_version || ""}`, `${p.arxiv_id}${p.arxiv_version || ""}`)
                                         + (p.category ? ` · ${esc(p.category)}` : ""));
    if (p.doi) row("about.doi", link(`https://doi.org/${p.doi}`, p.doi));
    row("about.pages", esc(p.pages));
    row("about.added", esc(fmtDate(p.added)));
    row("about.from", esc(t("about.src." + (p.meta_from || "PDF"))));
    if (p.source === "upload") row("about.file", esc(p.filename));
    if (!$("#aboutBody") || $("#aboutPane").dataset.pid !== p.id) {
      $("#aboutPane").dataset.pid = p.id;
      $("#aboutPane").innerHTML = `<div class="ab-grid"><div id="myLib" class="mylib"></div><div id="aboutBody"></div><div id="aboutDetails"></div></div>`;
      renderMyLib();
    }
    $("#aboutBody").innerHTML = `<div class="about"><h4>${esc(t("paper.abstract"))}</h4>${abstractHTML(p)}</div>`;
    $("#aboutDetails").innerHTML = `<div class="about"><h4>${esc(t("about.details"))}</h4><dl>${rows.join("")}</dl></div>`;
    const sw = $("#absSwitch");
    if (sw) sw.addEventListener("click", () => { state.absOriginal = !state.absOriginal; renderAbout(); });
    ensureAbstract(p);
    ensureBranches(p);
    ensureS2(p);
  }
  async function ensureS2(p) {
    if (state.s2Tried === p.id || !(p.doi || p.arxiv_id)) return;
    if (p.s2_checked && Date.now() / 1000 - p.s2_checked < 30 * 86400) return;
    state.s2Tried = p.id;
    try {
      const d = await api(`/api/sci/papers/${p.id}/s2`, {});
      if (!(state.paper && state.paper.id === p.id) || (!d.tldr && (d.infl === undefined || d.infl === null))) return;
      Object.assign(state.paper, { tldr: d.tldr, infl: d.infl, s2: d.s2, s2_cited: d.s2_cited, s2_checked: Date.now() / 1000 });
      renderAbout();
    } catch { /* a bonus: never blocks */ }
  }
  async function ensureBranches(p) {
    if (p.branches_checked || (p.branches && p.branches.length) || state.brTried === p.id) return;
    state.brTried = p.id;
    try {
      const d = await api(`/api/sci/papers/${p.id}/branches`, {});
      if (state.paper && state.paper.id === p.id && d.branches && d.branches.length) {
        state.paper.branches = d.branches; state.paper.branches_checked = true; renderAbout();
        const lp = state.papers.find(x => x.id === p.id); if (lp) lp.branches = d.branches;
      }
    } catch { /* not important */ }
  }
  function abstractHTML(p) {
    if (!p.abstract) return `<p class="abs none">${esc(t("about.noAbstract"))}</p>`;
    const restored = p.abstract_fmt === "ai" && p.abstract_tex;
    const text = restored && !state.absOriginal ? p.abstract_tex : (p.abstract_tex && p.abstract_fmt === "source" ? p.abstract_tex : p.abstract);
    let note = "";
    if (state.absBusy) note = `<span class="spin" aria-hidden="true"></span>${esc(t("about.mathBusy", { n: PROVIDER_NAMES[state.settings?.provider] || "AI" }))}`;
    else if (restored) note = `<span>${esc(t(state.absOriginal ? "about.mathOriginal" : "about.mathRestored", { n: p.abstract_by || "AI" }))}</span>
        <button class="btn-link" id="absSwitch">${esc(t(state.absOriginal ? "about.showRestored" : "about.showOriginal"))}</button>`;
    else if (state.absError) note = `<span>${esc(t("about.mathFail"))} ${esc(state.absError)}</span>`;
    return `<p class="abs">${renderMath(text)}</p>${note ? `<p class="abs-note">${note}</p>` : ""}`;
  }
  // Ask the server once per paper (per session) to put the abstract's maths into LaTeX.
  async function ensureAbstract(p) {
    if (!p.abstract || p.abstract_fmt || state.absTried[p.id] || state.absBusy) return;
    state.absTried[p.id] = true; state.absBusy = true; state.absError = "";
    renderAbout();
    try {
      const d = await api(`/api/sci/papers/${p.id}/abstract`, {});
      if (d.error) state.absError = d.error;
      if (state.paper && state.paper.id === p.id) state.paper = d.paper;
    } catch { state.absError = ""; }
    state.absBusy = false;
    if (state.paper && state.paper.id === p.id) renderAbout();
  }
  function showPane(name) {
    $$(".sp-tab").forEach(b => { const on = b.dataset.pane === name; b.classList.toggle("on", on); b.setAttribute("aria-selected", on); });
    $$(".sp-pane").forEach(p => { p.hidden = p.dataset.pane !== name; });
  }
  $$(".sp-tab").forEach(b => b.addEventListener("click", () => {
    showPane(b.dataset.pane);
    if (b.dataset.pane === "video" && state.paper && (vp.host !== $("#videoPane") || !vp.spec || vp.spec.pid !== state.paper.id)) openVideos($("#videoPane"), { pid: state.paper.id });
  }));
  $("#paperBack").addEventListener("click", () => showView("papers"));
  $("#pDelete").addEventListener("click", () => state.paper && deletePaper(state.paper.id));
  // Page links in notes and answers (step 4) call this to turn the PDF to page n.
  window.sciShowPage = (n) => {
    if (!state.paper) return;
    if (state.pdfHidden) setPdfHidden(false);
    $("#pdfFrame").src = `/api/sci/papers/${state.paper.id}/pdf?p=${n}#page=${n}`;
  };

  // ---------- Paper Roadmap and Compare (Roadmap tab) ----------
  const rm = { info: null, focuses: [], general: "", ai: null, compares: [], busy: false, ctrl: null, timer: null,
               err: "", mode: "own", form: false, cmpSel: "", pendingOther: "" };
  const rmPane = () => $("#roadmapPane");
  function effectiveTheme() {
    const th = document.documentElement.dataset.theme;
    return th === "dark" || (th === "system" && matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
  }
  async function loadRoadmap(keepMode) {
    const pid = state.paper.id;
    rm.info = null; rm.err = ""; rm.busy = false; rm.form = false;
    if (!keepMode) { rm.mode = "own"; rm.pendingOther = ""; rm.cmpSel = ""; }
    try {
      const d = await api(`/api/sci/papers/${pid}/roadmap`);
      if (!state.paper || state.paper.id !== pid) return;
      rm.info = d.roadmap; rm.focuses = d.focuses || []; rm.general = d.general || "General understanding of the paper";
      rm.ai = d.ai || null; rm.compares = d.compares || [];
    } catch { /* show the start form */ }
    renderRoadmap();
  }
  const segHTML = () => `<div class="rm-seg" role="tablist">
      <button class="${rm.mode === "own" ? "on" : ""}" data-m="own">◇ ${esc(t("rm.segOwn"))}</button>
      <button class="${rm.mode === "compare" ? "on" : ""}" data-m="compare">⇄ ${esc(t("rm.segCompare"))}${rm.compares.length ? ` <span class="n">${rm.compares.length}</span>` : ""}</button></div>`;
  function bindSeg(el) {
    $$(".rm-seg button", el).forEach(b => b.addEventListener("click", () => { rm.mode = b.dataset.m; rm.form = false; rm.err = ""; renderRoadmap(); }));
  }
  function focusField(placeholderKey, initial) {
    const chips = [...new Set(rm.focuses)].slice(0, 5).map(f => `<button class="rm-chip" data-focus="${esc(f)}" title="${esc(f)}">${esc(f)}</button>`).join("");
    return `<textarea id="rmFocus" placeholder="${esc(t(placeholderKey))}">${esc(initial)}</textarea>
      <div class="rm-chips">${chips}${placeholderKey === "rm.ph" ? `<button class="rm-chip gen" data-focus="${esc(rm.general)}">${esc(t("rm.general"))}</button>` : ""}</div>`;
  }
  function bindChips(el, onGeneral) {
    $$(".rm-chip", el).forEach(b => b.addEventListener("click", () => {
      if (b.classList.contains("gen")) { onGeneral(); return; }
      $("#rmFocus").value = b.dataset.focus; $("#rmFocus").focus();
    }));
  }
  function readyHTML(kind, i, frameSrc, downloadHref, picker) {
    const c = i.counts || {}, unv = (i.unverified || []).length;
    const pr = Array.isArray(i.pages_read) ? i.pages_read : [i.pages_read], pt = Array.isArray(i.pages) ? i.pages : [i.pages];
    const partial = pr.some((x, k) => x < pt[k]);
    return `${segHTML()}<div class="rm-bar">
        ${picker || `<span class="focus" title="${esc(i.focus)}">${esc(t("rm.readAgainst"))} <b>${esc(i.focus)}</b></span>`}
        <button class="btn-ghost small" id="rmWide">${esc(t(state.pdfHidden ? "rm.showPdf" : "rm.wide"))}</button>
        <a class="btn-ghost small" href="${downloadHref}">${esc(t("rm.download"))}</a>
        <button class="btn-ghost small" id="rmRemake">${esc(t(kind === "own" ? "rm.remake" : "cmp.new"))}</button>
      </div>
      <div class="rm-info">${picker ? `<span class="focus" title="${esc(i.focus)}">${esc(t("rm.readAgainst"))} <b>${esc(i.focus)}</b></span>` : ""}
        <span>${esc(t("rm.counts", { s: c.sections, n: c.nodes }))}</span>
        <span>★ ${esc(t("rm.relevant", { n: c.relevant || 0 }))}</span><span>⚑ ${esc(t("rm.flags", { n: c.flags || 0 }))}</span>
        ${unv ? `<span class="chk">${esc(t("rm.unverified", { n: unv }))}</span>` : ""}
        ${partial ? `<span class="chk">${esc(t("rm.partialAny"))}</span>` : ""}
        ${i.cut ? `<span class="chk" title="${esc(i.cut)}">⚠ ${esc(t("rm.cut"))}</span>` : ""}
        <span>${esc(t("rm.by", { n: i.by, d: fmtDate(i.created) }))}</span></div>
      <iframe class="rm-frame" title="${esc(t(kind === "own" ? "card.roadmap.t" : "cmp.title"))}" src="${frameSrc}"></iframe>`;
  }
  function renderRoadmap() {
    const el = rmPane(), p = state.paper;
    if (!p || rm.busy) return;
    el.classList.remove("full");
    const th = effectiveTheme();
    if (rm.mode === "own" && rm.info && !rm.form) {
      el.classList.add("full");
      el.innerHTML = readyHTML("own", rm.info, `/scientific/roadmap/${p.id}?theme=${th}&v=${encodeURIComponent(rm.info.created)}`,
                               `/api/sci/papers/${p.id}/roadmap/download`);
      bindReady(el, () => { rm.form = true; renderRoadmap(); });
      return;
    }
    if (rm.mode === "compare" && rm.compares.length && !rm.form) {
      const cur = rm.compares.find(c => `${c.a}__${c.b}` === rm.cmpSel) || rm.compares[0];
      rm.cmpSel = `${cur.a}__${cur.b}`;
      const picker = `<label class="cmp-pick"><span>${esc(t("cmp.vs"))}</span><select id="cmpSel">${rm.compares.map(c =>
          `<option value="${c.a}__${c.b}" ${`${c.a}__${c.b}` === rm.cmpSel ? "selected" : ""}>${esc(c.other_title || t("paper.untitled"))}</option>`).join("")}</select></label>`;
      el.classList.add("full");
      el.innerHTML = readyHTML("compare", cur, `/scientific/compare/${cur.a}/${cur.b}?theme=${th}&v=${encodeURIComponent(cur.created)}`,
                               `/api/sci/compare/${cur.a}/${cur.b}/download`, picker);
      $("#cmpSel").addEventListener("change", (e) => { rm.cmpSel = e.target.value; renderRoadmap(); });
      bindReady(el, () => { rm.form = true; renderRoadmap(); });
      return;
    }
    if (rm.mode === "own") {
      const last = (rm.info && rm.info.focus) || rm.focuses[0] || "";
      const ai = rm.ai ? (rm.ai.note || t("rm.timeBy", { n: rm.ai.by })) : "";
      el.innerHTML = `${segHTML()}<div class="rm-start">
          <span class="glyph">◇</span><h3>${esc(t("card.roadmap.t"))}</h3>
          <p>${esc(t("rm.intro"))}</p>
          ${rm.err ? `<p class="warn">${esc(rm.err)}</p>` : ""}
          <label class="field" for="rmFocus"><span>${esc(t("rm.ask"))}</span></label>
          ${focusField("rm.ph", last === rm.general ? "" : last)}
          <div class="rm-go"><button class="btn-primary" id="rmGo">${esc(t(rm.info ? "rm.remakeGo" : "rm.go"))}</button>
            ${rm.info ? `<button class="btn-ghost" id="rmBack">${esc(t("set.cancel"))}</button>` : ""}</div>
          <p class="hint small rm-ai">${esc(ai)} ${esc(t("rm.minutes"))}</p>
        </div>`;
      bindSeg(el);
      bindChips(el, () => makeRoadmap({ focus: rm.general }));
      $("#rmGo").addEventListener("click", () => makeRoadmap({ focus: $("#rmFocus").value.trim() || rm.general }));
      if (rm.info) $("#rmBack").addEventListener("click", () => { rm.form = false; renderRoadmap(); });
      return;
    }
    // compare form
    const others = state.papers.filter(x => x.id !== p.id);
    const opts = others.map(x => `<option value="${x.id}" ${x.id === rm.pendingOther ? "selected" : ""}>${esc(x.title || t("paper.untitled"))}${x.year ? ` (${x.year})` : ""}</option>`).join("");
    el.innerHTML = `${segHTML()}<div class="rm-start">
        <span class="glyph">⇄</span><h3>${esc(t("cmp.title"))}</h3>
        <p>${esc(t("cmp.intro"))}</p>
        ${rm.err ? `<p class="warn">${esc(rm.err)}</p>` : ""}
        <p class="cmp-a"><span class="tag a">A</span> ${esc(p.title || t("paper.untitled"))}</p>
        <label class="field cmp-b"><span><span class="tag b">B</span> ${esc(t("cmp.with"))}</span>
          <select id="cmpOther"><option value="">${esc(t(others.length ? "cmp.choose" : "cmp.none"))}</option>${opts}</select></label>
        <div class="cmp-add"><span>${esc(t("cmp.orAdd"))}</span>
          <button class="btn-ghost small" id="cmpUpload">⬆ ${esc(t("hero.upload"))}</button>
          <button class="btn-ghost small" id="cmpArxiv">↗ ${esc(t("hero.arxiv"))}</button></div>
        <label class="field" for="rmFocus"><span>${esc(t("cmp.ask"))}</span></label>
        ${focusField("cmp.ph", "")}
        <div class="rm-go"><button class="btn-primary" id="cmpGo">${esc(t("cmp.go"))}</button>
          ${rm.compares.length ? `<button class="btn-ghost" id="rmBack">${esc(t("set.cancel"))}</button>` : ""}</div>
        <p class="hint small rm-ai">${esc(t("cmp.ai"))}</p>
      </div>`;
    bindSeg(el);
    bindChips(el, () => {});
    const startAddFor = (fn) => { state.returnTo = { pid: p.id }; fn(); };
    $("#cmpUpload").addEventListener("click", () => startAddFor(pickPdf));
    $("#cmpArxiv").addEventListener("click", () => startAddFor(askArxiv));
    $("#cmpOther").addEventListener("change", (e) => { rm.pendingOther = e.target.value; });
    $("#cmpGo").addEventListener("click", () => {
      const other = $("#cmpOther").value;
      if (!other) { toast(t("cmp.pickFirst")); return; }
      makeRoadmap({ compare: other, focus: $("#rmFocus").value.trim() || rm.general });
    });
    if (rm.compares.length) $("#rmBack").addEventListener("click", () => { rm.form = false; renderRoadmap(); });
  }
  function bindReady(el, onRemake) {
    bindSeg(el);
    $("#rmWide").addEventListener("click", () => setPdfHidden(!state.pdfHidden));   // layout only: the map keeps its place
    $("#rmRemake").addEventListener("click", onRemake);
  }
  function rmWorking(titleKey, focus) {
    const el = rmPane();
    el.classList.remove("full");
    el.innerHTML = `<div class="rm-work"><h3>${esc(t(titleKey))}</h3>
        <p class="sub">${esc(t("rm.readAgainst"))} <b>${esc(focus)}</b></p>
        <ol class="steps" id="rmSteps">${["read", "write", "check"].map(s => `<li data-step="${s}">${esc(t("rm.step." + s))}</li>`).join("")}</ol>
        <p class="meter" id="rmMeter"></p><p class="hint small" id="rmNote"></p>
        <button class="btn-ghost" id="rmCancel">${esc(t("set.cancel"))}</button></div>`;
    $("#rmCancel").addEventListener("click", () => { if (rm.ctrl) rm.ctrl.abort(); });
  }
  function rmStep(step) {
    let seen = false;
    $$("#rmSteps li").forEach(li => {
      if (li.dataset.step === step) { li.className = "doing"; seen = true; } else if (!seen) li.className = "done";
    });
  }
  // job = {focus} for this paper's roadmap, or {compare: otherId, focus} for a comparison
  async function makeRoadmap(job) {
    const pid = state.paper.id, focus = job.focus, isCmp = !!job.compare;
    rm.busy = true; rm.err = ""; rm.ctrl = new AbortController();
    rmWorking(isCmp ? "cmp.making" : "rm.making", focus);
    const t0 = Date.now(); let chars = 0;
    const tick = () => { const m = $("#rmMeter"); if (m) m.textContent = t("rm.meter", { s: Math.round((Date.now() - t0) / 1000), c: chars.toLocaleString() }); };
    rm.timer = setInterval(tick, 1000); tick();
    let result = null;
    try {
      const resp = isCmp
        ? await fetch("/api/sci/compare", { method: "POST", signal: rm.ctrl.signal, headers: { "Content-Type": "application/json" },
                                            body: JSON.stringify({ a: pid, b: job.compare, focus }) })
        : await fetch(`/api/sci/papers/${pid}/roadmap`, { method: "POST", signal: rm.ctrl.signal,
                                            headers: { "Content-Type": "application/json" }, body: JSON.stringify({ focus }) });
      await readEvents(resp, (ev) => {
        if (ev.type === "step") {
          rmStep(ev.step);
          if (ev.by) { const li = $('#rmSteps li[data-step="write"]'); if (li) li.textContent = t(isCmp ? "cmp.step.writeBy" : "rm.step.writeBy", { n: ev.by }); }
          if (ev.note) $("#rmNote").textContent = ev.note;
        } else if (ev.type === "progress") { chars = ev.chars; tick(); }
        else if (ev.type === "note") { $("#rmNote").textContent = ev.text; }
        else if (ev.type === "error") { result = { error: ev.message }; }
        else if (ev.type === "done") { result = { info: ev.info }; }
      });
    } catch (e) {
      result = { error: e.name === "AbortError" ? t("rm.cancelled") : t("add.serverFail") };
    }
    clearInterval(rm.timer); rm.busy = false; rm.ctrl = null;
    if (!state.paper || state.paper.id !== pid) return;
    if (result && result.info) {
      toast(t(isCmp ? "cmp.ready" : "rm.ready"));
      if (isCmp) { rm.cmpSel = `${pid}__${job.compare}`; rm.pendingOther = ""; }
      await loadRoadmap(true);
    } else { rm.err = (result && result.error) || t("add.stopped"); rm.form = true; renderRoadmap(); }
  }
  // page links inside a roadmap or comparison
  window.sciOpenPage = (paperId, n) => {
    if (!state.paper) return;
    if (!paperId || paperId === state.paper.id) { window.sciShowPage(n); return; }
    window.open(`/api/sci/papers/${paperId}/pdf#page=${n}`, "_blank");
  };

  // ---------- Markdown with maths and citation chips (notes and answers) ----------
  const CITE_RE = /\[\s*(p\.?\s*\d+[^\]]{0,80})\]/gi;
  const CITE_ONE = /p\.?\s*(\d+)(?:\s*[¶§#]\s*(\d+))?/gi;
  // ctx: {check: {cited, bad, unverified}} -> chips are marked when their claim has numbers not found in them
  function mdRender(md, ctx = {}) {
    // a chip is marked only for its own claim: citations are numbered in order, as on the server
    const chk = ctx.check || {}, warnAt = new Set((chk.unverified || []).map(u => u.i)), bad = new Set(chk.bad || []);
    const math = [], cites = [];
    let src = String(md || "").replace(MATH_RE, (m) => { math.push(m); return `@@M${math.length - 1}@@`; });
    src = src.replace(CITE_RE, (m, g) => { cites.push(g); return `@@C${cites.length - 1}@@`; });
    let html = DOMPurify.sanitize(marked.parse(src, { breaks: false, gfm: true }));
    html = html.replace(/@@M(\d+)@@/g, (_, i) => renderMath(math[+i]));
    html = html.replace(/@@C(\d+)@@/g, (_, i) => {
      const chips = [];
      for (const m of cites[+i].matchAll(CITE_ONE)) {
        const pg = +m[1], n = m[2] ? +m[2] : null, key = n ? `${pg}.${n}` : String(pg);
        const label = n ? `p. ${pg} ¶${n}` : `p. ${pg}`;
        const cls = bad.has(label) ? " bad" : warnAt.has(+i) ? " warn" : "";
        chips.push(`<button class="cite${cls}" data-p="${pg}" data-k="${key}" title="${esc(t(cls === " warn" ? "cite.warnTip" : "cite.tip"))}">${label}</button>`);
      }
      return chips.join("");
    });
    return html;
  }
  function checksHTML(chk) {
    const u = (chk && chk.unverified) || [], b = (chk && chk.bad) || [];
    if (!u.length && !b.length) return "";
    const items = u.slice(0, 12).map(x => `<li><span class="num">${esc(x.nums.join(", "))}</span> — “…${esc(x.claim.slice(-120))}”</li>`).join("");
    return `<div class="checks"><b>⚑ ${esc(t("cite.checkTitle"))}</b> ${esc(t("cite.checkText"))}
      ${items ? `<ul>${items}</ul>` : ""}${b.length ? `<p style="margin:6px 0 0">${esc(t("cite.bad", { l: b.join(", ") }))}</p>` : ""}</div>`;
  }
  // citation pop-up: the cited passage, with a jump to its page
  const citeTexts = {};
  async function showCite(btn) {
    const pop = $("#citePop"), pg = +btn.dataset.p, key = btn.dataset.k;
    window.sciShowPage(pg);
    let text = citeTexts[key];
    pop.innerHTML = `<div class="h"><span>${esc(btn.textContent)}</span><span class="grow"></span><button class="icon-btn" id="citeClose" aria-label="Close">✕</button></div>
      <blockquote>${text ? esc(text) : esc(t(key.includes(".") ? "cite.loading" : "cite.page"))}</blockquote>
      ${btn.classList.contains("warn") ? `<p class="w">${esc(t("cite.warnTip"))}</p>` : ""}
      ${btn.classList.contains("bad") ? `<p class="w">${esc(t("cite.badTip"))}</p>` : ""}`;
    const r = btn.getBoundingClientRect();
    pop.hidden = false;
    const w = pop.offsetWidth, h = pop.offsetHeight;
    pop.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.left - w / 2 + r.width / 2)) + "px";
    pop.style.top = (r.bottom + h + 12 < innerHeight ? r.bottom + 6 : Math.max(8, r.top - h - 6)) + "px";
    $("#citeClose").addEventListener("click", () => { pop.hidden = true; });
    if (!text && key.includes(".") && state.paper) {
      try {
        const d = await api(`/api/sci/papers/${state.paper.id}/passages?keys=${encodeURIComponent(key)}`);
        Object.assign(citeTexts, d.passages || {});
        const bq = $("#citePop blockquote"); if (bq && !pop.hidden) bq.textContent = citeTexts[key] || t("cite.missing");
      } catch { /* keep the page jump */ }
    }
  }
  document.addEventListener("click", (e) => {
    const c = e.target.closest(".cite");
    if (c) { e.preventDefault(); showCite(c); return; }
    if (!e.target.closest("#citePop")) $("#citePop").hidden = true;
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("#citePop").hidden = true; });

  // ---------- Paper notes (Notes tab) ----------
  const nt = { notes: {}, ai: null, lang: "en", busy: false, ctrl: null, live: "", err: "" };
  const LANG_LABEL = { en: "English", hi: "हिंदी", hinglish: "Hinglish" };
  async function loadNotes() {
    const pid = state.paper.id;
    nt.notes = {}; nt.err = ""; nt.lang = state.lang === "hi" ? "hi" : "en";
    try {
      const d = await api(`/api/sci/papers/${pid}/notes`);
      if (!state.paper || state.paper.id !== pid) return;
      nt.notes = d.notes || {}; nt.ai = d.ai;
      if (!nt.notes[nt.lang]) nt.lang = Object.keys(nt.notes).find(k => nt.notes[k]) || nt.lang;
    } catch {}
    renderNotes();
  }
  function renderNotes() {
    const el = $("#notesPane"), n = nt.notes[nt.lang];
    if (!state.paper) return;
    const langs = Object.keys(LANG_LABEL).map(k => `<button class="${k === nt.lang ? "on" : ""}" data-l="${k}" ${nt.busy ? "disabled" : ""}>${LANG_LABEL[k]}${nt.notes[k] ? '<span class="dot" title="saved"></span>' : ""}</button>`).join("");
    const bar = `<div class="nt-bar"><div class="nt-langs">${langs}</div><span class="grow"></span>
        ${n && !nt.busy ? `<button class="btn-ghost small" id="ntCopy">${esc(t("nt.copy"))}</button><button class="btn-ghost small" id="ntRedo">${esc(t("nt.rewrite"))}</button>` : ""}
        ${nt.busy ? `<button class="btn-ghost small" id="ntStop">${esc(t("set.cancel"))}</button>` : ""}</div>`;
    if (nt.busy) {
      el.innerHTML = `${bar}<p class="hint small" id="ntNote">${esc(nt.note || "")}</p><div class="md streaming" id="ntLive">${mdRender(nt.live) || `<p class="hint">${esc(t("nt.writing"))}</p>`}</div>`;
    } else if (n) {
      const partial = n.pages_read && n.pages_read < n.pages ? ` · ${t("nt.partial", { a: n.pages_read, b: n.pages })}` : "";
      el.innerHTML = `${bar}<div class="md">${mdRender(n.md, { check: n.check })}</div>${checksHTML(n.check)}
        <p class="nt-meta">${esc(t("nt.meta", { n: n.by, d: fmtDate(n.created) }))}${esc(partial)} · ${esc(t("nt.citeHelp"))}</p>`;
      Object.assign(citeTexts, (n.check && n.check.cited) || {});
    } else {
      const ai = nt.ai ? (nt.ai.note || t("rm.timeBy", { n: nt.ai.by })) : "";
      el.innerHTML = `${bar}<div class="rm-start"><span class="glyph">¶</span><h3>${esc(t("card.notes.t"))}</h3>
          <p>${esc(t("nt.intro"))}</p>${nt.err ? `<p class="warn">${esc(nt.err)}</p>` : ""}
          <div class="rm-go"><button class="btn-primary" id="ntGo">${esc(t("nt.go", { l: LANG_LABEL[nt.lang] }))}</button></div>
          <p class="hint small rm-ai">${esc(ai)} ${esc(t("nt.minutes"))}</p></div>`;
      $("#ntGo").addEventListener("click", () => writeNotes(nt.lang));
    }
    $$(".nt-langs button", el).forEach(b => b.addEventListener("click", () => { nt.lang = b.dataset.l; nt.err = ""; renderNotes(); }));
    const cp = $("#ntCopy"); if (cp) cp.addEventListener("click", () => copyText(n.md));
    const rd = $("#ntRedo"); if (rd) rd.addEventListener("click", () => writeNotes(nt.lang));
    const sp = $("#ntStop"); if (sp) sp.addEventListener("click", () => nt.ctrl && nt.ctrl.abort());
  }
  async function writeNotes(lang) {
    const pid = state.paper.id;
    nt.busy = true; nt.live = ""; nt.err = ""; nt.note = ""; nt.ctrl = new AbortController();
    renderNotes();
    let result = null, pend = false;
    const paint = () => { pend = false; const box = $("#ntLive"); if (box) box.innerHTML = mdRender(nt.live) || box.innerHTML; };
    try {
      const resp = await fetch(`/api/sci/papers/${pid}/notes`, { method: "POST", signal: nt.ctrl.signal,
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ lang }) });
      await readEvents(resp, (ev) => {
        if (ev.type === "delta") { nt.live += ev.text; if (!pend) { pend = true; setTimeout(paint, 250); } }
        else if (ev.type === "step") { nt.note = ev.note || t("nt.writingBy", { n: ev.by }); const x = $("#ntNote"); if (x) x.textContent = nt.note; }
        else if (ev.type === "note") { const x = $("#ntNote"); if (x) x.textContent = ev.text; }
        else if (ev.type === "error") result = { error: ev.message };
        else if (ev.type === "done") result = { notes: ev.notes };
      });
    } catch (e) { result = { error: e.name === "AbortError" ? t("rm.cancelled") : t("add.serverFail") }; }
    nt.busy = false; nt.ctrl = null;
    if (!state.paper || state.paper.id !== pid) return;
    if (result && result.notes) { nt.notes[lang] = result.notes; toast(t("nt.ready")); }
    else nt.err = (result && result.error) || t("add.stopped");
    renderNotes();
  }
  async function copyText(text, msg) {
    try { await navigator.clipboard.writeText(text); toast(msg || t("nt.copied")); }
    catch { toast(t("nt.copyFail")); }
  }

  // ---------- Ask the paper (Ask tab) ----------
  const ak = { chat: [], ai: null, busy: false, ctrl: null, live: "", liveQ: "", err: "", lang: "en" };
  async function loadChat() {
    const pid = state.paper.id;
    ak.chat = []; ak.err = ""; ak.lang = state.lang === "hi" ? "hi" : "en";
    try {
      const d = await api(`/api/sci/papers/${pid}/chat`);
      if (!state.paper || state.paper.id !== pid) return;
      ak.chat = d.chat || []; ak.ai = d.ai;
      ak.chat.forEach(x => Object.assign(citeTexts, (x.check && x.check.cited) || {}));
    } catch {}
    renderAsk();
  }
  function answerHTML(x) {
    return `<div class="ask-q">${esc(x.q)}</div><div class="ask-a"><div class="md">${mdRender(x.a, { check: x.check })}</div>
      ${checksHTML(x.check)}<div class="meta">${esc(t("ask.meta", { n: x.by, d: fmtDate(x.at) }))}${x.passages < x.of ? " · " + esc(t("ask.searched", { a: x.passages, b: x.of })) : ""}</div></div>`;
  }
  function renderAsk(keepInput) {
    const el = $("#askPane");
    if (!state.paper) return;
    const prev = keepInput && $("#askInput") ? $("#askInput").value : "";
    const starters = ["ask.s1", "ask.s2", "ask.s3", "ask.s4"].map(k => `<button class="rm-chip" data-q="${esc(t(k))}">${esc(t(k))}</button>`).join("");
    const log = ak.chat.map(answerHTML).join("")
      + (ak.busy ? `<div class="ask-q">${esc(ak.liveQ)}</div><div class="ask-a"><div class="md streaming" id="askLive">${mdRender(ak.live) || `<p class="hint">${esc(t("ask.thinking", { n: ak.ai ? ak.ai.by : "AI" }))}</p>`}</div></div>` : "")
      + (ak.err ? `<div class="ask-a err">${esc(ak.err)}</div>` : "");
    el.innerHTML = `<div class="ask-wrap">
        ${ak.chat.length ? `<div class="ask-tools"><span>${esc(t("ask.count", { n: ak.chat.length }))}</span><button class="btn-link" id="askClear">${esc(t("ask.clear"))}</button></div>` : ""}
        <div class="ask-log" id="askLog">${log || `<div class="ask-empty"><span class="glyph">?</span><h3>${esc(t("card.ask.t"))}</h3>
          <p>${esc(t("ask.intro"))}</p><div class="ask-starters">${starters}</div></div>`}</div>
        <div class="ask-input">
          <textarea id="askInput" rows="1" placeholder="${esc(t("ask.ph"))}" ${ak.busy ? "disabled" : ""}></textarea>
          <select id="askLang" title="${esc(t("ask.langTip"))}">${Object.keys(LANG_LABEL).map(k => `<option value="${k}" ${k === ak.lang ? "selected" : ""}>${LANG_LABEL[k]}</option>`).join("")}</select>
          ${ak.busy ? `<button class="btn-ghost" id="askStop">${esc(t("set.cancel"))}</button>` : `<button class="btn-primary" id="askGo">${esc(t("ask.go"))}</button>`}
        </div></div>`;
    const inp = $("#askInput"); inp.value = prev;
    const log_ = $("#askLog"); log_.scrollTop = log_.scrollHeight;
    $$(".ask-starters .rm-chip", el).forEach(b => b.addEventListener("click", () => askQuestion(b.dataset.q)));
    $("#askLang").addEventListener("change", (e) => { ak.lang = e.target.value; });
    inp.addEventListener("input", () => { inp.style.height = "auto"; inp.style.height = Math.min(140, inp.scrollHeight) + "px"; });
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); askQuestion(inp.value); } });
    const go = $("#askGo"); if (go) go.addEventListener("click", () => askQuestion(inp.value));
    const st = $("#askStop"); if (st) st.addEventListener("click", () => ak.ctrl && ak.ctrl.abort());
    const cl = $("#askClear"); if (cl) cl.addEventListener("click", async () => {
      if (!confirm(t("ask.clearConfirm"))) return;
      try { await api(`/api/sci/papers/${state.paper.id}/chat`, undefined, "DELETE"); ak.chat = []; ak.err = ""; renderAsk(); } catch {}
    });
  }
  async function askQuestion(q) {
    q = (q || "").trim();
    if (!q || ak.busy) return;
    const pid = state.paper.id;
    ak.busy = true; ak.live = ""; ak.liveQ = q; ak.err = ""; ak.ctrl = new AbortController();
    renderAsk();
    let result = null, pend = false;
    const paint = () => { pend = false; const box = $("#askLive"); if (box) { box.innerHTML = mdRender(ak.live); const lg = $("#askLog"); lg.scrollTop = lg.scrollHeight; } };
    try {
      const resp = await fetch(`/api/sci/papers/${pid}/ask`, { method: "POST", signal: ak.ctrl.signal,
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ q, lang: ak.lang }) });
      await readEvents(resp, (ev) => {
        if (ev.type === "delta") { ak.live += ev.text; if (!pend) { pend = true; setTimeout(paint, 200); } }
        else if (ev.type === "error") result = { error: ev.message };
        else if (ev.type === "done") result = { entry: ev.entry };
      });
    } catch (e) { result = { error: e.name === "AbortError" ? t("rm.cancelled") : t("add.serverFail") }; }
    ak.busy = false; ak.ctrl = null;
    if (!state.paper || state.paper.id !== pid) return;
    if (result && result.entry) { ak.chat.push(result.entry); Object.assign(citeTexts, (result.entry.check && result.entry.check.cited) || {}); }
    else ak.err = (result && result.error) || t("add.stopped");
    renderAsk();
    if (!result || !result.entry) $("#askInput").value = q;
    $("#askInput").focus();
  }

  // ---------- Search: by topic, or by problem ----------
  const sr = { mode: "topic", domains: [], picked: new Set(), any: true, hasKey: true, busy: false, ctrl: null, result: null, err: "", ai: "" };
  async function loadDomains() {
    try {
      const d = await api("/api/sci/search/domains");
      sr.domains = d.domains || []; sr.hasKey = d.has_key; sr.ai = d.ai;
    } catch { sr.domains = []; }
    fillDomOne();
    renderDomChips();
  }
  // Domains suggested for the problem go to the top of the list (and first among the chips)
  sr.suggested = []; sr.sugFor = ""; sr.sugBusy = false;
  function fillDomOne() {
    const sel = $("#domOne"), keep = sel.value;
    const sug = sr.suggested.map(id => sr.domains.find(d => d.id === id)).filter(Boolean);
    const opt = (d, star) => `<option value="${d.id}">${star ? "✨ " : ""}${esc(d.label)}</option>`;
    sel.innerHTML = `<option value="">${esc(t("srch.chooseDomain"))}</option>`
      + (sug.length ? `<optgroup label="${esc(t("srch.sugGroup"))}">${sug.map(d => opt(d, true)).join("")}</optgroup>`
                     + `<optgroup label="${esc(t("srch.allGroup"))}">${sr.domains.filter(d => !sr.suggested.includes(d.id)).map(d => opt(d)).join("")}</optgroup>`
                    : sr.domains.map(d => opt(d)).join(""))
      + `<option value="other">${esc(t("srch.otherDomain"))}</option>`;
    sel.value = keep;
    const box = $("#domSug");
    if (sr.sugBusy) { box.hidden = false; box.innerHTML = `<span class="hint small">✨ ${esc(t("srch.sugBusy"))}</span>`; return; }
    box.hidden = !sug.length;
    box.innerHTML = sug.length ? `<span class="ds-l">✨ ${esc(t("srch.sugLabel"))}</span>` + sug.map(d => `<button type="button" class="dchip${sel.value === d.id ? " on" : ""}" data-sug="${d.id}">${esc(d.label)}</button>`).join("") : "";
  }
  $("#domSug").addEventListener("click", (e) => {
    const b = e.target.closest("[data-sug]"); if (!b) return;
    $("#domOne").value = b.dataset.sug; $("#domOther").hidden = true; fillDomOne();
  });
  let sugTimer = null, sugCtrl = null;
  async function suggestDomains() {
    const text = $("#srchP").value.trim();
    if (text.length < 20 || text === sr.sugFor) return;
    sr.sugFor = text; sr.sugBusy = true; fillDomOne();
    if (sugCtrl) sugCtrl.abort();
    const ctrl = sugCtrl = new AbortController();
    try {
      const r = await fetch("/api/sci/search/suggest-domains", { method: "POST", signal: ctrl.signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ problem: text }) });
      const d = await r.json();
      if (ctrl !== sugCtrl) return;
      sr.suggested = d.ids || [];
    } catch (e) { if (e.name === "AbortError") return; sr.suggested = []; }
    sr.sugBusy = false; fillDomOne(); renderDomChips();
  }
  $("#srchP").addEventListener("input", () => { clearTimeout(sugTimer); sugTimer = setTimeout(suggestDomains, 1200); });
  $("#srchP").addEventListener("blur", () => { clearTimeout(sugTimer); suggestDomains(); });
  function renderDomChips() {
    $$(".anypick .apick").forEach(b => { const on = (b.dataset.any === "1") === !!sr.any; b.classList.toggle("on", on); b.setAttribute("aria-checked", on); });
    $("#domChips").classList.toggle("off", !!sr.any);
    const sugg = sr.suggested || [];
    const ordered = [...sugg.map(id => sr.domains.find(d => d.id === id)).filter(Boolean), ...sr.domains.filter(d => !sugg.includes(d.id))];
    $("#domChips").innerHTML = ordered.map(d => `<button type="button" class="dchip${sr.picked.has(d.id) && !sr.any ? " on" : ""}${sugg.includes(d.id) ? " sug" : ""}" data-d="${d.id}"${sugg.includes(d.id) ? ` title="${esc(t("srch.sugLabel"))}"` : ""}>${sugg.includes(d.id) ? "✨ " : ""}${esc(d.label)}</button>`).join("");
    const n = sr.picked.size;
    $("#domPickHint").textContent = sr.any ? t("srch.anyOnHint") : (n >= 2 ? t("srch.pickedN", { n }) : t("srch.pickMore", { n }));
    $("#domPickHint").classList.toggle("warn-t", !sr.any && n < 2);
  }
  $$(".anypick .apick").forEach(b => b.addEventListener("click", () => { sr.any = b.dataset.any === "1"; renderDomChips(); }));
  $("#domChips").addEventListener("click", (e) => {
    const b = e.target.closest(".dchip"); if (!b) return;
    sr.any = false;                       // picking a domain switches to "choose from the list"
    sr.picked.has(b.dataset.d) ? sr.picked.delete(b.dataset.d) : sr.picked.add(b.dataset.d);
    renderDomChips();
  });
  $("#domOne").addEventListener("change", (e) => { $("#domOther").hidden = e.target.value !== "other"; if (!$("#domOther").hidden) $("#domOther").focus(); fillDomOne(); });
  $$('input[name="scope"]').forEach(r => r.addEventListener("change", () => {
    const multi = $('input[name="scope"]:checked').value === "multi";
    $("#scopeOne").hidden = multi; $("#scopeMulti").hidden = !multi;
  }));
  function setSearchMode(m) {
    sr.mode = m;
    $$(".srch-modes button").forEach(b => b.classList.toggle("on", b.dataset.mode === m));
    $("#srchTopic").hidden = m !== "topic"; $("#srchProblem").hidden = m !== "problem";
  }
  $$(".srch-modes button").forEach(b => b.addEventListener("click", () => { setSearchMode(b.dataset.mode); (m => $(m === "topic" ? "#srchQ" : "#srchP").focus())(b.dataset.mode); }));
  $("#srchForm").addEventListener("submit", (e) => { e.preventDefault(); runSearch(); });
  $("#srchP").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) runSearch(); });

  function searchRequest() {
    const body = { mode: sr.mode, months: +$("#srchMonths").value };
    if (sr.mode === "topic") { body.q = $("#srchQ").value.trim(); return body.q ? body : { error: t("toast.enterQuery") }; }
    body.q = $("#srchP").value.trim();
    if (body.q.length < 12) return { error: t("srch.needProblem") };
    if ($('input[name="scope"]:checked').value === "one") {
      const v = $("#domOne").value;
      if (!v) return { error: t("srch.needDomain") };
      if (v === "other") {
        body.other = $("#domOther").value.trim();
        if (!body.other) return { error: t("srch.needOther") };
        body.scope = "any";
      } else { body.scope = "one"; body.domains = [v]; }
    } else {
      if (sr.any) body.scope = "any";
      else if (sr.picked.size >= 2) { body.scope = "multi"; body.domains = [...sr.picked]; }
      else return { error: t("srch.needTwo") };
    }
    return body;
  }
  const SRCH_STEPS = { topic: ["search"], problem: ["plan", "search", "judge"] };
  async function runSearch(fresh) {
    if (sr.busy) return;
    const body = searchRequest();
    if (body.error) { toast(body.error); return; }
    if (fresh === true) body.fresh = true;
    sr.lastReq = { ...body }; delete sr.lastReq.fresh;
    sr.busy = true; sr.err = ""; sr.ctrl = new AbortController();
    $("#srchGo").disabled = true;
    const st = $("#srchStatus");
    st.innerHTML = `<div class="srch-work"><ol class="steps" id="srchSteps">${SRCH_STEPS[body.mode].map(x => `<li data-step="${x}">${esc(t("srch.step." + x, { n: sr.ai }))}</li>`).join("")}</ol>
      <p class="hint small" id="srchPlan"></p><button class="btn-ghost small" id="srchStop">${esc(t("set.cancel"))}</button></div>`;
    $("#srchStop").addEventListener("click", () => sr.ctrl && sr.ctrl.abort());
    $("#srchResults").innerHTML = ""; renderRecent();
    const mark = (step) => { let seen = false; $$("#srchSteps li").forEach(li => { if (li.dataset.step === step) { li.className = "doing"; seen = true; } else if (!seen) li.className = "done"; }); };
    let result = null;
    try {
      const resp = await fetch("/api/sci/search", { method: "POST", signal: sr.ctrl.signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (!resp.ok) { const d = await resp.json().catch(() => ({})); throw new Error(d.error || resp.status); }
      await readEvents(resp, (ev) => {
        if (ev.type === "step") { mark(ev.step); if (ev.step === "judge") { const li = $('#srchSteps li[data-step="judge"]'); if (li) li.textContent = t("srch.step.judgeN", { n: ev.by, c: ev.n }); } }
        else if (ev.type === "plan") $("#srchPlan").textContent = t("srch.searchingFor", { q: ev.queries.join(" · ") });
        else if (ev.type === "error") result = { error: ev.message, code: ev.code };
        else if (ev.type === "done") result = { data: ev };
      });
    } catch (e) { result = { error: e.name === "AbortError" ? t("rm.cancelled") : (e.message && isNaN(e.message) ? e.message : t("add.serverFail")) }; }
    sr.busy = false; sr.ctrl = null; $("#srchGo").disabled = false;
    st.innerHTML = "";
    if (result && result.data) { sr.result = result.data; sr.result.req = sr.lastReq; renderResults(); enrichS2(sr.result); loadRecent(); }
    else { sr.result = null; st.innerHTML = `<p class="warn srch-err">${esc((result && result.error) || t("add.stopped"))}</p>`; }
  }
  const fmtN = (n) => (n ?? 0).toLocaleString(state.lang === "hi" ? "hi-IN" : "en-IN");
  function resultCard(x, list, i) {
    const au = x.authors.length ? x.authors.slice(0, 3).join(", ") + (x.n_authors > 3 ? ` ${t("paper.etal")}` : "") : "";
    const when = x.date ? fmtDate(x.date) : (x.year || "");
    const badges = [];
    if (x.cited !== null && x.cited !== undefined) badges.push(`<span class="bdg cit" title="${esc(t("srch.citedTip"))}">${esc(t("srch.cited", { n: fmtN(x.cited) }))}</span>`);
    if (x.top1) badges.push(`<span class="bdg top" title="${esc(t("srch.topTip"))}">${esc(t("srch.top1"))}</span>`);
    else if (x.top10) badges.push(`<span class="bdg top10" title="${esc(t("srch.topTip"))}">${esc(t("srch.top10"))}</span>`);
    if (x.type === "preprint" || (x.arxiv && x.src.length === 1)) badges.push(`<span class="bdg">${esc(t("srch.preprint"))}</span>`);
    if (x.infl) badges.push(`<span class="bdg infl" title="${esc(t("s2.inflTip"))}">★ ${esc(t("s2.infl", { n: fmtN(x.infl) }))}</span>`);
    if (x.arxiv) badges.push(`<span class="bdg ax">arXiv</span>`);
    if (x.oa || x.pdf) badges.push(`<span class="bdg oa">${esc(t("srch.oa"))}</span>`);
    const canAdd = x.arxiv || x.pdf || x.doi;
    const act = x.have
      ? `<button class="btn-ghost small" data-open="${x.have}">✓ ${esc(t("srch.inPapers"))}</button>`
      : canAdd ? `<button class="btn-primary small" data-add="${list}:${i}">${esc(t(x.arxiv || x.pdf ? "srch.add" : "srch.tryAdd"))}</button>` : "";
    return `<article class="rc">
      <h4><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title || t("paper.untitled"))}</a></h4>
      <p class="rc-meta">${esc(au)}${au ? " · " : ""}${x.venue ? `<i>${esc(x.venue)}</i> · ` : ""}${esc(when)}</p>
      <div class="bdgs">${badges.join("")}</div>
      ${branchHTML(x.branches)}
      ${x.how ? `<p class="how"><b>${esc(t("srch.how"))}</b> ${esc(x.how)}</p>` : ""}
      ${x.tldr ? `<p class="tldr"><a href="https://www.semanticscholar.org/paper/${esc(x.s2)}?utm_source=api" target="_blank" rel="noopener" title="${esc(t("s2.tldrTip"))}">TLDR</a> ${esc(x.tldr)}</p>` : ""}
      ${x.abstract ? `<details><summary>${esc(t("paper.abstract"))}</summary><p>${esc(x.abstract)}</p></details>` : ""}
      <div class="rc-acts">${act}${cmpBtn("s:" + x.key, `${list}:${i}`)}<button class="btn-ghost small" data-vid="${list}:${i}">▶ ${esc(t("vid.btn"))}</button><a class="btn-ghost small" href="${esc(x.url)}" target="_blank" rel="noopener">${esc(t("srch.page"))} ↗</a></div>
    </article>`;
  }
  // Semantic Scholar: one batched request adds TLDRs and influential citations to the results shown
  async function enrichS2(res) {
    const all = [...(res.latest || []), ...(res.impact || [])].filter(x => !x.s2done && (x.doi || x.arxiv || x.s2));
    if (!all.length) return;
    let d;
    try { d = await api("/api/sci/search/s2", { items: all.map(x => ({ key: x.key, doi: x.doi, arxiv: x.arxiv, s2: x.s2 })) }); } catch { return; }
    if (sr.result !== res) return;
    all.forEach(x => {
      x.s2done = true;
      const f = d.facts && d.facts[x.key]; if (!f) return;
      if (f.tldr) x.tldr = f.tldr;
      if (f.infl !== undefined && f.infl !== null) x.infl = f.infl;
      if (f.s2) x.s2 = f.s2;
    });
    res.s2note = d.note || "";
    if (state.view === "search") renderResults();
  }
  function renderResults() {
    const r = sr.result, el = $("#srchResults");
    if (!r) { el.innerHTML = ""; return; }
    const notes = (r.notes || []).map(n => `<p class="warn">${esc(n)}</p>`).join("");
    const head = r.mode === "problem"
      ? `<div class="srch-head"><p><b>${esc(t("srch.readAs"))}</b> ${esc(r.restated)}</p>
          <p class="hint small">${esc(t("srch.judged", { a: r.relevant, b: r.judged, n: sr.ai }))} · ${esc(t("srch.searchedFor"))} ${r.queries.map(q => `<span class="qchip">${esc(q)}</span>`).join(" ")}</p></div>`
      : `<div class="srch-head"><p class="hint small">${esc(t("srch.topicHead", { q: r.query }))}</p></div>`;
    const col = (name, list, sub) => `<section class="srch-col"><h3>${name}<small>${esc(sub)}</small></h3>
        ${list.length ? list.map((x, i) => resultCard(x, name === "L" ? "latest" : "impact", i)).join("") : `<p class="hint">${esc(t("srch.noneHere"))}</p>`}</section>`;
    const saveBtn = r.id ? `<div class="srch-save"><button class="btn-ghost small${r.saved ? " on" : ""}" id="srSave">${r.saved ? "★ " + esc(t("ss.saved")) : "☆ " + esc(t("ss.save"))}</button>${r.savedFrom ? `<span class="hint small">${esc(t("ss.from", { d: fmtDate(r.savedFrom) }))}</span>` : ""}</div>` : "";
    el.innerHTML = `${saveBtn}${head}${notes}<div class="srch-cols">
        ${col("L", r.latest, t("srch.latestSub", { d: fmtDate(r.since) })).replace("<h3>L", `<h3>🕒 ${esc(t("srch.latest"))}`)}
        ${col("I", r.impact, t("srch.impactSub")).replace("<h3>I", `<h3>★ ${esc(t("srch.impact"))}`)}
      </div>
      <p class="hint small srch-foot">${esc(t("srch.sources"))} <a href="https://www.semanticscholar.org/?utm_source=api" target="_blank" rel="noopener">${esc(t("s2.credit"))}</a>${sr.hasKey ? "" : " " + esc(t("srch.noKey"))}${r.cached ? " · " + esc(t("srch.cached")) : ""}${r.s2note ? " · " + esc(r.s2note) : ""}</p>`;
  }
  $("#srchResults").addEventListener("click", async (e) => {
    if (e.target.closest("#srSave")) {
      const r = sr.result; if (!r || !r.id) return;
      try {
        if (r.saved) { await libCall(`/api/sci/searches/${r.id}`, undefined, "DELETE"); r.saved = false; toast(t("ss.removed")); }
        else { await libCall(`/api/sci/searches/${r.id}`, { req: r.req || sr.lastReq }); r.saved = true; toast(t("ss.savedToast"), 5000); }
        renderResults(); loadRecent();
      } catch (er) { toast(er.message); }
      return;
    }
    const add = e.target.closest("[data-add]");
    if (add) {
      const [list, i] = add.dataset.add.split(":"), x = sr.result[list][+i];
      state.addingItem = x;
      runAdd(x.arxiv ? "arxiv" : "link", x.title, () => fetch("/api/sci/search/add", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ item: x }) }));
      return;
    }
    const op = e.target.closest("[data-open]");
    if (op) { openPaper(op.dataset.open); return; }
    const cb = e.target.closest("[data-cmp]");
    if (cb) { const [list, i] = cb.dataset.src.split(":"); toggleCompare(fromSearch(sr.result[list][+i])); return; }
    const vb = e.target.closest("[data-vid]");
    if (vb && vb.tagName === "BUTTON") { const [list, i] = vb.dataset.vid.split(":"); videoForResult(sr.result[list][+i]); }
  });

  // ---------- Branches ----------
  function branchHTML(brs, bare) {
    if (!brs || !brs.length) return "";
    const chips = brs.map((b, i) => `<span class="br${i === 0 ? " prim" : ""}" title="${esc([b.field, b.topic].filter(Boolean).join(" · "))}">${esc(b.name)}</span>`).join("");
    return bare ? `<span class="brs">${chips}</span>` : `<div class="brs"><span class="brl">${esc(t("br.label"))}</span>${chips}</div>`;
  }

  // ---------- Compare up to 4 papers: tray + table ----------
  const MAX_CMP = 4;
  state.cmp = [];
  const inCompare = (key) => state.cmp.some(x => x.key === key);
  function cmpBtn(key, src) {
    const on = inCompare(key);
    return `<button class="btn-ghost small cmpb${on ? " on" : ""}" data-cmp="${esc(key)}" data-src="${esc(src)}">${on ? "✓ " + esc(t("cmp2.added")) : "+ " + esc(t("cmp2.add"))}</button>`;
  }
  function fromSearch(x) {
    return { key: "s:" + x.key, pid: x.have || "", title: x.title, year: x.year, authors: x.authors, venue: x.venue,
             cited: x.cited, branches: x.branches || [], abstract: x.abstract, url: x.url, doi: x.doi, arxiv: x.arxiv, pdf: x.pdf, src: x };
  }
  function fromPaper(p) {
    return { key: "p:" + p.id, pid: p.id, title: p.title, year: p.year, authors: p.authors, venue: p.venue,
             branches: p.branches || [], abstract: p.abstract, url: p.url || "" };
  }
  function toggleCompare(item) {
    const i = state.cmp.findIndex(x => x.key === item.key || (item.pid && x.pid === item.pid));
    if (i >= 0) state.cmp.splice(i, 1);
    else if (state.cmp.length >= MAX_CMP) { toast(t("cmp2.max")); return; }
    else state.cmp.push(item);
    refreshCompareUI();
  }
  function refreshCompareUI() {
    $$("[data-cmp]").forEach(b => {
      const on = inCompare(b.dataset.cmp);
      b.classList.toggle("on", on);
      b.textContent = on ? "✓ " + t("cmp2.added") : "+ " + t("cmp2.add");
    });
    const tray = $("#cTray");
    if (!state.cmp.length || state.view === "table") { tray.hidden = true; return; }
    tray.hidden = false;
    tray.innerHTML = `<span class="ct-l">${esc(t("cmp2.tray", { n: state.cmp.length, m: MAX_CMP }))}</span>
      <div class="ct-items">${state.cmp.map(x => `<span class="ct-it" title="${esc(x.title)}">${esc((x.title || "").slice(0, 48))}${(x.title || "").length > 48 ? "…" : ""}<button data-rm="${esc(x.key)}" aria-label="Remove">×</button></span>`).join("")}</div>
      <button class="btn-ghost small" id="ctClear">${esc(t("cmp2.clear"))}</button>
      <button class="btn-primary small" id="ctGo" ${state.cmp.length < 2 ? "disabled" : ""}>${esc(t(state.cmp.length < 2 ? "cmp2.needTwo" : "cmp2.go", { n: state.cmp.length }))}</button>`;
    $$("[data-rm]", tray).forEach(b => b.addEventListener("click", () => { state.cmp = state.cmp.filter(x => x.key !== b.dataset.rm); refreshCompareUI(); }));
    $("#ctClear").addEventListener("click", () => { state.cmp = []; refreshCompareUI(); });
    $("#ctGo").addEventListener("click", () => { state.tblFrom = state.view; showView("table"); tbl.result = null; $("#tblLang").value = state.lang === "hi" ? "hi" : "en"; makeTable(); });
  }
  const tbl = { busy: false, ctrl: null, result: null, items: [] };
  $("#tblBack").addEventListener("click", () => { if (tbl.ctrl) tbl.ctrl.abort(); showView(state.tblFrom && state.tblFrom !== "table" ? state.tblFrom : "search"); refreshCompareUI(); });
  $("#tblGo").addEventListener("click", () => makeTable(true));
  async function makeTable(fresh) {
    if (tbl.busy || state.cmp.length < 2) return;
    tbl.items = state.cmp.map(x => ({ ...x }));
    tbl.busy = true; tbl.ctrl = new AbortController();
    $("#tblTitle").textContent = t("tbl.titleN", { n: tbl.items.length });
    $("#tblOut").innerHTML = colsHTML(null);
    const st = $("#tblStatus");
    st.innerHTML = `<div class="srch-work"><ol class="steps" id="tblSteps">${["read", "write", "check"].map(x => `<li data-step="${x}">${esc(t("tbl.step." + x))}</li>`).join("")}</ol><p class="hint small" id="tblNote"></p></div>`;
    const mark = (step) => { let seen = false; $$("#tblSteps li").forEach(li => { if (li.dataset.step === step) { li.className = "doing"; seen = true; } else if (!seen) li.className = "done"; }); };
    let result = null;
    try {
      const resp = await fetch("/api/sci/table", { method: "POST", signal: tbl.ctrl.signal, headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ items: tbl.items.map(x => ({ pid: x.pid, key: x.key, title: x.title, year: x.year, authors: x.authors, abstract: x.abstract, doi: x.doi,
                                                  venue: x.venue, cited: x.cited, branches: x.branches, url: x.url, arxiv: x.arxiv, pdf: x.pdf })),
                               focus: $("#tblFocus").value.trim(), lang: $("#tblLang").value, fresh: !!fresh }) });
      if (!resp.ok) { const d = await resp.json().catch(() => ({})); throw new Error(d.error || resp.status); }
      await readEvents(resp, (ev) => {
        if (ev.type === "step") { mark(ev.step); if (ev.by) { const li = $('#tblSteps li[data-step="write"]'); if (li) li.textContent = t("tbl.step.writeBy", { n: ev.by }); } if (ev.note) $("#tblNote").textContent = ev.note; }
        else if (ev.type === "note") $("#tblNote").textContent = ev.text;
        else if (ev.type === "error") result = { error: ev.message };
        else if (ev.type === "done") result = { table: ev.table };
      });
    } catch (e) { result = { error: e.name === "AbortError" ? t("rm.cancelled") : (e.message && isNaN(e.message) ? e.message : t("add.serverFail")) }; }
    tbl.busy = false; tbl.ctrl = null; st.innerHTML = "";
    if (result && result.table) { tbl.result = result.table; renderTable(); }
    else st.innerHTML = `<p class="warn">${esc((result && result.error) || t("add.stopped"))}</p>`;
  }
  function colsHTML(tb) {
    const heads = tbl.items.map((x, i) => {
      const full = tb ? tb.papers[i].full : !!x.pid;
      const act = x.pid ? `<button class="btn-ghost small" data-open="${esc(x.pid)}">${esc(t("tbl.openPaper"))}</button>`
                        : (x.arxiv || x.pdf || x.doi) ? `<button class="btn-ghost small" data-tadd="${i}">${esc(t("tbl.addFull"))}</button>` : "";
      // a paper in the library opens inside the app; others open their web page; never a link to "#"
      const title = esc(x.title || t("paper.untitled"));
      const head = x.pid ? `<a href="#" class="pt" data-open="${esc(x.pid)}" title="${esc(t("tbl.openPaper"))}">${title}</a>`
        : /^https?:\/\//.test(x.url || "") ? `<a href="${esc(x.url)}" target="_blank" rel="noopener" class="pt">${title} ↗</a>`
        : `<span class="pt">${title}</span>`;
      return `<th class="pcol">${head}
        <div class="pm">${esc([x.year, x.venue].filter(Boolean).join(" · "))}${x.cited !== undefined && x.cited !== null ? ` · ${esc(t("srch.cited", { n: fmtN(x.cited) }))}` : ""}</div>
        ${branchHTML(x.branches, true)}
        <div class="pf"><span class="bdg ${full ? "oa" : "abs"}">${esc(t(full ? "tbl.full" : "tbl.absOnly"))}</span> ${act}</div></th>`;
    }).join("");
    return `<div class="ctbl-wrap"><table class="ctbl"><thead><tr><th class="hcol"></th>${heads}</tr></thead>
      <tbody>${tb ? tb.rows.map(r => `<tr><th class="hcol">${esc(r.core ? t("tbl.h." + r.key) : r.label)}${r.core ? "" : ` <span class="xtag">${esc(t("tbl.extra"))}</span>`}</th>
        ${r.cells.map((c, i) => `<td class="${c === "Not stated" ? "ns" : ""}">${renderMath(c === "Not stated" ? t("tbl.notStated") : c)}${(r.flags && r.flags[i] && r.flags[i].length) ? `<span class="tflag" title="${esc(t("tbl.flagTip"))}">⚑ ${esc(r.flags[i].join(", "))}</span>` : ""}</td>`).join("")}</tr>`).join("")
        : `<tr><td colspan="${tbl.items.length + 1}" class="hint">${esc(t("tbl.making"))}</td></tr>`}</tbody></table></div>`;
  }
  function renderTable() {
    const tb = tbl.result; if (!tb) return;
    const anyAbs = tb.papers.some(p => !p.full);
    $("#tblOut").innerHTML = `${anyAbs ? `<p class="warn">${esc(t("tbl.absNote"))}</p>` : ""}${colsHTML(tb)}
      <div class="tbl-sum"><h3>${esc(t("tbl.summary"))}</h3><p>${renderMath(tb.summary)}</p>
        ${tb.choose.length ? `<h3>${esc(t("tbl.choose"))}</h3><ul>${tb.choose.map(c => `<li>${renderMath(c)}</li>`).join("")}</ul>` : ""}
        <p class="hint small">${esc(t("rm.by", { n: tb.by, d: fmtDate(tb.created) }))} · ${esc(t("hist.savedHere"))}${tb.rows.some(r => (r.flags || []).some(f => f.length)) ? " · " + esc(t("tbl.flagNote")) : ""}</p>
        <div class="rc-acts"><span class="hint small dl-lab">${esc(t("tbl.download"))}</span>
          <button class="btn-ghost small" data-dl="pdf">PDF</button>
          <button class="btn-ghost small" data-dl="xlsx">Excel</button>
          <button class="btn-ghost small" data-dl="md">Markdown</button>
          <button class="btn-ghost small" id="tblRe">${esc(t("tbl.remake"))}</button></div></div>`;
    $$("#tblOut [data-dl]").forEach(b => b.addEventListener("click", () => downloadTable(b.dataset.dl, b)));
    $("#tblRe").addEventListener("click", () => makeTable(true));
  }
  // Downloads go through a hidden frame, so the app page never navigates away.
  function dlFrame() {
    let f = $("#dlFrame");
    if (!f) { f = document.createElement("iframe"); f.id = "dlFrame"; f.hidden = true; f.setAttribute("aria-hidden", "true"); document.body.appendChild(f); }
    return f;
  }
  function tableLang() { return state.lang === "hi" ? "hi" : "en"; }
  function downloadTable(fmt, btn) {
    const tb = tbl.result; if (!tb) return;
    if (!tb.id) { toast(t("tbl.dlRemake")); return; }
    const url = `/api/sci/table/${tb.id}/download?fmt=${fmt}&lang=${tableLang()}`;
    if (fmt === "pdf") {
      toast(t("tbl.pdfMaking"), 6000);
      if (btn) { btn.disabled = true; setTimeout(() => { btn.disabled = false; }, 4000); }
    }
    dlFrame().src = url + "&_=" + Date.now();
  }
  // No Edge/Chrome to write the PDF: open the print dialog, where "Save as PDF" is offered.
  window.sciPdfFallback = function () {
    const tb = tbl.result; if (!tb) return;
    toast(t("tbl.pdfPrint"), 6000);
    dlFrame().src = `/api/sci/table/${tb.id}/print?lang=${tableLang()}&auto=1`;
  };
  $("#tblOut").addEventListener("click", (e) => {
    const op = e.target.closest("[data-open]"); if (op) { e.preventDefault(); openPaper(op.dataset.open); return; }
    const ad = e.target.closest("[data-tadd]");
    if (ad) {
      const x = tbl.items[+ad.dataset.tadd];
      state.addingItem = x.src || null;
      runAdd(x.arxiv ? "arxiv" : "link", x.title, () => fetch("/api/sci/search/add", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item: { arxiv: x.arxiv, pdf: x.pdf, doi: x.doi, title: x.title, authors: x.authors, year: x.year, venue: x.venue, abstract: x.abstract, url: x.url, branches: x.branches } }) }));
      state.tblAddKey = x.key;
    }
  });

  // ---------- Explainer videos (step 5a): one panel, used in the paper reader and for search results ----------
  const VKIND = { talk: "🎤", paper: "📘", topic: "💡" };
  let ytLoading = null;
  function ytApi() {
    if (window.YT && YT.Player) return Promise.resolve();
    if (ytLoading) return ytLoading;
    ytLoading = new Promise((resolve, reject) => {
      const prev = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => { if (prev) try { prev(); } catch { /* ignore */ } resolve(); };
      const tag = document.createElement("script"); tag.src = "https://www.youtube.com/iframe_api"; tag.async = true;
      tag.onerror = () => { ytLoading = null; reject(new Error("api")); };
      document.head.appendChild(tag);
      setTimeout(() => { if (!(window.YT && YT.Player)) { ytLoading = null; reject(new Error("timeout")); } }, 9000);
    });
    return ytLoading;
  }
  function stopVideo() {
    vp.token++;
    if (typeof secTimer !== "undefined" && secTimer) { clearInterval(secTimer); secTimer = null; }
    try { vp.player && vp.player.destroy && vp.player.destroy(); } catch { /* ignore */ }
    vp.player = null;
    if (vp.ctrl) { vp.ctrl.abort(); vp.ctrl = null; }
  }
  // Plays a video in the panel's player box; start in seconds (5b will use it for section jumps).
  window.sciPlayVideo = function (id, start = 0, autoplay = false) {
    const box = vp.host && vp.host.querySelector(".vp-player"); if (!box) return;
    if (vp.player && vp.cur === id && vp.player.seekTo) { try { vp.player.seekTo(start, true); if (autoplay) vp.player.playVideo(); return; } catch { /* rebuild */ } }
    const my = ++vp.token; vp.cur = id;
    try { vp.player && vp.player.destroy && vp.player.destroy(); } catch { /* ignore */ }
    vp.player = null;
    box.innerHTML = '<div class="vp-frame"></div>';
    const plain = () => { box.innerHTML = `<iframe src="https://www.youtube.com/embed/${encodeURIComponent(id)}?rel=0&modestbranding=1&start=${Math.floor(start)}${autoplay ? "&autoplay=1" : ""}"
        allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen title="Video"></iframe>`; };
    ytApi().then(() => {
      if (my !== vp.token) return;
      vp.player = new YT.Player(box.querySelector(".vp-frame"), { videoId: id, width: "100%", height: "100%",
        playerVars: { rel: 0, modestbranding: 1, start: Math.floor(start), autoplay: autoplay ? 1 : 0 } });
    }).catch(() => { if (my === vp.token) plain(); });
    $$(".vp-item", vp.host).forEach(el => el.classList.toggle("on", el.dataset.vid === id));
    if (vp.spec && vp.spec.pid) secsFor(id); else { const sb = vp.host.querySelector(".vp-secs"); if (sb) sb.hidden = true; }
  };
  // ---- 5b: the paper's sections on the video's timeline ----
  const fmtT = (s) => { s = Math.max(0, Math.floor(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = String(s % 60).padStart(2, "0"); return h ? `${h}:${String(m).padStart(2, "0")}:${x}` : `${m}:${x}`; };
  let secTimer = null;
  function secsFor(id) {
    const box = vp.host && vp.host.querySelector(".vp-secs"); if (!box) return;
    clearInterval(secTimer); secTimer = null;
    const v = vp.res && vp.res.videos.find(x => x.id === id); if (!v) { box.hidden = true; return; }
    box.hidden = false;
    vp.secs = vp.secs || {};
    if (vp.secs[id]) { renderSecs(box, v, vp.secs[id]); return; }
    if ((vp.res.matched || []).includes(id)) { matchSections(v, false); return; }
    box.innerHTML = `<div class="vs-start"><button class="btn-ghost small" data-vsgo>⏱ ${esc(t("vs.go"))}</button>
      <span class="hint small">${esc(t(v.kind === "topic" ? "vs.hintTopic" : "vs.hint"))}</span></div>`;
    box.querySelector("[data-vsgo]").addEventListener("click", () => matchSections(v, false));
  }
  async function matchSections(v, fresh) {
    const box = vp.host.querySelector(".vp-secs"), host = vp.host, pid = vp.spec.pid;
    box.innerHTML = `<ol class="steps small">${["listen", "sections", "match"].map(x => `<li data-step="${x}">${esc(t("vs.step." + x))}</li>`).join("")}</ol><p class="hint small vs-note"></p>`;
    const mark = (step, by) => { let seen = false; $$("li", box).forEach(li => { if (li.dataset.step === step) { li.className = "doing"; seen = true; if (by) li.textContent = t("vs.step.matchBy", { n: by }); } else if (!seen) li.className = "done"; }); };
    let res = null;
    try {
      const resp = await fetch("/api/sci/videos/sections", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pid, video: v, ui: state.lang === "hi" ? "hi" : "en", fresh: !!fresh }) });
      if (!resp.ok) { const d = await resp.json().catch(() => ({})); throw new Error(d.error || resp.status); }
      await readEvents(resp, (ev) => {
        if (ev.type === "step") mark(ev.step, ev.by);
        else if (ev.type === "note") { const n = box.querySelector(".vs-note"); if (n) n.textContent = ev.text; }
        else if (ev.type === "error") res = { error: ev.message };
        else if (ev.type === "done") res = ev;
      });
    } catch (e) { res = { error: e.message && isNaN(e.message) ? e.message : t("add.serverFail") }; }
    if (vp.host !== host || !vp.spec || vp.spec.pid !== pid) return;
    if (!res || res.error) {
      box.innerHTML = `<p class="warn">${esc((res && res.error) || t("add.stopped"))}</p><button class="btn-ghost small" data-vsgo>↻ ${esc(t("vs.retry"))}</button>`;
      box.querySelector("[data-vsgo]").addEventListener("click", () => matchSections(v, true));
      return;
    }
    vp.secs = vp.secs || {}; vp.secs[v.id] = res;
    vp.res.matched = [...new Set([...(vp.res.matched || []), v.id])];
    if (vp.cur === v.id) renderSecs(box, v, res);
  }
  function renderSecs(box, v, r) {
    const rows = r.sections.map((x, i) => x.covered
      ? `<button class="vs-row lv${x.level}" data-i="${i}"><span class="vs-t">${esc(fmtT(x.start))}</span>
          <span class="vs-h">${esc(x.title)}${x.page ? ` <span class="vs-p">${esc(t("vs.page", { n: x.page }))}</span>` : ""}</span>
          ${x.note ? `<span class="vs-n">${esc(x.note)}</span>` : ""}</button>`
      : `<div class="vs-row lv${x.level} off"><span class="vs-t">—</span><span class="vs-h">${esc(x.title)}</span><span class="vs-n">${esc(t("vs.notIn"))}</span></div>`).join("");
    box.innerHTML = `<div class="vs-head"><b>${esc(t("vs.title"))}</b> <span class="hint small">${esc(t("vs.count", { a: r.covered, b: r.sections.filter(x => x.level === 1).length }))}</span>
        <button class="btn-link small" data-vsre>↻ ${esc(t("vs.redo"))}</button></div>
      ${r.summary ? `<p class="hint small vs-sum">${esc(r.summary)}</p>` : ""}
      ${r.generic ? `<p class="hint small">${esc(t("vs.generic"))}</p>` : ""}
      <div class="vs-list">${rows}</div>
      <p class="hint small vs-foot">${esc([t("vs.by", { n: r.by, d: fmtDate(r.created) }), r.transcript ? t("vs.from", { l: r.transcript }) : "", r.cut ? t("vs.cut") : ""].filter(Boolean).join(" · "))}</p>`;
    box.querySelector("[data-vsre]").addEventListener("click", () => matchSections(v, true));
    box.querySelector(".vs-list").addEventListener("click", (e) => {
      const b = e.target.closest("button.vs-row"); if (!b) return;
      const x = r.sections[+b.dataset.i];
      sciPlayVideo(v.id, x.start, true);
      if (x.page && window.sciShowPage) window.sciShowPage(x.page);
    });
    clearInterval(secTimer);
    secTimer = setInterval(() => {      // highlight the section being played
      if (!box.isConnected) { clearInterval(secTimer); return; }
      let now = null; try { now = vp.player && vp.cur === v.id && vp.player.getCurrentTime ? vp.player.getCurrentTime() : null; } catch { /* not ready */ }
      if (now === null) return;
      const cov = r.sections.map((x, i) => ({ ...x, i })).filter(x => x.covered).sort((a, b) => a.start - b.start);
      let cur = null;
      cov.forEach((x, k) => { const end = x.end || (cov[k + 1] ? cov[k + 1].start : Infinity); if (now >= x.start && now < end) cur = x.i; });
      $$("button.vs-row", box).forEach(b => b.classList.toggle("now", +b.dataset.i === cur));
    }, 1000);
  }
  function vpShell(host) {
    host.innerHTML = `<div class="vp">
      <div class="vp-bar"><label class="field inline"><span>${esc(t("vid.lang"))}</span>
          <select class="vp-lang"><option value="en">English</option><option value="hi">हिंदी</option><option value="any">${esc(t("vid.any"))}</option></select></label>
        <button class="btn-ghost small vp-again" hidden>↻ ${esc(t("vid.again"))}</button></div>
      <div class="vp-status"></div>
      <div class="vp-player" hidden></div>
      <div class="vp-secs" hidden></div>
      <div class="vp-list"></div>
      <p class="hint small vp-foot" hidden></p></div>`;
    host.querySelector(".vp-lang").value = vp.lang || (state.lang === "hi" ? "hi" : "en");
    host.querySelector(".vp-lang").addEventListener("change", (e) => { vp.lang = e.target.value; findVideos(false); });
    host.querySelector(".vp-again").addEventListener("click", () => findVideos(true));
    host.querySelector(".vp-list").addEventListener("click", (e) => {
      const it = e.target.closest(".vp-item"); if (!it || e.target.closest("a")) return;
      sciPlayVideo(it.dataset.vid, 0, true);
    });
  }
  // spec: { pid } for a paper of the user's, or { item } for a search result
  function openVideos(host, spec) {
    stopVideo();
    vp.host = host; vp.spec = spec; vp.res = null; vp.cur = ""; vp.secs = {};
    vpShell(host);
    findVideos(false);
  }
  async function findVideos(fresh) {
    const host = vp.host, spec = vp.spec; if (!host || !spec) return;
    stopVideo();
    const lang = host.querySelector(".vp-lang").value;
    const st = host.querySelector(".vp-status"), list = host.querySelector(".vp-list");
    host.querySelector(".vp-player").hidden = true; host.querySelector(".vp-again").hidden = true;
    host.querySelector(".vp-foot").hidden = true; list.innerHTML = "";
    st.innerHTML = `<ol class="steps"><li data-step="search">${esc(t("vid.step.search"))}</li><li data-step="judge">${esc(t("vid.step.judge"))}</li></ol>`;
    const mark = (step, extra) => { let seen = false; $$("li", st).forEach(li => { if (li.dataset.step === step) { li.className = "doing"; seen = true; if (extra) li.textContent = extra; } else if (!seen) li.className = "done"; }); };
    const ctrl = new AbortController(); vp.ctrl = ctrl;
    let res = null;
    try {
      const body = { lang, ui: state.lang === "hi" ? "hi" : "en", fresh: !!fresh };
      if (spec.pid) body.pid = spec.pid; else body.item = spec.item;
      const resp = await fetch("/api/sci/videos", { method: "POST", signal: ctrl.signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (!resp.ok) { const d = await resp.json().catch(() => ({})); throw new Error(d.error || resp.status); }
      await readEvents(resp, (ev) => {
        if (ev.type === "step") mark(ev.step, ev.step === "search" ? t("vid.step.searchQ", { q: ev.q }) : t("vid.step.judgeN", { n: ev.n }));
        else if (ev.type === "error") res = { error: ev.message, code: ev.code };
        else if (ev.type === "done") res = ev;
      });
    } catch (e) {
      if (e.name === "AbortError") return;
      res = { error: e.message && isNaN(e.message) ? e.message : t("add.serverFail") };
    }
    if (vp.ctrl !== ctrl || vp.host !== host) return;
    vp.ctrl = null;
    host.querySelector(".vp-again").hidden = false;
    if (!res || res.error) {
      st.innerHTML = `<p class="warn">${esc((res && res.error) || t("add.stopped"))}</p>${res && res.code === "key" ? `<button class="btn-ghost small" data-vset>${esc(t("vid.openSettings"))}</button>` : ""}`;
      const b = st.querySelector("[data-vset]"); if (b) b.addEventListener("click", () => $("#settingsBtn").click());
      return;
    }
    vp.res = res; st.innerHTML = "";
    if (!res.videos.length) {
      const near = res.near || [];
      list.innerHTML = `<p class="hint">${esc(t(res.checked ? "vid.noneN" : "vid.none", { n: res.checked || 0, by: res.by || "AI" }))}</p>`
        + (near.length ? `<p class="hint small vp-near-h">${esc(t("vid.nearH"))}</p>` + near.map(v => `
          <div class="vp-item near" data-vid="${esc(v.id)}" tabindex="0" role="button">
            <img src="${esc(v.thumb)}" alt="" loading="lazy">
            <div class="vp-meta"><span class="vk">${esc(t("vid.notChecked"))}</span><b>${esc(v.title)}</b>
              <span class="hint small">${esc([v.channel, v.duration, v.views ? t("vid.views", { n: fmtN(v.views) }) : ""].filter(Boolean).join(" · "))}</span>
              <a class="small" href="https://www.youtube.com/watch?v=${esc(v.id)}" target="_blank" rel="noopener">${esc(t("vid.onYT"))} ↗</a></div></div>`).join("") : "");
      if (near.length) { vp.res = { ...res, videos: near }; host.querySelector(".vp-player").hidden = false; }
      return;
    }
    const onPaper = res.videos.some(v => v.kind !== "topic");
    list.innerHTML = (onPaper ? "" : `<p class="hint small vp-note">${esc(t("vid.onlyTopic"))}</p>`) + res.videos.map(v => `
      <div class="vp-item" data-vid="${esc(v.id)}" tabindex="0" role="button">
        <img src="${esc(v.thumb)}" alt="" loading="lazy">
        <div class="vp-meta"><span class="vk ${v.kind}">${VKIND[v.kind]} ${esc(t("vid.k." + v.kind))}</span>
          <b>${esc(v.title)}</b>
          <span class="hint small">${esc([v.channel, v.duration, v.views ? t("vid.views", { n: fmtN(v.views) }) : "", (v.published || "").slice(0, 4)].filter(Boolean).join(" · "))}</span>
          ${v.why ? `<span class="vp-why">${esc(v.why)}</span>` : ""}
          <a class="small" href="https://www.youtube.com/watch?v=${esc(v.id)}" target="_blank" rel="noopener">${esc(t("vid.onYT"))} ↗</a></div>
      </div>`).join("");
    const foot = host.querySelector(".vp-foot"); foot.hidden = false;
    foot.textContent = [res.cached ? t("vid.saved", { d: fmtDate(res.created) }) : "", res.by ? t("vid.judgedBy", { n: res.by, c: res.checked || "" }) : t("vid.noJudge")].filter(Boolean).join(" · ");
    host.querySelector(".vp-player").hidden = false;
    sciPlayVideo(res.videos[0].id, 0, false);
  }
  document.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.classList && e.target.classList.contains("vp-item")) sciPlayVideo(e.target.dataset.vid, 0, true); });
  // From a search result
  function videoForResult(x) {
    $("#vidTitle").textContent = x.title || t("paper.untitled");
    showModal($("#vidModal"));
    openVideos($("#vidBody"), x.have ? { pid: x.have } : { item: { title: x.title, authors: x.authors, year: x.year, abstract: x.abstract, doi: x.doi, arxiv: x.arxiv, branches: x.branches } });
  }

  // ---------- Research library (step 6): projects, reading status, tags, notes, BibTeX ----------
  const STATUS_ICON = { "to-read": "○", reading: "▷", read: "✓" };
  state.lib = { projects: [], entries: {}, tags: [], statuses: ["to-read", "reading", "read"] };
  const lf = { kind: "all", id: "", status: "", tag: "", q: "", sort: "added", sel: new Set() };
  function setLib(d) { if (d && d.entries) state.lib = { ...state.lib, ...d }; }
  const libEntry = (pid) => state.lib.entries[pid] || { status: "to-read", projects: [], tags: [], note: "" };
  const projName = (id) => (state.lib.projects.find(p => p.id === id) || {}).name || "";
  function stBadge(pid) {
    const e = state.lib && state.lib.entries[pid]; if (!e || e.status === "to-read") return "";
    return `<span class="st st-${e.status}" title="${esc(t("lib.status"))}">${STATUS_ICON[e.status]} ${esc(t("lib.st." + e.status))}</span>`;
  }
  async function libCall(url, body, method) {
    const r = await fetch(url, { method: method || "POST", headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || t("toast.genericFail"));
    return d;
  }
  async function libUpdate(pid, change) {
    const d = await libCall(`/api/sci/library/papers/${pid}`, change);
    state.lib.entries[pid] = d.entry; state.lib.tags = d.tags;
    const counts = {}; Object.values(state.lib.entries).forEach(e => e.projects.forEach(p => { counts[p] = (counts[p] || 0) + 1; }));
    state.lib.projects.forEach(p => { p.n = counts[p.id] || 0; });
    return d.entry;
  }

  // -- the "My library" block at the top of a paper's About tab
  function renderMyLib() {
    const box = $("#myLib"); if (!box || !state.paper) return;
    const pid = state.paper.id, e = libEntry(pid);
    const others = state.lib.projects.filter(p => !e.projects.includes(p.id));
    box.innerHTML = `<div class="ml-row"><span class="ml-k">${esc(t("lib.status"))}</span>
        <div class="seg" role="radiogroup">${state.lib.statuses.map(st => `<button class="${e.status === st ? "on" : ""}" data-mst="${st}" role="radio" aria-checked="${e.status === st}">${STATUS_ICON[st]} ${esc(t("lib.st." + st))}</button>`).join("")}</div></div>
      <div class="ml-row"><span class="ml-k">${esc(t("lib.projects"))}</span><div class="chips">
        ${e.projects.map(id => `<span class="chip pj">${esc(projName(id))}<button data-mrp="${esc(id)}" aria-label="${esc(t("lib.remove"))}">×</button></span>`).join("")}
        <select class="ml-add" id="mlProj"><option value="">+ ${esc(t("lib.addToProject"))}</option>${others.map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("")}<option value="__new">${esc(t("lib.newProjectDots"))}</option></select></div></div>
      <div class="ml-row"><span class="ml-k">${esc(t("lib.tags"))}</span><div class="chips">
        ${e.tags.map(tg => `<span class="chip tg">#${esc(tg)}<button data-mrt="${esc(tg)}" aria-label="${esc(t("lib.remove"))}">×</button></span>`).join("")}
        <input class="ml-tag" id="mlTag" list="mlTags" placeholder="${esc(t("lib.addTag"))}"><datalist id="mlTags">${state.lib.tags.map(x => `<option value="${esc(x.tag)}">`).join("")}</datalist></div></div>
      <div class="ml-row col"><span class="ml-k">${esc(t("lib.note"))} <span class="hint small" id="mlSaved"></span></span>
        <textarea id="mlNote" rows="2" placeholder="${esc(t("lib.notePh"))}">${esc(e.note || "")}</textarea></div>
      <div class="ml-row"><span class="ml-k">BibTeX</span><button class="btn-ghost small" id="mlBib">${esc(t("lib.showBib"))}</button></div>`;
    $$("[data-mst]", box).forEach(b => b.addEventListener("click", () => libUpdate(pid, { status: b.dataset.mst }).then(() => { renderMyLib(); renderPapers(); }).catch(er => toast(er.message))));
    $$("[data-mrp]", box).forEach(b => b.addEventListener("click", () => libUpdate(pid, { remove_projects: [b.dataset.mrp] }).then(renderMyLib).catch(er => toast(er.message))));
    $$("[data-mrt]", box).forEach(b => b.addEventListener("click", () => libUpdate(pid, { remove_tags: [b.dataset.mrt] }).then(renderMyLib).catch(er => toast(er.message))));
    $("#mlProj").addEventListener("change", (ev) => {
      const v = ev.target.value; ev.target.value = "";
      if (v === "__new") openProjectModal(null, [pid]);
      else if (v) libUpdate(pid, { add_projects: [v] }).then(renderMyLib).catch(er => toast(er.message));
    });
    const tag = $("#mlTag");
    const addTag = () => { const v = tag.value.trim(); if (!v) return; libUpdate(pid, { add_tags: [v] }).then(() => { renderMyLib(); setTimeout(() => $("#mlTag") && $("#mlTag").focus(), 0); }).catch(er => toast(er.message)); };
    tag.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === ",") { ev.preventDefault(); addTag(); } });
    tag.addEventListener("change", () => { if (state.lib.tags.some(x => x.tag === tag.value.trim().toLowerCase())) addTag(); });
    let timer = null;
    $("#mlNote").addEventListener("input", (ev) => {
      clearTimeout(timer); $("#mlSaved").textContent = "…";
      const val = ev.target.value;
      timer = setTimeout(() => libUpdate(pid, { note: val }).then(() => { const s2 = $("#mlSaved"); if (s2) s2.textContent = t("lib.saved"); }).catch(er => toast(er.message)), 700);
    });
    $("#mlBib").addEventListener("click", () => showBib(`ids=${pid}`, state.paper.title));
  }

  // -- BibTeX preview / download
  let bibQuery = "";
  async function showBib(query, title) {
    bibQuery = query;
    $("#bibTitle").textContent = "BibTeX" + (title ? ` · ${title}` : "");
    $("#bibText").textContent = t("lib.bibMaking"); $("#bibInfo").textContent = "";
    showModal($("#bibModal"));
    try {
      const d = await libCall(`/api/sci/library/bibtex?${query}&view=1`, undefined, "GET");
      $("#bibText").textContent = d.bibtex;
      const c = d.counts;
      $("#bibInfo").textContent = t("lib.bibInfo", { n: d.n, a: c.publisher, b: c.arxiv, c: c.built });
    } catch (er) { $("#bibText").textContent = er.message; }
  }
  $("#bibCopy").addEventListener("click", () => copyText($("#bibText").textContent, t("lib.bibCopied")));
  $("#bibDl").addEventListener("click", () => { dlFrame().src = `/api/sci/library/bibtex?${bibQuery}&_=${Date.now()}`; });

  // -- New / rename project
  let prEditing = null, prPapers = [];
  function openProjectModal(pr, papers = []) {
    prEditing = pr; prPapers = papers;
    const f = $("#prForm"); f.name.value = pr ? pr.name : ""; f.description.value = pr ? (pr.description || "") : "";
    $("#prTitle").textContent = t(pr ? "lib.renameProjectT" : "lib.newProjectT");
    $("#prHint").hidden = !papers.length; $("#prHint").textContent = t("lib.prWith", { n: papers.length });
    showModal($("#prModal")); setTimeout(() => f.name.focus(), 30);
  }
  async function saveProject(ev) {
    if (ev) ev.preventDefault();
    const f = $("#prForm"), body = { name: f.name.value, description: f.description.value };
    try {
      let d;
      if (prEditing) d = await libCall(`/api/sci/library/projects/${prEditing.id}`, body, "PATCH");
      else {
        d = await libCall("/api/sci/library/projects", { ...body, papers: prPapers });
        if (state.view === "library") { lf.kind = "project"; lf.id = d.project.id; lf.sel.clear(); }
      }
      setLib(d); hideModal(); toast(t(prEditing ? "lib.renamed" : "lib.created"));
      if (state.view === "paper") renderMyLib(); else renderLibrary();
      renderPapers();
    } catch (er) { toast(er.message); }
  }
  $("#prSave").addEventListener("click", saveProject);
  $("#prForm").addEventListener("submit", saveProject);
  $("#prNew").addEventListener("click", () => openProjectModal(null, []));

  // -- Library page
  $$(".lib-tabs [data-lt]").forEach(b => b.addEventListener("click", () => {
    $$(".lib-tabs [data-lt]").forEach(x => x.classList.toggle("on", x === b));
    $("#libPapers").hidden = b.dataset.lt !== "papers"; $("#libComps").hidden = b.dataset.lt !== "comps";
    $("#libSearches").hidden = b.dataset.lt !== "searches";
    if (b.dataset.lt === "searches") loadSearches();
  }));
  function libVisible() {
    const q = lf.q.toLowerCase();
    let ps = state.papers.filter(p => {
      const e = libEntry(p.id);
      if (lf.kind === "unfiled" && e.projects.length) return false;
      if (lf.kind === "project" && !e.projects.includes(lf.id)) return false;
      if (lf.status && e.status !== lf.status) return false;
      if (lf.tag && !e.tags.includes(lf.tag)) return false;
      if (q && ![p.title, (p.authors || []).join(" "), p.venue, e.tags.join(" "), e.note].join(" ").toLowerCase().includes(q)) return false;
      return true;
    });
    const order = { reading: 0, "to-read": 1, read: 2 };
    if (lf.sort === "title") ps.sort((a, b) => (a.title || "").localeCompare(b.title || ""));
    else if (lf.sort === "year") ps.sort((a, b) => (b.year || 0) - (a.year || 0));
    else if (lf.sort === "status") ps.sort((a, b) => order[libEntry(a.id).status] - order[libEntry(b.id).status]);
    else ps.sort((a, b) => (b.added || "").localeCompare(a.added || ""));
    return ps;
  }
  function renderLibrary() {
    const L = state.lib;
    if (lf.kind === "project" && !L.projects.some(p => p.id === lf.id)) { lf.kind = "all"; lf.id = ""; }
    $$(".lib-side .lf").forEach(b => b.classList.toggle("on", lf.kind === b.dataset.lf));
    $("#lfAll").textContent = state.papers.length;
    $("#lfUnfiled").textContent = state.papers.filter(p => !libEntry(p.id).projects.length).length;
    $("#prList").innerHTML = L.projects.length ? L.projects.map(p => `<button class="lf${lf.kind === "project" && lf.id === p.id ? " on" : ""}" data-pr="${esc(p.id)}"><span>📁 ${esc(p.name)}</span><span class="n">${p.n}</span></button>`).join("")
      : `<p class="hint small">${esc(t("lib.noProjects"))}</p>`;
    $("#stFilter").innerHTML = ["", ...L.statuses].map(st => `<button class="chip${lf.status === st ? " on" : ""}" data-sf="${st}">${st ? STATUS_ICON[st] + " " + esc(t("lib.st." + st)) : esc(t("hist.all"))}</button>`).join("");
    $("#tagList").innerHTML = L.tags.length ? L.tags.map(x => `<button class="chip tg${lf.tag === x.tag ? " on" : ""}" data-tf="${esc(x.tag)}">#${esc(x.tag)} <small>${x.n}</small></button>`).join("")
      : `<p class="hint small">${esc(t("lib.noTags"))}</p>`;
    const pr = lf.kind === "project" ? L.projects.find(p => p.id === lf.id) : null;
    $("#libHead").innerHTML = pr
      ? `<div class="lh"><div><h3>📁 ${esc(pr.name)}</h3>${pr.description ? `<p class="hint">${esc(pr.description)}</p>` : ""}</div>
          <div class="lh-acts"><button class="btn-link small" id="prEdit">${esc(t("lib.rename"))}</button><button class="btn-link small danger" id="prDel">${esc(t("lib.deleteProject"))}</button></div></div>
        <div class="pt-launch"><button class="btn-ghost small" data-ptgo="gaps">🔎 ${esc(t("pt.gaps"))}</button><button class="btn-ghost small" data-ptgo="related">✍ ${esc(t("pt.related"))}</button><button class="btn-ghost small" data-ptgo="book">📘 ${esc(t("pt.book"))}</button></div>`
      : `<div class="lh"><h3>${esc(t(lf.kind === "unfiled" ? "lib.unfiled" : "lib.all"))}</h3></div>`;
    if (pr) {
      $$("[data-ptgo]").forEach(b => b.addEventListener("click", () => openTool(pr.id, b.dataset.ptgo)));
      $("#prEdit").addEventListener("click", () => openProjectModal(pr));
      $("#prDel").addEventListener("click", async () => {
        if (!confirm(t("lib.confirmDelProject", { n: pr.name }))) return;
        try { setLib(await libCall(`/api/sci/library/projects/${pr.id}`, undefined, "DELETE")); lf.kind = "all"; toast(t("lib.projectDeleted")); renderLibrary(); renderPapers(); }
        catch (er) { toast(er.message); }
      });
    }
    const ps = libVisible();
    [...lf.sel].forEach(id => { if (!state.papers.some(p => p.id === id)) lf.sel.delete(id); });
    $("#libRows").innerHTML = ps.map(p => {
      const e = libEntry(p.id);
      return `<div class="lrow${lf.sel.has(p.id) ? " sel" : ""}" data-pid="${esc(p.id)}">
        <input type="checkbox" class="lsel" ${lf.sel.has(p.id) ? "checked" : ""} aria-label="${esc(t("lib.select"))}">
        <div class="lr-main"><a href="#" class="lr-t" data-open="${esc(p.id)}">${esc(p.title || t("paper.untitled"))}</a>
          <div class="lr-m">${esc([authorsShort(p.authors), p.venue, p.year].filter(Boolean).join(" · "))}</div>
          <div class="chips">${e.projects.map(id => `<span class="chip pj sm">📁 ${esc(projName(id))}</span>`).join("")}${e.tags.map(tg => `<span class="chip tg sm">#${esc(tg)}</span>`).join("")}</div>
          ${e.note ? `<p class="lr-note">✎ ${esc(e.note.length > 160 ? e.note.slice(0, 160) + "…" : e.note)}</p>` : ""}</div>
        <select class="lr-st st-${e.status}" data-st aria-label="${esc(t("lib.status"))}">${L.statuses.map(st => `<option value="${st}" ${st === e.status ? "selected" : ""}>${STATUS_ICON[st]} ${esc(t("lib.st." + st))}</option>`).join("")}</select>
      </div>`;
    }).join("");
    const emp = $("#libEmpty");
    emp.hidden = ps.length > 0;
    if (!ps.length) emp.innerHTML = `<p>${esc(t(state.papers.length ? (lf.kind === "project" && !lf.status && !lf.tag && !lf.q ? "lib.emptyProject" : "lib.noMatch") : "lib.emptyAll"))}</p>`;
    renderSel();
  }
  function renderSel() {
    const box = $("#libSel"), n = lf.sel.size;
    box.hidden = !n; if (!n) return;
    const L = state.lib;
    box.innerHTML = `<b>${esc(t("lib.nSelected", { n }))}</b>
      <select id="selProj"><option value="">${esc(t("lib.addToProject"))}</option>${L.projects.map(p => `<option value="${esc(p.id)}">📁 ${esc(p.name)}</option>`).join("")}<option value="__new">${esc(t("lib.newProjectDots"))}</option></select>
      ${lf.kind === "project" ? `<button class="btn-ghost small" id="selOut">${esc(t("lib.removeFromProject"))}</button>` : ""}
      <select id="selSt"><option value="">${esc(t("lib.setStatus"))}</option>${L.statuses.map(st => `<option value="${st}">${STATUS_ICON[st]} ${esc(t("lib.st." + st))}</option>`).join("")}</select>
      <input id="selTag" list="selTags" placeholder="${esc(t("lib.addTag"))}"><datalist id="selTags">${L.tags.map(x => `<option value="${esc(x.tag)}">`).join("")}</datalist>
      <button class="btn-ghost small" id="selBib">⤓ BibTeX</button>
      <button class="btn-link small" id="selClear">${esc(t("lib.clearSel"))}</button>`;
    const ids = [...lf.sel];
    const bulk = async (change, msg) => { try { setLib(await libCall("/api/sci/library/bulk", { ids, ...change })); toast(msg); renderLibrary(); renderPapers(); } catch (er) { toast(er.message); } };
    $("#selProj").addEventListener("change", (e) => { const v = e.target.value; if (v === "__new") openProjectModal(null, ids); else if (v) bulk({ add_projects: [v] }, t("lib.addedTo", { n: ids.length, p: projName(v) })); });
    if ($("#selOut")) $("#selOut").addEventListener("click", () => { const id = lf.id; bulk({ remove_projects: [id] }, t("lib.removedFrom", { n: ids.length })).then(() => { lf.sel.clear(); renderLibrary(); }); });
    $("#selSt").addEventListener("change", (e) => { if (e.target.value) bulk({ status: e.target.value }, t("lib.statusSet", { n: ids.length })); });
    $("#selTag").addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.value.trim()) bulk({ add_tags: [e.target.value.trim()] }, t("lib.tagged", { n: ids.length })); });
    $("#selBib").addEventListener("click", () => showBib(`ids=${ids.join(",")}`, t("lib.nSelected", { n: ids.length })));
    $("#selClear").addEventListener("click", () => { lf.sel.clear(); renderLibrary(); });
  }
  $(".lib-side").addEventListener("click", (e) => {
    const b = e.target.closest("[data-lf],[data-pr],[data-sf],[data-tf]"); if (!b) return;
    if (b.dataset.lf) { lf.kind = b.dataset.lf; lf.id = ""; }
    else if (b.dataset.pr) { lf.kind = "project"; lf.id = b.dataset.pr; }
    else if (b.dataset.sf !== undefined) lf.status = b.dataset.sf;
    else if (b.dataset.tf) lf.tag = lf.tag === b.dataset.tf ? "" : b.dataset.tf;
    lf.sel.clear(); renderLibrary();
  });
  $("#libQ").addEventListener("input", (e) => { lf.q = e.target.value.trim(); renderLibrary(); });
  $("#libSort").addEventListener("change", (e) => { lf.sort = e.target.value; renderLibrary(); });
  $("#libBib").addEventListener("click", () => {
    const ps = libVisible(); if (!ps.length) { toast(t("lib.noMatch")); return; }
    const filtered = lf.status || lf.tag || lf.q || lf.kind === "unfiled";
    if (lf.kind === "project" && !filtered) showBib(`project=${lf.id}`, projName(lf.id));
    else if (lf.kind === "all" && !filtered) showBib("all=1", t("lib.all"));
    else showBib(`ids=${ps.map(p => p.id).join(",")}`, t("lib.nShown", { n: ps.length }));
  });
  $("#libRows").addEventListener("click", (e) => {
    const o = e.target.closest("[data-open]"); if (o) { e.preventDefault(); openPaper(o.dataset.open); return; }
    const cb = e.target.closest(".lsel");
    if (cb) { const id = cb.closest(".lrow").dataset.pid; if (cb.checked) lf.sel.add(id); else lf.sel.delete(id); cb.closest(".lrow").classList.toggle("sel", cb.checked); renderSel(); }
  });
  $("#libRows").addEventListener("change", (e) => {
    const s = e.target.closest("[data-st]"); if (!s) return;
    const id = s.closest(".lrow").dataset.pid;
    libUpdate(id, { status: s.value }).then(() => { renderLibrary(); renderPapers(); }).catch(er => toast(er.message));
  });

  // ---------- Zotero import ----------
  const zot = { tok: "", rows: [], name: "", busy: false };
  const ZSRC = { file: "📎", arxiv: "arXiv", doi: "DOI", none: "—" };
  function zotReset() {
    zot.tok = ""; zot.rows = []; zot.busy = false;
    $("#zotPick").hidden = false; $("#zotPreview").hidden = true; $("#zotRun").hidden = true; $("#zotFoot").hidden = true;
    $("#zotFile").value = "";
  }
  $("#zotOpen").addEventListener("click", () => { zotReset(); showModal($("#zotModal")); });
  $("#zotFile").addEventListener("change", (e) => { const f = e.target.files[0]; if (f) zotParse(f); });
  const zd = $("#zotDrop");
  ["dragover", "dragenter"].forEach(k => zd.addEventListener(k, (e) => { e.preventDefault(); e.stopPropagation(); zd.classList.add("over"); }));
  ["dragleave", "drop"].forEach(k => zd.addEventListener(k, (e) => { e.preventDefault(); e.stopPropagation(); zd.classList.remove("over"); }));
  zd.addEventListener("drop", (e) => { const f = e.dataTransfer.files[0]; if (f) zotParse(f); });
  async function zotParse(file) {
    $("#zotDrop").classList.add("busy"); $("#zotDrop b").textContent = t("zot.reading");
    const fd = new FormData(); fd.append("file", file);
    let d;
    try {
      const r = await fetch("/api/sci/import/parse", { method: "POST", body: fd });
      d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || t("toast.genericFail"));
    } catch (er) { toast(er.message, 6000); $("#zotDrop").classList.remove("busy"); $("#zotDrop b").textContent = t("zot.choose"); return; }
    $("#zotDrop").classList.remove("busy"); $("#zotDrop b").textContent = t("zot.choose");
    zot.tok = d.token; zot.rows = d.rows; zot.name = d.name;
    zotPreview();
  }
  function zotPreview() {
    const rows = zot.rows, can = (x) => !x.have && x.src !== "none";
    const n = { file: 0, arxiv: 0, doi: 0, none: 0, have: 0 };
    rows.forEach(x => { if (x.have) n.have++; else n[x.src]++; });
    $("#zotPick").hidden = true; $("#zotPreview").hidden = false;
    $("#zotPreview").innerHTML = `
      <p class="zot-sum">${esc(t("zot.found", { n: rows.length }))} ${n.file ? `<span class="zs file">📎 ${esc(t("zot.sFile", { n: n.file }))}</span>` : ""}${n.arxiv ? `<span class="zs">arXiv ${n.arxiv}</span>` : ""}${n.doi ? `<span class="zs">DOI ${n.doi}</span>` : ""}${n.have ? `<span class="zs have">✓ ${esc(t("zot.sHave", { n: n.have }))}</span>` : ""}${n.none ? `<span class="zs none">${esc(t("zot.sNone", { n: n.none }))}</span>` : ""}</p>
      <div class="zot-opts">
        <label class="field"><span>${esc(t("zot.project"))}</span><input id="zotProject" value="${esc(zot.name)}" maxlength="80"></label>
        <label class="ck"><input type="checkbox" id="zotTags" checked> ${esc(t("zot.useTags"))}</label>
        <label class="ck"><input type="checkbox" id="zotNotes" checked> ${esc(t("zot.useNotes"))}</label>
        <label class="ck"><input type="checkbox" id="zotOnline" checked> ${esc(t("zot.online"))}</label>
      </div>
      <div class="zot-list">
        <label class="zr zr-all"><input type="checkbox" id="zotAll" checked> <b>${esc(t("zot.all"))}</b></label>
        ${rows.map(x => `<label class="zr${x.have ? " have" : ""}"><input type="checkbox" data-zi="${x.i}" ${x.have || x.src !== "none" ? "checked" : ""}>
          <span class="zr-main"><b>${esc(x.title || t("paper.untitled"))}</b>
            <small>${esc([x.authors.join(", ") + (x.n_authors > 4 ? " " + t("paper.etal") : ""), x.venue, x.year].filter(Boolean).join(" · "))}</small></span>
          <span class="zr-src ${x.have ? "have" : x.src}" title="${esc(t("zot.src." + (x.have ? "have" : x.src)))}">${x.have ? "✓ " + esc(t("zot.inLib")) : ZSRC[x.src] + " " + esc(t("zot.src." + x.src))}</span></label>`).join("")}
      </div>`;
    const sync = () => { const all = $$("[data-zi]"); $("#zotAll").checked = all.every(c => c.checked); zotFoot(); };
    $$("[data-zi]").forEach(c => c.addEventListener("change", sync));
    $("#zotAll").addEventListener("change", (e) => { $$("[data-zi]").forEach(c => { c.checked = e.target.checked; }); zotFoot(); });
    sync();
    void can;
  }
  function zotFoot() {
    const n = $$("[data-zi]").filter(c => c.checked).length;
    const f = $("#zotFoot"); f.hidden = false;
    f.innerHTML = `<button class="btn-ghost" id="zotBack">${esc(t("zot.other"))}</button><button class="btn-primary" id="zotGo" ${n ? "" : "disabled"}>${esc(t("zot.go", { n }))}</button>`;
    $("#zotBack").addEventListener("click", zotReset);
    $("#zotGo").addEventListener("click", zotRun);
  }
  async function zotRun() {
    const picks = $$("[data-zi]").filter(c => c.checked).map(c => +c.dataset.zi);
    const body = { token: zot.tok, picks, project: $("#zotProject").value.trim(), tags: $("#zotTags").checked, notes: $("#zotNotes").checked, online: $("#zotOnline").checked };
    zot.busy = true;
    $("#zotPreview").hidden = true; $("#zotRun").hidden = false; $("#zotFoot").hidden = true;
    const byI = Object.fromEntries(zot.rows.map(x => [x.i, x]));
    $("#zotRun").innerHTML = `<div class="zot-prog"><div class="zp-bar"><span id="zpFill"></span></div><p class="hint small" id="zpText"></p></div>
      <div class="zot-list run">${picks.map(i => `<div class="zr" data-zr="${i}"><span class="zr-st">·</span><span class="zr-main"><b>${esc(byI[i].title || t("paper.untitled"))}</b><small class="zr-msg"></small></span></div>`).join("")}</div>`;
    let done = 0, final = null;
    const ICON = { working: "⏳", added: "✓", exists: "↺", skipped: "–", failed: "✕" };
    try {
      const resp = await fetch("/api/sci/import/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      await readEvents(resp, (ev) => {
        if (ev.type === "item") {
          const row = $(`[data-zr="${ev.i}"]`); if (!row) return;
          row.className = "zr " + ev.state;
          row.querySelector(".zr-st").textContent = ICON[ev.state] || "·";
          row.querySelector(".zr-msg").textContent = ev.state === "working" ? t("zot.working") : (ev.msg || t("zot.st." + ev.state));
          if (ev.state === "working") row.scrollIntoView({ block: "nearest" });
          else { done++; $("#zpFill").style.width = `${Math.round(done * 100 / picks.length)}%`; $("#zpText").textContent = t("zot.progress", { a: done, b: picks.length }); }
        } else if (ev.type === "done") final = ev;
        else if (ev.type === "error") toast(ev.message, 6000);
      });
    } catch { toast(t("add.serverFail")); }
    zot.busy = false;
    if (final) {
      $("#zpText").textContent = t("zot.summary", { a: final.added, b: final.exists, c: final.skipped, d: final.failed });
      await loadPapers();
      if (final.project) { lf.kind = "project"; lf.id = final.project; lf.sel.clear(); }
      if (state.view === "library") renderLibrary();
    }
    const f = $("#zotFoot"); f.hidden = false;
    f.innerHTML = `<button class="btn-ghost" id="zotMore">${esc(t("zot.other"))}</button><button class="btn-primary" data-close>${esc(t("zot.done"))}</button>`;
    $("#zotMore").addEventListener("click", zotReset);
    f.querySelector("[data-close]").addEventListener("click", () => hideModal());
  }

  // ---------- Project tools (Phase 2): research gaps, related-work draft, book export ----------
  const pt = { prid: "", tab: "gaps", ctrl: null, gaps: null, rel: null, style: "numeric", busy: false };
  const ptProject = () => state.lib.projects.find(p => p.id === pt.prid);
  const ptPapers = () => state.papers.filter(p => libEntry(p.id).projects.includes(pt.prid));
  function openTool(prid, tab) {
    if (pt.ctrl) pt.ctrl.abort();
    pt.prid = prid; pt.tab = tab || "gaps"; pt.gaps = null; pt.rel = null; pt.busy = false;
    showView("ptool"); renderTool();
  }
  $("#ptBack").addEventListener("click", () => { if (pt.ctrl) pt.ctrl.abort(); lf.kind = "project"; lf.id = pt.prid; showView("library"); });
  $$(".pt-tabs [data-pt]").forEach(b => b.addEventListener("click", () => { if (pt.busy) return; pt.tab = b.dataset.pt; renderTool(); }));
  async function renderTool() {
    const pr = ptProject(); if (!pr) { showView("library"); return; }
    $("#ptTitle").textContent = "📁 " + pr.name;
    $("#ptCount").textContent = t("pt.nPapers", { n: ptPapers().length });
    $$(".pt-tabs [data-pt]").forEach(b => b.classList.toggle("on", b.dataset.pt === pt.tab));
    const body = $("#ptBody");
    if (pt.tab === "gaps") {
      if (!pt.gaps) { try { pt.gaps = (await api(`/api/sci/library/projects/${pt.prid}/gaps`)).gaps || false; } catch { pt.gaps = false; } }
      body.innerHTML = `<p class="hint">${esc(t("pt.gapsIntro"))}</p>
        <div class="tbl-controls"><label class="field grow"><span>${esc(t("pt.focus"))}</span><input id="gpFocus" type="text" maxlength="300" placeholder="${esc(t("pt.focusPh"))}" value="${esc((pt.gaps && pt.gaps.focus) || "")}"></label>
          <label class="field"><span>${esc(t("ask.langTip"))}</span><select id="gpLang"><option value="en">English</option><option value="hi">हिंदी</option><option value="hinglish">Hinglish</option></select></label>
          <button class="btn-primary" id="gpGo">${esc(t(pt.gaps ? "pt.gapsAgain" : "pt.gapsGo"))}</button></div>
        <div id="gpStatus"></div><div id="gpOut"></div>`;
      $("#gpLang").value = (pt.gaps && pt.gaps.lang) || (state.lang === "hi" ? "hi" : "en");
      fancySelect($("#gpLang"));
      $("#gpGo").addEventListener("click", runGaps);
      if (pt.gaps) renderGaps();
    } else if (pt.tab === "related") {
      if (!pt.rel) { try { pt.rel = (await api(`/api/sci/library/projects/${pt.prid}/relwork`)).relwork || false; } catch { pt.rel = false; } }
      const r = pt.rel || {};
      body.innerHTML = `<p class="hint">${esc(t("pt.relIntro"))}</p>
        <label class="field"><span>${esc(t("pt.topic"))}</span><textarea id="rwTopic" rows="2" maxlength="600" placeholder="${esc(t("pt.topicPh"))}">${esc(r.topic || "")}</textarea></label>
        <div class="tbl-controls"><label class="field"><span>${esc(t("pt.length"))}</span><select id="rwLen"><option value="short">${esc(t("pt.len.short"))}</option><option value="medium">${esc(t("pt.len.medium"))}</option><option value="long">${esc(t("pt.len.long"))}</option></select></label>
          <label class="field"><span>${esc(t("ask.langTip"))}</span><select id="rwLang"><option value="en">English</option><option value="hi">हिंदी</option></select></label>
          <span class="grow"></span><button class="btn-primary" id="rwGo">${esc(t(pt.rel ? "pt.relAgain" : "pt.relGo"))}</button></div>
        <div id="rwStatus"></div><div id="rwOut"></div>`;
      $("#rwLen").value = r.length || "medium"; $("#rwLang").value = r.lang || "en";
      fancySelect($("#rwLen")); fancySelect($("#rwLang"));
      $("#rwGo").addEventListener("click", runRelwork);
      if (pt.rel) renderRelwork();
    } else renderBookTab();
  }
  function ptSteps(box, steps, prefix) {
    box.innerHTML = `<div class="srch-work"><ol class="steps">${steps.map(x => `<li data-step="${x}">${esc(t(prefix + x))}</li>`).join("")}</ol><p class="hint small pt-note"></p></div>`;
    return (step, by) => { let seen = false; $$("li", box).forEach(li => { if (li.dataset.step === step) { li.className = "doing"; seen = true; if (by && step !== "gather") li.textContent = t(prefix + step + "By", { n: by }); } else if (!seen) li.className = "done"; }); };
  }
  async function ptStream(url, body, box, steps, prefix, onDone) {
    if (pt.busy) return; pt.busy = true;
    const mark = ptSteps(box, steps, prefix);
    const ctrl = pt.ctrl = new AbortController();
    let res = null, chars = 0;
    try {
      const resp = await fetch(url, { method: "POST", signal: ctrl.signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      await readEvents(resp, (ev) => {
        if (ev.type === "step") { mark(ev.step, ev.by); if (ev.note) box.querySelector(".pt-note").textContent = ev.note; }
        else if (ev.type === "progress") { chars = ev.chars; box.querySelector(".pt-note").textContent = t("pt.writing", { n: fmtN(chars) }); }
        else if (ev.type === "note") box.querySelector(".pt-note").textContent = ev.text;
        else if (ev.type === "error") res = { error: ev.message };
        else if (ev.type === "done") res = ev;
      });
    } catch (e) { res = { error: e.name === "AbortError" ? t("rm.cancelled") : t("add.serverFail") }; }
    pt.busy = false; pt.ctrl = null;
    if (!res || res.error) { box.innerHTML = `<p class="warn">${esc((res && res.error) || t("add.stopped"))}</p>`; return; }
    box.innerHTML = ""; onDone(res);
  }
  // -- research gaps
  function runGaps() {
    if (ptPapers().length < 1) { toast(t("pt.needPapers")); return; }
    $("#gpOut").innerHTML = "";
    ptStream(`/api/sci/library/projects/${pt.prid}/gaps`, { focus: $("#gpFocus").value.trim(), lang: $("#gpLang").value }, $("#gpStatus"),
      ["gather", "think", "check"], "pt.gstep.", (ev) => { pt.gaps = ev.gaps; $("#gpGo").textContent = t("pt.gapsAgain"); renderGaps(); });
  }
  function renderGaps() {
    const g = pt.gaps, P = g.papers || [];
    const thin = P.filter(p => !p.has_roadmap && !p.has_notes).length;
    $("#gpOut").innerHTML = `
      <div class="gp-head"><p>${renderMath(g.summary)}</p>${g.themes.length ? `<div class="chips">${g.themes.map(x => `<span class="chip">${esc(x)}</span>`).join("")}</div>` : ""}</div>
      ${g.questions.map((q, i) => `<article class="gq">
        <div class="gq-top"><span class="gq-n">${i + 1}</span><h3>${renderMath(q.q)}</h3></div>
        <div class="gq-tags"><span class="bdg">${esc(t("pt.type." + q.type.replace(/ /g, "_")))}</span><span class="bdg lvl-${q.difficulty}">${esc(t("pt.diff." + q.difficulty))}</span>${q.spans > 1 ? `<span class="bdg oa">${esc(t("pt.spans", { n: q.spans }))}</span>` : ""}</div>
        <p>${renderMath(q.why)}</p>
        <div class="gq-ev"><b>${esc(t("pt.evidence"))}</b><ul>${q.evidence.map(e => { const p = P[e.paper] || {}; return `<li><button class="ev-link" data-pid="${esc(p.pid || "")}" data-page="${e.page || ""}">${esc(p.title || "")}${e.cite && e.cite !== "flag" && e.cite !== "notes" ? ` · ${esc(e.cite)}` : e.cite ? ` · ${esc(t("pt.src." + e.cite))}` : ""}</button> ${renderMath(e.says)}</li>`; }).join("")}</ul></div>
        ${q.approach ? `<p class="gq-x"><b>${esc(t("pt.approach"))}</b> ${renderMath(q.approach)}</p>` : ""}
        ${q.novelty ? `<p class="gq-x"><b>${esc(t("pt.novelty"))}</b> ${renderMath(q.novelty)}</p>` : ""}
      </article>`).join("")}
      <p class="hint small">${esc([t("rm.by", { n: g.by, d: fmtDate(g.created) }), g.focus ? t("pt.focusWas", { f: g.focus }) : "", g.dropped ? t("pt.dropped", { n: g.dropped }) : "", thin ? t("pt.thin", { n: thin }) : ""].filter(Boolean).join(" · "))}</p>
      <div class="rc-acts"><button class="btn-ghost small" id="gpCopy">${esc(t("pt.copyMd"))}</button><button class="btn-ghost small" id="gpDl">⤓ Markdown</button></div>`;
    $("#gpCopy").addEventListener("click", () => copyText(g.markdown, t("pt.copied")));
    $("#gpDl").addEventListener("click", () => { dlFrame().src = `/api/sci/library/projects/${pt.prid}/gaps/download?_=${Date.now()}`; });
  }
  $("#ptBody").addEventListener("click", async (e) => {
    const b = e.target.closest(".ev-link"); if (!b || !b.dataset.pid) return;
    await openPaper(b.dataset.pid);
    if (b.dataset.page && window.sciShowPage) window.sciShowPage(+b.dataset.page);
  });
  // -- related work
  function runRelwork() {
    if (ptPapers().length < 2) { toast(t("pt.needTwo")); return; }
    $("#rwOut").innerHTML = "";
    ptStream(`/api/sci/library/projects/${pt.prid}/relwork`, { topic: $("#rwTopic").value.trim(), length: $("#rwLen").value, lang: $("#rwLang").value },
      $("#rwStatus"), ["gather", "write", "check"], "pt.rstep.", (ev) => { pt.rel = ev.relwork; $("#rwGo").textContent = t("pt.relAgain"); renderRelwork(); });
  }
  const VSTATE = { ok: "✓", mismatch: "⚠", notfound: "✕", unchecked: "?", none: "–" };
  function renderRelwork() {
    const r = pt.rel, st = pt.style;
    const refs = r.refs[st] || [];
    const keysInRefOrder = st === "numeric" ? r.order : [...r.order].sort((a, b) => refs.findIndex(x => x.includes(r.papers[a].title)) - refs.findIndex(x => x.includes(r.papers[b].title)));
    const bad = r.order.filter(k => ["mismatch", "notfound"].includes((r.checks[k] || {}).state)).length;
    $("#rwOut").innerHTML = `
      <div class="rw-bar"><div class="seg">${["numeric", "author-year"].map(s => `<button class="${st === s ? "on" : ""}" data-rws="${s}">${esc(t("pt.style." + s))}</button>`).join("")}</div>
        <span class="hint small">${esc(t("pt.cited", { a: r.order.length, b: r.order.length + r.uncited.length }))}</span></div>
      <div class="rw-text md">${mdRender(r.text[st])}</div>
      <h3 class="rw-h">${esc(t("pt.refs"))}</h3>
      <ol class="rw-refs">${refs.map((x, i) => { const k = keysInRefOrder[i], c = r.checks[k] || {}; return `<li><span class="vchk v-${c.state || "none"}" title="${esc(c.how || "")}${c.title ? ": " + esc(c.title) : ""}">${VSTATE[c.state] || "–"}</span> <span>${renderMath(x).replace(/\*([^*]+)\*/g, "<i>$1</i>")}</span></li>`; }).join("")}</ol>
      <p class="hint small">${esc(t("pt.vlegend"))}</p>
      ${bad ? `<p class="warn">${esc(t("pt.vbad", { n: bad }))}</p>` : ""}
      ${r.flags.length ? `<div class="warn"><b>${esc(t("pt.numFlags"))}</b><ul>${r.flags.map(f => `<li>“${esc(f.sentence)}” → ${esc(f.nums.join(", "))}</li>`).join("")}</ul></div>` : ""}
      ${r.removed ? `<p class="hint small">${esc(t("pt.removed", { n: r.removed }))}</p>` : ""}
      ${r.uncited_titles.length ? `<p class="hint small">${esc(t("pt.uncited"))} ${r.uncited_titles.map(esc).join("; ")}</p>` : ""}
      <p class="hint small">${esc(t("rm.by", { n: r.by, d: fmtDate(r.created) }))} · ${esc(t("pt.checkIt"))}</p>
      <div class="rc-acts"><button class="btn-ghost small" id="rwCopy">${esc(t("pt.copyMd"))}</button>
        <button class="btn-ghost small" data-rwdl="md">⤓ Markdown</button><button class="btn-ghost small" data-rwdl="tex">⤓ LaTeX</button><button class="btn-ghost small" data-rwdl="bib">⤓ BibTeX</button></div>
      ${overleafHTML()}`;
    $$("[data-rws]").forEach(b => b.addEventListener("click", () => { pt.style = b.dataset.rws; renderRelwork(); }));
    wireOverleaf(() => pt.style);
    $("#rwCopy").addEventListener("click", () => copyText(`## Related work\n\n${r.text[st]}\n\n### References\n\n${refs.join("\n\n")}`, t("pt.copied")));
    $$("[data-rwdl]").forEach(b => b.addEventListener("click", () => { dlFrame().src = `/api/sci/library/projects/${pt.prid}/relwork/download?fmt=${b.dataset.rwdl}&style=${st}&_=${Date.now()}`; }));
  }
  // -- Overleaf: download a ready-to-compile project, or send it to Overleaf in the default browser
  function overleafHTML() {
    return `<div class="ovl"><div class="ovl-t"><span class="ovl-ic" aria-hidden="true">🍃</span><div><b>Overleaf</b>
        <small>${esc(t(pt.rel ? "ovl.withDraft" : "ovl.noDraft"))}</small></div></div>
      <div class="ovl-acts"><button class="btn-primary small" id="ovlOpen">${esc(t("ovl.open"))} ↗</button>
        <button class="btn-ghost small" id="ovlZip">⤓ ${esc(t("ovl.zip"))}</button></div></div>`;
  }
  function wireOverleaf(styleOf) {
    const o = $("#ovlOpen"), z = $("#ovlZip"); if (!o) return;
    z.addEventListener("click", () => { dlFrame().src = `/api/sci/library/projects/${pt.prid}/overleaf.zip?style=${styleOf()}&_=${Date.now()}`; toast(t("ovl.zipHint"), 7000); });
    o.addEventListener("click", async () => {
      try {
        const d = await libCall(`/api/sci/library/projects/${pt.prid}/overleaf/open`, { style: styleOf() });
        toast(t(d.ok ? "ovl.opened" : "ovl.noBrowser"), 8000);
      } catch (er) { toast(er.message); }
    });
  }
  // -- book export
  const BOOK_OPTS = ["notes", "roadmap", "abstract", "mynotes", "gaps", "related", "glossary"];
  async function renderBookTab() {
    const ps = ptPapers();
    let g = pt.gaps, r = pt.rel;
    if (g === null) { try { g = pt.gaps = (await api(`/api/sci/library/projects/${pt.prid}/gaps`)).gaps || false; } catch { g = false; } }
    if (r === null) { try { r = pt.rel = (await api(`/api/sci/library/projects/${pt.prid}/relwork`)).relwork || false; } catch { r = false; } }
    $("#ptBody").innerHTML = `<p class="hint">${esc(t("pt.bookIntro"))}</p>
      <div class="bk-opts">${BOOK_OPTS.map(k => `<label class="ck"><input type="checkbox" data-bo="${k}" ${(k === "gaps" && !g) || (k === "related" && !r) ? "disabled" : "checked"}> ${esc(t("pt.bo." + k))}${(k === "gaps" && !g) || (k === "related" && !r) ? ` <span class="hint small">(${esc(t("pt.notYet"))})</span>` : ""}</label>`).join("")}
        <label class="ck"><span>${esc(t("pt.citeStyle"))}</span><select id="bkStyle"><option value="numeric">${esc(t("pt.style.numeric"))}</option><option value="author-year">${esc(t("pt.style.author-year"))}</option></select></label></div>
      <p class="hint small">${esc(t("pt.bookReady", { n: ps.length }))}</p>
      <div class="rc-acts"><button class="btn-primary" id="bkPdf">⤓ ${esc(t("pt.bookPdf"))}</button><button class="btn-ghost" id="bkPrev">👁 ${esc(t("pt.bookPreview"))}</button>
        <button class="btn-ghost" id="bkBib">⤓ BibTeX</button><button class="btn-ghost" id="bkHtml">⤓ HTML</button></div>
      ${overleafHTML()}
      <div id="bkFrameBox" hidden><iframe id="bkFrame" class="bk-frame" title="Book preview"></iframe></div>`;
    fancySelect($("#bkStyle"));
    wireOverleaf(() => $("#bkStyle").value);
    const q = () => BOOK_OPTS.map(k => { const c = $(`[data-bo="${k}"]`); return `${k}=${c.checked && !c.disabled ? 1 : 0}`; }).join("&") + `&style=${$("#bkStyle").value}&lang=${state.lang === "hi" ? "hi" : "en"}`;
    $("#bkPdf").addEventListener("click", () => { toast(t("pt.bookMaking"), 7000); dlFrame().src = `/api/sci/library/projects/${pt.prid}/book/download?fmt=pdf&${q()}&_=${Date.now()}`; });
    $("#bkBib").addEventListener("click", () => { dlFrame().src = `/api/sci/library/projects/${pt.prid}/book/download?fmt=bib&_=${Date.now()}`; });
    $("#bkHtml").addEventListener("click", () => { dlFrame().src = `/api/sci/library/projects/${pt.prid}/book/download?fmt=html&${q()}&_=${Date.now()}`; });
    $("#bkPrev").addEventListener("click", () => { $("#bkFrameBox").hidden = false; $("#bkFrame").src = `/api/sci/library/projects/${pt.prid}/book?${q()}`; $("#bkFrameBox").scrollIntoView({ behavior: "smooth" }); });
    window.sciBookFallback = () => { toast(t("tbl.pdfPrint"), 6000); dlFrame().src = `/api/sci/library/projects/${pt.prid}/book?${q()}&auto=1`; };
  }

  // ---------- Recent and saved searches ----------
  const ss = { saved: [], recent: [], q: "", kind: "all" };
  const domLabel = (id) => ((sr.domains || []).find(d => d.id === id) || {}).label || id;
  function reqChips(req) {
    if (req.mode === "topic") return `<span class="chip sm">${esc(t("ss.topic"))}</span>`;
    const scope = req.scope === "any" ? (req.other ? req.other : t("srch.anyDomain")) : (req.domains || []).map(domLabel).join(" + ");
    return `<span class="chip sm">${esc(t("ss.problem"))}</span><span class="chip sm pj">${esc(scope)}</span>`;
  }
  const periodLabel = (m) => t({ 6: "srch.m6", 12: "srch.m12", 24: "srch.m24", 60: "srch.m60" }[m] || "srch.m24");
  async function loadRecent() {
    try { const d = await api("/api/sci/searches"); ss.saved = d.saved || []; ss.recent = d.recent || []; } catch { return; }
    renderRecent(); $("#ssCount").textContent = ss.saved.length || "";
  }
  async function loadSearches() { await loadRecent(); renderSaved(); }
  function renderRecent() {
    const box = $("#srchRecent"), list = ss.recent.slice(0, 6);
    box.hidden = !list.length || sr.busy;
    box.innerHTML = list.length ? `<details ${sr.result ? "" : "open"}><summary class="sr-h"><b>🕒 ${esc(t("ss.recent"))}</b>${ss.saved.length ? `<button class="btn-link small" id="ssAll">★ ${esc(t("ss.allSaved", { n: ss.saved.length }))}</button>` : ""}</summary>
      ${list.map((r, i) => `<button class="sr-item" data-ri="${i}"><span class="sr-q">${r.saved ? "★ " : ""}${esc(r.req.q)}</span>
        <span class="sr-m">${esc([r.req.mode === "topic" ? t("ss.topic") : t("ss.problem"), fmtDate(r.at), r.n ? t("ss.nPapers", { n: r.n }) : ""].filter(Boolean).join(" · "))}</span></button>`).join("")}</details>` : "";
    $$("#srchRecent [data-ri]").forEach(b => b.addEventListener("click", () => {
      const r = ss.recent[+b.dataset.ri];
      if (r.saved) openSavedSearch(r.id); else { fillSearch(r.req); runSearch(); }
    }));
    const all = $("#ssAll"); if (all) all.addEventListener("click", (e) => { e.preventDefault(); showView("library"); $('.lib-tabs [data-lt="searches"]').click(); });
  }
  function fillSearch(req) {
    showView("search");
    setSearchMode(req.mode);
    $("#srchMonths").value = String(req.months || 24);
    if (req.mode === "topic") { $("#srchQ").value = req.q; return; }
    $("#srchP").value = req.q;
    const one = req.scope === "one" || (req.scope === "any" && req.other);
    $(`input[name="scope"][value="${one ? "one" : "multi"}"]`).checked = true;
    $('input[name="scope"]:checked').dispatchEvent(new Event("change"));
    if (one) {
      $("#domOne").value = req.other ? "other" : (req.domains || [])[0] || "";
      $("#domOther").hidden = !req.other; $("#domOther").value = req.other || "";
    } else {
      sr.any = req.scope === "any"; sr.picked = new Set(req.domains || []); renderDomChips();
    }
  }
  async function openSavedSearch(id) {
    let d;
    try { d = await api(`/api/sci/searches/${id}`); } catch { toast(t("ss.gone")); loadRecent(); return; }
    fillSearch(d.req);
    sr.lastReq = d.req;
    sr.result = { ...d.result, id: d.id, saved: true, req: d.req, savedFrom: d.updated || d.saved };
    $("#srchStatus").innerHTML = ""; renderResults(); enrichS2(sr.result); renderRecent();
    $("#srchResults").scrollIntoView({ behavior: "smooth", block: "start" });
  }
  function renderSaved() {
    const q = ss.q.toLowerCase();
    const list = ss.saved.filter(x => (ss.kind === "all" || x.req.mode === ss.kind) &&
      (!q || [x.req.q, x.restated, x.note, ...(x.top || [])].join(" ").toLowerCase().includes(q)));
    $("#ssTools").hidden = !ss.saved.length; $("#ssEmpty").hidden = ss.saved.length > 0;
    $("#ssList").innerHTML = list.length ? list.map(x => `<article class="hcard ss-card" data-sid="${esc(x.id)}">
        <div class="chips">${reqChips(x.req)}<span class="chip sm">🕒 ${esc(periodLabel(x.req.months))}</span></div>
        <h4 class="ss-q">${esc(x.req.q)}</h4>
        ${x.restated && x.restated !== x.req.q ? `<p class="hc-focus">${esc(t("srch.readAs"))} ${esc(x.restated)}</p>` : ""}
        ${x.top.length ? `<ul class="ss-top">${x.top.map(tt => `<li>${esc(tt)}</li>`).join("")}</ul>` : ""}
        <p class="hint small">${esc([t("ss.savedOn", { d: fmtDate(x.saved) }), x.updated && x.updated !== x.saved ? t("ss.updatedOn", { d: fmtDate(x.updated) }) : "",
          x.judged ? t("ss.judged", { a: x.relevant, b: x.judged }) : t("ss.nPapers", { n: x.n })].filter(Boolean).join(" · "))}</p>
        <textarea class="ss-note" rows="1" placeholder="${esc(t("ss.notePh"))}">${esc(x.note || "")}</textarea>
        <div class="hc-acts"><button class="btn-primary small" data-ss="open">${esc(t("ss.open"))}</button>
          <button class="btn-ghost small" data-ss="rerun">↻ ${esc(t("ss.rerun"))}</button><button class="btn-ghost small" data-ss="edit">✎ ${esc(t("ss.edit"))}</button>
          <button class="btn-link small danger" data-ss="del">${esc(t("hist.delete"))}</button></div>
      </article>`).join("") : (ss.saved.length ? `<p class="hint">${esc(t("hist.none"))}</p>` : "");
  }
  $("#ssList").addEventListener("click", async (e) => {
    const card = e.target.closest(".ss-card"), b = e.target.closest("[data-ss]"); if (!card || !b) return;
    const x = ss.saved.find(y => y.id === card.dataset.sid); if (!x) return;
    if (b.dataset.ss === "open") openSavedSearch(x.id);
    else if (b.dataset.ss === "rerun") { fillSearch(x.req); runSearch(true); }
    else if (b.dataset.ss === "edit") { fillSearch(x.req); sr.result = null; renderResults(); renderRecent(); (x.req.mode === "topic" ? $("#srchQ") : $("#srchP")).focus(); }
    else if (b.dataset.ss === "del") {
      if (!confirm(t("ss.confirmDel"))) return;
      try { await libCall(`/api/sci/searches/${x.id}`, undefined, "DELETE"); toast(t("ss.removed")); loadSearches(); } catch (er) { toast(er.message); }
    }
  });
  let ssNoteTimer = null;
  $("#ssList").addEventListener("input", (e) => {
    const ta = e.target.closest(".ss-note"); if (!ta) return;
    const id = ta.closest(".ss-card").dataset.sid; clearTimeout(ssNoteTimer);
    ssNoteTimer = setTimeout(() => { libCall(`/api/sci/searches/${id}`, { note: ta.value }).then(() => { const x = ss.saved.find(y => y.id === id); if (x) x.note = ta.value; }).catch(() => {}); }, 700);
  });
  $("#ssQ").addEventListener("input", (e) => { ss.q = e.target.value.trim(); renderSaved(); });
  $("#ssKind").addEventListener("change", (e) => { ss.kind = e.target.value; renderSaved(); });

  // ---------- Saved comparisons (Library): every table and comparison map kept on this computer ----------
  const hist = { items: [], q: "", kind: "all" };
  async function loadHistory() {
    try { hist.items = (await api("/api/sci/history")).items || []; } catch { hist.items = []; }
    renderHistory();
  }
  function renderHistory() {
    const q = hist.q.toLowerCase();
    const list = hist.items.filter(h => (hist.kind === "all" || h.kind === hist.kind) &&
      (!q || (h.titles.join(" ") + " " + (h.focus || "")).toLowerCase().includes(q)));
    $("#histCount").textContent = hist.items.length ? t("hist.count", { n: hist.items.length }) : "";
    $("#histTools").hidden = !hist.items.length;
    $("#histEmpty").hidden = hist.items.length > 0;
    $("#histList").innerHTML = list.length ? list.map(h => `
      <article class="hcard" data-hk="${esc(h.kind)}" data-hid="${esc(h.id)}" tabindex="0">
        <div class="hc-kind ${h.kind}">${h.kind === "table" ? "▦ " + esc(t("hist.table", { n: h.titles.length })) : "⇄ " + esc(t("hist.map"))}</div>
        <ol class="hc-titles">${h.titles.map((x, i) => `<li>${esc(x || t("paper.untitled"))}${h.full[i] ? "" : ` <span class="bdg abs">${esc(t("tbl.absOnly"))}</span>`}</li>`).join("")}</ol>
        ${h.focus ? `<p class="hc-focus">“${esc(h.focus)}”</p>` : ""}
        <p class="hint small">${esc([fmtDate(h.created), h.by, h.kind === "table" && h.lang !== "en" ? (h.lang === "hi" ? "हिंदी" : "Hinglish") : "",
                                     h.flagged ? "⚑ " + h.flagged : ""].filter(Boolean).join(" · "))}</p>
        <div class="hc-acts"><button class="btn-ghost small" data-hopen>${esc(t("tbl.openPaper"))}</button>
          <button class="btn-link small danger" data-hdel>${esc(t("hist.delete"))}</button></div>
      </article>`).join("") : (hist.items.length ? `<p class="hint">${esc(t("hist.none"))}</p>` : "");
  }
  async function openSavedTable(id) {
    let d;
    try { d = await api(`/api/sci/table/${id}`); } catch { toast(t("hist.gone")); loadHistory(); return; }
    const tb = d.table;
    const have = new Set(state.papers.map(p => p.id));
    tbl.items = (tb.items && tb.items.length ? tb.items : tb.papers.map(p => ({ key: p.key, title: p.title })))
      .map((x, i) => {
        // older saved tables kept no paper ids: a full-text column's key is "p:<paper id>"
        const k = String((tb.papers[i] || {}).key || x.key || "");
        const pid = x.pid || (k.startsWith("p:") ? k.slice(2) : "");
        return { ...x, pid: pid && have.has(pid) ? pid : "", branches: x.branches || [] };
      });
    state.cmp = tbl.items.map(x => ({ ...x }));      // "Make again" and the tray use the same papers
    tbl.result = tb; state.tblFrom = "library";
    $("#tblFocus").value = tb.focus || "";
    $("#tblLang").value = tb.lang || "en";
    $("#tblTitle").textContent = t("tbl.titleN", { n: tbl.items.length });
    $("#tblStatus").innerHTML = "";
    showView("table"); renderTable();
  }
  $("#histList").addEventListener("click", async (e) => {
    const card = e.target.closest(".hcard"); if (!card) return;
    const h = hist.items.find(x => x.id === card.dataset.hid && x.kind === card.dataset.hk); if (!h) return;
    if (e.target.closest("[data-hdel]")) {
      if (!confirm(t("hist.confirmDel"))) return;
      try {
        await api(h.kind === "table" ? `/api/sci/table/${h.id}` : `/api/sci/compare/${h.a}/${h.b}`, undefined, "DELETE");
        toast(t("hist.deleted")); loadHistory();
      } catch { toast(t("toast.genericFail")); }
      return;
    }
    if (h.kind === "table") openSavedTable(h.id);
    else openPaper(h.a, { openCompare: `${h.a}__${h.b}` });
  });
  $("#histList").addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.classList.contains("hcard")) e.target.querySelector("[data-hopen]").click(); });
  $("#histQ").addEventListener("input", (e) => { hist.q = e.target.value.trim(); renderHistory(); });
  $("#histKind").addEventListener("change", (e) => { hist.kind = e.target.value; renderHistory(); });

  // ---------- Resizable divider and Hide PDF (remembered between sessions) ----------
  const reader = $(".reader"), gutter = $("#gutter");
  let prefsTimer;
  function savePrefs() {
    clearTimeout(prefsTimer);
    prefsTimer = setTimeout(() => api("/api/sci/prefs", { split: state.split, pdf_hidden: state.pdfHidden }).catch(() => {}), 400);
  }
  function applySplit(v) {
    state.split = Math.min(85, Math.max(20, Math.round(v * 10) / 10));
    reader.style.gridTemplateColumns = `minmax(0,${state.split}fr) 14px minmax(300px,${100 - state.split}fr)`;
    gutter.setAttribute("aria-valuenow", Math.round(state.split));
  }
  function updatePdfToggle() {
    const h = state.pdfHidden, b = $("#pTogglePdf");
    b.setAttribute("aria-pressed", h);
    $("#pToggleText").textContent = t(h ? "paper.showPdf" : "paper.hidePdf");
    $("#pToggleIcon").textContent = h ? "▣" : "◧";
  }
  function setPdfHidden(h, save = true) {
    state.pdfHidden = !!h;
    reader.classList.toggle("nopdf", state.pdfHidden);
    updatePdfToggle();
    const w = $("#rmWide"); if (w) w.textContent = t(state.pdfHidden ? "rm.showPdf" : "rm.wide");
    if (save) savePrefs();
  }
  $("#pTogglePdf").addEventListener("click", () => {
    if (state.pdfHidden && state.split < 30) applySplit(62);
    setPdfHidden(!state.pdfHidden);
  });
  gutter.setAttribute("aria-valuemin", "20"); gutter.setAttribute("aria-valuemax", "85");
  gutter.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    gutter.setPointerCapture(e.pointerId);
    reader.classList.add("dragging");
    const cs = getComputedStyle(reader), rect = reader.getBoundingClientRect();
    const left = rect.left + parseFloat(cs.paddingLeft), width = rect.width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    const move = (ev) => {
      const pct = (ev.clientX - left) / width * 100;
      if (pct < 12) { end(); setPdfHidden(true); return; }      // dragged to the edge: hide the PDF
      applySplit(pct);
    };
    const end = () => {
      reader.classList.remove("dragging");
      gutter.removeEventListener("pointermove", move);
      gutter.removeEventListener("pointerup", end);
      gutter.removeEventListener("pointercancel", end);
      savePrefs();
    };
    gutter.addEventListener("pointermove", move);
    gutter.addEventListener("pointerup", end);
    gutter.addEventListener("pointercancel", end);
  });
  gutter.addEventListener("dblclick", () => { applySplit(62); savePrefs(); });
  gutter.addEventListener("keydown", (e) => {
    const step = { ArrowLeft: -3, ArrowRight: 3 }[e.key];
    if (step) { e.preventDefault(); applySplit(state.split + step); savePrefs(); }
    if (e.key === "Home") { applySplit(20); savePrefs(); }
    if (e.key === "End") { applySplit(85); savePrefs(); }
  });

  // ---------- Adding a paper (upload or arXiv), with progress ----------
  const STEPS = { upload: ["extract", "meta", "save"], arxiv: ["fetch", "download", "extract", "save"], link: ["download", "extract", "save"] };
  function startAdd(kind, label) {
    $("#addName").textContent = label;
    $("#addSteps").innerHTML = STEPS[kind].map(s => `<li data-step="${s}">${esc(t("step." + s))}</li>`).join("");
    $("#addError").hidden = true; $("#addFoot").hidden = true;
    showModal($("#addModal"));
  }
  function markStep(step) {
    let seen = false;
    $$("#addSteps li").forEach(li => {
      if (li.dataset.step === step) { li.className = "doing"; seen = true; }
      else if (!seen) li.className = "done";
    });
  }
  function failAdd(msg) {
    const cur = $("#addSteps li.doing");
    if (cur) cur.className = "fail";
    $("#addError").textContent = msg; $("#addError").hidden = false;
    $("#addFoot").hidden = false;
  }
  async function runAdd(kind, label, request) {
    state.lastAdd = { kind, label, request };
    startAdd(kind, label);
    let finished = false;
    try {
      const resp = await request();
      await readEvents(resp, (ev) => {
        if (ev.type === "step") markStep(ev.step);
        else if (ev.type === "error") {
          finished = true;
          const hi = state.lang === "hi" && I18N.hi["err." + ev.code];
          failAdd(hi ? t("err." + ev.code) : (ev.message || t("toast.genericFail")));
        }
        else if (ev.type === "done") {
          finished = true;
          $$("#addSteps li").forEach(li => li.className = "done");
          if (state.addingItem) { state.addingItem.have = ev.paper.id; state.addingItem = null; }
          if (state.tblAddKey) { state.cmp.forEach(x => { if (x.key === state.tblAddKey) x.pid = ev.paper.id; }); state.tblAddKey = null; }
          setTimeout(async () => {
            hideModal();
            toast(ev.paper.existed ? t("add.existed") : t("add.added"));
            await loadPapers();
            const back = state.returnTo; state.returnTo = null;
            if (back && back.pid !== ev.paper.id && state.papers.some(x => x.id === back.pid)) {
              await openPaper(back.pid, { compareWith: ev.paper.id });
            } else openPaper(ev.paper.id);
          }, 350);
        }
      });
      if (!finished) failAdd(t("add.stopped"));
    } catch {
      failAdd(t("add.serverFail"));
    }
  }
  $("#addRetry").addEventListener("click", () => { const a = state.lastAdd; if (a) runAdd(a.kind, a.label, a.request); });

  function uploadFile(file) {
    if (!file) return;
    if (!/\.pdf$/i.test(file.name) && file.type !== "application/pdf") { toast(t("add.notPdf")); return; }
    if (file.size > 80 * 1024 * 1024) { toast(t("add.tooBig")); return; }
    runAdd("upload", file.name, () => {
      const fd = new FormData(); fd.append("file", file, file.name);
      return fetch("/api/sci/papers/upload", { method: "POST", body: fd });
    });
  }
  function openArxiv(link) {
    link = (link || "").trim();
    if (!link) { toast(t("ax.empty")); return; }
    runAdd("arxiv", link, () => fetch("/api/sci/papers/arxiv", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ link }) }));
  }

  // buttons
  const pickPdf = () => $("#pdfInput").click();
  $("#uploadBtn").addEventListener("click", pickPdf);
  $("#pdfInput").addEventListener("change", (e) => { uploadFile(e.target.files[0]); e.target.value = ""; });
  const askArxiv = () => { $("#arxivInput").value = ""; showModal($("#arxivModal")); setTimeout(() => $("#arxivInput").focus(), 30); };
  $("#arxivBtn").addEventListener("click", askArxiv);
  $$("[data-act]").forEach(b => b.addEventListener("click", () => (b.dataset.act === "upload" ? pickPdf() : askArxiv())));
  $("#arxivForm").addEventListener("submit", (e) => { e.preventDefault(); openArxiv($("#arxivInput").value); });
  $("#arxivGo").addEventListener("click", () => openArxiv($("#arxivInput").value));

  // hero search: an arXiv link or ID opens that paper; topic search comes in step 5
  $("#heroSearch").addEventListener("submit", (e) => {
    e.preventDefault();
    const q = $("#heroQuery").value.trim();
    if (!q) { toast(t("toast.enterQuery")); return; }
    if (ARXIV_LIKE.test(q)) { openArxiv(q); return; }
    showView("search"); setSearchMode("topic"); $("#srchQ").value = q; runSearch();
  });

  // drag and drop a PDF anywhere
  let dragDepth = 0;
  const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
  window.addEventListener("dragenter", (e) => { if (!hasFiles(e)) return; e.preventDefault(); dragDepth++; $("#dropZone").hidden = false; });
  window.addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
  window.addEventListener("dragleave", () => { dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) $("#dropZone").hidden = true; });
  window.addEventListener("drop", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault(); dragDepth = 0; $("#dropZone").hidden = true;
    uploadFile(e.dataTransfer.files[0]);
  });

  // ---------- Settings (one .env shared with ekagra) ----------
  const modal = $("#settingsModal"), form = $("#settingsForm");
  const SCI_FIELDS = ["OPENALEX_API_KEY", "SEMANTIC_SCHOLAR_API_KEY", "UNPAYWALL_EMAIL"];
  async function openSettings() {
    const s = await refreshSettings();
    let sci = {};
    try { sci = await api("/api/sci/settings"); } catch {}
    if (s) {
      form.provider.value = s.provider || "gemini";
      form.speed.value = s.speed || "fast";
      form.ollama_model.value = s.ollama_model || "";
      ["gemini_key", "groq_key", "anthropic_key", "youtube_key"].forEach(k => {
        form[k].value = ""; form[k].placeholder = s.has && s.has[k] ? t("set.saved") : "";
      });
      const w = $("#setWarn");
      w.hidden = !(s.missing && s.missing.length);
      if (!w.hidden) w.textContent = t("set.missing", { m: s.missing.join(", ") });
    }
    ["OPENALEX_API_KEY", "SEMANTIC_SCHOLAR_API_KEY"].forEach(k => {
      form[k].value = ""; form[k].placeholder = sci[k] && sci[k].set ? sci[k].value : "";
    });
    form.UNPAYWALL_EMAIL.value = (sci.UNPAYWALL_EMAIL && sci.UNPAYWALL_EMAIL.value) || "";
    showModal(modal);
    setTimeout(() => form.provider.focus(), 30);
  }
  $("#settingsBtn").addEventListener("click", openSettings);
  $("#settingsClose").addEventListener("click", hideModal);
  $("#settingsCancel").addEventListener("click", hideModal);
  form.addEventListener("submit", (e) => { e.preventDefault(); saveSettings(); });
  $("#settingsSave").addEventListener("click", saveSettings);
  $("#keysGuide").addEventListener("click", async (e) => {
    e.preventDefault();
    try { await api("/api/open_setup_page", {}); } catch { toast(t("toast.guideFail")); }
  });

  async function saveSettings() {
    const body = {
      provider: form.provider.value, speed: form.speed.value, ollama_model: form.ollama_model.value,
      gemini_key: form.gemini_key.value, groq_key: form.groq_key.value,
      anthropic_key: form.anthropic_key.value, youtube_key: form.youtube_key.value,
    };
    const sci = {};
    SCI_FIELDS.forEach(k => { sci[k] = form[k].value; });
    try {
      const s = await api("/api/settings", body);
      await api("/api/sci/settings", sci);
      state.settings = s; renderAiChip();
      if (sci.OPENALEX_API_KEY) sr.hasKey = true;
      if (s.save_error) { toast(s.save_error, 7000); return; }
      hideModal();
      toast(t("toast.saved"));
    } catch { toast(t("toast.saveFail")); }
  }

  // ---------- Modern dropdowns: a styled list over a native <select> (the select stays the source of truth) ----------
  const VALUE = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value");
  let fselOpen = null;
  function fancySelect(sel, opts = {}) {
    if (!sel || sel.dataset.fancy) return;
    sel.dataset.fancy = "1";
    const wrap = document.createElement("div");
    wrap.className = "fsel" + (opts.cls ? " " + opts.cls : "");
    sel.parentNode.insertBefore(wrap, sel);
    // The native select only holds the value. It moves out of its <label> into a hidden store, so a click on
    // the label can never open the old list; the label now belongs to the new button.
    let store = $("#fselStore");
    if (!store) { store = document.createElement("div"); store.id = "fselStore"; store.hidden = true; document.body.appendChild(store); }
    store.appendChild(sel); sel.classList.add("fsel-native"); sel.tabIndex = -1; sel.setAttribute("aria-hidden", "true");
    const btn = document.createElement("button");
    btn.type = "button"; btn.className = "fsel-btn"; btn.setAttribute("aria-haspopup", "listbox"); btn.setAttribute("aria-expanded", "false");
    wrap.appendChild(btn);
    const pop = document.createElement("div"); pop.className = "fsel-pop"; pop.hidden = true; wrap.appendChild(pop);
    let active = -1, filter = "";
    const items = () => [...sel.options].filter(o => !o.hidden);
    function refresh() {
      const o = sel.options[sel.selectedIndex];
      const empty = !o || o.value === "";
      btn.innerHTML = `${opts.icon ? `<span class="fsel-ic" aria-hidden="true">${opts.icon}</span>` : ""}<span class="fsel-lab${empty ? " ph" : ""}">${esc(o ? o.textContent : "")}</span><span class="fsel-chev" aria-hidden="true"></span>`;
    }
    function build() {
      const f = filter.toLowerCase();
      let html = opts.search ? `<div class="fsel-search"><input type="search" placeholder="${esc(t("fsel.search"))}" value="${esc(filter)}" aria-label="${esc(t("fsel.search"))}"></div>` : "";
      html += `<div class="fsel-list" role="listbox">`;
      let shown = 0;
      [...sel.children].forEach(node => {
        const group = node.tagName === "OPTGROUP" ? node : null;
        const optsIn = group ? [...group.children] : [node];
        const vis = optsIn.filter(o => o.tagName === "OPTION" && !o.hidden && o.value !== "" && (!f || o.textContent.toLowerCase().includes(f)));
        if (!vis.length) return;
        if (group) html += `<div class="fsel-grp">${esc(group.label)}</div>`;
        vis.forEach(o => {
          const i = [...sel.options].indexOf(o);
          html += `<div class="fsel-opt${i === sel.selectedIndex ? " sel" : ""}${o.value === "" ? " ph" : ""}" role="option" data-i="${i}" aria-selected="${i === sel.selectedIndex}">${esc(o.textContent)}<span class="fsel-tick" aria-hidden="true">✓</span></div>`;
          shown++;
        });
      });
      if (!shown) html += `<div class="fsel-none">${esc(t("fsel.none"))}</div>`;
      html += `</div>`;
      pop.innerHTML = html;
      const inp = pop.querySelector(".fsel-search input");
      if (inp) {
        inp.addEventListener("input", () => { filter = inp.value; build(); const n = pop.querySelector(".fsel-search input"); n.focus(); n.setSelectionRange(n.value.length, n.value.length); setActive(0); });
        inp.addEventListener("keydown", keys);
      }
    }
    const optEls = () => [...pop.querySelectorAll(".fsel-opt")];
    function setActive(k) {
      const els = optEls(); if (!els.length) { active = -1; return; }
      active = Math.max(0, Math.min(els.length - 1, k));
      els.forEach((e, j) => e.classList.toggle("act", j === active));
      els[active].scrollIntoView({ block: "nearest" });
    }
    function open() {
      if (fselOpen && fselOpen !== close) fselOpen();
      filter = ""; build(); pop.hidden = false; wrap.classList.add("open"); btn.setAttribute("aria-expanded", "true");
      const r = btn.getBoundingClientRect();
      wrap.classList.toggle("up", window.innerHeight - r.bottom < 300 && r.top > window.innerHeight - r.bottom);
      const els = optEls(); setActive(Math.max(0, els.findIndex(e => e.classList.contains("sel"))));
      const inp = pop.querySelector(".fsel-search input"); (inp || btn).focus();
      fselOpen = close;
    }
    function close(focusBtn) {
      pop.hidden = true; wrap.classList.remove("open"); btn.setAttribute("aria-expanded", "false");
      if (fselOpen === close) fselOpen = null;
      if (focusBtn) btn.focus();
    }
    function choose(i) {
      if (sel.selectedIndex !== i) { sel.selectedIndex = i; refresh(); sel.dispatchEvent(new Event("change", { bubbles: true })); }
      close(true);
    }
    function keys(e) {
      if (e.key === "ArrowDown") { e.preventDefault(); if (pop.hidden) open(); else setActive(active + 1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); if (pop.hidden) open(); else setActive(active - 1); }
      else if (e.key === "Home" && !pop.hidden) { e.preventDefault(); setActive(0); }
      else if (e.key === "End" && !pop.hidden) { e.preventDefault(); setActive(1e9); }
      else if (e.key === "Enter" || (e.key === " " && e.target === btn)) {
        e.preventDefault();
        if (pop.hidden) open(); else { const el = optEls()[active]; if (el) choose(+el.dataset.i); }
      }
      else if (e.key === "Escape" && !pop.hidden) { e.preventDefault(); e.stopPropagation(); close(true); }
      else if (e.key === "Tab" && !pop.hidden) close(false);
    }
    btn.addEventListener("click", () => (pop.hidden ? open() : close(true)));
    btn.addEventListener("keydown", keys);
    pop.addEventListener("mousedown", (e) => { if (!e.target.closest(".fsel-search")) e.preventDefault(); });
    pop.addEventListener("click", (e) => { const o = e.target.closest(".fsel-opt"); if (o) choose(+o.dataset.i); });
    pop.addEventListener("mousemove", (e) => { const o = e.target.closest(".fsel-opt"); if (o) setActive(optEls().indexOf(o)); });
    // keep in step when code changes the options or the value
    new MutationObserver(() => { refresh(); if (!pop.hidden) build(); }).observe(sel, { childList: true, subtree: true, characterData: true, attributes: true });
    Object.defineProperty(sel, "value", { configurable: true, get() { return VALUE.get.call(this); }, set(v) { VALUE.set.call(this, v); refresh(); } });
    sel.addEventListener("change", refresh);
    const lab = wrap.closest("label");
    if (lab) lab.addEventListener("click", (e) => {   // the label text focuses the button; clicks in the list stay in it
      if (e.target.closest(".fsel-btn")) return;
      e.preventDefault();
      if (!e.target.closest(".fsel")) btn.focus();
    });
    refresh();
  }
  document.addEventListener("mousedown", (e) => { if (fselOpen && !e.target.closest(".fsel.open")) fselOpen(false); });
  window.addEventListener("resize", () => { if (fselOpen) fselOpen(false); });

  // ---------- Boot ----------
  applyTheme((window.SCI && SCI.theme) || "system");
  applyLang(state.lang);
  refreshSettings();
  loadPapers();
  loadDomains();
  fancySelect($("#srchMonths"), { icon: "🕒", cls: "months-sel" });
  fancySelect($("#domOne"), { search: true, cls: "wide" });
  ["#libSort", "#histKind", "#tblLang", "#ssKind"].forEach(id => fancySelect($(id)));
  api("/api/sci/prefs").then(pr => {
    if (pr.split) applySplit(pr.split);
    setPdfHidden(!!pr.pdf_hidden, false);
  }).catch(() => { applySplit(62); updatePdfToggle(); });
})();
