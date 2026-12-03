"""ekagra. Scientific — research-paper companion (desktop app).

Flask serves a single-page UI; pywebview shows it in a maximised desktop window.
Run:  python app.py            (desktop window)
      python app.py --browser  (open in the default browser instead)
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import webbrowser
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv, set_key
from flask import Flask, abort, jsonify, render_template, request

APP_NAME = "ekagra. Scientific"
VERSION = "0.1.0"

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
CACHE_DIR = BASE_DIR / "cache"
LIBRARY_PATH = BASE_DIR / "library.json"
PREFS_PATH = CACHE_DIR / "prefs.json"

CACHE_DIR.mkdir(exist_ok=True)
if not ENV_PATH.exists():
    ENV_PATH.touch()
load_dotenv(ENV_PATH, override=True)

# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------
# Secrets are never sent back to the page in full, only masked.
SECRET_KEYS = {
    "GEMINI_API_KEY", "GROQ_API_KEY", "ANTHROPIC_API_KEY",
    "YOUTUBE_API_KEY", "SEMANTIC_SCHOLAR_API_KEY",
}
PLAIN_KEYS = {
    "AI_PROVIDER", "GEMINI_MODEL", "GROQ_MODEL", "GROQ_FAST_MODEL",
    "OLLAMA_HOST", "OLLAMA_MODEL", "CLAUDE_MODEL", "UNPAYWALL_EMAIL",
}
ALLOWED_KEYS = SECRET_KEYS | PLAIN_KEYS

DEFAULTS = {
    "AI_PROVIDER": "auto",
    "GEMINI_MODEL": "gemini-2.5-flash",
    "GROQ_MODEL": "openai/gpt-oss-120b",
    "GROQ_FAST_MODEL": "openai/gpt-oss-20b",
}

# Display names: busy and error messages must name the service actually in use.
PROVIDER_NAMES = {
    "gemini": "Gemini",
    "groq": "Groq",
    "ollama": "Ollama (local)",
    "claude": "Claude",
}
AUTO_ORDER = ["gemini", "groq", "claude", "ollama"]


def env(key: str) -> str:
    return (os.environ.get(key) or DEFAULTS.get(key, "")).strip()


def provider_ready(p: str) -> bool:
    return {
        "gemini": bool(env("GEMINI_API_KEY")),
        "groq": bool(env("GROQ_API_KEY")),
        "claude": bool(env("ANTHROPIC_API_KEY")),
        "ollama": bool(env("OLLAMA_HOST")),
    }.get(p, False)


def active_provider() -> str | None:
    """The AI service that requests will go to, or None if nothing is set up."""
    choice = env("AI_PROVIDER").lower() or "auto"
    if choice in PROVIDER_NAMES and provider_ready(choice):
        return choice
    for p in AUTO_ORDER:
        if provider_ready(p):
            return p
    return None


def mask(value: str) -> str:
    if not value:
        return ""
    return "••••" + value[-4:] if len(value) > 8 else "••••"


def load_prefs() -> dict:
    try:
        return json.loads(PREFS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_prefs(prefs: dict) -> None:
    PREFS_PATH.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")


# --------------------------------------------------------------------------
# Flask app
# --------------------------------------------------------------------------
app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["JSON_AS_ASCII"] = False
app.config["TEMPLATES_AUTO_RELOAD"] = True


@app.context_processor
def inject_globals():
    return {"app_name": APP_NAME, "version": VERSION, "year": datetime.now().year}


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/setup")
def setup_page():
    return render_template("setup.html")


@app.get("/api/status")
def api_status():
    p = active_provider()
    library_count = 0
    if LIBRARY_PATH.exists():
        try:
            library_count = len(json.loads(LIBRARY_PATH.read_text(encoding="utf-8")).get("papers", []))
        except (OSError, ValueError):
            pass
    return jsonify({
        "app": APP_NAME,
        "version": VERSION,
        "provider": p,
        "provider_name": PROVIDER_NAMES.get(p, ""),
        "providers": {k: {"name": v, "ready": provider_ready(k)} for k, v in PROVIDER_NAMES.items()},
        "library_count": library_count,
        "prefs": load_prefs(),
    })


@app.get("/api/settings")
def api_settings_get():
    out = {}
    for k in sorted(ALLOWED_KEYS):
        v = env(k)
        out[k] = {"set": bool(v), "value": mask(v) if k in SECRET_KEYS else v}
    return jsonify(out)


@app.post("/api/settings")
def api_settings_post():
    data = request.get_json(silent=True) or {}
    changed = []
    for k, v in data.items():
        if k not in ALLOWED_KEYS or not isinstance(v, str):
            continue
        v = v.strip()
        # Blank secret field means "keep what is saved"; use {"clear": [...]} to remove.
        if k in SECRET_KEYS and not v:
            continue
        set_key(str(ENV_PATH), k, v, quote_mode="never")
        os.environ[k] = v
        changed.append(k)
    for k in data.get("clear", []) if isinstance(data.get("clear"), list) else []:
        if k in ALLOWED_KEYS:
            set_key(str(ENV_PATH), k, "", quote_mode="never")
            os.environ[k] = ""
            changed.append(k)
    return jsonify({"ok": True, "changed": changed, "provider": active_provider(),
                    "provider_name": PROVIDER_NAMES.get(active_provider(), "")})


@app.post("/api/prefs")
def api_prefs():
    data = request.get_json(silent=True) or {}
    prefs = load_prefs()
    if data.get("lang") in ("en", "hi"):
        prefs["lang"] = data["lang"]
    save_prefs(prefs)
    return jsonify({"ok": True, "prefs": prefs})


@app.before_request
def local_only():
    # The app is for this PC only.
    if request.remote_addr not in ("127.0.0.1", "::1"):
        abort(403)


# --------------------------------------------------------------------------
# Launch
# --------------------------------------------------------------------------
def free_port(preferred: int = 5077) -> int:
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("No free port")


def run_server(port: int) -> None:
    from werkzeug.serving import make_server
    make_server("127.0.0.1", port, app, threaded=True).serve_forever()


def main() -> None:
    port = free_port()
    url = f"http://127.0.0.1:{port}/"

    if "--browser" in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
        run_server(port)
        return

    threading.Thread(target=run_server, args=(port,), daemon=True).start()
    try:
        import webview  # pywebview
    except ImportError:
        print("pywebview is not installed; opening in your browser instead.")
        webbrowser.open(url)
        threading.Event().wait()
        return

    webview.create_window(
        APP_NAME, url,
        maximized=True, min_size=(1000, 680),
        background_color="#F6F5F1", text_select=True,
    )
    webview.start(private_mode=False, storage_path=str(CACHE_DIR / "webview"))


if __name__ == "__main__":
    main()
