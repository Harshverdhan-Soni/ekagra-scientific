# ekagra. *Scientific*: project brief

This brief starts a new project. It is a sister app to **ekagra.** (the learning app), but lives in its **own git repo** and is developed separately.

- **Owner:** Harshverdhan Soni, C-DAC Centre in North East (CINE)
- **Credit line (footer):** © {year} Centre for Development of Advanced Computing (C-DAC). All rights reserved. · Developed by C-DAC Centre in North East
- **Suggested repo:** `github.com/Harshverdhan-Soni/ekagra-scientific`
- **Suggested local folder:** `C:\Widgets\ekagra-scientific`

---

## 1. What it is

A free desktop research companion for researchers, PhD scholars and faculty.
- ekagra helps people **learn a topic from videos**.
- ekagra. *Scientific* helps people **read, find, organise and write with research papers**.

**Tagline ideas:**
- "Read papers with focus."
- "From paper to insight."

---

## 2. Brand

**Wordmark**
- **ekagra.** in Montserrat ExtraBold, navy, with an orange full stop.
- Followed by ***Scientific*** in an italic serif: *Instrument Serif Italic* (first choice) or *Fraunces Italic*.

**Hindi wordmark**
- **एकाग्र.** *वैज्ञानिक*, set in *Tiro Devanagari Hindi Italic*.

**Colours (shared with ekagra, plus one research accent)**

| Role | Hex |
|---|---|
| Primary navy | `#12263F` |
| Navy mid | `#3A5A82` |
| Brand orange (full stop, highlights) | `#F7931E` |
| Action orange (buttons, links) | `#C2410C` |
| **Research accent (Scientific only)** | `#2B78E4` |
| Ice blue (text on navy) | `#C9D4E3` |
| Page cream | `#F6F5F1` |
| Peach tint | `#FFF1E8` |
| Line | `#E4E2DB` |
| Ink | `#1D1D1B` |
| Muted | `#6B6A65` |
| Success green | `#16A34A` |

**Style**
- Formal and academic, flat, white cards on cream.
- A navy hero band with a search box, matching ekagra's home screen.
- No neon and no orange glow borders.

**Fonts**
- Montserrat for the wordmark.
- Inter for body text.
- Space Grotesk for headings.
- JetBrains Mono for code and equations.

---

## 3. Tech stack (same pattern as ekagra, proven to work)

**App structure**
- Python + Flask backend.
- A **pywebview** desktop window that opens maximised.
- One `templates/index.html` single-page UI.

**Platform**
- Windows first.
- `INSTALL-Windows.bat` creates the icon and shortcut.
- macOS and Linux install scripts are optional.

**Settings and data**
- Keys live in a local `.env` (never committed). Settings (⚙) has a link to a step-by-step key setup page.
- Local data goes in `cache/` (JSON per item) and `library.json`. Both are git-ignored.

**AI services**
- Gemini (free API) is the default.
- Groq (free API) is the backup. **Note:** Groq retired Llama 3.x in Aug 2026, so use `openai/gpt-oss-120b`, with `openai/gpt-oss-20b` as the fast model. Pass `reasoning_effort: "low"`, `include_reasoning: false`, and `max_completion_tokens`.
- Ollama (local) and Claude (paid) are optional.
- Busy and error messages must name the service actually in use.

**Rendering and export**
- KaTeX for maths, and marked + DOMPurify for markdown, all bundled in `static/`.
- PDF export: print an HTML page with headless Edge or Chrome (`--print-to-pdf`). For a contents page with real page numbers, print twice and read the page numbers back with `pypdf`. The same approach works in ekagra v6.8.

**Language**
- Bilingual interface, English / हिंदी, switched by a button in the header.
- Notes can be in English, Hindi or Hinglish.

**Free paper data sources**
- arXiv API
- Semantic Scholar API
- OpenAlex
- Crossref
- Unpaywall (for legal open-access PDFs)

**PDF text extraction**
- `pypdf` or `pdfminer.six`.
- The Roadmap skill uses `pdftotext -layout` when it is available.

---

## 4. Features

### A. Read a paper
1. **Paper Roadmap (flagship).** A paper (PDF upload or arXiv link) becomes an interactive roadmap.sh-style mind map. It includes:
   - relevance markers set against the user's research focus;
   - a Reuse kit;
   - Flags & gaps (contradictions, numbers that don't reconcile, missing reproducibility details, reference issues, open problems);
   - a glossary;
   - NEW tags when a new version of the paper arrives.

   The spec and HTML template are in the attached `SKILL.md` (paper-roadmap).
2. **Paper notes.** Summary, key ideas, method, results and limitations. Every claim links to its page, like video timestamps in ekagra.
3. **Ask the paper.** Q&A with page- and paragraph-cited answers. Clicking a citation jumps to that page in the built-in PDF viewer.
4. **Equation explainer.** Explains each symbol and its assumptions, shows the derivation steps and a tiny worked example, and gives a NumPy version.
5. **Tables and figures to data.** Export tables to CSV and recompute the paper's claimed improvements.
6. **Explain in हिंदी.** The paper explained in simple Hindi, keeping technical terms in English.

### B. Find the right papers
7. **"Best paper" search.** Topic → ranked papers (relevance, citations, recency) from the free sources above.
8. **Paper + video pairing.** Each paper gets the best talk or explainer video on YouTube, with its timestamps matched to the paper's sections.
9. **Citation-graph roadmap.** A field's classic papers, key follow-ups and latest work, laid out as a learning path.
10. **Weekly digest.** New papers on the user's saved focus, each with "why this matters to you".

### C. Organise and write
11. **Research library.** Projects (like ekagra's books), reading status, tags and notes. BibTeX export and Zotero import.
12. **Literature matrix.** 5–30 papers compared in one table (problem, method, dataset, metric, result, limitation), with Excel export.
13. **Research-gap finder.** Combines the open-problem flags across a project into candidate research questions, each citing its papers.
14. **Draft checker.** Runs the user's own draft through the roadmap's consistency checks, then gives a reviewer-style critique.
15. **Related-work draft.** Written from the user's library. Every citation is checked against its DOI or Crossref, with no invented references.
16. **Scientific book export.** A project becomes a PDF compendium: paper roadmaps or notes, a combined glossary, a reference list, and a BibTeX file.

### D. Scholars and teachers
17. **Seminar and viva prep.** Likely examiner questions, plus flashcards built from the nodes marked "remembered".
18. **Journal-club slides.** Paper → slide deck. The first slide defines the topic and why it is needed.
19. **Dataset, baseline and code finder.** For each paper: its datasets, baselines and code (GitHub search by title), plus a reproducibility checklist.

### E. Platform links (later)
20. **Vector Circle reading groups.** Shared highlights on a roadmap, and admin progress monitoring (vectorcircle.netlify.app).
21. **Sarthitantra research careers.** Maps research skills to fellowships, PhD positions and R&D roles (sarthitantra.netlify.app).

### Trust rules (apply everywhere)
- Every number, quote and citation links to its source page.
- References are verified against DOI or Crossref.
- No made-up results.
- An option to keep unpublished drafts fully local (Ollama).

---

## 5. Phases

| Phase | Scope | Done when |
|---|---|---|
| **1. MVP** | App shell and branding; Settings and key setup page; Paper Roadmap; paper notes with page links; Ask the paper; paper search with video pairing; research library with BibTeX export | A user can find a paper, understand it, ask questions about it, and save it into a project |
| **2** | Equation explainer, literature matrix, gap finder, draft checker, Hindi explanations, book export | — |
| **3** | Citation-graph roadmap, weekly digest, Vector Circle reading groups, Sarthitantra link | — |

**Phase 1 build order**
1. Repo scaffold, the app window, and the home screen with the *Scientific* wordmark.
2. PDF upload and arXiv link → stored paper + extracted text.
3. Paper Roadmap generation, rendered inside the app.
4. Paper notes and Ask the paper, with page links.
5. Paper search (arXiv / Semantic Scholar / OpenAlex) with video pairing.
6. Projects library and BibTeX export.
7. Install script, README and setup page.

---

## 6. Working notes carried over from ekagra

**Git on the PC**
- Claude works in the folder on the PC through the desktop app's connected folder and commits there.
- **Pushing from Claude's side is blocked**, so Harshverdhan runs `git push` himself.
- Git leaves `.lock` files under `.git` because deleting in a connected folder needs permission. Move stale locks aside, or grant delete permission for the folder.

**Files that are never committed**
- `.env` (API keys), `cache/`, `library.json`, and log files.
- Never put keys in a published page.

**App behaviour expected**
- The footer sticks to the bottom of the window.
- The app opens full screen.
- Videos reload themselves if blank.
- The interface switches between English and हिंदी.

---

## 7. Starter message for the new chat

> I'm starting a new project, **ekagra. Scientific**, a research-paper companion app. It is separate from my ekagra learning app and lives in its own repo. The full brief is attached (`ekagra-scientific-project-brief.md`), plus the Paper Roadmap skill (`SKILL.md`). I've created an empty GitHub repo at github.com/Harshverdhan-Soni/ekagra-scientific and connected the folder C:\Widgets\ekagra-scientific. Please start Phase 1, step 1: scaffold the repo and build the app shell with the *Scientific* wordmark.
