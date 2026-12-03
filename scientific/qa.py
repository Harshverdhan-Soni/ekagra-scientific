"""Paper notes and Ask the paper, for ekagra. Scientific.

The paper is split into short numbered passages (page 3, passage 2 = "3.2", cited as [p. 3 ¶2]).
Notes and answers must cite a passage after every claim. The app then checks each claim's
numbers against the passages it cites, so the user can see what is backed by the paper.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

LANGS = {"en": "English", "hi": "Hindi", "hinglish": "Hinglish"}

# --------------------------------------------------------------------------- passages
def passages(pages: list[str], target: int = 650) -> list[dict]:
    """Split every page into passages of about `target` characters, breaking at line ends,
    preferably after a full stop. -> [{"key": "3.2", "p": 3, "n": 2, "text": ...}]"""
    out = []
    for pi, page in enumerate(pages, 1):
        lines = [ln.strip() for ln in page.splitlines() if ln.strip()]
        buf, n = [], 0
        def flush():
            nonlocal buf, n
            if buf:
                n += 1
                out.append({"key": f"{pi}.{n}", "p": pi, "n": n, "text": " ".join(buf)})
                buf = []
        size = 0
        for ln in lines:
            buf.append(ln)
            size += len(ln) + 1
            if size >= target * 1.6 or (size >= target and re.search(r"[.!?:]['”\")\]]?$", ln)):
                flush()
                size = 0
        flush()
    return out


def marked_text(ps: list[dict]) -> str:
    return "\n".join(f"[p{x['p']}¶{x['n']}] {x['text']}" for x in ps)


STOP = set("""a an the and or of to in on for with by from as at is are was were be been being this that these those it its
we our they their there which who whom what when where why how not no can could would should may might will shall do does
did done than then also such into over under between about after before more most less least very per via each both any all
paper section figure table eq equation using use used based show shows shown""".split())


def _terms(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9][a-z0-9\-]{1,}", text.lower()) if w not in STOP and len(w) > 2]


def retrieve(ps: list[dict], query: str, budget: int) -> list[dict]:
    """The passages most related to the query (simple BM25), kept in paper order, within `budget`
    characters. The first passages of page 1 (title, abstract) are always included."""
    docs = [_terms(p["text"]) for p in ps]
    N = len(docs) or 1
    avg = sum(len(d) for d in docs) / N or 1
    df = Counter(t for d in docs for t in set(d))
    q = _terms(query)
    def score(d):
        tf = Counter(d)
        s = 0.0
        for t in q:
            if t in tf:
                idf = math.log(1 + (N - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * tf[t] * 2.2 / (tf[t] + 1.2 * (0.25 + 0.75 * len(d) / avg))
        return s
    ranked = sorted(range(len(ps)), key=lambda i: score(docs[i]), reverse=True)
    pick, used = [], 0
    for i in [k for k, p in enumerate(ps) if p["p"] == 1][:2] + ranked:
        if i in pick:
            continue
        L = len(ps[i]["text"]) + 12
        if used + L > budget:
            continue
        pick.append(i)
        used += L
    return [ps[i] for i in sorted(pick)]


# --------------------------------------------------------------------------- prompts
CITE_RULES = r"""CITATIONS (most important)
- The paper is given as numbered passages: [p3¶2] means page 3, passage 2.
- End every factual sentence or bullet with the passage(s) it comes from, written exactly like [p. 3 ¶2]
  (several: [p. 3 ¶2; p. 4 ¶1]). Cite only passages you were given.
- Only say what the passages say. Copy numbers exactly. Never invent results, names or details.

MATHS: write every mathematical expression as LaTeX: inline \( ... \), display \[ ... \] on its own line.
Never use $ signs."""

LANG_RULES = {
    "en": "Write in clear, plain English.",
    "hi": ("Write in Hindi (Devanagari script), simple and clear. Keep technical terms, method, model and dataset "
           "names in English. Write numbers with digits 0-9."),
    "hinglish": ("Write in Hinglish: conversational Hindi in Roman script mixed with English, the way Indian students "
                 "talk about technical topics. Keep technical terms in English. Numbers with digits 0-9."),
}

NOTES_SYSTEM = """You write study notes on a research paper for a graduate student.

{cite}

FORMAT: Markdown with exactly these sections, in this order:
## TL;DR
2-3 sentences: the problem, the idea, the headline result.
## Key ideas
4-8 bullets.
## Problem and motivation
## Method
How it works, step by step; the key equations in display maths, each followed by what its symbols mean.
## Experiments and results
Datasets, baselines, metrics; the main numbers exactly as reported (a small Markdown table is fine).
## Limitations and open questions
What the authors admit, and what is missing (only if the passages support it).
## Why it matters
Who should read it and what to reuse.

LANGUAGE: {lang}"""

ASK_SYSTEM = """You answer questions about ONE research paper, using only the numbered passages given.

{cite}

ANSWERS
- Answer the question directly first, then the supporting detail. Usually 1-3 short paragraphs or a few bullets.
- If the passages do not answer it, say plainly that the paper (in the passages provided) does not say, and
  mention what it does say that is closest. Do not use outside knowledge to fill gaps, except to explain a
  general term briefly, and then say that it is general background, not from the paper.
- For a follow-up question, use the earlier turns for context.

LANGUAGE: {lang}"""


def notes_system(lang: str) -> str:
    return NOTES_SYSTEM.format(cite=CITE_RULES, lang=LANG_RULES.get(lang, LANG_RULES["en"]))


def ask_system(lang: str) -> str:
    return ASK_SYSTEM.format(cite=CITE_RULES, lang=LANG_RULES.get(lang, LANG_RULES["en"]))


def notes_prompt(meta: dict, ps: list[dict], cut: bool) -> str:
    head = f"Title: {meta.get('title','')}\nAuthors: {', '.join(meta.get('authors') or [])}\nYear: {meta.get('year') or ''}\n"
    note = "\n(Only the first part of the paper fits; say in Limitations that the notes cover only that part.)\n" if cut else ""
    return f"{head}{note}\nThe paper, as numbered passages:\n{marked_text(ps)}\n\nNow write the notes."


def ask_prompt(meta: dict, ps: list[dict], history: list[dict], question: str) -> str:
    turns = "".join(f"Q: {h['q']}\nA: {h['a']}\n\n" for h in history[-3:])
    earlier = f"Earlier in this conversation:\n{turns}" if turns else ""
    return (f"Paper: {meta.get('title','')}\n\nPassages:\n{marked_text(ps)}\n\n{earlier}"
            f"Question: {question}\n\nAnswer with citations.")


# --------------------------------------------------------------------------- citations + checks
CITE_GROUP = re.compile(r"\[\s*(p\.?\s*\d+[^\]]{0,80})\]", re.I)
CITE_ONE = re.compile(r"p\.?\s*(\d+)(?:\s*[¶§#]\s*(\d+))?", re.I)
NUM = re.compile(r"(?<![\w.])\d+(?:\.\d+)?%?")


def parse_cites(group: str) -> list[tuple[int, int | None]]:
    return [(int(a), int(b) if b else None) for a, b in CITE_ONE.findall(group)]


def _sig(num: str) -> bool:
    n = num.rstrip("%")
    if "." in n or num.endswith("%"):
        return True
    return len(n) >= 2 and not (1900 <= int(n) <= 2100)


def _norm(t: str) -> str:
    return t.replace("−", "-").replace("–", "-").replace(" ", " ")


def check(md: str, ps: list[dict], pages: list[str]) -> dict:
    """Check every claim: its citations exist, and its numbers appear in what it cites.
    -> {"cited": {key: text}, "bad": [keys], "unverified": [{"claim", "nums", "cites"}], "uncited_nums": [...]}"""
    by_key = {p["key"]: p for p in ps}
    cited, bad, unverified = {}, [], []
    last = 0
    text = _norm(md)
    for gi, m in enumerate(CITE_GROUP.finditer(text)):     # gi = the citation's position, used to mark its chip
        claim = text[last:m.start()]
        last = m.end()
        refs = parse_cites(m.group(1))
        if not refs:
            continue
        keys, src = [], []
        for pg, n in refs:
            if n is not None and f"{pg}.{n}" in by_key:
                k = f"{pg}.{n}"
                keys.append(k)
                cited[k] = by_key[k]["text"][:900]
                src.append(by_key[k]["text"])
            elif 1 <= pg <= len(pages):
                keys.append(str(pg))                     # page-level citation
                src.append(pages[pg - 1])
            else:
                bad.append(f"p. {pg}" + (f" ¶{n}" if n else ""))
        claim_line = claim.split("\n")[-1] if "\n" in claim.strip() else claim
        plain = re.sub(r"\\\(.+?\\\)|\\\[.+?\\\]", " ", claim_line, flags=re.S)
        nums = [x for x in NUM.findall(plain) if _sig(x)]
        if not nums or not src:
            continue
        hay = _norm(" ".join(src))
        found = set(NUM.findall(hay)) | {x.rstrip("%") for x in NUM.findall(hay)}
        page_hay = _norm(" ".join(pages[pg - 1] for pg, _ in refs if 1 <= pg <= len(pages)))
        page_found = set(NUM.findall(page_hay)) | {x.rstrip("%") for x in NUM.findall(page_hay)}
        miss = [x for x in nums if x not in found and x.rstrip("%") not in found and x not in page_found
                and x.rstrip("%") not in page_found]
        if miss:
            unverified.append({"i": gi, "claim": " ".join(claim_line.split())[-220:], "nums": sorted(set(miss)), "cites": keys})
    return {"cited": cited, "bad": sorted(set(bad)), "unverified": unverified}


# --------------------------------------------------------------------------- storage
def notes_path(folder: Path, lang: str) -> Path:
    return folder / f"notes-{lang}.json"


def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")
