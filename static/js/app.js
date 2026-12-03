/* ekagra. Scientific — app shell */
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const state = { lang: "en", status: null };

  // ---------- i18n ----------
  const t = (key) => (I18N[state.lang] && I18N[state.lang][key]) || I18N.en[key] || key;
  function applyLang(lang) {
    state.lang = lang === "hi" ? "hi" : "en";
    document.documentElement.lang = state.lang;
    $$("[data-i18n]").forEach(el => { el.textContent = t(el.dataset.i18n); });
    $$("[data-i18n-ph]").forEach(el => { el.placeholder = t(el.dataset.i18nPh); });
    $("#langBtn").textContent = state.lang === "hi" ? "English" : "हिंदी";
    document.title = state.lang === "hi" ? "एकाग्र. वैज्ञानिक" : "ekagra. Scientific";
    renderAiChip();
  }
  $("#langBtn").addEventListener("click", () => {
    applyLang(state.lang === "hi" ? "en" : "hi");
    api("/api/prefs", { lang: state.lang }).catch(() => {});
  });

  // ---------- API ----------
  async function api(url, body) {
    const opt = body === undefined ? {} :
      { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    const r = await fetch(url, opt);
    if (!r.ok) throw new Error(`${r.status}`);
    return r.json();
  }

  // ---------- Toast ----------
  let toastTimer;
  function toast(msg, ms = 3200) {
    const el = $("#toast");
    el.textContent = msg; el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, ms);
  }

  // ---------- AI status chip ----------
  function renderAiChip() {
    const chip = $("#aiChip"), s = state.status;
    if (!s) return;
    const ready = !!s.provider;
    chip.classList.toggle("ready", ready);
    $("#aiChipText").textContent = ready ? t("ai.prefix") + s.provider_name : t("ai.none");
    chip.title = ready ? s.provider_name : t("toast.noAi");
  }
  async function refreshStatus() {
    try {
      state.status = await api("/api/status");
      renderAiChip();
      return state.status;
    } catch { return null; }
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
    const q = $("#heroQuery").value.trim();
    toast(q ? t("toast.searchSoon") : t("toast.enterQuery"));
  });
  $("#uploadBtn").addEventListener("click", () => $("#pdfInput").click());
  $("#pdfInput").addEventListener("change", (e) => { if (e.target.files.length) toast(t("toast.uploadSoon")); e.target.value = ""; });
  $("#arxivBtn").addEventListener("click", () => toast(t("toast.arxivSoon")));

  // ---------- Settings ----------
  const modal = $("#settingsModal"), scrim = $("#scrim"), form = $("#settingsForm");
  async function openSettings() {
    try {
      const s = await api("/api/settings");
      $$("input, select", form).forEach(el => {
        const v = s[el.name];
        if (!v) return;
        if (el.type === "password") { el.value = ""; el.placeholder = v.set ? v.value : ""; }
        else if (v.value) el.value = v.value;
      });
    } catch { /* still open with blanks */ }
    scrim.hidden = false; modal.hidden = false;
    setTimeout(() => $("select", form).focus(), 30);
  }
  function closeSettings() { modal.hidden = true; scrim.hidden = true; }
  $("#settingsBtn").addEventListener("click", openSettings);
  $("#settingsClose").addEventListener("click", closeSettings);
  $("#settingsCancel").addEventListener("click", closeSettings);
  scrim.addEventListener("click", closeSettings);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !modal.hidden) closeSettings(); });
  form.addEventListener("submit", (e) => { e.preventDefault(); saveSettings(); });
  $("#settingsSave").addEventListener("click", saveSettings);

  async function saveSettings() {
    const body = {};
    $$("input, select", form).forEach(el => { body[el.name] = el.value; });
    try {
      await api("/api/settings", body);
      closeSettings();
      await refreshStatus();
      toast(t("toast.saved"));
    } catch { toast(t("toast.saveFail")); }
  }

  // ---------- Boot ----------
  (async () => {
    applyLang("en");
    const s = await refreshStatus();
    if (s && s.prefs && s.prefs.lang) applyLang(s.prefs.lang);
  })();
})();
