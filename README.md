# ekagra. *Scientific*

**Read papers with focus.** A free desktop research companion for researchers, PhD scholars and faculty:
find the right papers, understand them as an interactive roadmap, ask questions with page-cited answers,
and organise everything in a research library.

Sister app to **ekagra.** (the learning app), developed separately.

> Status: **Phase 1, step 1 done** — app shell, branding, Settings and key setup page.
> See [`docs/project-brief.md`](docs/project-brief.md) for the full plan.

## Install (Windows)

1. Install **Python 3.10+** from python.org (tick *Add python.exe to PATH*).
2. Double-click **`INSTALL-Windows.bat`**. It creates a `.venv`, installs the packages, copies
   `.env.example` to `.env`, and adds **ekagra. Scientific** to the Desktop and Start Menu.
3. Open the app, click **⚙ Settings**, and add a free **Gemini** key
   (the *How to get free keys* link walks through every key).

The window uses Microsoft Edge WebView2, which is already on Windows 10/11.

## Run without installing a shortcut

```bat
run.bat              :: desktop window
run.bat --browser    :: open in your default browser instead
```

or `python app.py` after `pip install -r requirements.txt`.

## Project layout

```
app.py                  Flask backend + pywebview window (opens maximised)
templates/index.html    single-page UI (home, papers, library)
templates/setup.html    step-by-step key setup page
static/css, static/js   styles, app script, English/हिंदी strings
static/img              logo (SVG) and app icon (ICO/PNG)
skills/paper-roadmap    Paper Roadmap spec + HTML template (flagship feature)
scripts/                install helpers
docs/project-brief.md   full project brief and phase plan
```

## Data and secrets

Never committed (see `.gitignore`): `.env` (API keys), `cache/` (per-item JSON, preferences),
`library.json`, and log files.

## AI services

| Service | Cost | Role |
|---|---|---|
| Gemini | free | default |
| Groq (`openai/gpt-oss-120b`, fast: `openai/gpt-oss-20b`) | free | backup |
| Ollama | local | optional, keeps drafts on this PC |
| Claude | paid | optional |

`AI_PROVIDER=auto` uses the first one that has a key, in the order Gemini → Groq → Claude → Ollama.
Busy and error messages always name the service in use.

---

© Centre for Development of Advanced Computing (C-DAC). All rights reserved. · Developed by C-DAC Centre in North East
