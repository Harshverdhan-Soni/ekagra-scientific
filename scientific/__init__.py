"""ekagra. Scientific: the research-paper mode of ekagra.

A Flask blueprint that plugs into ekagra's server (app.py). It shares ekagra's
.env, AI providers, Settings, interface language and theme; it adds only what
is specific to research papers. Pages live under /scientific/, APIs under /api/sci/.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from flask import Blueprint, Response, abort, jsonify, render_template, request, send_file, stream_with_context

from . import papers

SCI_VERSION = "0.3"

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
    p = _store().get(pid)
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


@api.delete("/papers/<pid>")
def paper_delete(pid):
    if not _store().get(pid):
        return jsonify(error="Paper not found."), 404
    _store().delete(pid)
    return jsonify(ok=True)


def init_app(app, *, cfg, save_env, version, remember_mode, cache_dir):
    """Called once by app.py. The host passes its helpers in, so this module
    never imports app.py (which may be running as __main__)."""
    _host.update(cfg=cfg, save_env=save_env, version=version, remember_mode=remember_mode,
                 store=papers.Store(cache_dir))
    app.config.setdefault("MAX_CONTENT_LENGTH", papers.MAX_PDF_BYTES + 1024 * 1024)
    app.register_blueprint(bp)
    app.register_blueprint(api)
