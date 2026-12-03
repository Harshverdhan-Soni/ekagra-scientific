/* ekagra. Scientific — app shell.
   Shares ekagra's settings (/api/settings), interface language (/api/uilang) and theme (/api/theme). */
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const state = { lang: (window.SCI && SCI.ui) || "en", settings: null };

  const PROVIDER_NAMES = { gemini: "Gemini", groq: "Groq", ollama: "Ollama (local)", anthropic: "Claude" };

  // ---------- API ----------
  async function api(url, body) {
    const opt = body === undefined ? {} :
      { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    const r = await fetch(url, opt);
    if (!r.ok) throw new Error(`${r.status}`);
    return r.json();
  }

  // ---------- i18n ----------
  const t = (key, vars) => {
    let s = (I18N[state.lang] && I18N[state.lang][key]) || I18N.en[key] || key;
    if (vars) for (const k in vars) s = s.replace(`{${k}}`, vars[k]);
    return s;
  };
  function applyLang(lang) {
    state.lang = lang === "hi" ? "hi" : "en";
    const root = document.documentElement;
    root.lang = state.lang; root.dataset.ui = state.lang;
    $$("[data-i18n]").forEach(el => { el.textContent = t(el.dataset.i18n, { y: el.dataset.year || new Date().getFullYear() }); });
    $$("[data-i18n-ph]").forEach(el => { el.placeholder = t(el.dataset.i18nPh); });
    $("#langBtn").textContent = state.lang === "hi" ? "English" : "हिंदी";
    document.title = state.lang === "hi" ? "एकाग्र. वैज्ञानिक" : "ekagra. Scientific";
    applyTheme(root.dataset.theme || "system");
    renderAiChip();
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
    $$(".tab").forEach(b => b.classList.toggle("active", b.dataset.view === name));
    $$("section.view").forEach(s => { s.hidden = s.dataset.view !== name; });
    window.scrollTo({ top: 0 });
  }
  $$(".tab").forEach(b => b.addEventListener("click", () => showView(b.dataset.view)));

  // ---------- Hero actions (wired in later steps) ----------
  $("#heroSearch").addEventListener("submit", (e) => {
    e.preventDefault();
    toast($("#heroQuery").value.trim() ? t("toast.searchSoon") : t("toast.enterQuery"));
  });
  $("#uploadBtn").addEventListener("click", () => $("#pdfInput").click());
  $("#pdfInput").addEventListener("change", (e) => { if (e.target.files.length) toast(t("toast.uploadSoon")); e.target.value = ""; });
  $("#arxivBtn").addEventListener("click", () => toast(t("toast.arxivSoon")));

  // ---------- Settings (one .env shared with ekagra) ----------
  const modal = $("#settingsModal"), scrim = $("#scrim"), form = $("#settingsForm");
  const SCI_FIELDS = ["SEMANTIC_SCHOLAR_API_KEY", "UNPAYWALL_EMAIL"];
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
    form.SEMANTIC_SCHOLAR_API_KEY.value = "";
    form.SEMANTIC_SCHOLAR_API_KEY.placeholder = sci.SEMANTIC_SCHOLAR_API_KEY && sci.SEMANTIC_SCHOLAR_API_KEY.set ? sci.SEMANTIC_SCHOLAR_API_KEY.value : "";
    form.UNPAYWALL_EMAIL.value = (sci.UNPAYWALL_EMAIL && sci.UNPAYWALL_EMAIL.value) || "";
    scrim.hidden = false; modal.hidden = false;
    setTimeout(() => form.provider.focus(), 30);
  }
  function closeSettings() { modal.hidden = true; scrim.hidden = true; }
  $("#settingsBtn").addEventListener("click", openSettings);
  $("#settingsClose").addEventListener("click", closeSettings);
  $("#settingsCancel").addEventListener("click", closeSettings);
  scrim.addEventListener("click", closeSettings);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !modal.hidden) closeSettings(); });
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
      if (s.save_error) { toast(s.save_error, 7000); return; }
      closeSettings();
      toast(t("toast.saved"));
    } catch { toast(t("toast.saveFail")); }
  }

  // ---------- Boot ----------
  applyTheme((window.SCI && SCI.theme) || "system");
  applyLang(state.lang);
  refreshSettings();
})();
