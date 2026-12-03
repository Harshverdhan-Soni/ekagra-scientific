"""ekagra. Scientific: the research-paper mode of ekagra.

A Flask blueprint that plugs into ekagra's server (app.py). It shares ekagra's
.env, AI providers, Settings, interface language and theme; it adds only what
is specific to research papers. Pages live under /scientific/, APIs under /api/sci/.
"""
from __future__ import annotations

from datetime import datetime

from flask import Blueprint, jsonify, render_template, request

SCI_VERSION = "0.2"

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

_host = {}   # filled by init_app: cfg, save_env, version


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


@bp.get("/")
def index():
    _host["remember_mode"]("scientific")
    return render_template("scientific/index.html", **_ctx())


@bp.get("/setup")
def setup_page():
    return render_template("scientific/setup.html", **_ctx())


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


def init_app(app, *, cfg, save_env, version, remember_mode):
    """Called once by app.py. The host passes its helpers in, so this module
    never imports app.py (which may be running as __main__)."""
    _host.update(cfg=cfg, save_env=save_env, version=version, remember_mode=remember_mode)
    app.register_blueprint(bp)
    app.register_blueprint(api)
