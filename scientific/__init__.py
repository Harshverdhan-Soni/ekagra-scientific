"""ekagra. Scientific: the research-paper mode of ekagra.

A Flask blueprint that plugs into ekagra's server (app.py). It shares ekagra's
.env, AI providers, Settings, interface language and theme; it adds only what
is specific to research papers. Pages live under /scientific/, APIs under /api/sci/.
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from flask import Blueprint, Response, abort, jsonify, render_template, request, send_file, stream_with_context

from . import papers, roadmap

SCI_VERSION = "0.5"

# Scientific-only settings (stored in the same .env as ekagra's).
SECRET_KEYS = {"SEMANTIC_SCHOLAR_API_KEY"}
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


def _ai_error(who: str, e: Exception) -> str:
    t = str(e)
    if any(k in t.lower() for k in ("429", "quota", "busy", "overloaded", "rate", "limit", "unavailable")):
        return f"{who}'s free servers are busy or at their limit right now. Try again in a minute."
    if "401" in t or "403" in t or "api key" in t.lower():
        return f"{who} rejected the API key. Check it in Settings (⚙)."
    return f"{who} could not write the roadmap ({t[:160]}). Try again."


def roadmap_events(pid: str, focus: str):
    ev = lambda kind, **d: json.dumps({"type": kind, **d}, ensure_ascii=False) + "\n"  # noqa: E731
    st = _store()
    meta, pages = st.get(pid), st.pages(pid)
    if meta.get("scanned") or not any(p.strip() for p in pages):
        yield ev("error", code="scanned", message="This PDF has almost no readable text (it looks scanned), so a roadmap cannot be made yet.")
        return
    yield ev("step", step="read")
    total_chars = sum(len(p) + 20 for p in pages)
    use, limit, note = _roadmap_ai(total_chars + 9_000)
    who = _name(use)
    prompt, pages_read = roadmap.build_prompt(meta, pages, focus, max(limit - 9_000, 8_000))
    yield ev("step", step="write", by=who, note=note)
    buf, n, last = [], 0, time.time()
    try:
        for c in _host["llm_stream"](roadmap.SYSTEM, prompt, max_tokens=32_000, use=use, json_mode=True):
            if isinstance(c, dict):
                if c.get("switch"):
                    yield ev("note", text=c["switch"])
                continue
            buf.append(c)
            n += len(c)
            if time.time() - last > 0.8:
                last = time.time()
                yield ev("progress", chars=n)
    except Exception as e:  # noqa: BLE001
        yield ev("error", code="ai", message=_ai_error(who, e))
        return
    yield ev("step", step="check")
    try:
        data, fixes = roadmap.normalise(roadmap.parse_json("".join(buf)), len(pages))
    except Exception:  # noqa: BLE001
        yield ev("error", code="badjson",
                 message=f"{who} returned a roadmap the app could not read (it may have been cut off). Try again.")
        return
    dropped, missing = roadmap.check_numbers(data, pages)
    roadmap.add_app_flags(data, dropped, missing, pages_read, len(pages))
    info = roadmap.save(st.folder(pid), data, focus, who, pages_read, len(pages), fixes, dropped, missing)
    st.update(pid, roadmap=info["created"])
    _remember_focus(focus)
    yield ev("done", info=info)


@api.get("/papers/<pid>/roadmap")
def roadmap_get(pid):
    if not _store().get(pid):
        return jsonify(error="Paper not found."), 404
    rm = roadmap.load(_store().folder(pid))
    return jsonify(roadmap=rm["info"] if rm else None, focuses=_load_prefs().get("focuses", []),
                   general=roadmap.GENERAL_FOCUS)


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


@api.delete("/papers/<pid>")
def paper_delete(pid):
    if not _store().get(pid):
        return jsonify(error="Paper not found."), 404
    _store().delete(pid)
    return jsonify(ok=True)


def init_app(app, *, cfg, save_env, version, remember_mode, cache_dir, llm, busy_msg, provider,
             llm_stream, char_budget, has_key):
    """Called once by app.py. The host passes its helpers in (settings, the AI call with its
    provider fallback, busy messages), so this module never imports app.py (which may be running
    as __main__)."""
    _host.update(cfg=cfg, save_env=save_env, version=version, remember_mode=remember_mode,
                 store=papers.Store(cache_dir), cache_dir=Path(cache_dir),
                 llm=llm, busy_msg=busy_msg, provider=provider,
                 llm_stream=llm_stream, char_budget=char_budget, has_key=has_key)
    app.config.setdefault("MAX_CONTENT_LENGTH", papers.MAX_PDF_BYTES + 1024 * 1024)
    app.register_blueprint(bp)
    app.register_blueprint(api)
