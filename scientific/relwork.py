"""Related-work draft for ekagra. Scientific (Phase 2).

Written only from the papers in one project. The AI cites with [@key] using keys we give it; keys it invents
are removed (and counted). The reference list is built by the app from the library's own details, never by the
AI, and every cited reference is checked: DOI against Crossref (the title must match), arXiv ids against the
paper's arXiv record. Numbers in a sentence must appear in the papers that sentence cites, or they are flagged.
"""
from __future__ import annotations

import difflib
import re

import requests

from .library import cite_key, unique_keys
from .qa import NUM, _norm, _sig

LENGTHS = {"short": (250, 350, "2-3 paragraphs, no sub-headings"),
           "medium": (500, 700, "3-5 paragraphs, grouped under 2-4 '### ' sub-headings by theme"),
           "long": (900, 1200, "5-8 paragraphs, grouped under 3-5 '### ' sub-headings by theme")}

SYSTEM = """You draft the Related Work section of a research paper or thesis chapter.

Use ONLY the papers given (each has a citation key like pearce2022asleep). For each one you get its details,
abstract, and (when available) a one-line TLDR and the reader's notes.
- Organise by THEME, not paper by paper: compare and contrast approaches, show how the work developed.
- Cite with [@key] right after the claim; several at once as [@key1; @key2]. Use only the keys given.
- Say only what the given text of a paper supports. Copy numbers exactly; do not invent results.
- Cite every paper at least once if it is relevant; skip a paper only if it clearly does not fit.
- {ending}
- Academic register, third person, present tense for what papers do, past tense for what they found.
- Length: about {lo}-{hi} words, {shape}. No title line for the whole section.
LANGUAGE: {lang}

Write the section in Markdown now (no preamble, no references list: the app adds it)."""

ENDING_WITH_TOPIC = ("End with a short paragraph positioning the researcher's own work (described below) against "
                     "these papers: what gap it addresses. Do not claim results for it.")
ENDING_NO_TOPIC = "End with one or two sentences on what these papers leave open (from what they say)."
LANG_TEXT = {"en": "English (academic).", "hi": "Hindi (Devanagari), keeping technical terms, method names and dataset names in English."}

CITE_RE = re.compile(r"\[(@[^\[\]]+?)\]")


def paper_entries(metas: list[dict], extras: dict) -> list[dict]:
    """[{key, meta, tldr, notes}] with unique citation keys."""
    keys = unique_keys([cite_key(m) for m in metas])
    return [{"key": k, "meta": m, **extras.get(m["id"], {})} for k, m in zip(keys, metas)]


def notes_digest(md: str, limit: int = 900) -> str:
    keep = []
    for head in ("TL;DR", "Key ideas", "Experiments and results"):
        m = re.search(rf"^##\s*{re.escape(head)}[^\n]*\n(.*?)(?=^##\s|\Z)", md or "", re.S | re.M)
        if m:
            keep.append(" ".join(re.sub(r"\[p\d+[^\]]*\]", "", m.group(1)).split()))
    return " ".join(keep)[:limit]


def build_prompt(entries: list[dict], topic: str, limit: int) -> str:
    cap = max(700, min(2200, (limit - 2500) // max(1, len(entries))))
    blocks = []
    for e in entries:
        m = e["meta"]
        au = ", ".join((m.get("authors") or [])[:4]) + (" et al." if len(m.get("authors") or []) > 4 else "")
        b = [f"=== [@{e['key']}] {m.get('title', '')} — {au} ({m.get('year') or 'n.d.'}){', ' + m['venue'] if m.get('venue') else ''}"]
        if e.get("tldr"):
            b.append("TLDR: " + e["tldr"])
        ab = " ".join((m.get("abstract") or "").split())
        if ab:
            b.append("Abstract: " + ab)
        if e.get("notes"):
            b.append("Reader's notes: " + e["notes"])
        if e.get("note"):
            b.append("Reader's own remark: " + e["note"][:300])
        blocks.append("\n".join(b)[:cap])
    head = f"THE RESEARCHER'S OWN WORK: {topic}\n\n" if topic else ""
    return head + "PAPERS\n" + "\n\n".join(blocks)


def system_prompt(length: str, lang: str, topic: str) -> str:
    lo, hi, shape = LENGTHS.get(length, LENGTHS["medium"])
    return SYSTEM.format(ending=ENDING_WITH_TOPIC if topic else ENDING_NO_TOPIC, lo=lo, hi=hi, shape=shape,
                         lang=LANG_TEXT.get(lang, LANG_TEXT["en"]))


def clean_citations(md: str, keys: set[str]) -> tuple[str, list[str], int]:
    """Keep only known keys in [@a; @b] groups. -> (markdown, keys in order of first use, removed count)."""
    order, removed = [], 0

    def fix(m):
        nonlocal removed
        parts = [p.strip().lstrip("@").strip() for p in m.group(1).split(";")]
        good = []
        for p in parts:
            p = re.sub(r"[,\s].*$", "", p)          # "@key, p. 4" -> key
            if p in keys:
                if p not in good:
                    good.append(p)
                if p not in order:
                    order.append(p)
            elif p:
                removed += 1
        return "[" + "; ".join("@" + g for g in good) + "]" if good else ""
    out = CITE_RE.sub(fix, md or "")
    out = re.sub(r"[ \t]+([.,;:])", r"\1", out)
    return out.strip(), order, removed


def check_numbers(md: str, texts: dict[str, str]) -> list[dict]:
    """Sentences whose numbers are not in any paper they cite."""
    flags = []
    for sent in re.split(r"(?<=[.!?])\s+", md):
        cites = [k.strip().lstrip("@") for grp in CITE_RE.findall(sent) for k in grp.split(";")]
        if not cites:
            continue
        nums = [x for x in NUM.findall(_norm(CITE_RE.sub(" ", sent))) if _sig(x)]
        if not nums:
            continue
        hay = " ".join(texts.get(k, "") for k in cites)
        found = set(NUM.findall(_norm(re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", hay))))
        miss = [x for x in nums if x not in found and x.rstrip("%") not in found]
        if miss:
            flags.append({"sentence": " ".join(sent.split())[:300], "nums": sorted(set(miss)), "cites": cites})
    return flags


# --------------------------------------------------------------------------- rendering
def _last(a: str) -> str:
    a = " ".join(str(a or "").split())
    return a.split(",")[0] if "," in a else (a.split(" ")[-1] if a else "")


def author_year(m: dict) -> str:
    au = m.get("authors") or []
    y = m.get("year") or "n.d."
    if not au:
        return f"{(m.get('title') or 'Anon')[:30]}, {y}"
    if len(au) == 1:
        return f"{_last(au[0])}, {y}"
    if len(au) == 2:
        return f"{_last(au[0])} & {_last(au[1])}, {y}"
    return f"{_last(au[0])} et al., {y}"


def render(md: str, order: list[str], by_key: dict, style: str) -> str:
    num = {k: i + 1 for i, k in enumerate(order)}

    def rep(m):
        ks = [k.strip().lstrip("@") for k in m.group(1).split(";")]
        if style == "latex":
            return "\\cite{" + ",".join(ks) + "}"
        if style == "author-year":
            return "(" + "; ".join(author_year(by_key[k]) for k in ks) + ")"
        ns = sorted(num[k] for k in ks)
        return "[" + ", ".join(str(n) for n in ns) + "]"
    return CITE_RE.sub(rep, md)


def ref_line(m: dict) -> str:
    au = [" ".join(a.split()) for a in (m.get("authors") or [])]
    names = ", ".join(au[:6]) + (", et al." if len(au) > 6 else "")
    bits = [f"{names} ({m.get('year') or 'n.d.'})." if names else f"({m.get('year') or 'n.d.'}).", f"{m.get('title', '').rstrip('.')}."]
    if m.get("venue"):
        bits.append(f"*{m['venue']}*.")
    if m.get("doi"):
        bits.append(f"https://doi.org/{m['doi']}")
    elif m.get("arxiv_id"):
        bits.append(f"arXiv:{m['arxiv_id']}")
    return " ".join(bits)


def references(order: list[str], by_key: dict, style: str) -> list[str]:
    if style == "author-year":
        keys = sorted(order, key=lambda k: (_last((by_key[k].get("authors") or [""])[0]).lower(), str(by_key[k].get("year") or "")))
        return [ref_line(by_key[k]) for k in keys]
    return [f"[{i}] " + ref_line(by_key[k]) for i, k in enumerate(order, 1)]


# --------------------------------------------------------------------------- verification
def _similar(a: str, b: str) -> float:
    n = lambda s: re.sub(r"[^a-z0-9 ]", "", " ".join(str(s or "").lower().split()))
    return difflib.SequenceMatcher(None, n(a), n(b)).ratio()


def verify(meta: dict, email: str = "", timeout: int = 12) -> dict:
    """{'state': 'ok'|'mismatch'|'notfound'|'unchecked'|'none', 'how', 'title'} for one reference."""
    doi = meta.get("doi") or ""
    if doi:
        try:
            r = requests.get(f"https://api.crossref.org/works/{requests.utils.quote(doi)}", timeout=timeout,
                             headers={"User-Agent": "ekagra-scientific/1.0" + (f" (mailto:{email})" if email else "")})
        except requests.RequestException:
            return {"state": "unchecked", "how": "Crossref could not be reached"}
        if r.status_code == 404:
            return {"state": "notfound", "how": "Crossref does not know this DOI"}
        if r.status_code != 200:
            return {"state": "unchecked", "how": f"Crossref answered {r.status_code}"}
        try:
            t = ((r.json().get("message") or {}).get("title") or [""])[0]
        except ValueError:
            return {"state": "unchecked", "how": "Crossref sent an unreadable answer"}
        sim = _similar(t, meta.get("title", ""))
        return {"state": "ok" if sim >= 0.8 else "mismatch", "how": "DOI checked with Crossref", "title": t}
    if meta.get("arxiv_id") and meta.get("meta_from") in ("arXiv", "Zotero", "OpenAlex"):
        return {"state": "ok", "how": "arXiv record"}
    return {"state": "none", "how": "No DOI or arXiv id to check against"}
