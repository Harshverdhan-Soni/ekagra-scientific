"""Comparison table of 2-4 papers for ekagra. Scientific.

Each paper is read from its full text when it is in the user's papers, otherwise from its abstract
(marked as such). The AI fills a fixed set of headings plus up to three headings specific to these
papers, then a short summary and "which to choose when". Numbers in each cell are checked against
that paper's own text.
"""
from __future__ import annotations

import json
import re

from .qa import LANG_RULES, NUM, _norm, _sig
from .roadmap import salvage_json

CORE_HEADS = [
    ("problem", "Problem addressed"),
    ("approach", "Approach / key idea"),
    ("method", "Methodology & techniques"),
    ("models", "Models, architecture & tools"),
    ("data", "Data & datasets"),
    ("evaluation", "Evaluation (metrics & baselines)"),
    ("results", "Key results"),
    ("novelty", "Novelty / contribution"),
    ("limits", "Limitations"),
    ("suited", "Best suited for"),
]

SYSTEM = """You compare research papers side by side for a researcher, as a table.

For EACH paper fill EVERY heading below with a short cell (at most 40 words; a few phrases or one or two
sentences). Write in your own words. Use only what the given text of that paper says. If its text does not
say (for example, only an abstract is given), write "Not stated" rather than guessing. Copy numbers exactly.

Headings (keys): {heads}

Also add 0-3 EXTRA headings that matter for comparing THESE particular papers and are not covered above
(e.g. "Threat model", "Languages covered", "Compute cost"), each with a short label and a cell per paper.

Then write:
- "summary": 2-4 sentences on how the papers relate and differ (shared goal, main differences).
- "choose": 2-4 short bullets, "Use <paper short name> when ..." , to help pick between them.
{focus}
LANGUAGE: {lang} (headings' labels in "extra" also in this language; keep paper titles, method and dataset
names in their original form).

Return ONLY JSON:
{{"cells": {{"P1": {{"problem": "...", "approach": "...", ...every key...}}, "P2": {{...}}}},
 "extra": [{{"label": "...", "cells": {{"P1": "...", "P2": "..."}}}}],
 "summary": "...", "choose": ["...", "..."]}}"""


def paper_block(i: int, p: dict, text: str) -> str:
    who = ", ".join((p.get("authors") or [])[:3])
    return (f"=== P{i}: {p.get('title','')} ({p.get('year') or ''}; {who}) — "
            f"{'FULL TEXT' if p.get('full') else 'ABSTRACT ONLY'} ===\n{text}\n")


def fit_text(full: str, share: int) -> str:
    """Keep a long paper within its share: the start (abstract, intro, method) and the end
    (results, conclusion)."""
    if len(full) <= share:
        return full
    head = int(share * 0.62)
    return full[:head] + "\n[... middle of the paper omitted ...]\n" + full[-(share - head):]


def build_prompt(papers: list[dict], focus: str, lang: str, limit: int) -> str:
    share = max(limit // max(len(papers), 1), 2000)
    blocks = "\n".join(paper_block(i + 1, p, fit_text(p["text"], share)) for i, p in enumerate(papers))
    return f"Papers to compare:\n\n{blocks}\nNow return the JSON for P1-P{len(papers)}."


def system_prompt(lang: str, focus: str) -> str:
    heads = ", ".join(f"{k} ({label})" for k, label in CORE_HEADS)
    fl = (f"- The researcher's interest: {focus}. Where it matters, say in the cells and in \"choose\" how each "
          "paper serves it.\n") if focus else ""
    return SYSTEM.format(heads=heads, focus=fl, lang=LANG_RULES.get(lang, LANG_RULES["en"]))


def _cell(x) -> str:
    return " ".join(str(x or "").split())[:500] or "Not stated"


def normalise(raw: dict, n: int) -> dict:
    cells = raw.get("cells") if isinstance(raw.get("cells"), dict) else {}
    rows = []
    for key, label in CORE_HEADS:
        rows.append({"key": key, "label": label, "core": True,
                     "cells": [_cell((cells.get(f"P{i + 1}") or {}).get(key)) for i in range(n)]})
    for e in (raw.get("extra") or [])[:3]:
        if not isinstance(e, dict) or not str(e.get("label") or "").strip():
            continue
        c = e.get("cells") if isinstance(e.get("cells"), dict) else {}
        rows.append({"key": "x" + str(len(rows)), "label": " ".join(str(e["label"]).split())[:60], "core": False,
                     "cells": [_cell(c.get(f"P{i + 1}")) for i in range(n)]})
    choose = [" ".join(str(x).split())[:300] for x in (raw.get("choose") or []) if str(x).strip()][:5]
    return {"rows": rows, "summary": " ".join(str(raw.get("summary") or "").split())[:1200], "choose": choose}


def check(table: dict, papers: list[dict]) -> None:
    """Mark cells whose numbers do not appear in that paper's text."""
    hays = []
    for p in papers:
        found = set(NUM.findall(_norm(p["text"])))
        hays.append(found | {x.rstrip("%") for x in found})
    for r in table["rows"]:
        r["flags"] = []
        for i, cell in enumerate(r["cells"]):
            nums = [x for x in NUM.findall(_norm(re.sub(r"\\\(.+?\\\)", " ", cell))) if _sig(x)]
            miss = [x for x in nums if x not in hays[i] and x.rstrip("%") not in hays[i]]
            r["flags"].append(miss)


def salvage(text: str):
    return salvage_json(text)


def to_markdown(table: dict, papers: list[dict]) -> str:
    head = "| | " + " | ".join(p.get("title", "")[:60] for p in papers) + " |"
    sep = "|---|" + "---|" * len(papers)
    rows = [f"| **{r['label']}** | " + " | ".join(c.replace("|", "/") for c in r["cells"]) + " |" for r in table["rows"]]
    tail = f"\n\n**Summary.** {table['summary']}\n" + "".join(f"\n- {c}" for c in table["choose"])
    return "\n".join([head, sep] + rows) + tail


def json_dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False)
