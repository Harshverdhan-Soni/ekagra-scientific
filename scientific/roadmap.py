"""Paper Roadmap for ekagra. Scientific.

The AI reads the whole paper and returns the roadmap as JSON (the PAPER object of the
paper-roadmap skill, with bodies given as structured fields instead of HTML). This module
checks and repairs that JSON, verifies numbers against the paper text, escapes every string
(paper text and AI output are untrusted), builds the node bodies as HTML itself, and fills the
skill's own HTML template (skills/paper-roadmap/SKILL.md), so every roadmap looks the same.
"""
from __future__ import annotations

import html
import json
import re
from datetime import datetime
from pathlib import Path

SKILL_FILE = Path(__file__).resolve().parent.parent / "skills" / "paper-roadmap" / "SKILL.md"
TYPES = ("concept", "method", "model", "eq", "data", "result")
FLAG_KINDS = ("contradiction", "numbers", "missing", "reference", "format", "opportunity")
GENERAL_FOCUS = "General understanding of the paper"

# --------------------------------------------------------------------------- prompt
SYSTEM = r"""You turn a research paper into a study roadmap in the style of roadmap.sh, returned as JSON.
A vertical spine of the paper's sections; each section branches into short "leaf" nodes (concepts,
methods, models/tools, equations, datasets/metrics, results). The reader also gives a research focus:
tag the leaves that matter for it.

ACCURACY RULES (most important)
- Every number, name, equation and result must come from the paper. Never invent or estimate results.
- Copy numbers exactly as printed. If the paper is ambiguous, say so in the node.
- Write everything in your own words: never copy sentences from the paper (quote at most a few words,
  e.g. a method's name). Plain, clear English for a graduate student.
- Every leaf gives "p": the page number (from the === Page N === markers) where its content is stated.

STRUCTURE
- sections: 8-14 spine nodes following the paper's reasoning: problem -> questions/contributions ->
  prior work -> formulation -> each method stage -> theory -> setup -> results (2-3 sections if large)
  -> limits/future. "sec" is the paper's own section ref (e.g. "§4.2"). novel=true for sections holding
  the paper's own new contribution. "mn": a 1-2 word label for the 4-7 sections in "pipeline", else "".
- leaves ("nodes"): 3-7 per section (never fewer than 3; about 30-70 in total), split evenly between side "L"
  and "R". label: 2-7 words.
  t: concept | method | model | eq | data | result.
- body: 1-3 short paragraphs (2-5 sentences in total) explaining the node.
- eqs: the paper's numbered equations for this node, with the paper's numbering ("Eq. 3") and LaTeX.
- table: for results, exact numbers from the paper: {"head":[...], "rows":[[...]], "us": index of the
  paper's own method row or null}.
- hook: a one-line memory hook, only for the 5-10 most important ideas; else "".
- links: every leaf links to 1-4 other node ids (equation <-> method that uses it, question <-> result
  that answers it, dataset <-> result, limitation <-> component it qualifies). Only existing ids.
- pipeline: 4-7 section ids forming the memorable flow of the method.
- stats: 3-5 headline numbers that are the paper's point, copied exactly ({"v":"41%","l":"less context"}).

RELEVANCE to the reader's focus (on leaves only)
- rel = {"level":"high"|"med","why":"1-2 concrete sentences on HOW the reader could use it for their
  focus","kind":"Methods|Equations to reuse|Datasets|Metrics|Baselines|Hyperparameters|Tools & models|
  Results to cite|Reusable assets|Experiments to add|Core contributions to extend","snippet":"a copyable
  item: equation in plain text, hyperparameters, dataset + split, a pseudo-code step, or a headline result"}
- high = reusable as-is or with small changes; med = adjacent, inspiration, a baseline or dataset.
- Tag honestly: usually 15-35% of leaves. Leave rel out (null) when a leaf does not matter for the focus.

FLAGS & GAPS (check the paper against itself; report only what you verified)
- kind: contradiction | numbers | missing | reference | format | opportunity.
- numbers: recompute deltas, ratios, sums and reductions from the tables and flag claims that do not match.
- missing: reproducibility details (seeds, splits, hardware, code availability, hyperparameters).
- contradiction: abstract vs results, method vs implementation, wrong section pointers.
- opportunity: open problems and limitations the reader's focus could address.
- Each flag: {"kind","title","body","links":[node ids]}. Neutral wording.
- flagsNote: one sentence on what you checked.

GLOSSARY: every acronym in the paper: {"abbr","full","node": id where it is best explained or ""}.

MATHS (important): write EVERY mathematical expression as LaTeX inside \( ... \), wherever it appears:
body, why, hook, thesis, flag text. This includes short ones. Examples:
  "achieves a \(\tfrac{1}{2}(1 - 1/e)\) approximation"   (not "1/2(1-1/e)")
  "runs in \(O(|V|^2 \log |V|)\) time"                     (not "O(|V|2 log |V|)")
  "with budget \(T_{\max}\) and weights \(\alpha, \beta\)" (not "T_max", "alpha")
Equations go in "eqs" as LaTeX without delimiters. A "snippet" that is maths is plain LaTeX without
delimiters (it is rendered and copied as LaTeX). Never use $ signs. Escape backslashes in JSON strings.

Return ONLY this JSON object (no markdown fences, no comments):
{"short":"2-12 letters/digits naming the paper, e.g. GCPGRAPHRAG",
 "title":"...", "eyebrow":"Paper roadmap · First author et al. · Venue Year", "thesis":"2-3 sentences",
 "citation":"Authors, \"Title,\" Venue, Year.", "stats":[{"v":"...","l":"..."}], "pipeline":["s1","s3"],
 "flagsNote":"...",
 "sections":[{"id":"s1","sec":"§1","title":"...","mn":"","novel":false,"p":1,"body":["..."]}],
 "nodes":[{"id":"n1","s":"s1","side":"L","t":"concept","label":"...","novel":false,"p":2,
           "body":["..."],"eqs":[{"tag":"Eq. 1","tex":"..."}],"table":null,"hook":"","links":["n2"],"rel":null}],
 "flags":[{"kind":"missing","title":"...","body":"...","links":["n4"]}],
 "glossary":[{"abbr":"RAG","full":"Retrieval-Augmented Generation","node":"n1"}]}"""


def paper_text(pages: list[str], limit: int) -> tuple[str, int]:
    """Whole paper with page markers, cut to `limit` characters. -> (text, pages included)."""
    out, used, n = [], 0, 0
    for i, t in enumerate(pages, 1):
        block = f"=== Page {i} ===\n{t}\n"
        if used + len(block) > limit and out:
            break
        out.append(block[: max(0, limit - used)])
        used += len(block)
        n = i
    return "".join(out), n


def build_prompt(meta: dict, pages: list[str], focus: str, limit: int) -> tuple[str, int]:
    text, n = paper_text(pages, limit)
    head = (f"Title: {meta.get('title','')}\nAuthors: {', '.join(meta.get('authors') or [])}\n"
            f"Year: {meta.get('year') or ''}\nVenue: {meta.get('venue') or ''}\n")
    cut = "" if n >= len(pages) else f"\n(Only pages 1-{n} of {len(pages)} fit; say so in flagsNote.)\n"
    return (f"Reader's research focus: {focus}\n\n{head}{cut}\nThe paper:\n{text}\n\n"
            "Now return the roadmap JSON."), n


COMPARE_SYSTEM = SYSTEM.split("STRUCTURE")[0].replace(
    "You turn a research paper into a study roadmap", "You compare TWO research papers (A and B) as one study roadmap") + r"""
STRUCTURE (a comparison graph)
- sections: 5-8 spine nodes, each a point of comparison that fits these two papers, in a sensible order,
  e.g. Problem, Core idea, Model/architecture, Theory, Data, Evaluation setup, Results, Cost/efficiency,
  Limitations, When to use which. "sec" is a short tag ("Problem", "Results"). body: 1-3 short paragraphs
  saying how A and B compare on this point: what is shared, what differs, which is stronger and why.
  novel=true where one paper clearly goes beyond the other. "mn": 1-2 words for the 4-7 pipeline sections.
- leaves ("nodes"): for every section 1-3 leaves from paper A ("paper":"A") and 1-3 from paper B
  ("paper":"B"); if one paper says nothing on a point, add one leaf saying so. Keep each body to 1-2
  sentences: this map must stay compact. label: 2-7 words. t: concept |
  method | model | eq | data | result. "p" = page number in THAT paper (from its own === Paper X, Page N ===
  markers). body, eqs, table, hook as for a single paper; tables keep each paper's exact numbers.
- links: connect each leaf to its counterpart in the other paper on the same point, and to related leaves.
- pipeline: 4-7 section ids, the order to read the comparison.
- stats: 3-4 headline numbers, each label starting "A:" or "B:" ({"v":"41%","l":"A: less context"}).
- title: "A short name vs B short name". eyebrow: "Paper comparison · A first author Year · B first author Year".
  thesis: 2-3 sentences on how the papers relate. citation: both references, "A: ...; B: ...".

RELEVANCE to the reader's focus: as for one paper (rel on leaves of either paper, 15-35% of leaves).

FLAGS & GAPS (verified only)
- contradiction: the papers make claims that disagree.
- numbers: results that look comparable but are not (different datasets, splits, metrics or budgets), or
  claims that do not match their own tables.
- missing: details one paper gives and the other omits, needed to compare fairly.
- opportunity: problems neither paper solves, or ways to combine them, especially for the reader's focus.
- links: the leaves involved (from both papers).

GLOSSARY: the acronyms used in this map (at most 15).

""" + "MATHS" + SYSTEM.split("MATHS", 1)[1].replace('"sections":[{"id":"s1","sec":"§1"', '"sections":[{"id":"s1","sec":"Problem"').replace(
    '"nodes":[{"id":"n1","s":"s1","side":"L"', '"nodes":[{"id":"n1","s":"s1","paper":"A"')


def build_compare_prompt(a: dict, pages_a: list[str], b: dict, pages_b: list[str], focus: str, limit: int):
    """Both papers, each cut to its share of the limit. -> (prompt, pages of A read, pages of B read)."""
    la, lb = sum(len(x) for x in pages_a) + 1, sum(len(x) for x in pages_b) + 1
    share_a = max(int(limit * la / (la + lb)), limit // 4)
    ta, na = paper_text(pages_a, share_a)
    tb, nb = paper_text(pages_b, limit - min(share_a, len(ta)))
    ta, tb = ta.replace("=== Page ", "=== Paper A, Page "), tb.replace("=== Page ", "=== Paper B, Page ")
    def head(m, n, total, who):
        cut = "" if n >= total else f" (only pages 1-{n} of {total} fit)"
        return (f"PAPER {who}: {m.get('title','')}\nAuthors: {', '.join(m.get('authors') or [])}\n"
                f"Year: {m.get('year') or ''}  Venue: {m.get('venue') or ''}{cut}\n")
    prompt = (f"Reader's research focus: {focus}\n\n{head(a, na, len(pages_a), 'A')}{head(b, nb, len(pages_b), 'B')}\n"
              f"{ta}\n\n{tb}\n\nNow return the comparison roadmap JSON.")
    return prompt, na, nb


# --------------------------------------------------------------------------- parse + repair
def parse_json(text: str) -> dict:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except ValueError:
        a, b = t.find("{"), t.rfind("}")
        if a >= 0 and b > a:
            return json.loads(t[a:b + 1])
        raise


def salvage_json(text: str):
    """Parse the AI's JSON; if it was cut off, keep everything that arrived complete.
    -> (dict or None, was_cut)."""
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    try:
        return json.loads(t), False
    except ValueError:
        pass
    start = t.find("{")
    if start < 0:
        return None, True
    stack, safe, in_str, esc = [], [], False, False
    last, is_value = "", False          # last significant character; is the open string a value (not a key)?
    for i in range(start, len(t)):
        ch = t[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
                if is_value:            # a finished text value: also a safe place to cut
                    safe.append((i + 1, tuple(stack)))
                last = '"'
            continue
        if ch.isspace():
            continue
        if ch == '"':
            in_str = True
            top = stack[-1] if stack else ""
            is_value = (top == "{" and last == ":") or (top == "[" and last in "[,")
            continue
        last = ch
        if ch in "{[":
            stack.append(ch)
        elif ch in "}]":
            if not stack:
                break
            stack.pop()
            safe.append((i + 1, tuple(stack)))
            if not stack:
                break
    for pos, st in reversed(safe[-400:]):
        frag = t[start:pos].rstrip().rstrip(",")
        tail = "".join("}" if c == "{" else "]" for c in reversed(st))
        try:
            d = json.loads(frag + tail)
            if isinstance(d, dict):
                return d, True
        except ValueError:
            continue
    return None, True


STOP_REASONS = {
    "MAX_TOKENS": "it reached its length limit", "length": "it reached its length limit",
    "RECITATION": "it was copying text from the paper word for word",
    "SAFETY": "its safety filter stopped it", "PROHIBITED_CONTENT": "its content filter stopped it",
    "BLOCKLIST": "its content filter stopped it", "SPII": "its privacy filter stopped it",
    "MALFORMED_FUNCTION_CALL": "it produced a malformed answer", "OTHER": "of an unspecified problem on its side",
}


def stop_reason_text(finish) -> str:
    if not finish or finish in ("STOP", "stop"):
        return ""
    if str(finish).startswith("BLOCKED_"):
        return "it refused the request (" + str(finish)[8:].lower().replace("_", " ") + ")"
    return STOP_REASONS.get(finish, f"of '{finish}'")


RETRY_NOTE = """

IMPORTANT (second attempt: the first answer stopped early): keep the JSON compact (short bodies, fewer
leaves if needed) and write every sentence in your own words; do not copy any sentence from the paper."""


def _s(x, n=4000) -> str:
    return re.sub(r"\s+", " ", str(x or "")).strip()[:n]


def _paras(x) -> list[str]:
    if isinstance(x, str):
        x = re.split(r"\n\s*\n", x)
    return [_s(p, 2500) for p in (x or []) if _s(p)][:6]


def _page(x, total) -> int | None:
    try:
        n = int(x)
        return n if 1 <= n <= total else None
    except (TypeError, ValueError):
        return None


def normalise(d: dict, total_pages: int, compare: tuple[int, int] | None = None) -> tuple[dict, list[str]]:
    """Make the AI's JSON safe to render: unique ids, known types, links that exist, balanced sides.
    For a comparison, `compare` = (pages of A, pages of B): leaves carry "paper": "A" (left) or "B" (right).
    Returns (clean data, list of repairs made)."""
    fixes = []
    secs, seen = [], set()
    for i, s in enumerate(d.get("sections") or [], 1):
        sid = _s(s.get("id"), 20) or f"s{i}"
        if not re.fullmatch(r"[A-Za-z][\w-]{0,19}", sid) or sid in seen:
            sid = f"s{i}x"
        seen.add(sid)
        secs.append({"id": sid, "sec": _s(s.get("sec"), 20) or f"§{i}", "title": _s(s.get("title"), 80) or f"Section {i}",
                     "mn": _s(s.get("mn"), 24), "novel": bool(s.get("novel")), "p": _page(s.get("p"), total_pages),
                     "body": _paras(s.get("body"))})
    if not secs:
        raise ValueError("the AI returned no sections")
    sec_ids = {s["id"] for s in secs}
    nodes = []
    for i, n in enumerate(d.get("nodes") or [], 1):
        nid = _s(n.get("id"), 20) or f"n{i}"
        if not re.fullmatch(r"[A-Za-z][\w-]{0,19}", nid) or nid in seen:
            nid = f"n{i}x"
            fixes.append("renamed a duplicate node id")
        seen.add(nid)
        s = _s(n.get("s"), 20)
        if s not in sec_ids:
            fixes.append(f"dropped node '{_s(n.get('label'),40)}' (unknown section)")
            continue
        t = n.get("t") if n.get("t") in TYPES else "concept"
        paper = None
        if compare:
            paper = "B" if str(n.get("paper", "")).upper() == "B" or n.get("side") == "R" else "A"
            side, pages_of = ("L", compare[0]) if paper == "A" else ("R", compare[1])
        else:
            side, pages_of = ("L" if n.get("side") == "L" else "R"), total_pages
        eqs = [{"tag": _s(e.get("tag"), 20), "tex": str(e.get("tex") or "").strip()[:1500]}
               for e in (n.get("eqs") or []) if isinstance(e, dict) and str(e.get("tex") or "").strip()][:4]
        tb = n.get("table") if isinstance(n.get("table"), dict) else None
        table = None
        if tb and tb.get("head") and tb.get("rows"):
            head = [_s(h, 60) for h in tb["head"]][:10]
            rows = [[_s(c, 60) for c in r][:10] for r in tb["rows"] if isinstance(r, list)][:25]
            us = tb.get("us") if isinstance(tb.get("us"), int) and 0 <= tb["us"] < len(rows) else None
            table = {"head": head, "rows": rows, "us": us}
        rel = n.get("rel") if isinstance(n.get("rel"), dict) else None
        if rel and rel.get("level") in ("high", "med"):
            rel = {"level": rel["level"], "why": _s(rel.get("why"), 600), "kind": _s(rel.get("kind"), 40) or "Methods",
                   "snippet": str(rel.get("snippet") or "").strip()[:800]}
        else:
            rel = None
        nodes.append({"id": nid, "s": s, "side": side, "t": t, "paper": paper,
                      "label": _s(n.get("label"), 70) or "Untitled", "novel": bool(n.get("novel")),
                      "isnew": False, "p": _page(n.get("p"), pages_of), "body": _paras(n.get("body")),
                      "eqs": eqs, "table": table, "hook": _s(n.get("hook"), 300),
                      "links": [_s(x, 20) for x in (n.get("links") or [])][:8], "rel": rel})
    ids = sec_ids | {n["id"] for n in nodes}
    for n in nodes:
        good = [x for x in dict.fromkeys(n["links"]) if x in ids and x != n["id"]]
        if len(good) != len(n["links"]):
            fixes.append("removed links to missing nodes")
        n["links"] = good
    # keep each section's leaves on both sides (a comparison keeps A left, B right)
    for s in ([] if compare else secs):
        kids = [n for n in nodes if n["s"] == s["id"]]
        if len(kids) > 1 and len({k["side"] for k in kids}) == 1:
            for j, k in enumerate(kids):
                k["side"] = "L" if j % 2 == 0 else "R"
            fixes.append("balanced left/right branches")
    pipeline = [x for x in (d.get("pipeline") or []) if x in sec_ids][:7]
    for s in secs:
        if s["id"] in pipeline and not s["mn"]:
            s["mn"] = " ".join(s["title"].split()[:2])[:22]
    flags = []
    for f in d.get("flags") or []:
        if not isinstance(f, dict):
            continue
        kind = f.get("kind") if f.get("kind") in FLAG_KINDS else "missing"
        flags.append({"kind": kind, "title": _s(f.get("title"), 160) or "Flag", "body": _s(f.get("body"), 1500),
                      "links": [x for x in (f.get("links") or []) if x in ids][:8]})
    glossary = []
    for g in d.get("glossary") or []:
        if isinstance(g, dict) and _s(g.get("abbr")):
            glossary.append({"abbr": _s(g.get("abbr"), 30), "full": _s(g.get("full"), 160),
                             "node": g.get("node") if g.get("node") in ids else ""})
    short = re.sub(r"[^A-Za-z0-9]", "", str(d.get("short") or ""))[:12].upper() or "PAPER"
    data = {"short": short, "title": _s(d.get("title"), 300), "eyebrow": _s(d.get("eyebrow"), 200),
            "thesis": _s(d.get("thesis"), 1500), "citation": _s(d.get("citation"), 500),
            "stats": [{"v": _s(x.get("v"), 24), "l": _s(x.get("l"), 80)} for x in (d.get("stats") or [])
                      if isinstance(x, dict) and _s(x.get("v"))][:5],
            "pipeline": pipeline, "flagsNote": _s(d.get("flagsNote"), 400),
            "sections": secs, "nodes": nodes, "flags": flags, "glossary": glossary}
    return data, sorted(set(fixes))


# --------------------------------------------------------------------------- maths left as plain text
MATHY = re.compile(r"\\[a-zA-Z]{2,}|[≤≥≈≠∑∏∫√∞±×∈∉∀∃∂∇λμσθαβγδεπφψωΩΔΣ]|\^|_\{|\b\d+/\d+\s*\(|\bO\(|\|[A-Za-z]\s?\||\(1\s*[-−]\s*1/e\)")
TEXISH = re.compile(r"\\[a-zA-Z]+|[\^_]\{|[\^_][A-Za-z0-9]")


def _outside_math(t: str) -> str:
    return re.sub(r"\\\(.+?\\\)", " ", t)


def is_tex(t: str) -> bool:
    """A snippet written as LaTeX (rendered as maths, copied as LaTeX)."""
    return bool(TEXISH.search(t or "")) and "\\(" not in t


def bare_math(data: dict) -> list[tuple[tuple, str]]:
    """Texts that still contain maths outside \\( \\): [(where, text)]."""
    out = []
    def chk(where, t):
        if t and MATHY.search(_outside_math(t)):
            out.append((where, t))
    chk(("thesis",), data.get("thesis"))
    for i, s in enumerate(data["sections"]):
        for j, p in enumerate(s["body"]):
            chk(("sections", i, "body", j), p)
    for i, n in enumerate(data["nodes"]):
        for j, p in enumerate(n["body"]):
            chk(("nodes", i, "body", j), p)
        chk(("nodes", i, "hook"), n.get("hook"))
        if n.get("rel"):
            chk(("nodes", i, "rel", "why"), n["rel"].get("why"))
    for i, f in enumerate(data["flags"]):
        chk(("flags", i, "body"), f.get("body"))
    return out


def _set(data, where, value):
    obj = data
    for k in where[:-1]:
        obj = obj[k]
    obj[where[-1]] = value


MATH_FIX_SYSTEM = r"""Each item is a sentence or short paragraph from a study note about a research paper. Some maths in
it is written as plain text. Rewrite each item with EVERY mathematical expression in LaTeX inside \( ... \)
(e.g. "a 1/2(1-1/e) approximation" -> "a \(\tfrac{1}{2}(1 - 1/e)\) approximation"; "O(|V|2 log |V|)" ->
"\(O(|V|^2 \log |V|)\)"; "T_max" -> "\(T_{\max}\)"). Keep every word and number exactly; change nothing else.
Text already inside \( \) stays as it is. Return JSON: {"items":[{"i":0,"text":"..."}]} with the same i values."""


def repair_math(data: dict, llm) -> int:
    """One extra AI call for texts with maths left as plain text. Each repaired text is kept only if
    its words and numbers are unchanged. -> number of texts repaired."""
    from .papers import same_wording
    todo = bare_math(data)[:60]
    if not todo:
        return 0
    payload = json.dumps({"items": [{"i": k, "text": t} for k, (_, t) in enumerate(todo)]}, ensure_ascii=False)
    try:
        got = parse_json(llm(MATH_FIX_SYSTEM, payload, max_tokens=8000, json_mode=True)).get("items") or []
    except Exception:  # noqa: BLE001  (the roadmap is still fine without this)
        return 0
    fixed = 0
    for it in got:
        try:
            k, new = int(it.get("i")), _s(it.get("text"), 2500)
        except (TypeError, ValueError):
            continue
        if 0 <= k < len(todo) and new and "\\(" in new and same_wording(todo[k][1], new):
            _set(data, todo[k][0], new)
            fixed += 1
    return fixed


# --------------------------------------------------------------------------- thin roadmaps
EXPAND_SYSTEM = SYSTEM.split("Return ONLY this JSON object")[0] + r"""
TASK NOW: a roadmap of this paper was started but some sections have too few leaves. Add leaves ONLY for the
sections listed, so each listed section ends up with 3-6 leaves in total. Do not repeat existing leaves.
Use new ids x1, x2, ... Link new leaves to existing ids where it makes sense.
Return ONLY: {"nodes":[{"id":"x1","s":"<section id>","side":"L","t":"method","label":"...","p":3,
"body":["..."],"eqs":[],"table":null,"hook":"","links":["n2"],"rel":null}]}"""


def thin_sections(data: dict, minimum: int = 3) -> list[dict]:
    return [s for s in data["sections"] if sum(1 for n in data["nodes"] if n["s"] == s["id"]) < minimum]


def expand_prompt(data: dict, focus: str, paper: str, thin: list[dict]) -> str:
    existing = [{"id": n["id"], "s": n["s"], "label": n["label"]} for n in data["nodes"]]
    want = [{"id": s["id"], "sec": s["sec"], "title": s["title"],
             "has": sum(1 for n in data["nodes"] if n["s"] == s["id"])} for s in thin]
    return (f"Reader's research focus: {focus}\n\n"
            f"Sections that need more leaves:\n{json.dumps(want, ensure_ascii=False)}\n\n"
            f"Existing leaves (do not repeat):\n{json.dumps(existing, ensure_ascii=False)}\n\n"
            f"The paper:\n{paper}\n\nNow return the JSON with the new leaves.")


def merge_nodes(raw: dict, new_nodes: list) -> dict:
    """Raw (un-normalised) roadmap dict with extra leaves appended, ids kept unique."""
    have = {n.get("id") for n in raw.get("nodes") or []} | {s.get("id") for s in raw.get("sections") or []}
    k = 1
    for n in new_nodes or []:
        if not isinstance(n, dict):
            continue
        while f"x{k}" in have:
            k += 1
        if n.get("id") in have or not n.get("id"):
            n["id"] = f"x{k}"
        have.add(n["id"])
        raw.setdefault("nodes", []).append(n)
    return raw


# --------------------------------------------------------------------------- number check
NUM = re.compile(r"(?<![\w.])\d+(?:\.\d+)?%?|(?<![\w.])\.\d+")


def _norm(text: str) -> str:
    return (text.replace("\u2212", "-").replace("\u2013", "-").replace("\u2009", " ").replace("\u00a0", " "))


def _significant(num: str) -> bool:
    """Numbers worth checking: decimals, percentages and anything with 3+ digits (not years/refs)."""
    n = num.rstrip("%")
    if "." in n or num.endswith("%"):
        return True
    return len(n) >= 3 and not (1900 <= int(n) <= 2100)


def check_numbers(data: dict, pages: list[str]) -> tuple[list[str], list[tuple[str, str]]]:
    """Find numbers in stats, tables and bodies that do not appear in the paper.
    Drops unverifiable stats. -> (dropped stats, [(node label, number)])."""
    hay = _norm(" ".join(pages))
    found_nums = set(NUM.findall(hay))
    found_nums |= {x.rstrip("%") for x in found_nums}

    def ok(num: str) -> bool:
        return num in found_nums or num.rstrip("%") in found_nums

    dropped = []
    keep = []
    for st in data["stats"]:
        nums = [x for x in NUM.findall(_norm(st["v"]))]
        if nums and not all(ok(x) for x in nums):
            dropped.append(f'{st["v"]} ({st["l"]})')
        else:
            keep.append(st)
    data["stats"] = keep
    missing = []
    for n in data["nodes"]:
        texts = list(n["body"]) + ([" ".join(" ".join(r) for r in n["table"]["rows"])] if n["table"] else [])
        for t in texts:
            t = re.sub(r"\\\(.+?\\\)", " ", _norm(t))          # skip maths
            for num in NUM.findall(t):
                if _significant(num) and not ok(num):
                    missing.append((n["label"], num))
    return dropped, list(dict.fromkeys(missing))


# --------------------------------------------------------------------------- build HTML
E = lambda s: html.escape(str(s or ""), quote=True)  # noqa: E731


def _tex(t: str) -> str:
    """LaTeX kept as written but made HTML-safe (KaTeX/MathJax read the decoded text)."""
    return html.escape(t, quote=False)


def _text_with_math(t: str) -> str:
    out, last = [], 0
    for m in re.finditer(r"\\\((.+?)\\\)", t):
        out.append(E(t[last:m.start()]))
        out.append(r"\(" + _tex(m.group(1)) + r"\)")
        last = m.end()
    out.append(E(t[last:]))
    return "".join(out)


def _body(item: dict, papers: dict | None = None) -> str:
    parts = []
    for e in item.get("eqs") or []:
        parts.append(f'<div class="eq"><span class="tag">{E(e["tag"])}</span>\\[{_tex(e["tex"])}\\]</div>')
    parts += [f"<p>{_text_with_math(p)}</p>" for p in item.get("body") or []]
    tb = item.get("table")
    if tb:
        head = "".join(f"<th>{E(h)}</th>" for h in tb["head"])
        rows = "".join(f'<tr class="{"us" if tb["us"] == i else ""}">' + "".join(f"<td>{E(c)}</td>" for c in r) + "</tr>"
                       for i, r in enumerate(tb["rows"]))
        parts.append(f'<div class="tbl"><table><tr>{head}</tr>{rows}</table></div>')
    if item.get("hook"):
        parts.append(f'<div class="hook"><b>Memory hook</b>{_text_with_math(item["hook"])}</div>')
    if item.get("p"):
        pg = int(item["p"])
        if papers and item.get("paper") in papers:
            who = item["paper"]
            parts.append(f'<p class="srcp">Source: <a href="#" data-page="{pg}" data-paper="{E(papers[who]["id"])}">'
                         f'page {pg} of paper {who}</a></p>')
        else:
            parts.append(f'<p class="srcp">Source: <a href="#" data-page="{pg}">page {pg} of the paper</a></p>')
    return "".join(parts)


def _snippet(t: str) -> str:
    """Snippets written as LaTeX are rendered as maths (the reuse kit still copies the LaTeX)."""
    t = (t or "").strip()
    return E(r"\(" + t + r"\)") if is_tex(t) else E(t)


def to_template_data(data: dict, focus: str, papers: dict | None = None) -> dict:
    """The skill's PAPER object: every string escaped, bodies as HTML built here.
    `papers` (comparison only): {"A": {"id", "title"}, "B": {...}}."""
    M = _text_with_math
    secs = [{"id": s["id"], "sec": E(s["sec"]), "title": E(s["title"]), "mn": E(s["mn"]), "novel": s["novel"],
             "body": _body(s)} for s in data["sections"]]
    nodes = []
    for n in data["nodes"]:
        label = n["label"]
        if papers and n.get("paper"):
            label = f'{n["paper"]} · {label}'
        o = {"id": n["id"], "s": n["s"], "side": n["side"], "t": n["t"], "label": E(label),
             "novel": n["novel"], "isnew": n["isnew"], "links": n["links"], "body": _body(n, papers)}
        if n["rel"]:
            o["rel"] = {"level": n["rel"]["level"], "why": M(n["rel"]["why"]), "kind": E(n["rel"]["kind"]),
                        "snippet": _snippet(n["rel"]["snippet"])}
        nodes.append(o)
    return {"short": data["short"], "title": E(data["title"]), "eyebrow": E(data["eyebrow"]),
            "thesis": M(data["thesis"]), "focus": E(focus), "citation": E(data["citation"]),
            "stats": [{"v": E(s["v"]), "l": M(s["l"])} for s in data["stats"]], "pipeline": data["pipeline"],
            "flagsNote": E(data["flagsNote"]), "sections": secs, "nodes": nodes,
            "flags": [{"kind": f["kind"], "title": M(f["title"]), "body": M(f["body"]), "links": f["links"]}
                      for f in data["flags"]],
            "glossary": [{"abbr": E(g["abbr"]), "full": E(g["full"]), "node": g["node"]} for g in data["glossary"]]}


def template() -> str:
    s = SKILL_FILE.read_text(encoding="utf-8")
    m = re.search(r"````html\n(.*?)\n````", s, re.S)
    if not m:
        raise RuntimeError("The paper-roadmap template was not found in skills/paper-roadmap/SKILL.md.")
    return m.group(1)


KATEX_SHIM = r"""<link rel="stylesheet" href="/static/katex/katex.min.css">
<script src="/static/katex/katex.min.js"></script>
<style>
.mth{background:color-mix(in srgb,#2b78e4 12%,transparent);border-radius:5px;padding:1px 4px;margin:0 1px;
  box-shadow:inset 0 0 0 1px color-mix(in srgb,#2b78e4 25%,transparent);white-space:nowrap}
.mth .katex{font-size:1.04em}
.snip .mth{background:none;box-shadow:none;white-space:normal;padding:0}
.eq .katex-display{margin:.3em 0}
</style>
<script>
/* MathJax stand-in: renders \( \) and \[ \] with the KaTeX bundled in the app (works offline);
   inline maths is marked the same way as in the rest of ekagra. Scientific. */
(function(){
  const dec=t=>{const a=document.createElement('textarea');a.innerHTML=t;return a.value};
  function render(el){
    if(!el||!window.katex) return;
    el.innerHTML=el.innerHTML.replace(/\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)/g,(m,d,i)=>{
      const disp=d!==undefined, tex=dec(disp?d:i);
      try{const h=katex.renderToString(tex,{displayMode:disp,throwOnError:false,strict:'ignore'});
          return disp?h:'<span class="mth" title="'+tex.replace(/"/g,'&quot;').replace(/</g,'&lt;')+'">'+h+'</span>'}catch(e){return m}});
  }
  window.MathJax={typesetPromise:els=>{(els||[]).forEach(render);return Promise.resolve()}};
  addEventListener('load',()=>['h-thesis','h-stats'].forEach(id=>render(document.getElementById(id))));
})();
</script>"""

APP_SCRIPT = r"""<style>.srcp{font-size:13px;color:var(--muted)}.srcp a{color:var(--focus);font-weight:600}</style>
<script>
/* Inside ekagra. Scientific: "page N" links turn the PDF beside the roadmap to that page
   (in a comparison, a page of the other paper opens that paper's PDF). */
document.addEventListener('click',e=>{const a=e.target.closest('a[data-page]'); if(!a) return; e.preventDefault();
  const pg=+a.dataset.page, other=a.dataset.paper;
  try{ const P=window.parent; if(P&&P!==window&&P.sciOpenPage){ P.sciOpenPage(other||null,pg); return } }catch(err){}
  if(other) window.open('/api/sci/papers/'+other+'/pdf#page='+pg,'_blank');});
</script>"""

STANDALONE_SCRIPT = r"""<style>.srcp{font-size:13px;color:var(--muted)}</style>
<script>document.addEventListener('click',e=>{const a=e.target.closest('a[data-page]'); if(a) e.preventDefault()});</script>"""


COMPARE_CSS = """<style>
.cmp-legend{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:0 0 14px;font-size:13px}
.cmp-legend span{border:1.5px solid var(--line);border-radius:8px;padding:6px 10px;background:var(--surface);max-width:48%}
.cmp-legend .a{border-color:#0e7a6e}.cmp-legend .b{border-color:#6d3fd6;text-align:right}
.cmp-legend b{font-family:var(--f-mono);font-size:11px;letter-spacing:.06em;margin-right:6px}
.cmp-legend .a b{color:#0e7a6e}.cmp-legend .b b{color:#6d3fd6}
.col.L .node.sub{border-left:5px solid #0e7a6e}.col.R .node.sub{border-right:5px solid #6d3fd6}
@media (max-width:820px){.cmp-legend span{max-width:100%}}
</style>"""


def build_html(data: dict, focus: str, *, in_app: bool = True, theme: str = "light", papers: dict | None = None) -> str:
    """The roadmap page. `papers` makes it a comparison: {"A": {"id", "title"}, "B": {...}}."""
    tpl = template()
    payload = json.dumps(to_template_data(data, focus, papers), ensure_ascii=False)
    payload = payload.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    a, b = "/*__PAPER_DATA_START__*/", "/*__PAPER_DATA_END__*/"
    i, j = tpl.index(a), tpl.index(b)
    tpl = tpl[:i] + a + "\nconst PAPER=" + payload + ";\n" + tpl[j:]
    tpl = tpl.replace("__SHORT__", E(data["short"]))
    # don't escape text twice: strings arrive already escaped
    tpl = tpl.replace("const esc=s=>String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));",
                      "const esc=s=>String(s).replace(/&(?!(amp|lt|gt|quot|#39|#x27);)/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');")
    tpl = tpl.replace("let mode=load('theme','light');", f"let mode=load('theme','{'dark' if theme == 'dark' else 'light'}');")
    # these fields hold escaped text, so they are inserted as HTML (safe: every string was escaped above)
    for el in ("h-eyebrow", "h-title", "h-thesis"):
        tpl = tpl.replace(f"document.getElementById('{el}').textContent=", f"document.getElementById('{el}').innerHTML=")
    tpl = tpl.replace("document.getElementById('d-title').textContent=title;", "document.getElementById('d-title').innerHTML=title;")
    tpl = tpl.replace("p.style.setProperty('--c',pillColor); p.textContent=pillText;", "p.style.setProperty('--c',pillColor); p.innerHTML=pillText;")
    # the copied Markdown reuse kit should be plain text, not HTML entities
    tpl = tpl.replace("function kitText(){", "function kitText(){const dec=x=>{const a=document.createElement('textarea');a.innerHTML=x;return a.value};")
    tpl = tpl.replace("  return t;\n}\nfunction openPanel", "  return dec(t);\n}\nfunction openPanel")
    if in_app:
        tpl = re.sub(r"<script>\s*window\.MathJax=\{.*?</script>\s*<script src=\"https://cdnjs[^\"]*mathjax[^\"]*\" async></script>",
                     lambda _m: KATEX_SHIM, tpl, flags=re.S)
    # split the page content into head (title, fonts, style) and body
    k = tpl.index('<div class="wrap">')
    head, body = tpl[:k], tpl[k:]
    if papers:
        legend = (f'<div class="cmp-legend"><span class="a"><b>LEFT · A</b>{E(papers["A"]["title"])}</span>'
                  f'<span class="b"><b>RIGHT · B</b>{E(papers["B"]["title"])}</span></div>')
        body = body.replace('<div class="wrap">', '<div class="wrap">' + legend, 1)
        head += COMPARE_CSS
    extra = APP_SCRIPT if in_app else STANDALONE_SCRIPT
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1,viewport-fit=cover\">\n"
            f"{head}\n</head>\n<body>\n{body}\n{extra}\n</body>\n</html>\n")


# --------------------------------------------------------------------------- storage
def save(path: Path, data: dict, focus: str, by: str, pages_read, total, fixes, dropped, missing, extra=None) -> dict:
    info = {"focus": focus, "by": by, "created": datetime.now().isoformat(timespec="seconds"),
            "pages_read": pages_read, "pages": total, "fixes": fixes, "dropped_stats": dropped,
            "unverified": [{"node": a, "num": b} for a, b in missing],
            "counts": {"sections": len(data["sections"]), "nodes": len(data["nodes"]),
                       "relevant": sum(1 for n in data["nodes"] if n["rel"]),
                       "high": sum(1 for n in data["nodes"] if n["rel"] and n["rel"]["level"] == "high"),
                       "flags": len(data["flags"]), "glossary": len(data["glossary"])}}
    info.update(extra or {})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"info": info, "data": data}, ensure_ascii=False), encoding="utf-8")
    return info


def load(path: Path) -> dict | None:
    """A saved roadmap: pass the paper folder (its roadmap.json) or the JSON file itself."""
    path = Path(path)
    if path.is_dir():
        path = path / "roadmap.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def add_app_flags(data: dict, dropped: list[str], missing: list[tuple[str, str]], pages_read, total, math_fixed: int = 0,
                  cut: str = "") -> None:
    """Make the app's own checks visible in the Flags & gaps panel."""
    ids = {n["label"]: n["id"] for n in data["nodes"]}
    if missing:
        lines = "; ".join(f"{num} in “{lab}”" for lab, num in missing[:20])
        data["flags"].insert(0, {"kind": "numbers", "title": "Numbers the app could not find in the paper",
                                 "body": "These numbers in the roadmap do not appear in the paper's text. They may be "
                                         "derived values or AI mistakes; check them against the PDF before relying on "
                                         f"them: {lines}.",
                                 "links": list(dict.fromkeys(ids[lab] for lab, _ in missing if lab in ids))[:8]})
    if dropped:
        data["flags"].insert(0, {"kind": "numbers", "title": "Headline numbers removed",
                                 "body": "These headline numbers were not found in the paper and were left out: "
                                         + "; ".join(dropped) + ".", "links": []})
    note = data.get("flagsNote") or ""
    app_note = "The app checked every id and link, and looked up each decimal, percentage and large number in the paper's text."
    if math_fixed:
        app_note += f" Maths written as plain text was marked up in {math_fixed} place(s), wording checked unchanged."
    if isinstance(pages_read, (list, tuple)):
        for who, a, b in zip("AB", pages_read, total):
            if a < b:
                app_note += f" Only pages 1-{a} of {b} of paper {who} fitted the AI's limit."
    elif pages_read < total:
        app_note += f" Only pages 1-{pages_read} of {total} fitted the AI's limit."
    data["flagsNote"] = (note + " " + app_note).strip()
    if cut:                                   # first in the panel: the most important thing to know
        data["flags"].insert(0, {"kind": "missing", "title": "The AI's answer was cut short",
                                 "body": f"The AI stopped before finishing because {cut}. Everything shown arrived complete, "
                                         "but some branches, flags or glossary entries may be missing. Remake to try again.",
                                 "links": []})
