# ekagra + ekagra. *Scientific*

One desktop app with two modes, switched from the header (**ekagra.** ⇄ ***Scientific***).
The app always opens on ekagra; switch to Scientific from the app switcher. Both modes share the same keys, Settings,
interface language (English / हिंदी) and theme.

| Mode | What it is for |
|---|---|
| **ekagra.** | *Study, not scroll.* Learn a topic from the single best YouTube video, with notes you can read instead, roadmaps, explanations and books (PDF). Everything below under "ekagra mode". |
| **ekagra. *Scientific*** | *Read papers with focus.* A research-paper companion: Paper Roadmap, paper notes and Q&A with page links, paper + talk search, research library with BibTeX. **Phase 1 complete:** adding and reading papers; Paper Roadmap and two-paper comparison maps; notes and Ask the paper (English, Hindi, Hinglish); paper search by topic or problem (OpenAlex, arXiv, Semantic Scholar); explainer videos linked to sections; comparison tables of up to 4 papers; research library with projects and BibTeX. Plan: [`docs/project-brief.md`](docs/project-brief.md). |

> This repo carries ekagra v6.8 as its base. The standalone ekagra app (its own repo) keeps working on
> its own; this app installs separately, with its own "ekagra. Scientific" shortcut and taskbar icon.

## ekagra mode

Type a topic. You get the **single most relevant YouTube video** (playable in the app) and
**study notes from its transcript** that you can read instead of watching. The notes include a TL;DR,
key concepts, detailed notes, revision questions, and clickable timestamps that jump the video.

## Install (one time)
You need **Python 3.9+** (Windows: install from python.org and tick *"Add python.exe to PATH"*).

| OS | Do this |
|---|---|
| **Windows** | Unzip the folder somewhere permanent (e.g. `Documents\ekagra`), then double-click **`INSTALL-Windows.bat`** |
| **Linux** | `bash install-linux.sh` |
| **macOS** | Right-click **`install-mac.command`**, then choose Open |

The installer creates an **ekagra. Scientific icon on your Desktop** (and in the Start Menu on Windows).
Double-click it and the app opens in its own window, with no terminal or browser tab.
The first time, it asks for your keys. You can change them later with the ⚙ button.

> Keep the folder where it is after installing. The shortcut points to it.

## Keys (all free, no credit card)

**Easiest way:** open `ekagra.html` in this folder (or press *Open the step-by-step setup page* in Settings ⚙). It walks you through each key with direct links and Copy buttons.
| What | Service | Get it |
|---|---|---|
| Search | YouTube Data API v3 | Google Cloud Console |
| Notes (default) | Gemini API free tier | Same Google key (see below) or aistudio.google.com/apikey |
| Transcribing videos with no captions (optional) | Groq Whisper free tier | console.groq.com/keys |

**One Google key for both YouTube and Gemini.** Run this in Google Cloud Shell and copy the `keyString`:
```bash
gcloud services enable youtube.googleapis.com generativelanguage.googleapis.com
gcloud services api-keys create --display-name="ekagra" \
  --api-target=service=youtube.googleapis.com \
  --api-target=service=generativelanguage.googleapis.com
```
Paste it as the YouTube key and leave the Gemini field blank. Do **not** enable billing on that
project, so it stays on the free tier.

**How a transcript is obtained (cheapest first):**
1. YouTube's own captions: free, no key needed.
2. If there are none and a Groq key is set, the audio is transcribed with Whisper on Groq's free tier (videos up to 1 hour).
3. If that still fails and Gemini is selected, Gemini watches the video itself and writes notes. The Transcript tab is then empty.

**Other note writers:** Groq (free, but only suited to shorter videos because of its small per-minute token limit),
Ollama (local and offline: `ollama pull llama3.1`), or Claude (paid).

**About the free tiers:** they have per-minute and per-day caps. If you hit one, the app tells you to wait a minute.
Each search uses 2 Gemini calls, one to rank the videos and one to write the notes. Repeat searches are served from `cache/`.


## Download a book (PDF)

Each book card has a download button (and **Download book** inside an open book). ekagra compiles every
video note and explanation in that book into a fresh PDF: a cover with the title and key learning heads,
a contents page with page numbers, one chapter per video lesson (timestamps link to YouTube), the
explanations, and a back cover with a short summary. It is saved to `Downloads\ekagra Books\<book>.pdf`
and opened. Click it again any time to get the updated book. It uses Microsoft Edge (or Chrome) to print
the PDF; set `BOOKS_DIR` in `.env` to save somewhere else.

## How it picks the video
1. Takes YouTube's top 10 results by relevance (embeddable only).
2. Drops Shorts and clips (< 3 min) and very long streams (> 3 h).
3. The AI ranks the remaining candidates *for learning*: credible educator, exact topic, no clickbait.
4. The first candidate that has a transcript wins. The others appear under "Other good options".

## Files
- `launcher.py`: what the desktop icon runs. It starts the local server and opens the app window.
  If the native window component can't load, it opens an Edge or Chrome app-style window instead.
- `app.py`: search, ranking, transcript and summary logic. `templates/index.html` is the UI.
- `.env`: your saved keys (written by the Settings screen). `cache/`: saved results. Delete it to refresh.
- `studytube.log`: error log, used when the app is started from the icon.

Developer mode: `python app.py`, then open http://127.0.0.1:5000

## Notes
- Transcripts come from `youtube-transcript-api`. It works from home or office internet, but YouTube often blocks
  cloud-server IPs, so this is designed to run on your own computer.
- English is the preferred transcript language, with Hindi as a fallback. Notes can be in English, Hindi or Hinglish.


## ekagra. *Scientific* mode

Open it with the **Scientific** switch in the header.

**Add a paper** in any of these ways:
- **Upload a PDF** (button on Home or Papers), or drop a PDF anywhere on the window.
- **Open an arXiv link**: paste a link (`https://arxiv.org/abs/1706.03762`, `/pdf/...`) or an ID (`1706.03762`, `1706.03762v7`,
  `hep-th/9901001`) in the dialog or straight into the search box.

The paper is saved on this computer with its text, page by page. Its title, authors, year and abstract come from arXiv
(arXiv links, or uploaded PDFs carrying an arXiv stamp), from Crossref (a DOI on the first page), or else from the PDF itself.
Open a paper to read the PDF beside a side panel: **About** (abstract, authors, venue, arXiv and DOI links) now, and
**Roadmap**, **Notes** and **Ask** as they arrive. The extracted page text is kept for those AI features; it is not shown.
Drag the divider between the PDF and the panel to resize (double-click resets), or **Hide PDF** to give the
panel the full width; both are remembered. Maths is rendered with KaTeX and highlighted. Abstracts copied out of a
PDF have their maths restored by the AI once per paper, kept only if every word and figure is unchanged
(**Show original** is always available); arXiv abstracts already carry LaTeX.
Scanned PDFs with no text layer are flagged (OCR comes later).

**Paper Roadmap** (Roadmap tab): say what to read the paper against (your research focus; recent ones are one
click away), and the AI reads the whole paper and returns the roadmap as data. The app repairs ids and links,
looks up every decimal, percentage and large number in the paper's text (headline numbers it cannot find are
dropped; others are listed under Flags & gaps), escapes all text, and fills the template from
`skills/paper-roadmap/SKILL.md`, so every roadmap looks the same. "page N" links in a node turn the PDF to that page.
After the AI writes it, sections with fewer than 3 branches get one extra call for more, and maths left as plain
text is marked up (kept only if the wording is unchanged); all maths is rendered and highlighted.

**Compare two papers** (Roadmap tab → Compare): pick another of your papers, or add one by PDF or arXiv link, and
optionally say what you want from the comparison. Both papers go on one map: a shared spine of comparison points,
paper A branching left and paper B right, links between matching parts, and flags where they disagree, where results
are not comparable, or where neither covers something. Page links open the right paper. Saved in `cache/sci/compare/`.

**Branches.** Each paper shows the branch (or branches) of science it belongs to, such as *Computer Science ›
Artificial Intelligence*, on search results and in the paper's About section. They come from OpenAlex topics
(arXiv categories as a fallback) and are looked up once per paper.

**Compare up to 4 papers in a table.** Press **+ Compare** on any search result or paper card; a tray at the
bottom collects up to 4. **Compare N papers** builds a table with one column per paper and rows for problem,
approach, methodology, techniques/models, data, evaluation, key results, novelty, limitations and best suited for,
plus up to 3 extra rows the AI judges important, a short summary and "which to use when". Papers in your library
are read in full; others from their abstract (marked). Numbers not found in the paper are flagged. **Download**
it as a PDF (A4 landscape, maths and Hindi included; made with Edge or Chrome in the background, or through the
print dialog's "Save as PDF" if neither is installed), an Excel file (.xlsx) or Markdown.

**Semantic Scholar.** Topic searches also ask Semantic Scholar (good coverage of computer-science conference
papers); the same paper from several sources is shown once. Every result then gets Semantic Scholar's one-line
**TLDR** and its **influential citations** (papers that build on it, not just cite it) in one batched request, and a
paper in your library shows them in About. Requests go one at a time (~1 per second), back off and retry when
Semantic Scholar is busy, and are cached for 14 days in `cache/sci/s2/`. Works without a key (shared, often busy
pool); add the free `SEMANTIC_SCHOLAR_API_KEY` in Settings for reliable speed. Data links back to semanticscholar.org.

**Explainer videos.** Press **▶ Video** on a search result, or open a paper's **Video** tab. The app searches
YouTube for the paper's title (and, if needed, its topic; each search uses about 1% of a key's free daily quota),
then the AI checks every video against the paper's abstract and labels it honestly: 🎤 *Talk on this paper*,
📘 *Explains this paper*, or 💡 *Explains the topic*. A video can only claim the paper if its title matches and it
is not older than the paper. Choose English, Hindi or any language. Picks are saved in `cache/sci/videos/` for
60 days and shared between search and the library. Uses the YouTube key from Settings (same key as ekagra).

**Video ⇄ paper sections.** In a paper's Video tab, press **Link this video to the paper's sections**. The app
reads the video's captions (or, with no captions, listens to the audio with Groq Whisper), finds the paper's own
headings, and the AI says where the video covers each one. Click a section to play the video from there and turn
the PDF to its page; the section being played is highlighted. Saved per paper and video in `cache/sci/videos/sections/`.

**Research library (Library → Papers & projects).** Put papers into **projects** (a paper can be in several;
deleting a project never deletes papers), set a **reading status** (To read / Reading / Read), add **tags** and a
personal **note**: on the Library page or in the *My library* box at the top of a paper's About tab. Filter by
project, status, tag or text; select several papers to add them to a project, set their status or tag them at once.
**BibTeX export** for a project, the papers shown, a selection, or one paper: the publisher's entry from Crossref
when the paper has a DOI (asked once and kept), a proper arXiv entry for preprints, otherwise built from the
paper's details (marked so you can check it). Citation keys are unique (e.g. `pearce2022asleep`). Stored in
`cache/sci/library.json` (separate from ekagra's `library.json` of books; both are git-ignored).

**Zotero import (Library → Import from Zotero).** In Zotero, export a collection or your library as BibTeX (RIS and
CSL JSON also work). PDFs Zotero keeps on this computer are read straight from its storage; from another computer,
export with *Export Files* ticked and choose the zipped folder. Preview the references (which have a PDF, which are
already in your papers), choose a project, and import: Zotero's titles, authors, tags and notes are kept; items
without a PDF can be fetched from arXiv or as free open-access PDFs; papers you already have are just added to the
project, never duplicated.

**Project tools (Library → a project → Research gaps / Related-work draft / Book export).**
- *Research gaps*: combines each paper's roadmap flags, notes on limitations and its own passages on limitations and
  future work into 4–8 candidate research questions, each citing its papers (click to open the PDF at that page).
  Anything the app cannot trace to a paper and passage is dropped. Optional research focus; English, Hindi, Hinglish.
- *Related-work draft*: written only from the project's papers, organised by theme, optionally positioned against
  your own work. Citations use keys from the library; invented ones are removed. The reference list is built by the
  app, never the AI, and each reference is checked against Crossref (DOI title must match) or arXiv. Numbers not found
  in the cited papers are flagged. Numbered or author–year style; download Markdown, LaTeX (`\\cite{}`) and BibTeX.
- *Book export*: the project as one A4 compendium — cover, contents, a chapter per paper (TLDR, abstract, notes or
  roadmap outline, your note), research gaps, related work, a combined glossary and references — as PDF (made with
  Edge/Chrome in the background), HTML, plus the project's BibTeX.
- *Overleaf* (Related-work and Book tabs): **Open in Overleaf** sends a ready-to-compile project (main.tex, the
  related-work section, references.bib with matching keys; natbib, numbered or author–year) to Overleaf through your
  web browser, using Overleaf's public "Open in Overleaf" form, so no account linking is needed; or download it as
  a .zip and use New Project → Upload Project. Without a draft, main.tex lists every paper with \\nocite{*}.
Results are kept per project in `cache/sci/projects/<id>/`.

**Saved searches (Library → Saved searches).** Press **☆ Save search** above any search's results to keep it, with
its results, until you delete it; open it any time (also offline), **Run again** for new papers (the saved results
are updated), **Change and search**, or add a note. The Search page also lists your **Recent searches** (last 12).
Stored in `cache/sci/saved-searches/` and `cache/sci/recent-searches.json`.

**Saved comparisons (Library).** Every comparison table and two-paper comparison map is kept on this computer
(`cache/sci/tables/`, `cache/sci/compare/`) with no expiry, and listed in **Library → Saved comparisons**. Filter by
title or focus, open one any time (no internet needed), or delete it. Comparing the same papers with the same focus
and language again opens the saved copy instantly; **Make again** replaces it.

Long papers that exceed the chosen AI's limits (Groq's free tier reads about 6 pages) are written by Gemini when a
Gemini key is set. **Download** saves a standalone HTML copy (maths via MathJax online); in the app, maths uses the
bundled KaTeX and works offline. Saved as `cache/sci/papers/<id>/roadmap.json`.

**Paper notes** (Notes tab) and **Ask the paper** (Ask tab): the paper is split into short numbered passages, and the
AI must end every claim with the passage it comes from, e.g. **[p. 3 ¶2]**. Each citation is a chip: click it to see
the exact passage and turn the PDF to its page. The app checks every number in a claim against the passage it cites;
a chip whose claim has a number not found there is marked, and those claims are listed under "Numbers to check".
Notes are written in English, Hindi or Hinglish (each saved separately) and stream in as they are written; long papers
use Gemini, like the roadmap. Ask works with any AI service: when the paper is too long for it (Groq), the most relevant
passages are found first. Follow-up questions see the earlier turns; the conversation is saved per paper.

**Search** (Search tab, or type a topic in the Home search box) finds papers in two lists: **Latest** (newest
first, from the chosen window) and **High impact** (most cited; a badge marks papers in the top 1% or 10% of their
field, normalised by year and type). Two ways to search:
- **By topic**: OpenAlex keyword search plus the newest arXiv preprints.
- **By problem**: describe the problem; choose **one domain** (from about 30, or type another) or
  **interdisciplinary** (two or more domains a paper must span, widened if too few do, or "any relevant domain").
  The AI turns the problem into searches, OpenAlex keyword and meaning-based search run within that scope, and the
  AI then keeps only papers that address the problem, each with one line on how.
**Add & open** imports a result (arXiv, or its legal open-access PDF via OpenAlex/Unpaywall). A free OpenAlex key
(Settings) raises the daily allowance from about 100 to about 1,000 searches; results are kept for a day.

Saved papers live in `cache/sci/papers/<id>/` (`paper.pdf`, `pages.json`, `meta.json`) and are listed in
`cache/sci/papers.json`. Like the rest of `cache/`, they are never committed.

 Extra settings (in ⚙, under *Paper sources*):
an optional Semantic Scholar key and an e-mail address for Unpaywall. arXiv, OpenAlex and Crossref need
no key. The *Paper sources guide* link in Settings explains each one.

Code: `scientific/` is a Flask blueprint registered by `app.py`. Pages are served under `/scientific/`,
its APIs under `/api/sci/`, and its own templates, styles, scripts, fonts and icon live inside `scientific/`.
`skills/paper-roadmap/SKILL.md` is the spec and HTML template for the flagship Paper Roadmap feature.

| Route | What |
|---|---|
| `/` | opens ekagra (the app always starts there) |
| `/ekagra` | ekagra mode |
| `/scientific/` | Scientific mode · `/scientific/setup` paper-sources guide |
| `/api/sci/papers` | list · `POST /upload` (PDF) · `POST /arxiv` (link) · `GET/DELETE /<id>` · `GET /<id>/pdf` |
| `/api/sci/papers/<id>/roadmap` | status · `POST` make (streams progress) · `/download` · page: `/scientific/roadmap/<id>` |
| `/api/sci/papers/<id>/notes` | saved notes (all languages) · `POST {lang}` write (streams) · `/passages?keys=3.2` |
| `/api/sci/papers/<id>/ask` | `POST {q, lang}` (streams) · `/chat` history · `DELETE /chat` |
| `/api/sci/search` | `POST {mode, q, months, scope, domains, other}` (streams) · `/domains` · `POST /add {item}` |
| `/api/sci/compare` | `POST {a, b, focus}` make · `/<a>/<b>/download` · `DELETE /<a>/<b>` · page: `/scientific/compare/<a>/<b>` |

---

© Centre for Development of Advanced Computing (C-DAC). All rights reserved. · Developed by C-DAC Centre in North East
