"""ekagra. Scientific: the research-paper mode of ekagra.

A Flask blueprint that plugs into ekagra's server (app.py). It shares ekagra's
.env, AI providers, Settings, interface language and theme; it adds only what
is specific to research papers. Pages live under /scientific/, APIs under /api/sci/.
"""
from __future__ import annotations

import json
import re
from html import escape as html_escape
import time
from datetime import datetime
from pathlib import Path

from flask import Blueprint, Response, abort, jsonify, render_template, request, send_file, stream_with_context

from . import book, gaps, library, papers, qa, relwork, roadmap, s2, search, table, videos, zotero

SCI_VERSION = "0.10"

# Scientific-only settings (stored in the same .env as ekagra's).
SECRET_KEYS = {"SEMANTIC_SCHOLAR_API_KEY", "OPENALEX_API_KEY"}
PLAIN_KEYS = {"UNPAYWALL_EMAIL"}

bp = Blueprint(
    "scientific", __name__,
    url_prefix="/scientific",
    template_folder="templates",
    static_folder="static", static_url_path="/static",
)
api = Blueprint("sci_api", __name__, url_prefix="/api/sci")

_host = {}   # filled by init_app: cfg, save_env, version, remember_mode, store


def _mask(v: str) -> str:
    return ("••••" + v[-4:]) if len(v) > 8 else ("••••" if v else "")


def _ctx():
    cfg = _host["cfg"]
    theme = cfg("THEME", "system").lower()
    ui = cfg("UI_LANG", "en").lower()
    return dict(
        theme=theme if theme in ("system", "light", "dark") else "system",
        ui=ui if ui in ("en", "hi") else "en",
        app_version=_host["version"], sci_version=SCI_VERSION, year=datetime.now().year,
    )


def _store() -> papers.Store:
    return _host["store"]


def _email() -> str:
    return _host["cfg"]("UNPAYWALL_EMAIL")


def _stream(gen):
    return Response(stream_with_context(gen), mimetype="application/x-ndjson",
                    headers={"X-Accel-Buffering": "no"})


# --------------------------------------------------------------------------- pages
@bp.get("/")
def index():
    _host["remember_mode"]("scientific")
    return render_template("scientific/index.html", **_ctx())


@bp.get("/setup")
def setup_page():
    return render_template("scientific/setup.html", **_ctx())


# --------------------------------------------------------------------------- settings
@api.get("/settings")
def sci_settings_get():
    cfg = _host["cfg"]
    out = {k: {"set": bool(cfg(k)), "value": _mask(cfg(k))} for k in SECRET_KEYS}
    out |= {k: {"set": bool(cfg(k)), "value": cfg(k)} for k in PLAIN_KEYS}
    return jsonify(out)


@api.post("/settings")
def sci_settings_post():
    b = request.get_json(force=True) or {}
    upd = {}
    for k in SECRET_KEYS:          # blank = keep the saved key
        v = (b.get(k) or "").strip()
        if v:
            upd[k] = v
    for k in PLAIN_KEYS:
        if isinstance(b.get(k), str):
            upd[k] = b[k].strip()
    if upd:
        _host["save_env"](upd)
    return jsonify(ok=True, changed=sorted(upd))


# --------------------------------------------------------------------------- papers
@api.get("/papers")
def papers_list():
    return jsonify(papers=_store().list())


@api.post("/papers/upload")
def papers_upload():
    f = request.files.get("file")
    if not f:
        return jsonify(error="No file received."), 400
    data = f.read(papers.MAX_PDF_BYTES + 1)
    name = Path(f.filename or "paper.pdf").name
    return _stream(papers.upload_events(_store(), data, name, _email()))


@api.post("/papers/arxiv")
def papers_arxiv():
    link = ((request.get_json(force=True) or {}).get("link") or "").strip()
    return _stream(papers.arxiv_events(_store(), link, _email()))


@api.get("/papers/<pid>")
def paper_get(pid):
    p = _store().refresh_text(pid)       # papers saved by an older text extraction are re-read once
    if not p:
        return jsonify(error="Paper not found."), 404
    # The page text is for the AI features (notes, Q&A, roadmap); the UI does not show it.
    if request.args.get("pages"):
        return jsonify(paper=p, pages=_store().pages(pid))
    return jsonify(paper=p)


@api.get("/papers/<pid>/pdf")
def paper_pdf(pid):
    p = _store().get(pid)
    if not p:
        abort(404)
    return send_file(_store().folder(pid) / "paper.pdf", mimetype="application/pdf",
                     download_name=p.get("filename") or f"{pid}.pdf", conditional=True)


PROVIDER_NAMES = {"gemini": "Gemini", "groq": "Groq", "ollama": "Ollama", "anthropic": "Claude"}


@api.post("/papers/<pid>/abstract")
def paper_abstract(pid):
    """Abstract with its maths as LaTeX. arXiv abstracts already carry LaTeX; abstracts copied
    out of a PDF get their notation restored by the AI, and are kept only if the wording is unchanged."""
    st = _store()
    p = st.get(pid)
    if not p:
        return jsonify(error="Paper not found."), 404
    if p.get("abstract_fmt") or not p.get("abstract"):
        return jsonify(paper=p)
    if p.get("meta_from") == "arXiv" or not papers.needs_math(p["abstract"]):
        return jsonify(paper=st.update(pid, abstract_tex=p["abstract"], abstract_fmt="source"))
    who = PROVIDER_NAMES.get(_host["provider"](), "the AI")
    pages = st.pages(pid)
    try:
        tex, status = papers.format_abstract(p["abstract"], pages[0] if pages else "", _host["llm"])
    except Exception as e:  # noqa: BLE001  busy / quota / no key: show the plain abstract, try again next time
        return jsonify(paper=p, error=_host["busy_msg"](e), provider=who)
    return jsonify(paper=st.update(pid, abstract_tex=tex, abstract_fmt=status, abstract_by=who))


# --------------------------------------------------------------------------- layout preferences
PREF_KEYS = {"split": (float, 20.0, 85.0), "pdf_hidden": (bool, None, None)}


def _prefs_path() -> Path:
    return _host["cache_dir"] / "sci" / "prefs.json"


def _load_prefs() -> dict:
    try:
        return json.loads(_prefs_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@api.get("/prefs")
def prefs_get():
    return jsonify(_load_prefs())


@api.post("/prefs")
def prefs_post():
    b = request.get_json(force=True) or {}
    prefs = _load_prefs()
    for k, (kind, lo, hi) in PREF_KEYS.items():
        if k in b:
            try:
                v = kind(b[k])
            except (TypeError, ValueError):
                continue
            if kind is float:
                v = round(min(max(v, lo), hi), 1)
            prefs[k] = v
    _prefs_path().parent.mkdir(parents=True, exist_ok=True)
    _prefs_path().write_text(json.dumps(prefs), encoding="utf-8")
    return jsonify(prefs)


# --------------------------------------------------------------------------- Paper Roadmap
def _name(p: str) -> str:
    return PROVIDER_NAMES.get(p, p)


def _roadmap_ai(chars: int):
    """The AI service for a roadmap: the chosen one if the whole paper fits its limits, else a
    long-context one the user has a key for. -> (service, char limit, note for the user)."""
    p, budget, has = _host["provider"](), _host["char_budget"], _host["has_key"]
    if chars <= budget.get(p, 24_000):
        return p, budget.get(p, 24_000), ""
    for alt in ("gemini", "anthropic"):
        if alt != p and has(alt) and chars <= budget[alt]:
            return alt, budget[alt], f"This paper is too long for {_name(p)}'s limits, so {_name(alt)} writes the roadmap."
    return p, budget.get(p, 24_000), f"This paper is longer than {_name(p)} can read at once, so only its first pages are used."


def _remember_focus(focus: str) -> None:
    prefs = _load_prefs()
    fl = [f for f in prefs.get("focuses", []) if f != focus]
    if focus != roadmap.GENERAL_FOCUS:
        prefs["focuses"] = ([focus] + fl)[:6]
    _prefs_path().parent.mkdir(parents=True, exist_ok=True)
    _prefs_path().write_text(json.dumps(prefs), encoding="utf-8")


def _ai_error(who: str, e: Exception, what: str = "the roadmap") -> str:
    t = str(e)
    if any(k in t.lower() for k in ("429", "quota", "busy", "overloaded", "rate", "limit", "unavailable")):
        return f"{who}'s free servers are busy or at their limit right now. Try again in a minute."
    if "401" in t or "403" in t or "api key" in t.lower():
        return f"{who} rejected the API key. Check it in Settings (⚙)."
    return f"{who} could not write {what} ({t[:160]}). Try again."


def _ev(kind, **d):
    return json.dumps({"type": kind, **d}, ensure_ascii=False) + "\n"


def _ai_text(use: str):
    """A blocking AI call on a given service (for the smaller follow-up passes)."""
    def call(system, prompt, max_tokens=8000, json_mode=False):
        return "".join(c for c in _host["llm_stream"](system, prompt, max_tokens=max_tokens, use=use, json_mode=json_mode)
                       if isinstance(c, str))
    return call


def _write_json(use, system, prompt, progress):
    """Stream one AI answer, yielding progress events; returns the text via progress['text']."""
    buf, n, last = [], 0, time.time()
    for c in _host["llm_stream"](system, prompt, max_tokens=32_000, use=use, json_mode=True):
        if isinstance(c, dict):
            if c.get("switch"):
                yield _ev("note", text=c["switch"])
            continue
        buf.append(c)
        n += len(c)
        if time.time() - last > 0.8:
            last = time.time()
            yield _ev("progress", chars=n)
    progress["text"] = "".join(buf)


def _save_debug(kind: str, text: str, finish, model) -> None:
    """Keep the AI's raw answer when it could not be used (cache/sci/debug, last 10), to diagnose."""
    folder = _host["cache_dir"] / "sci" / "debug"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    (folder / f"{stamp}-{kind}.txt").write_text(f"model: {model}\nfinish: {finish}\nchars: {len(text)}\n\n{text}",
                                                encoding="utf-8")
    for old in sorted(folder.glob("*.txt"))[:-10]:
        old.unlink(missing_ok=True)


def _ai_last():
    f = _host.get("ai_last")
    return f() if f else (None, None)


def _generate(use, who, system, prompt, kind, res, enough=12):
    """Write the roadmap/comparison JSON. A cut-off answer keeps what arrived complete; if too little
    arrived, try once more asking for a compact answer in the AI's own words.
    Sets res = {"raw": dict, "cut": reason text or ""} or {"error": message}."""
    for attempt in (1, 2):
        out = {}
        try:
            yield from _write_json(use, system + (roadmap.RETRY_NOTE if attempt == 2 else ""), prompt, out)
        except Exception as e:  # noqa: BLE001
            res["error"] = _ai_error(who, e, "the comparison" if kind == "compare" else "the roadmap")
            return
        text = out.get("text", "")
        finish, model = _ai_last()
        raw, cut = roadmap.salvage_json(text)
        nodes = len(raw.get("nodes") or []) if isinstance(raw, dict) else 0
        usable = isinstance(raw, dict) and raw.get("sections") and nodes >= 4
        why = roadmap.stop_reason_text(finish) or ("its answer ended unfinished" if cut else "")
        if usable and (not cut or nodes >= enough or attempt == 2):
            res.update(raw=raw, cut=why if cut else "", model=model)
            return
        _save_debug(kind, text, finish, model)
        if attempt == 1:
            yield _ev("note", text=f"{who} stopped early" + (f" because {why}" if why else "")
                      + f" ({len(text):,} characters). Trying once more…")
    res["error"] = (f"{who} stopped early twice" + (f" because {why}" if why else "")
                    + ", so the " + ("comparison" if kind == "compare" else "roadmap") + " could not be made. "
                    + ("Gemini's main model is often busy at peak hours, and its backup model is weaker; "
                       "try again in a few minutes." if use == "gemini" else "Try again in a few minutes."))


def _finish(data, raw, pages_all, use, who, pages_read, totals, *, expand_ctx=None, compare=None, cut=""):
    """Shared checks after the AI has written a roadmap: add leaves to thin sections (single paper),
    mark up maths left as plain text, check numbers, record the app's checks as flags."""
    fixes_extra = []
    if expand_ctx and roadmap.thin_sections(data):
        thin = roadmap.thin_sections(data)
        yield _ev("note", text=f"Adding branches to {len(thin)} thin section(s)…")
        try:
            got = roadmap.parse_json(_ai_text(use)(roadmap.EXPAND_SYSTEM, roadmap.expand_prompt(data, *expand_ctx, thin),
                                                   max_tokens=16_000, json_mode=True))
            raw = roadmap.merge_nodes(raw, got.get("nodes") or [])
            data, fixes = roadmap.normalise(raw, totals, compare)
            fixes_extra += fixes
        except Exception:  # noqa: BLE001  (keep the roadmap as it is)
            pass
    fixed = 0
    if roadmap.bare_math(data):
        yield _ev("note", text="Marking up maths written as plain text…")
        fixed = roadmap.repair_math(data, _ai_text(use))
    dropped, missing = roadmap.check_numbers(data, pages_all)
    roadmap.add_app_flags(data, dropped, missing, pages_read, totals if not compare else list(compare), fixed, cut)
    return data, fixes_extra, dropped, missing


def roadmap_events(pid: str, focus: str):
    st = _store()
    meta, pages = st.get(pid), st.pages(pid)
    if meta.get("scanned") or not any(p.strip() for p in pages):
        yield _ev("error", code="scanned", message="This PDF has almost no readable text (it looks scanned), so a roadmap cannot be made yet.")
        return
    yield _ev("step", step="read")
    use, limit, note = _roadmap_ai(sum(len(p) + 20 for p in pages) + 9_000)
    who = _name(use)
    prompt, pages_read = roadmap.build_prompt(meta, pages, focus, max(limit - 9_000, 8_000))
    yield _ev("step", step="write", by=who, note=note)
    g = {}
    yield from _generate(use, who, roadmap.SYSTEM, prompt, "roadmap", g, enough=20)
    if "error" in g:
        yield _ev("error", code="ai", message=g["error"])
        return
    yield _ev("step", step="check")
    raw = g["raw"]
    try:
        data, fixes = roadmap.normalise(raw, len(pages))
    except Exception:  # noqa: BLE001
        yield _ev("error", code="badjson", message=f"{who} returned a roadmap the app could not use. Try again.")
        return
    paper_text, _ = roadmap.paper_text(pages, max(limit - 12_000, 8_000))
    res = {}
    def run():
        res["v"] = yield from _finish(data, raw, pages, use, who, pages_read, len(pages),
                                      expand_ctx=(focus, paper_text), cut=g["cut"])
    yield from run()
    data, more, dropped, missing = res["v"]
    info = roadmap.save(st.folder(pid) / "roadmap.json", data, focus, who, pages_read, len(pages),
                        sorted(set(fixes + more)), dropped, missing,
                        extra={"cut": g["cut"], "model": g.get("model") or ""})
    st.update(pid, roadmap=info["created"])
    _remember_focus(focus)
    yield _ev("done", info=info)


@api.get("/papers/<pid>/roadmap")
def roadmap_get(pid):
    if not _store().get(pid):
        return jsonify(error="Paper not found."), 404
    rm = roadmap.load(_store().folder(pid))
    use, _, note = _roadmap_ai(sum(len(p) + 20 for p in _store().pages(pid)) + 9_000)
    return jsonify(roadmap=rm["info"] if rm else None, focuses=_load_prefs().get("focuses", []),
                   general=roadmap.GENERAL_FOCUS, ai={"by": _name(use), "note": note},
                   compares=_compares_of(pid))


@api.post("/papers/<pid>/roadmap")
def roadmap_make(pid):
    if not _store().get(pid):
        return jsonify(error="Paper not found."), 404
    focus = " ".join(((request.get_json(force=True) or {}).get("focus") or "").split())[:400] or roadmap.GENERAL_FOCUS
    return _stream(roadmap_events(pid, focus))


def _roadmap_html(pid: str, in_app: bool):
    if not _store().get(pid):
        abort(404)
    rm = roadmap.load(_store().folder(pid))
    if not rm:
        abort(404)
    theme = request.args.get("theme", "light")
    return roadmap.build_html(rm["data"], rm["info"]["focus"], in_app=in_app, theme=theme), rm


@bp.get("/roadmap/<pid>")
def roadmap_page(pid):
    page, _ = _roadmap_html(pid, True)
    return Response(page, mimetype="text/html")


@api.get("/papers/<pid>/roadmap/download")
def roadmap_download(pid):
    page, rm = _roadmap_html(pid, False)
    name = f'{rm["data"]["short"].lower()}-roadmap.html'
    return Response(page, mimetype="text/html", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# --------------------------------------------------------------------------- Paper notes and Ask the paper
_PS_CACHE = {}


def _passages(pid: str):
    """(pages, passages) of a paper, cached while its text stays the same."""
    st = _store()
    meta = st.get(pid)
    key = (pid, meta.get("text_v"), meta.get("chars"))
    if key not in _PS_CACHE:
        pages = st.pages(pid)
        _PS_CACHE.clear() if len(_PS_CACHE) > 20 else None
        _PS_CACHE[key] = (pages, qa.passages(pages))
    return _PS_CACHE[key]


def _lang(x) -> str:
    return x if x in qa.LANGS else "en"


def _stream_text(use, system, prompt, max_tokens, out):
    """Stream an AI answer as delta events; the full text ends up in out["text"]."""
    buf, pend, last = [], [], 0.0          # the first words go out at once
    for c in _host["llm_stream"](system, prompt, max_tokens=max_tokens, use=use):
        if isinstance(c, dict):
            if c.get("switch"):
                yield _ev("note", text=c["switch"])
            continue
        buf.append(c)
        pend.append(c)
        if time.time() - last > 0.25:
            yield _ev("delta", text="".join(pend))
            pend, last = [], time.time()
    if pend:
        yield _ev("delta", text="".join(pend))
    out["text"] = "".join(buf)


@api.get("/papers/<pid>/notes")
def notes_get(pid):
    st = _store()
    if not st.get(pid):
        return jsonify(error="Paper not found."), 404
    pages, ps = _passages(pid)
    use, _, note = _roadmap_ai(len(qa.marked_text(ps)) + 6_000)
    return jsonify(notes={k: qa.load_json(qa.notes_path(st.folder(pid), k)) for k in qa.LANGS},
                   ai={"by": _name(use), "note": note.replace("the roadmap", "the notes")})


def notes_events(pid: str, lang: str):
    st = _store()
    meta = st.get(pid)
    pages, ps = _passages(pid)
    if meta.get("scanned") or not ps:
        yield _ev("error", code="scanned", message="This PDF has almost no readable text (it looks scanned), so notes cannot be written yet.")
        return
    total = len(qa.marked_text(ps))
    use, limit, note = _roadmap_ai(total + 6_000)
    who = _name(use)
    budget, used, keep = max(limit - 6_000, 8_000), 0, []
    for x in ps:                                   # in paper order; a cut keeps the first part
        used += len(x["text"]) + 12
        if used > budget:
            break
        keep.append(x)
    yield _ev("step", step="write", by=who, note=note.replace("the roadmap", "the notes"))
    out = {}
    try:
        yield from _stream_text(use, qa.notes_system(lang), qa.notes_prompt(meta, keep, len(keep) < len(ps)), 12_000, out)
    except Exception as e:  # noqa: BLE001
        yield _ev("error", code="ai", message=_ai_error(who, e, "the notes"))
        return
    md = out.get("text", "").strip()
    if not md:
        yield _ev("error", code="ai", message=f"{who} returned empty notes. Try again.")
        return
    data = {"md": md, "lang": lang, "by": who, "created": qa.now(), "check": qa.check(md, ps, pages),
            "pages_read": keep[-1]["p"] if keep else 0, "pages": len(pages)}
    qa.save_json(qa.notes_path(st.folder(pid), lang), data)
    yield _ev("done", notes=data)


@api.post("/papers/<pid>/notes")
def notes_make(pid):
    if not _store().get(pid):
        return jsonify(error="Paper not found."), 404
    return _stream(notes_events(pid, _lang((request.get_json(force=True) or {}).get("lang"))))


@api.get("/papers/<pid>/passages")
def passages_get(pid):
    """Text of cited passages (for the citation pop-up). ?keys=3.2,5.1"""
    if not _store().get(pid):
        return jsonify(error="Paper not found."), 404
    _, ps = _passages(pid)
    want = {k for k in (request.args.get("keys") or "").split(",") if re.fullmatch(r"\d{1,4}\.\d{1,4}", k)}
    return jsonify(passages={x["key"]: x["text"] for x in ps if x["key"] in want})


def _chat_path(pid: str) -> Path:
    return _store().folder(pid) / "chat.json"


@api.get("/papers/<pid>/chat")
def chat_get(pid):
    if not _store().get(pid):
        return jsonify(error="Paper not found."), 404
    p = _host["provider"]()
    return jsonify(chat=qa.load_json(_chat_path(pid), []), ai={"by": _name(p)})


@api.delete("/papers/<pid>/chat")
def chat_clear(pid):
    if _store().get(pid):
        _chat_path(pid).unlink(missing_ok=True)
    return jsonify(ok=True)


def ask_events(pid: str, question: str, lang: str):
    st = _store()
    meta = st.get(pid)
    pages, ps = _passages(pid)
    if meta.get("scanned") or not ps:
        yield _ev("error", code="scanned", message="This PDF has almost no readable text (it looks scanned), so questions cannot be answered yet.")
        return
    history = qa.load_json(_chat_path(pid), [])
    use = _host["provider"]()
    who = _name(use)
    room = max(_host["char_budget"].get(use, 24_000) - 9_000, 6_000)
    whole = len(qa.marked_text(ps))
    query = question + " " + (history[-1]["q"] if history else "")
    chosen = ps if whole <= room else qa.retrieve(ps, query, room)
    yield _ev("step", step="write", by=who, passages=len(chosen), of=len(ps))
    out = {}
    try:
        yield from _stream_text(use, qa.ask_system(lang), qa.ask_prompt(meta, chosen, history, question), 3_000, out)
    except Exception as e:  # noqa: BLE001
        yield _ev("error", code="ai", message=_ai_error(who, e, "an answer"))
        return
    answer = out.get("text", "").strip()
    if not answer:
        yield _ev("error", code="ai", message=f"{who} returned an empty answer. Try again.")
        return
    entry = {"q": question, "a": answer, "lang": lang, "by": who, "at": qa.now(),
             "check": qa.check(answer, ps, pages), "passages": len(chosen), "of": len(ps)}
    history = (history + [entry])[-60:]
    qa.save_json(_chat_path(pid), history)
    yield _ev("done", entry=entry)


@api.post("/papers/<pid>/ask")
def ask(pid):
    if not _store().get(pid):
        return jsonify(error="Paper not found."), 404
    b = request.get_json(force=True) or {}
    q = " ".join((b.get("q") or "").split())[:1000]
    if not q:
        return jsonify(error="Type a question."), 400
    return _stream(ask_events(pid, q, _lang(b.get("lang"))))


# --------------------------------------------------------------------------- paper search
@api.get("/search/domains")
def search_domains():
    return jsonify(domains=[{"id": d["id"], "label": d["label"]} for d in search.DOMAINS],
                   has_key=bool(_host["cfg"]("OPENALEX_API_KEY")), ai=_name(_host["provider"]()))


@api.post("/search/suggest-domains")
def search_suggest_domains():
    b = request.get_json(force=True) or {}
    problem = " ".join(str(b.get("problem") or "").split())
    if len(problem) < 20:
        return jsonify(ids=[], by="")
    def ask(system, prompt):
        return _host["llm"](system, prompt, 200, fast=True, json_mode=True)
    ids, how = search.suggest_domains(problem, ask)
    return jsonify(ids=ids, by=_name(_host["provider"]()) if how == "ai" else "")


def _mark_owned(items: list[dict]) -> None:
    """Results already in the user's papers carry their paper id."""
    st = _store()
    titles = {search._tkey(p.get("title", "")): p["id"] for p in st.list()}
    for it in items:
        hit = (it.get("arxiv") and st.find_arxiv(it["arxiv"])) or (it.get("doi") and st.find_doi(it["doi"]))
        it["have"] = hit["id"] if hit else titles.get(search._tkey(it.get("title", "")), "")


def search_events(b: dict):
    cfg = _host["cfg"]
    key, email = cfg("OPENALEX_API_KEY"), cfg("UNPAYWALL_EMAIL")
    mode = "problem" if b.get("mode") == "problem" else "topic"
    q = " ".join((b.get("q") or "").split())[:(1500 if mode == "problem" else 300)]
    months = b.get("months") if b.get("months") in (6, 12, 24, 60) else 24
    scope = b.get("scope") if b.get("scope") in ("one", "multi", "any") else "any"
    doms = [d for d in (b.get("domains") or []) if d in search.DOMAIN_BY_ID][:8]
    other = " ".join((b.get("other") or "").split())[:80]
    folder = _host["cache_dir"] / "sci" / "search"
    ck = search.cache_key(mode, q.lower(), months, scope, sorted(doms), other.lower())
    req = {"mode": mode, "q": q, "months": months, "scope": scope, "domains": doms, "other": other}
    hit = None if b.get("fresh") else search.cached(folder, ck)
    if hit:
        _remember_search(ck, req, hit)
        for k in ("latest", "impact"):
            _mark_owned(hit[k])
        yield _ev("done", cached=True, id=ck, saved=_saved_path(ck).exists(), **hit)
        return
    final = None
    if mode == "topic":
        gen = search.topic_events(q, months, key, email, _host["cfg"]("SEMANTIC_SCHOLAR_API_KEY"))
    else:
        use = _host["provider"]()
        gen = search.problem_events(q, scope, doms, other, months, key, email, _ai_text(use), _name(use))
    for line in gen:
        ev = json.loads(line)
        if ev["type"] == "done":
            final = ev
            continue
        yield line
    if final:
        final.pop("type")
        search.store_cache(folder, ck, final)
        _remember_search(ck, req, final)
        saved = _saved_path(ck)
        if saved.exists():                       # a saved search that was run again keeps its newest results
            old_ = qa.load_json(saved) or {}
            qa.save_json(saved, {**old_, "req": req, "result": final, "updated": qa.now()})
        for k in ("latest", "impact"):
            _mark_owned(final[k])
        yield _ev("done", id=ck, saved=saved.exists(), **final)


# --------------------------------------------------------------------------- recent and saved searches
def _saved_path(sid: str) -> Path:
    return _host["cache_dir"] / "sci" / "saved-searches" / f"{sid}.json"


def _search_summary(sid: str, req: dict, res: dict) -> dict:
    lat, imp = res.get("latest") or [], res.get("impact") or []
    top = [x.get("title", "") for x in (imp[:2] + lat[:2]) if x.get("title")]
    return {"id": sid, "req": req, "restated": res.get("restated", ""), "n": len({x.get("key") for x in lat + imp}),
            "relevant": res.get("relevant"), "judged": res.get("judged"), "by": res.get("by", ""), "top": top[:3]}


def _remember_search(sid: str, req: dict, res: dict) -> None:
    """The last 12 searches (what was asked, not the results), for the Recent list on the Search page."""
    f = _host["cache_dir"] / "sci" / "recent-searches.json"
    items = [x for x in (qa.load_json(f) or {}).get("items", []) if x.get("id") != sid]
    items.insert(0, {**_search_summary(sid, req, res), "at": qa.now()})
    f.parent.mkdir(parents=True, exist_ok=True)
    qa.save_json(f, {"items": items[:12]})


@api.get("/searches")
def searches_list():
    folder = _host["cache_dir"] / "sci" / "saved-searches"
    saved = []
    for f in folder.glob("*.json") if folder.exists() else []:
        d = qa.load_json(f)
        if d and d.get("req"):
            saved.append({**_search_summary(f.stem, d["req"], d.get("result") or {}), "saved": d.get("saved", ""),
                          "updated": d.get("updated") or d.get("saved", ""), "note": d.get("note", "")})
    saved.sort(key=lambda x: x["updated"], reverse=True)
    recent = (qa.load_json(_host["cache_dir"] / "sci" / "recent-searches.json") or {}).get("items", [])
    ids = {x["id"] for x in saved}
    return jsonify(saved=saved, recent=[{**r, "saved": r["id"] in ids} for r in recent])


@api.get("/searches/<sid>")
def searches_get(sid):
    if not re.fullmatch(r"[0-9a-f]{20}", sid):
        abort(404)
    d = qa.load_json(_saved_path(sid))
    if not d:
        return jsonify(error="This search is not saved."), 404
    res = d.get("result") or {}
    for k in ("latest", "impact"):
        _mark_owned(res.get(k) or [])
    return jsonify(id=sid, req=d["req"], result=res, saved=d.get("saved", ""), updated=d.get("updated", ""), note=d.get("note", ""))


@api.post("/searches/<sid>")
def searches_save(sid):
    """Save a search the user has just run (its results come from the search cache, or are sent along)."""
    if not re.fullmatch(r"[0-9a-f]{20}", sid):
        abort(404)
    b = request.get_json(force=True) or {}
    old = qa.load_json(_saved_path(sid)) or {}
    if old and "note" in b and len(b) == 1:            # only the note changes
        qa.save_json(_saved_path(sid), {**old, "note": str(b["note"])[:600]})
        return jsonify(ok=True)
    res = search.cached(_host["cache_dir"] / "sci" / "search", sid, max_age=10 ** 9) or old.get("result")
    req = b.get("req") if isinstance(b.get("req"), dict) else old.get("req")
    if not res or not req:
        return jsonify(error="These results are no longer available. Run the search again, then save it."), 400
    for k in ("latest", "impact"):
        for x in res.get(k) or []:
            x.pop("have", None)
    _saved_path(sid).parent.mkdir(parents=True, exist_ok=True)
    qa.save_json(_saved_path(sid), {"req": req, "result": res, "saved": old.get("saved") or qa.now(), "updated": qa.now(),
                                     "note": str(b.get("note") or old.get("note") or "")[:600]})
    return jsonify(ok=True)


@api.delete("/searches/<sid>")
def searches_delete(sid):
    if not re.fullmatch(r"[0-9a-f]{20}", sid):
        abort(404)
    _saved_path(sid).unlink(missing_ok=True)
    return jsonify(ok=True)


@api.post("/search")
def search_run():
    b = request.get_json(force=True) or {}
    if not " ".join((b.get("q") or "").split()):
        return jsonify(error="Type a topic or describe a problem."), 400
    return _stream(search_events(b))


@api.post("/search/add")
def search_add():
    item = (request.get_json(force=True) or {}).get("item") or {}
    if not isinstance(item, dict) or not (item.get("arxiv") or item.get("pdf") or item.get("doi")):
        return jsonify(error="Nothing to add."), 400
    clean = {k: item.get(k) for k in ("arxiv", "pdf", "doi", "title", "authors", "year", "date", "venue", "abstract", "url")}
    if clean["pdf"] and not str(clean["pdf"]).startswith(("http://", "https://")):
        clean["pdf"] = ""
    return _stream(papers.link_events(_store(), clean, _host["cfg"]("UNPAYWALL_EMAIL")))


# --------------------------------------------------------------------------- branches of a saved paper
@api.post("/papers/<pid>/branches")
def paper_branches(pid):
    """Research branches of a paper in the library, looked up once (OpenAlex single-work lookup is free;
    arXiv categories are the fallback)."""
    st = _store()
    p = st.get(pid)
    if not p:
        return jsonify(error="Paper not found."), 404
    if p.get("branches") or p.get("branches_checked"):
        return jsonify(branches=p.get("branches") or [])
    cfg = _host["cfg"]
    br = search.lookup_branches(p.get("doi", ""), p.get("arxiv_id", ""), cfg("OPENALEX_API_KEY"), cfg("UNPAYWALL_EMAIL"))
    if not br and p.get("category"):
        br = search.branches_from_arxiv([p["category"]])
    st.update(pid, branches=br, branches_checked=True)
    return jsonify(branches=br)


# --------------------------------------------------------------------------- Semantic Scholar (TLDR, influential citations)
def _s2_folder() -> Path:
    return _host["cache_dir"] / "sci" / "s2"


@api.post("/search/s2")
def search_s2():
    """TLDRs and influential citations for search results, in one batched request (cached 14 days)."""
    b = request.get_json(force=True) or {}
    want = {}
    for it in (b.get("items") or [])[:120]:
        if not isinstance(it, dict):
            continue
        rid = s2.ref_id(str(it.get("doi") or ""), str(it.get("arxiv") or "")) or str(it.get("s2") or "")
        if rid and re.fullmatch(r"(DOI:|ARXIV:)?[\w./:;()<>\-]{4,200}", rid):
            want[str(it.get("key") or "")[:200]] = rid
    out, miss = {}, {}
    for k, rid in want.items():
        hit = s2.cache_get(_s2_folder(), rid)
        if hit is not None:
            out[k] = hit
        else:
            miss.setdefault(rid, []).append(k)
    note = ""
    if miss:
        ids = list(miss)
        try:
            got = s2.batch(ids, _host["cfg"]("SEMANTIC_SCHOLAR_API_KEY"))
            for rid, f in zip(ids, got):
                s2.cache_put(_s2_folder(), rid, f)
                for k in miss[rid]:
                    out[k] = f
        except s2.S2Error as e:
            note = str(e)
    return jsonify(facts={k: v for k, v in out.items() if v}, note=note)


@api.post("/papers/<pid>/s2")
def paper_s2(pid):
    """TLDR and influential citations for a paper in the library (looked up once, refreshed after 30 days)."""
    st = _store()
    p = st.get(pid)
    if not p:
        return jsonify(error="Paper not found."), 404
    fresh = p.get("s2_checked") and (time.time() - float(p.get("s2_checked") or 0) < 30 * 24 * 3600)
    keep = {k: p.get(k) for k in ("s2", "tldr", "infl", "s2_cited")}
    if fresh:
        return jsonify(**keep)
    if not (p.get("doi") or p.get("arxiv_id")):
        st.update(pid, s2_checked=time.time())
        return jsonify(**keep)
    try:
        f = s2.paper(p.get("doi", ""), p.get("arxiv_id", ""), _host["cfg"]("SEMANTIC_SCHOLAR_API_KEY"))
    except s2.S2Error as e:
        return jsonify(**keep, note=str(e))
    st.update(pid, s2_checked=time.time(), **f)
    return jsonify(**f)


# --------------------------------------------------------------------------- comparison table (2-4 papers)
_ITEM_KEYS = {"pid": 40, "key": 200, "title": 400, "year": 10, "venue": 200, "doi": 200, "arxiv": 60, "pdf": 600,
              "url": 600, "abstract": 4000, "src": 300}


def _keep_item(it: dict) -> dict:
    """What a saved comparison keeps about each paper, so it can be shown (and made again) later."""
    out = {}
    for k, cap in _ITEM_KEYS.items():
        v = it.get(k)
        if isinstance(v, (str, int, float)) and str(v).strip():
            out[k] = v if not isinstance(v, str) else v[:cap]
    if isinstance(it.get("cited"), (int, float)):
        out["cited"] = it["cited"]
    out["authors"] = [str(a)[:120] for a in (it.get("authors") or [])[:8] if a]
    out["branches"] = [b for b in (it.get("branches") or [])[:4] if isinstance(b, dict)]
    return out


def table_events(items: list[dict], focus: str, lang: str, fresh: bool):
    st = _store()
    papers_ = []
    for it in items:
        pid = it.get("pid") or it.get("have") or ""
        meta = st.get(pid) if pid else None
        if meta and not meta.get("scanned"):
            pages, _ = _passages(pid)
            papers_.append({"key": "p:" + pid, "title": meta.get("title", ""), "authors": meta.get("authors") or [],
                            "year": meta.get("year"), "full": True, "text": "\n".join(pages)})
        else:
            ab = " ".join(str(it.get("abstract") or "").split())
            papers_.append({"key": "s:" + str(it.get("key") or it.get("doi") or it.get("title", ""))[:120],
                            "title": str(it.get("title") or "")[:300], "authors": list(it.get("authors") or [])[:5],
                            "year": it.get("year"), "full": False,
                            "text": f"Title: {it.get('title','')}\nAbstract: {ab or 'No abstract available.'}"})
    folder = _host["cache_dir"] / "sci" / "tables"
    ck = search.cache_key(sorted(p["key"] for p in papers_), [p["key"] for p in papers_], focus.lower(), lang)
    if not fresh:
        hit = search.cached(folder, ck, max_age=100 * 365 * 24 * 3600)   # saved comparisons never expire
        if hit:
            hit["id"] = ck
            if not hit.get("items"):          # saved before the history log: keep the papers' details now
                hit["items"] = [_keep_item(it) for it in items]
                search.store_cache(folder, ck, {k: v for k, v in hit.items() if k != "id"})
            yield _ev("done", table=hit, cached=True)
            return
    yield _ev("step", step="read")
    total = sum(len(p["text"]) for p in papers_)
    use, limit, note = _roadmap_ai(total + 8_000)
    who = _name(use)
    prompt = table.build_prompt(papers_, focus, lang, max(limit - 8_000, 8_000))
    yield _ev("step", step="write", by=who, note=note.replace("This paper is", "These papers are").replace("the roadmap", "the table"))
    system = table.system_prompt(lang, focus)
    raw = None
    for attempt in (1, 2):
        out = {}
        try:
            yield from _write_json(use, system + (roadmap.RETRY_NOTE if attempt == 2 else ""), prompt, out)
        except Exception as e:  # noqa: BLE001
            yield _ev("error", code="ai", message=_ai_error(who, e, "the table"))
            return
        raw, cut = table.salvage(out.get("text", ""))
        if isinstance(raw, dict) and isinstance(raw.get("cells"), dict) and raw["cells"]:
            break
        finish, model = _ai_last()
        _save_debug("table", out.get("text", ""), finish, model)
        why = roadmap.stop_reason_text(finish)
        if attempt == 1:
            yield _ev("note", text=f"{who} stopped early" + (f" because {why}" if why else "") + ". Trying once more…")
        raw = None
    if raw is None:
        yield _ev("error", code="ai", message=f"{who} could not write the table twice in a row. Try again in a few minutes.")
        return
    yield _ev("step", step="check")
    tbl = table.normalise(raw, len(papers_))
    table.check(tbl, papers_)
    tbl.update(by=who, created=qa.now(), focus=focus, lang=lang,
               papers=[{"key": p["key"], "title": p["title"], "full": p["full"]} for p in papers_],
               markdown="")
    tbl["markdown"] = table.to_markdown(tbl, papers_, lang)
    tbl["id"] = ck
    tbl["items"] = [_keep_item(it) for it in items]
    search.store_cache(folder, ck, tbl)
    yield _ev("done", table=tbl)


@api.post("/table")
def table_make():
    b = request.get_json(force=True) or {}
    items = [x for x in (b.get("items") or []) if isinstance(x, dict)][:4]
    if len(items) < 2:
        return jsonify(error="Choose at least two papers to compare."), 400
    focus = " ".join((b.get("focus") or "").split())[:300]
    return _stream(table_events(items, focus, _lang(b.get("lang")), bool(b.get("fresh"))))


def _table_by_id(tid: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{20}", tid or ""):
        abort(404)
    f = _host["cache_dir"] / "sci" / "tables" / f"{tid}.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        abort(404)


@api.get("/table/<tid>")
def table_get(tid):
    tb = _table_by_id(tid)
    tb["id"] = tid
    return jsonify(table=tb)


@api.delete("/table/<tid>")
def table_delete(tid):
    _table_by_id(tid)
    (_host["cache_dir"] / "sci" / "tables" / f"{tid}.json").unlink(missing_ok=True)
    return jsonify(ok=True)


@api.get("/history")
def history():
    """Every saved comparison on this computer: tables (2-4 papers) and two-paper comparison maps."""
    out = []
    folder = _host["cache_dir"] / "sci" / "tables"
    for f in folder.glob("*.json") if folder.exists() else []:
        try:
            tb = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(tb, dict) or "rows" not in tb:
            continue
        flagged = sum(1 for r in tb["rows"] for fl in (r.get("flags") or []) if fl)
        out.append({"kind": "table", "id": f.stem, "titles": [p.get("title", "") for p in tb.get("papers", [])],
                    "full": [bool(p.get("full")) for p in tb.get("papers", [])],
                    "created": tb.get("created", ""), "by": tb.get("by", ""), "focus": tb.get("focus", ""),
                    "lang": tb.get("lang", "en"), "rows": len(tb["rows"]), "flagged": flagged})
    st = _store()
    folder = _host["cache_dir"] / "sci" / "compare"
    for f in folder.glob("*__*.json") if folder.exists() else []:
        a, _, b = f.stem.partition("__")
        pa, pb = st.get(a), st.get(b)
        rm = roadmap.load(f)
        if not (rm and pa and pb):
            continue
        out.append({"kind": "map", "id": f.stem, "a": a, "b": b, "titles": [pa.get("title", ""), pb.get("title", "")],
                    "full": [True, True], "created": rm["info"].get("created", ""), "by": rm["info"].get("by", ""),
                    "focus": rm["info"].get("focus", ""), "lang": "en",
                    "flagged": len(rm["info"].get("unverified", []))})
    out.sort(key=lambda x: x["created"] or "", reverse=True)
    return jsonify(items=out)


def _table_name(tb: dict, ext: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", " ".join(p.get("title", "").split(":")[0] for p in tb.get("papers", [])[:2]))
    stem = "-".join(w.lower() for w in words[:6]) or "papers"
    return f"comparison-{len(tb.get('papers', []))}-{stem}.{ext}"


def _pdf_browser():
    """Edge or Chrome on this computer, used headless to turn the print page into a PDF file."""
    import os
    import shutil
    env = os.getenv("SCI_PDF_BROWSER", "")
    cands = [env,
             os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
             os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
             os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
             os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
             "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
             "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"] + \
            [shutil.which(n) or "" for n in ("msedge", "microsoft-edge", "google-chrome", "chromium", "chromium-browser")]
    for c in cands:
        if c and Path(c).exists():
            return c
    return None


def _make_pdf(url: str):
    import subprocess
    import sys
    import tempfile
    exe = _pdf_browser()
    if not exe:
        return None
    work = _host["cache_dir"] / "sci" / "pdf-work"
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        out = Path(tmp) / "out.pdf"
        cmd = [exe, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
               "--disable-extensions", f"--user-data-dir={Path(tmp) / 'profile'}", "--no-pdf-header-footer",
               "--print-to-pdf-no-header", "--virtual-time-budget=8000", f"--print-to-pdf={out}", url]
        flags = 0x08000000 if sys.platform == "win32" else 0     # CREATE_NO_WINDOW
        try:
            subprocess.run(cmd, timeout=60, capture_output=True, creationflags=flags)
        except Exception:  # noqa: BLE001
            return None
        try:
            data = out.read_bytes()
        except OSError:
            return None
        return data if data.startswith(b"%PDF") else None


@api.get("/table/<tid>/print")
def table_print(tid):
    tb = _table_by_id(tid)
    lang = _lang(request.args.get("lang") or tb.get("lang"))
    return Response(table.to_print_html(tb, tb.get("papers", []), lang), mimetype="text/html")


@api.get("/table/<tid>/download")
def table_download(tid):
    tb = _table_by_id(tid)
    lang = _lang(request.args.get("lang") or tb.get("lang"))
    fmt = request.args.get("fmt", "md")
    ps = tb.get("papers", [])
    if fmt == "md":
        body, mime, ext = table.to_markdown(tb, ps, lang).encode("utf-8"), "text/markdown; charset=utf-8", "md"
    elif fmt == "xlsx":
        body, ext = table.to_xlsx(tb, ps, lang), "xlsx"
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif fmt == "pdf":
        body = _make_pdf(request.host_url.rstrip("/") + f"/api/sci/table/{tid}/print?lang={lang}")
        if body is None:     # no Edge/Chrome to make the file: open the print dialog instead (Save as PDF)
            return Response("<script>parent.sciPdfFallback && parent.sciPdfFallback()</script>", mimetype="text/html")
        mime, ext = "application/pdf", "pdf"
    else:
        abort(400)
    name = _table_name(tb, ext)
    return Response(body, mimetype=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})


# --------------------------------------------------------------------------- explainer videos (step 5a)
def _video_paper(b: dict) -> dict | None:
    """The paper to find videos for: one of the user's papers (pid) or a search result (item)."""
    pid = str(b.get("pid") or "")
    if pid:
        m = _store().get(pid)
        if not m:
            return None
        return {"title": m.get("title", ""), "authors": m.get("authors") or [], "year": m.get("year"),
                "abstract": m.get("abstract", ""), "doi": m.get("doi", ""), "arxiv": m.get("arxiv_id", ""),
                "branches": m.get("branches") or []}
    it = b.get("item") if isinstance(b.get("item"), dict) else None
    if not it or not str(it.get("title") or "").strip():
        return None
    return {"title": str(it.get("title"))[:400], "authors": [str(a)[:120] for a in (it.get("authors") or [])[:8]],
            "year": it.get("year"), "abstract": str(it.get("abstract") or "")[:4000], "doi": str(it.get("doi") or ""),
            "arxiv": str(it.get("arxiv") or ""), "branches": [x for x in (it.get("branches") or [])[:3] if isinstance(x, dict)]}


def _videos_folder() -> Path:
    return _host["cache_dir"] / "sci" / "videos"


def video_events(paper: dict, lang: str, ui: str, fresh: bool):
    ck = search.cache_key(videos.identity(paper), lang)
    if not fresh:
        hit = search.cached(_videos_folder(), ck, max_age=60 * 24 * 3600)
        if hit:
            yield _ev("done", **hit, cached=True)
            return
    yt = _host.get("youtube_search")
    if not yt:
        yield _ev("error", code="key", message="Video search is not available in this build.")
        return
    qs = videos.queries(paper, lang)
    cands, used = [], []
    for k, q in enumerate(qs):
        if k == 1 and videos.enough_on_paper(paper, cands):
            break
        yield _ev("step", step="search", q=q)
        try:
            found = yt(q, 8)
        except Exception as e:  # noqa: BLE001
            code, msg = videos.youtube_problem(e)
            if cands and code == "net":
                break
            yield _ev("error", code=code, message=msg)
            return
        used.append(q)
        cands = videos.dedupe(cands + found)
    if not cands:
        yield _ev("done", videos=[], queries=used, lang=lang, by="", created=qa.now())
        return
    yield _ev("step", step="judge", n=len(cands))
    by = _name(_host["provider"]())
    out = ""
    try:      # the main model: small "fast" models too often answer with nothing usable here
        out = _host["llm"](videos.system_prompt(lang, ui), videos.build_prompt(paper, cands), 1500, json_mode=True)
        picks = videos.parse_picks(out, len(cands))
    except Exception as e:  # noqa: BLE001  (judging is a bonus: fall back to title match)
        _host_log(f"video judging failed: {e}")
        picks, by = videos.fallback_picks(paper, cands, lang), ""
    vids = videos.finish(paper, cands, picks)
    res = {"videos": vids, "queries": used, "lang": lang, "by": by, "created": qa.now(), "checked": len(cands)}
    if not vids:
        # the AI judged none helpful: say so, show the closest titles apart, keep its answer for checking,
        # and do not keep this empty result (a later "Find again" or visit asks again)
        res["near"] = videos.near_misses(paper, cands, set())
        finish_, model = _ai_last()
        _save_debug("videos", out or "", finish_, model)
        yield _ev("done", **res)
        return
    search.store_cache(_videos_folder(), ck, res)
    yield _ev("done", **res)


def _host_log(msg: str) -> None:
    try:
        from flask import current_app
        current_app.logger.warning(msg)
    except Exception:  # noqa: BLE001
        pass


# 5b: video times <-> the paper's sections
def _sec_path(pid: str, vid: str) -> Path:
    return _videos_folder() / "sections" / f"{pid}__{vid}.json"


def _clean_video(v) -> dict | None:
    if not isinstance(v, dict) or not re.fullmatch(r"[\w-]{11}", str(v.get("id") or "")):
        return None
    try:
        secs = int(v.get("seconds") or 0)
    except (TypeError, ValueError):
        secs = 0
    return {"id": v["id"], "title": str(v.get("title") or "")[:300], "channel": str(v.get("channel") or "")[:120],
            "seconds": secs, "duration": str(v.get("duration") or "")[:12], "audio_lang": str(v.get("audio_lang") or "")[:12],
            "kind": v.get("kind") if v.get("kind") in videos.KINDS else "topic"}


def sections_events(pid: str, video: dict, ui: str, fresh: bool):
    path = _sec_path(pid, video["id"])
    if not fresh and path.exists():
        try:
            yield _ev("done", **json.loads(path.read_text(encoding="utf-8")), cached=True)
            return
        except (OSError, ValueError):
            pass
    meta = _store().get(pid)
    if not meta:
        yield _ev("error", code="paper", message="Paper not found.")
        return
    get = _host.get("transcript")
    if not get:
        yield _ev("error", code="na", message="Reading video captions is not available in this build.")
        return
    yield _ev("step", step="listen")
    try:
        segs, tlang = get(video)
    except Exception as e:  # noqa: BLE001
        _host_log(f"transcript failed for {video['id']}: {e}")
        yield _ev("error", code="transcript", message=(
            "Could not get this video's words: it has no usable captions" +
            ("" if _host["cfg"]("GROQ_API_KEY") else ", and listening to the audio needs a free Groq key in Settings") +
            ". Try another video."))
        return
    blocks = _host["transcript_blocks"](segs) if _host.get("transcript_blocks") else []
    if not blocks:
        yield _ev("error", code="transcript", message="This video's captions are empty. Try another video.")
        return
    yield _ev("step", step="sections")
    pages, _ = _passages(pid)
    heads = videos.paper_headings(pages)
    generic = len([h for h in heads if h["level"] == 1]) < 3
    if generic:
        heads = [{"title": g, "page": None, "level": 1} for g in videos.GENERIC]
    text_len = sum(len(b) + 1 for b in blocks)
    use, limit, _note = _roadmap_ai(text_len + 6_000)
    who = _name(use)
    prompt, cut = videos.match_prompt(meta.get("title", ""), heads, blocks, max(limit - 6_000, 8_000))
    yield _ev("step", step="match", by=who)
    system = videos.MATCH_SYSTEM.format(lang="Hindi (Devanagari)" if ui == "hi" else "English")
    secs, summary = None, ""
    for attempt in (1, 2):
        out = {}
        try:
            yield from _write_json(use, system + (roadmap.RETRY_NOTE if attempt == 2 else ""), prompt, out)
            secs, summary = videos.parse_matches(out.get("text", ""), heads, blocks, video["seconds"])
            break
        except Exception as e:  # noqa: BLE001
            if attempt == 2:
                yield _ev("error", code="ai", message=_ai_error(who, e, "the section links"))
                return
            yield _ev("note", text=f"{who} stopped early. Trying once more…")
    res = {"video_id": video["id"], "video_title": video["title"], "sections": secs, "summary": summary,
           "generic": generic, "cut": cut, "transcript": tlang, "by": who, "created": qa.now(),
           "covered": sum(1 for x in secs if x["covered"])}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    yield _ev("done", **res)


@api.post("/videos/sections")
def video_sections():
    b = request.get_json(force=True) or {}
    pid, video = str(b.get("pid") or ""), _clean_video(b.get("video"))
    if not re.fullmatch(r"[0-9a-f]{16}", pid) or not video:
        return jsonify(error="Choose a video of one of your papers."), 400
    ui = "hi" if b.get("ui") == "hi" else "en"
    return _stream(sections_events(pid, video, ui, bool(b.get("fresh"))))


@api.post("/videos")
def videos_find():
    b = request.get_json(force=True) or {}
    paper = _video_paper(b)
    if not paper:
        return jsonify(error="Paper not found."), 404
    lang = b.get("lang") if b.get("lang") in videos.LANGS else "en"
    ui = "hi" if b.get("ui") == "hi" else "en"
    pid = str(b.get("pid") or "")
    return _stream(_with_matched(video_events(paper, lang, ui, bool(b.get("fresh"))), pid))


def _with_matched(gen, pid: str):
    """Adds which videos already have their sections linked to this paper."""
    for line in gen:
        if pid and '"type": "done"' in line[:30]:
            d = json.loads(line)
            d["matched"] = [v["id"] for v in d.get("videos", []) if _sec_path(pid, v["id"]).exists()]
            line = json.dumps(d, ensure_ascii=False) + "\n"
        yield line


# --------------------------------------------------------------------------- compare two papers
def _cmp_path(a: str, b: str) -> Path:
    return _host["cache_dir"] / "sci" / "compare" / f"{a}__{b}.json"


def _compares_of(pid: str) -> list[dict]:
    out = []
    folder = _host["cache_dir"] / "sci" / "compare"
    for f in sorted(folder.glob("*__*.json")) if folder.exists() else []:
        a, _, b = f.stem.partition("__")
        if pid not in (a, b):
            continue
        rm = roadmap.load(f)
        other = _store().get(b if a == pid else a)
        if rm and other:
            out.append({"a": a, "b": b, "other": other["id"], "other_title": other.get("title", ""),
                        "created": rm["info"]["created"], "focus": rm["info"]["focus"], "by": rm["info"]["by"],
                        "counts": rm["info"]["counts"], "unverified": len(rm["info"].get("unverified", [])),
                        "pages_read": rm["info"]["pages_read"], "pages": rm["info"]["pages"],
                        "cut": rm["info"].get("cut", "")})
    return sorted(out, key=lambda x: x["created"], reverse=True)


def compare_events(a: str, b: str, focus: str):
    st = _store()
    ma, mb = st.get(a), st.get(b)
    pa, pb = st.pages(a), st.pages(b)
    for m, pg in ((ma, pa), (mb, pb)):
        if m.get("scanned") or not any(x.strip() for x in pg):
            yield _ev("error", code="scanned", message=f"“{m.get('title','')}” has almost no readable text (it looks scanned), so it cannot be compared yet.")
            return
    yield _ev("step", step="read")
    use, limit, note = _roadmap_ai(sum(len(x) + 30 for x in pa + pb) + 11_000)
    who = _name(use)
    prompt, na, nb = roadmap.build_compare_prompt(ma, pa, mb, pb, focus, max(limit - 11_000, 10_000))
    if note:
        note = note.replace("This paper is too long", "These two papers are too long").replace("only its first pages", "only their first pages")
    yield _ev("step", step="write", by=who, note=note)
    g = {}
    yield from _generate(use, who, roadmap.COMPARE_SYSTEM, prompt, "compare", g, enough=10)
    if "error" in g:
        yield _ev("error", code="ai", message=g["error"])
        return
    yield _ev("step", step="check")
    raw = g["raw"]
    try:
        data, fixes = roadmap.normalise(raw, max(len(pa), len(pb)), compare=(len(pa), len(pb)))
    except Exception:  # noqa: BLE001
        yield _ev("error", code="badjson", message=f"{who} returned a comparison the app could not use. Try again.")
        return
    res = {}
    def run():
        res["v"] = yield from _finish(data, raw, pa + pb, use, who, [na, nb], max(len(pa), len(pb)),
                                      compare=(len(pa), len(pb)), cut=g["cut"])
    yield from run()
    data, more, dropped, missing = res["v"]
    info = roadmap.save(_cmp_path(a, b), data, focus, who, [na, nb], [len(pa), len(pb)],
                        sorted(set(fixes + more)), dropped, missing,
                        extra={"a": a, "b": b, "cut": g["cut"], "model": g.get("model") or ""})
    _remember_focus(focus)
    yield _ev("done", info=info)


@api.post("/compare")
def compare_make():
    b = request.get_json(force=True) or {}
    pa, pb = (b.get("a") or "").strip(), (b.get("b") or "").strip()
    if pa == pb or not _store().get(pa) or not _store().get(pb):
        return jsonify(error="Choose two different papers."), 400
    focus = " ".join((b.get("focus") or "").split())[:400] or roadmap.GENERAL_FOCUS
    return _stream(compare_events(pa, pb, focus))


def _compare_html(a: str, b: str, in_app: bool):
    st = _store()
    rm = roadmap.load(_cmp_path(a, b))
    if not rm or not st.get(a) or not st.get(b):
        abort(404)
    papers_ = {"A": {"id": a, "title": st.get(a).get("title", "")}, "B": {"id": b, "title": st.get(b).get("title", "")}}
    return roadmap.build_html(rm["data"], rm["info"]["focus"], in_app=in_app, theme=request.args.get("theme", "light"),
                              papers=papers_), rm


@bp.get("/compare/<a>/<b>")
def compare_page(a, b):
    page, _ = _compare_html(a, b, True)
    return Response(page, mimetype="text/html")


@api.get("/compare/<a>/<b>/download")
def compare_download(a, b):
    page, rm = _compare_html(a, b, False)
    return Response(page, mimetype="text/html",
                    headers={"Content-Disposition": f'attachment; filename="{rm["data"]["short"].lower()}-comparison.html"'})


@api.delete("/compare/<a>/<b>")
def compare_delete(a, b):
    f = _cmp_path(a, b)
    if f.exists() and re.fullmatch(r"[0-9a-f]{16}", a) and re.fullmatch(r"[0-9a-f]{16}", b):
        f.unlink()
        return jsonify(ok=True)
    return jsonify(error="Comparison not found."), 404


@api.delete("/papers/<pid>")
def paper_delete(pid):
    if not _store().get(pid):
        return jsonify(error="Paper not found."), 404
    _store().delete(pid)
    _lib().forget(pid)
    folder = _host["cache_dir"] / "sci" / "compare"
    for f in folder.glob(f"*{pid}*.json") if folder.exists() else []:
        f.unlink(missing_ok=True)
    return jsonify(ok=True)


# --------------------------------------------------------------------------- research library (step 6)
def _lib() -> "library.Library":
    if "lib" not in _host:
        _host["lib"] = library.Library(_host["cache_dir"] / "sci" / "library.json")
    return _host["lib"]


def _lib_state() -> dict:
    d = _lib().data()
    ids = {p["id"] for p in _store().list()}
    entries = {pid: {**library.Library.blank(), **e} for pid, e in d["papers"].items() if pid in ids}
    counts = {pr["id"]: sum(1 for e in entries.values() if pr["id"] in e["projects"]) for pr in d["projects"]}
    return {"projects": [{**pr, "n": counts.get(pr["id"], 0)} for pr in d["projects"]], "entries": entries,
            "tags": _lib().tags(), "statuses": list(library.STATUSES)}


@api.get("/library")
def library_get():
    return jsonify(_lib_state())


@api.post("/library/projects")
def library_project_add():
    b = request.get_json(force=True) or {}
    try:
        pr = _lib().add_project(b.get("name", ""), b.get("description", ""))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    ids = [x for x in (b.get("papers") or []) if isinstance(x, str) and _store().get(x)]
    for pid in ids:
        _lib().update(pid, add_projects=[pr["id"]])
    return jsonify(project=pr, **_lib_state())


@api.patch("/library/projects/<prid>")
def library_project_edit(prid):
    b = request.get_json(force=True) or {}
    try:
        _lib().edit_project(prid, b.get("name"), b.get("description"))
    except KeyError:
        return jsonify(error="Project not found."), 404
    except ValueError as e:
        return jsonify(error=str(e)), 400
    return jsonify(_lib_state())


@api.delete("/library/projects/<prid>")
def library_project_delete(prid):
    if not _lib().delete_project(prid):
        return jsonify(error="Project not found."), 404
    import shutil
    if re.fullmatch(r"[0-9a-f]{10}", prid):
        shutil.rmtree(_proj_dir(prid), ignore_errors=True)
    return jsonify(_lib_state())


def _lib_changes(b: dict) -> dict:
    ch = {}
    for k in ("status", "projects", "tags", "note"):
        if k in b:
            ch[k] = b[k]
    for k in ("add_projects", "remove_projects", "add_tags", "remove_tags"):
        if isinstance(b.get(k), list):
            ch[k] = [str(x) for x in b[k]][:50]
    if "tags" in ch and not isinstance(ch["tags"], list):
        ch.pop("tags")
    if "projects" in ch and not isinstance(ch["projects"], list):
        ch.pop("projects")
    return ch


@api.post("/library/papers/<pid>")
def library_paper(pid):
    if not _store().get(pid):
        return jsonify(error="Paper not found."), 404
    try:
        e = _lib().update(pid, **_lib_changes(request.get_json(force=True) or {}))
    except ValueError as ex:
        return jsonify(error=str(ex)), 400
    return jsonify(entry=e, tags=_lib().tags())


@api.post("/library/bulk")
def library_bulk():
    b = request.get_json(force=True) or {}
    ids = [x for x in (b.get("ids") or []) if isinstance(x, str) and _store().get(x)][:500]
    ch = _lib_changes(b)
    ch.pop("note", None)
    try:
        for pid in ids:
            _lib().update(pid, **ch)
    except ValueError as ex:
        return jsonify(error=str(ex)), 400
    return jsonify(changed=len(ids), **_lib_state())


def _bib_fetch(meta: dict) -> str:
    """Crossref's entry for a DOI, cached on the paper (an empty answer is remembered for a week)."""
    st = _store()
    if meta.get("bib_src"):
        return meta["bib_src"]
    tried = float(meta.get("bib_tried") or 0)
    if tried and time.time() - tried < 7 * 24 * 3600:
        return ""
    text = library.crossref_bibtex(meta.get("doi", ""), _host["cfg"]("UNPAYWALL_EMAIL") or "")
    if text is None:                 # offline / server trouble: build it this time, ask again next time
        return ""
    st.update(meta["id"], bib_src=text, bib_tried=time.time())
    return text


def _bib_select(args) -> tuple[list[dict], str]:
    st = _store()
    allp = st.list()
    if args.get("ids"):
        want = [x for x in args.get("ids", "").split(",") if x]
        metas = [p for x in want for p in allp if p["id"] == x]
        return metas, "selected"
    if args.get("project"):
        d = _lib().data()
        pr = next((x for x in d["projects"] if x["id"] == args["project"]), None)
        if not pr:
            abort(404)
        metas = [p for p in allp if args["project"] in d["papers"].get(p["id"], {}).get("projects", [])]
        return metas, re.sub(r"[^a-z0-9]+", "-", pr["name"].lower()).strip("-") or "project"
    return allp, "all-papers"


@api.get("/library/bibtex")
def library_bibtex():
    metas, name = _bib_select(request.args)
    if not metas:
        return jsonify(error="No papers to export."), 400
    text, counts = library.bibtex_for(metas, _bib_fetch)
    if request.args.get("view"):
        return jsonify(bibtex=text, counts=counts, n=len(metas))
    return Response(text, mimetype="application/x-bibtex; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}.bib"'})


# --------------------------------------------------------------------------- project tools (Phase 2)
def _proj_dir(prid: str) -> Path:
    return _host["cache_dir"] / "sci" / "projects" / prid


def _project(prid: str):
    d = _lib().data()
    pr = next((x for x in d["projects"] if x["id"] == prid), None)
    if not pr:
        return None, []
    st = _store()
    metas = [p for p in st.list() if prid in d["papers"].get(p["id"], {}).get("projects", [])]
    return pr, metas


def _notes_md(pid: str) -> str:
    folder = _store().folder(pid)
    for lang in ("en", "hinglish", "hi"):
        n = qa.load_json(qa.notes_path(folder, lang))
        if n and n.get("md"):
            return n["md"]
    return ""


def _gap_inputs(metas: list[dict]) -> list[dict]:
    out = []
    for m in metas:
        pages, ps = _passages(m["id"])
        rm = roadmap.load(_store().folder(m["id"]))
        flags = []
        if rm:
            flags = [f for f in rm["data"].get("flags", []) if f.get("kind") in ("opportunity", "missing", "contradiction", "reference")]
        out.append({"pid": m["id"], "title": m.get("title") or "Untitled", "year": m.get("year"), "authors": m.get("authors") or [],
                    "flags": flags, "limits": gaps.notes_limits(_notes_md(m["id"])), "passages": gaps.evidence_passages(ps),
                    "pages": len(pages), "has_roadmap": bool(rm), "has_notes": bool(_notes_md(m["id"]))})
    return out


def gap_events(prid: str, focus: str, lang: str):
    pr, metas = _project(prid)
    if not pr:
        yield _ev("error", message="Project not found.")
        return
    metas = [m for m in metas if not m.get("scanned")][:30]
    if not metas:
        yield _ev("error", message="This project has no readable papers yet. Add papers to it first.")
        return
    yield _ev("step", step="gather", n=len(metas))
    papers_ = _gap_inputs(metas)
    prompt_len = sum(len(gaps.paper_block(i, p, 4500)) for i, p in enumerate(papers_, 1))
    use, limit, note = _roadmap_ai(prompt_len + 4_000)
    who = _name(use)
    yield _ev("step", step="think", by=who, note=note.replace("This paper is", "These papers are").replace("the roadmap", "the gaps"))
    prompt = gaps.build_prompt(papers_, limit)
    system = gaps.system_prompt(lang, focus)
    raw = None
    for attempt in (1, 2):
        out = {}
        try:
            yield from _write_json(use, system + (roadmap.RETRY_NOTE if attempt == 2 else ""), prompt, out)
        except Exception as e:  # noqa: BLE001
            yield _ev("error", message=_ai_error(who, e, "the research gaps"))
            return
        raw, _cut = gaps.salvage(out.get("text", ""))
        if isinstance(raw, dict) and raw.get("questions"):
            break
        finish, model = _ai_last()
        _save_debug("gaps", out.get("text", ""), finish, model)
        raw = None
        if attempt == 1:
            yield _ev("note", text=f"{who} stopped early. Trying once more…")
    if raw is None:
        yield _ev("error", message=f"{who} could not write the research questions twice in a row. Try again in a few minutes.")
        return
    yield _ev("step", step="check")
    res, dropped = gaps.normalise(raw, papers_)
    if not res["questions"]:
        yield _ev("error", message="The AI's questions did not cite the papers properly, so none were kept. Try again.")
        return
    res.update(project=pr["name"], focus=focus, lang=lang, by=who, created=qa.now(), dropped=dropped,
               papers=[{"pid": p["pid"], "title": p["title"], "year": p["year"], "has_roadmap": p["has_roadmap"],
                        "has_notes": p["has_notes"]} for p in papers_])
    res["markdown"] = gaps.to_markdown(res, res["papers"])
    folder = _proj_dir(prid)
    folder.mkdir(parents=True, exist_ok=True)
    qa.save_json(folder / "gaps.json", res)
    yield _ev("done", gaps=res)


@api.get("/library/projects/<prid>/gaps")
def project_gaps_get(prid):
    return jsonify(gaps=qa.load_json(_proj_dir(prid) / "gaps.json") if re.fullmatch(r"[0-9a-f]{10}", prid) else None)


@api.get("/library/projects/<prid>/gaps/download")
def project_gaps_download(prid):
    g = qa.load_json(_proj_dir(prid) / "gaps.json") if re.fullmatch(r"[0-9a-f]{10}", prid) else None
    if not g:
        abort(404)
    stem = "research-gaps-" + (re.sub(r"[^a-z0-9]+", "-", g.get("project", "").lower()).strip("-") or "project")
    return Response(g["markdown"], mimetype="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{stem}.md"'})


@api.post("/library/projects/<prid>/gaps")
def project_gaps_run(prid):
    b = request.get_json(force=True) or {}
    return _stream(gap_events(prid, " ".join(str(b.get("focus") or "").split())[:300], _lang(b.get("lang"))))


def _collect_text(use, system, prompt, out, max_tokens=8000):
    """Stream a plain-text AI answer, yielding progress events; the text ends up in out['text']."""
    buf, n, last = [], 0, time.time()
    for c in _host["llm_stream"](system, prompt, max_tokens=max_tokens, use=use):
        if isinstance(c, dict):
            if c.get("switch"):
                yield _ev("note", text=c["switch"])
            continue
        buf.append(c)
        n += len(c)
        if time.time() - last > 0.8:
            last = time.time()
            yield _ev("progress", chars=n)
    out["text"] = "".join(buf)


def _verify_ref(meta: dict) -> dict:
    chk = meta.get("ref_check") or {}
    if chk.get("state") in ("ok", "mismatch", "notfound", "none") and time.time() - float(chk.get("at") or 0) < 30 * 24 * 3600:
        return chk
    v = relwork.verify(meta, _email())
    v["at"] = time.time()
    if v["state"] != "unchecked":
        _store().update(meta["id"], ref_check=v)
    return v


def relwork_events(prid: str, topic: str, length: str, lang: str):
    pr, metas = _project(prid)
    if not pr:
        yield _ev("error", message="Project not found.")
        return
    metas = [m for m in metas if not m.get("scanned")][:30]
    if not metas:
        yield _ev("error", message="This project has no papers yet. Add papers to it first.")
        return
    yield _ev("step", step="gather", n=len(metas))
    lib = _lib()
    extras = {m["id"]: {"tldr": m.get("tldr", ""), "notes": relwork.notes_digest(_notes_md(m["id"])),
                        "note": lib.entry(m["id"]).get("note", "")} for m in metas}
    entries = relwork.paper_entries(metas, extras)
    by_key = {e["key"]: e["meta"] for e in entries}
    use, limit, note = _roadmap_ai(sum(len(relwork.build_prompt([e], "", 10**6)) for e in entries) + 4_000)
    who = _name(use)
    yield _ev("step", step="write", by=who, note=note.replace("This paper is", "These papers are").replace("the roadmap", "the draft"))
    out = {}
    try:
        yield from _collect_text(use, relwork.system_prompt(length, lang, topic), relwork.build_prompt(entries, topic, limit), out)
    except Exception as e:  # noqa: BLE001
        yield _ev("error", message=_ai_error(who, e, "the related-work draft"))
        return
    md, order, removed = relwork.clean_citations(out.get("text", ""), set(by_key))
    if len(md) < 200 or not order:
        finish, model = _ai_last()
        _save_debug("relwork", out.get("text", ""), finish, model)
        yield _ev("error", message=f"{who} did not write a usable draft (too short or without citations). Try again.")
        return
    yield _ev("step", step="check")
    texts = {k: " ".join(_store().pages(by_key[k]["id"])) for k in order}
    flags = relwork.check_numbers(md, texts)
    checks = {}
    for k in order:
        checks[k] = {x: y for x, y in _verify_ref(by_key[k]).items() if x != "at"}
    res = {"md": md, "order": order, "keys": {k: by_key[k]["id"] for k in by_key}, "checks": checks, "flags": flags,
           "removed": removed, "uncited": [k for k in by_key if k not in order], "topic": topic, "length": length,
           "lang": lang, "by": who, "created": qa.now(), "project": pr["name"]}
    folder = _proj_dir(prid)
    folder.mkdir(parents=True, exist_ok=True)
    qa.save_json(folder / "relwork.json", res)
    yield _ev("done", relwork=_relwork_view(res))


def _relwork_view(res: dict) -> dict:
    """The saved draft with its text in every citation style and its reference lists, from current paper details."""
    st = _store()
    by_key = {k: st.get(pid) for k, pid in res["keys"].items()}
    gone = [k for k in res["order"] if not by_key.get(k)]
    if gone:                                   # a cited paper was deleted since: keep its key readable
        for k in gone:
            by_key[k] = {"title": f"[removed paper: {k}]", "authors": [], "year": ""}
    view = dict(res)
    view["text"] = {s: relwork.render(res["md"], res["order"], by_key, s) for s in ("numeric", "author-year", "latex")}
    view["refs"] = {s: relwork.references(res["order"], by_key, s) for s in ("numeric", "author-year")}
    view["papers"] = {k: {"pid": res["keys"][k], "title": by_key[k].get("title", ""), "year": by_key[k].get("year")} for k in res["order"]}
    view["uncited_titles"] = [by_key[k].get("title", "") for k in res.get("uncited", []) if by_key.get(k)]
    return view


@api.get("/library/projects/<prid>/relwork")
def project_relwork_get(prid):
    res = qa.load_json(_proj_dir(prid) / "relwork.json") if re.fullmatch(r"[0-9a-f]{10}", prid) else None
    return jsonify(relwork=_relwork_view(res) if res else None)


@api.post("/library/projects/<prid>/relwork")
def project_relwork_run(prid):
    b = request.get_json(force=True) or {}
    length = b.get("length") if b.get("length") in relwork.LENGTHS else "medium"
    lang = "hi" if b.get("lang") == "hi" else "en"
    return _stream(relwork_events(prid, " ".join(str(b.get("topic") or "").split())[:600], length, lang))


def _md_to_tex(md: str) -> str:
    t = md
    t = re.sub(r"^###\s*(.+)$", r"\\subsection*{\1}", t, flags=re.M)
    t = re.sub(r"^##\s*(.+)$", r"\\subsection*{\1}", t, flags=re.M)
    t = re.sub(r"\*\*(.+?)\*\*", r"\\textbf{\1}", t)
    t = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"\\emph{\1}", t)
    t = re.sub(r"(?<![\\])([&%#_])", r"\\\1", t)
    return t


@api.get("/library/projects/<prid>/relwork/download")
def project_relwork_download(prid):
    res = qa.load_json(_proj_dir(prid) / "relwork.json") if re.fullmatch(r"[0-9a-f]{10}", prid) else None
    if not res:
        abort(404)
    v = _relwork_view(res)
    style = request.args.get("style") if request.args.get("style") in ("numeric", "author-year") else "numeric"
    fmt = request.args.get("fmt", "md")
    stem = "related-work-" + (re.sub(r"[^a-z0-9]+", "-", res.get("project", "").lower()).strip("-") or "project")
    if fmt == "md":
        body = f"## Related work\n\n{v['text'][style]}\n\n### References\n\n" + "\n\n".join(v["refs"][style]) + "\n"
        return Response(body, mimetype="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{stem}.md"'})
    if fmt == "tex":
        body = ("% Related work drafted with ekagra. Scientific from your library. Check every sentence before use.\n"
                "\\section{Related Work}\n\n" + _md_to_tex(v["text"]["latex"]) + "\n\n% \\bibliography{" + stem + "}\n")
        return Response(body, mimetype="application/x-tex; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{stem}.tex"'})
    if fmt == "bib":
        st = _store()
        metas, keys = [], []
        for k in res["order"]:
            m = st.get(res["keys"][k])
            if m:
                metas.append(m)
                keys.append(k)
        text, _c = library.bibtex_for(metas, _bib_fetch, keys)
        return Response(text, mimetype="application/x-bibtex; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{stem}.bib"'})
    abort(400)


def _book_html(prid: str, args) -> str:
    pr, metas = _project(prid)
    if not pr:
        abort(404)
    lib = _lib()
    items = []
    for m in sorted(metas, key=lambda x: ((x.get("year") or 0), x.get("title") or "")):
        items.append({"meta": m, "entry": lib.entry(m["id"]), "notes_md": _notes_md(m["id"]),
                      "roadmap": roadmap.load(_store().folder(m["id"]))})
    folder = _proj_dir(prid)
    g = qa.load_json(folder / "gaps.json")
    r = qa.load_json(folder / "relwork.json")
    opts = book.opts_from(args)
    opts["date"] = datetime.now().strftime("%d %B %Y")
    return book.build_html(pr, items, opts, g, _relwork_view(r) if r else None, lang="hi" if args.get("lang") == "hi" else "en")


@api.get("/library/projects/<prid>/book")
def project_book_page(prid):
    return Response(_book_html(prid, request.args), mimetype="text/html")


@api.get("/library/projects/<prid>/book/download")
def project_book_download(prid):
    pr, metas = _project(prid)
    if not pr:
        abort(404)
    stem = re.sub(r"[^a-z0-9]+", "-", pr["name"].lower()).strip("-") or "project"
    fmt = request.args.get("fmt", "pdf")
    if fmt == "bib":
        text, _c = library.bibtex_for(metas, _bib_fetch)
        return Response(text, mimetype="application/x-bibtex; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{stem}.bib"'})
    if fmt == "html":
        return Response(_book_html(prid, request.args), mimetype="text/html",
                        headers={"Content-Disposition": f'attachment; filename="{stem}-compendium.html"'})
    if fmt == "pdf":
        q = "&".join(f"{k}={v}" for k, v in request.args.items() if k != "fmt" and re.fullmatch(r"\w+", k) and re.fullmatch(r"[\w-]*", v))
        data = _make_pdf(request.host_url.rstrip("/") + f"/api/sci/library/projects/{prid}/book?{q}")
        if data is None:
            return Response("<script>parent.sciBookFallback && parent.sciBookFallback()</script>", mimetype="text/html")
        return Response(data, mimetype="application/pdf", headers={"Content-Disposition": f'attachment; filename="{stem}-compendium.pdf"'})
    abort(400)


# --------------------------------------------------------------------------- Overleaf: a ready-to-compile project
MAIN_TEX = r"""%% Made with ekagra. Scientific for the project "%(name)s" (%(date)s).
%% Upload this folder to Overleaf (New Project -> Upload Project) or open it there directly; it compiles as is.
\documentclass[11pt]{article}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage[margin=2.5cm]{geometry}
\usepackage{amsmath,amssymb}
\usepackage[%(natopt)s]{natbib}
\usepackage[hidelinks]{hyperref}

\title{%(title)s}
\author{Your name}
\date{\today}

\begin{document}
\maketitle

%(body)s

\bibliographystyle{plainnat}
\bibliography{references}
\end{document}
"""


def _tex_safe(s: str) -> str:
    return re.sub(r"([&%#_$])", r"\\\1", s or "")


def _overleaf_files(prid: str, style: str) -> tuple[dict, str]:
    """{file name: text} for a compilable Overleaf project, and its folder name."""
    pr, metas = _project(prid)
    if not pr:
        abort(404)
    stem = re.sub(r"[^a-z0-9]+", "-", pr["name"].lower()).strip("-") or "project"
    res = qa.load_json(_proj_dir(prid) / "relwork.json")
    files = {}
    if res:
        v = _relwork_view(res)
        tex = _md_to_tex(v["text"]["latex"])
        if style == "author-year":
            tex = tex.replace("\\cite{", "\\citep{")
        files["related-work.tex"] = "% Related work drafted with ekagra. Scientific. Check every sentence before use.\n\\section{Related Work}\n\n" + tex + "\n"
        st = _store()
        cited, keys = [], []
        for k in res["order"]:
            m = st.get(res["keys"][k])
            if m:
                cited.append(m)
                keys.append(k)
        rest = [m for m in metas if m["id"] not in {x["id"] for x in cited}]
        bib1, _ = library.bibtex_for(cited, _bib_fetch, keys)
        rest_keys = [k for k in library.unique_keys(keys + [library.cite_key(m) for m in rest])][len(keys):]
        bib2, _ = library.bibtex_for(rest, _bib_fetch, rest_keys) if rest else ("", None)
        files["references.bib"] = bib1 + ("\n% Other papers in the project (not cited above)\n" + bib2.split("\n", 2)[-1] if rest else "")
        body = "\\input{related-work}"
    else:
        bib, _ = library.bibtex_for(metas, _bib_fetch)
        files["references.bib"] = bib
        body = ("% No related-work draft yet: every paper in the project is listed below.\n"
                "% Write your text here and cite with \\cite{key} (keys are in references.bib).\n\\nocite{*}")
    files["main.tex"] = MAIN_TEX % {"name": _tex_safe(pr["name"]), "date": datetime.now().strftime("%d %b %Y"),
                                    "natopt": "round,authoryear" if style == "author-year" else "numbers,square",
                                    "title": _tex_safe(pr["name"]), "body": body}
    return files, stem


def _overleaf_zip(prid: str, style: str) -> tuple[bytes, str]:
    import io
    import zipfile
    files, stem = _overleaf_files(prid, style)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buf.getvalue(), stem


def _style(args) -> str:
    return "author-year" if args.get("style") == "author-year" else "numeric"


@api.get("/library/projects/<prid>/overleaf.zip")
def project_overleaf_zip(prid):
    data, stem = _overleaf_zip(prid, _style(request.args))
    return Response(data, mimetype="application/zip", headers={"Content-Disposition": f'attachment; filename="{stem}-overleaf.zip"'})


@api.get("/library/projects/<prid>/overleaf/open")
def project_overleaf_open_page(prid):
    """A page for the user's own browser that sends the project to Overleaf ("Open in Overleaf" API: a form
    POST of the zip as a base64 data URL). Overleaf creates the project in whatever account is signed in there."""
    import base64
    data, stem = _overleaf_zip(prid, _style(request.args))
    uri = "data:application/zip;base64," + base64.b64encode(data).decode()
    return Response(f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Opening in Overleaf…</title>
<style>body{{font:16px system-ui,Segoe UI,sans-serif;display:grid;place-items:center;height:90vh;color:#10233f}}
button{{font:inherit;padding:10px 18px;border-radius:8px;border:0;background:#138a07;color:#fff;cursor:pointer}}</style></head>
<body><form id="f" action="https://www.overleaf.com/docs" method="post">
<input type="hidden" name="snip_uri" value="{uri}"><input type="hidden" name="engine" value="pdflatex">
<input type="hidden" name="visual_editor" value="false">
<p>Sending <b>{html_escape(stem)}</b> to Overleaf… If nothing happens, press the button.</p>
<p><button type="submit">Open in Overleaf</button></p></form>
<script>setTimeout(function(){{document.getElementById('f').submit();}}, 400);</script></body></html>""", mimetype="text/html")


@api.post("/library/projects/<prid>/overleaf/open")
def project_overleaf_open(prid):
    """Opens the send-to-Overleaf page in the computer's default browser (where the user is signed in to Overleaf)."""
    import webbrowser
    pr, _m = _project(prid)
    if not pr:
        return jsonify(error="Project not found."), 404
    url = request.host_url.rstrip("/") + f"/api/sci/library/projects/{prid}/overleaf/open?style={_style(request.get_json(silent=True) or {})}"
    try:
        ok = webbrowser.open(url)
    except Exception:  # noqa: BLE001
        ok = False
    return jsonify(ok=bool(ok), url=url)


# --------------------------------------------------------------------------- Zotero import
_IMPORTS: dict[str, dict] = {}


@api.post("/import/parse")
def import_parse():
    f = request.files.get("file")
    if not f:
        return jsonify(error="No file received."), 400
    data = f.read(papers.MAX_PDF_BYTES + 1)
    if len(data) > papers.MAX_PDF_BYTES:
        return jsonify(error="This file is larger than 80 MB. Export without files, or zip a smaller collection."), 400
    try:
        entries, members = zotero.parse_upload(f.filename or "", data)
    except zotero.ImportError_ as e:
        return jsonify(error=str(e)), 400
    st = _store()
    rows = []
    for i, e in enumerate(entries):
        have = (st.find_doi(e["doi"]) if e["doi"] else None) or (st.find_arxiv(e["arxiv"]) if e["arxiv"] else None)
        has_file = any(zotero.read_attachment(x, members) is not None for x in e["files"][:3])
        src = "file" if has_file else "arxiv" if e["arxiv"] else "doi" if e["doi"] else "none"
        rows.append({"i": i, "title": e["title"], "authors": e["authors"][:4], "n_authors": len(e["authors"]), "year": e["year"],
                     "venue": e["venue"], "doi": e["doi"], "arxiv": e["arxiv"], "tags": e["tags"], "note": bool(e["note"]),
                     "src": src, "have": have["id"] if have else ""})
    for k in [k for k, v in _IMPORTS.items() if time.time() - v["at"] > 3600]:
        _IMPORTS.pop(k, None)
    tok = __import__("secrets").token_hex(8)
    _IMPORTS[tok] = {"entries": entries, "members": members, "at": time.time()}
    stem = re.sub(r"\.(bib|ris|json|zip)$", "", f.filename or "", flags=re.I).strip() or "Zotero"
    return jsonify(token=tok, rows=rows, name=f"Zotero: {stem}"[:80])


def import_events(tok: str, picks: list[int], project: str, use_tags: bool, use_notes: bool, online: bool):
    job = _IMPORTS.get(tok)
    if not job:
        yield _ev("error", message="This import has expired. Choose the file again.")
        return
    st, lib, email = _store(), _lib(), _email()
    prid = ""
    if project:
        d = lib.data()
        pr = next((x for x in d["projects"] if x["name"].lower() == project.lower()), None)
        prid = pr["id"] if pr else lib.add_project(project, "Imported from Zotero")["id"]
    counts = {"added": 0, "exists": 0, "skipped": 0, "failed": 0}
    for i in picks:
        if not 0 <= i < len(job["entries"]):
            continue
        e = job["entries"][i]
        yield _ev("item", i=i, state="working")
        have = (st.find_doi(e["doi"]) if e["doi"] else None) or (st.find_arxiv(e["arxiv"]) if e["arxiv"] else None)
        paper, msg = None, ""
        if have:
            paper, state = have, "exists"
        else:
            pdf = next((b for b in (zotero.read_attachment(x, job["members"]) for x in e["files"]) if b), None)
            gen = None
            if pdf:
                gen = papers.upload_events(st, pdf, (re.sub(r"[^A-Za-z0-9 _.-]", "", e["title"])[:80] or "paper") + ".pdf", email)
            elif e["arxiv"]:
                gen = papers.arxiv_events(st, e["arxiv"], email)
            elif online and e["doi"]:
                gen = papers.link_events(st, {"doi": e["doi"], "title": e["title"], "authors": e["authors"], "year": e["year"],
                                              "venue": e["venue"], "abstract": e["abstract"], "url": e["url"]}, email)
            if gen is None:
                state, msg = "skipped", ("No PDF in Zotero for this item." + ("" if online or not e["doi"] else " Tick “find free PDFs online” to look for one."))
            else:
                state = "failed"
                for line in gen:
                    ev = json.loads(line)
                    if ev["type"] == "done":
                        paper, state = ev["paper"], ("exists" if ev["paper"].get("existed") else "added")
                    elif ev["type"] == "error":
                        msg = ev.get("message", "")
                if paper and state == "added":
                    upd = {k: e[k] for k in ("title", "authors", "year", "venue", "abstract", "url") if e.get(k)}
                    if e["doi"] and not paper.get("doi"):
                        upd["doi"] = e["doi"]
                    upd["meta_from"] = "Zotero"
                    st.update(paper["id"], **upd)
        if paper:
            change = {}
            if prid:
                change["add_projects"] = [prid]
            if use_tags and e["tags"]:
                change["add_tags"] = e["tags"]
            if use_notes and e["note"]:
                old = lib.entry(paper["id"]).get("note", "")
                if e["note"] not in old:
                    change["note"] = (old + "\n\n" if old else "") + e["note"]
            if change:
                lib.update(paper["id"], **change)
        counts[state] += 1
        yield _ev("item", i=i, state=state, pid=paper["id"] if paper else "", msg=msg)
    yield _ev("done", project=prid, **counts)


@api.post("/import/run")
def import_run():
    b = request.get_json(force=True) or {}
    picks = [int(x) for x in (b.get("picks") or []) if isinstance(x, int) or str(x).isdigit()][:1000]
    project = " ".join(str(b.get("project") or "").split())[:80]
    return _stream(import_events(str(b.get("token") or ""), picks, project, bool(b.get("tags", True)),
                                 bool(b.get("notes", True)), bool(b.get("online", True))))


def init_app(app, *, cfg, save_env, version, remember_mode, cache_dir, llm, busy_msg, provider,
             llm_stream, char_budget, has_key, ai_last=None, youtube_search=None, transcript=None,
             transcript_blocks=None):
    """Called once by app.py. The host passes its helpers in (settings, the AI call with its
    provider fallback, busy messages), so this module never imports app.py (which may be running
    as __main__)."""
    _host.update(cfg=cfg, save_env=save_env, version=version, remember_mode=remember_mode,
                 store=papers.Store(cache_dir), cache_dir=Path(cache_dir),
                 llm=llm, busy_msg=busy_msg, provider=provider,
                 llm_stream=llm_stream, char_budget=char_budget, has_key=has_key, ai_last=ai_last,
                 youtube_search=youtube_search, transcript=transcript, transcript_blocks=transcript_blocks)
    app.config.setdefault("MAX_CONTENT_LENGTH", papers.MAX_PDF_BYTES + 1024 * 1024)
    app.register_blueprint(bp)
    app.register_blueprint(api)
