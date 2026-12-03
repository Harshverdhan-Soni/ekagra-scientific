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
- Explain in your own words (no long quotes). Plain, clear English for a graduate student.
- Every leaf gives "p": the page number (from the === Page N === markers) where its content is stated.

STRUCTURE
- sections: 8-14 spine nodes following the paper's reasoning: problem -> questions/contributions ->
  prior work -> formulation -> each method stage -> theory -> setup -> results (2-3 sections if large)
  -> limits/future. "sec" is the paper's own section ref (e.g. "§4.2"). novel=true for sections holding
  the paper's own new contribution. "mn": a 1-2 word label for the 4-7 sections in "pipeline", else "".
- leaves ("nodes"): 3-7 per section, split evenly between side "L" and "R". label: 2-7 words.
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

MATHS: write maths as LaTeX. Inline maths inside text: \( ... \). Equations go in "eqs" (no delimiters).
Never use $ signs. Remember to escape backslashes in JSON strings.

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


def normalise(d: dict, total_pages: int) -> tuple[dict, list[str]]:
    """Make the AI's JSON safe to render: unique ids, known types, links that exist, balanced sides.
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
        nodes.append({"id": nid, "s": s, "side": "L" if n.get("side") == "L" else "R", "t": t,
                      "label": _s(n.get("label"), 70) or "Untitled", "novel": bool(n.get("novel")),
                      "isnew": False, "p": _page(n.get("p"), total_pages), "body": _paras(n.get("body")),
                      "eqs": eqs, "table": table, "hook": _s(n.get("hook"), 300),
                      "links": [_s(x, 20) for x in (n.get("links") or [])][:8], "rel": rel})
    ids = sec_ids | {n["id"] for n in nodes}
    for n in nodes:
        good = [x for x in dict.fromkeys(n["links"]) if x in ids and x != n["id"]]
        if len(good) != len(n["links"]):
            fixes.append("removed links to missing nodes")
        n["links"] = good
    # keep each section's leaves on both sides
    for s in secs:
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


def _body(item: dict) -> str:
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
        parts.append(f'<div class="hook"><b>Memory hook</b>{E(item["hook"])}</div>')
    if item.get("p"):
        parts.append(f'<p class="srcp">Source: <a href="#" data-page="{int(item["p"])}">page {int(item["p"])} of the paper</a></p>')
    return "".join(parts)


def to_template_data(data: dict, focus: str) -> dict:
    """The skill's PAPER object: every string escaped, bodies as HTML built here."""
    secs = [{"id": s["id"], "sec": E(s["sec"]), "title": E(s["title"]), "mn": E(s["mn"]), "novel": s["novel"],
             "body": _body(s)} for s in data["sections"]]
    nodes = []
    for n in data["nodes"]:
        o = {"id": n["id"], "s": n["s"], "side": n["side"], "t": n["t"], "label": E(n["label"]),
             "novel": n["novel"], "isnew": n["isnew"], "links": n["links"], "body": _body(n)}
        if n["rel"]:
            o["rel"] = {"level": n["rel"]["level"], "why": E(n["rel"]["why"]), "kind": E(n["rel"]["kind"]),
                        "snippet": E(n["rel"]["snippet"])}
        nodes.append(o)
    return {"short": data["short"], "title": E(data["title"]), "eyebrow": E(data["eyebrow"]),
            "thesis": E(data["thesis"]), "focus": E(focus), "citation": E(data["citation"]),
            "stats": [{"v": E(s["v"]), "l": E(s["l"])} for s in data["stats"]], "pipeline": data["pipeline"],
            "flagsNote": E(data["flagsNote"]), "sections": secs, "nodes": nodes,
            "flags": [{"kind": f["kind"], "title": E(f["title"]), "body": E(f["body"]), "links": f["links"]}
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
<script>
/* MathJax stand-in: renders \( \) and \[ \] with the KaTeX bundled in the app (works offline). */
(function(){
  const dec=t=>{const a=document.createElement('textarea');a.innerHTML=t;return a.value};
  function render(el){
    el.innerHTML=el.innerHTML.replace(/\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)/g,(m,d,i)=>{
      try{return katex.renderToString(dec(d!==undefined?d:i),{displayMode:d!==undefined,throwOnError:false,strict:'ignore'})}catch(e){return m}});
  }
  window.MathJax={typesetPromise:els=>{(els||[]).forEach(el=>el&&render(el));return Promise.resolve()}};
})();
</script>"""

APP_SCRIPT = r"""<style>.srcp{font-size:13px;color:var(--muted)}.srcp a{color:var(--focus);font-weight:600}</style>
<script>
/* Inside ekagra. Scientific: "page N" links turn the PDF beside the roadmap to that page. */
document.addEventListener('click',e=>{const a=e.target.closest('a[data-page]'); if(!a) return; e.preventDefault();
  try{ if(window.parent&&window.parent!==window&&window.parent.sciShowPage){ window.parent.sciShowPage(+a.dataset.page); return } }catch(err){}
  a.textContent='page '+a.dataset.page+' of the paper (open the PDF to see it)';});
</script>"""

STANDALONE_SCRIPT = r"""<style>.srcp{font-size:13px;color:var(--muted)}</style>
<script>document.addEventListener('click',e=>{const a=e.target.closest('a[data-page]'); if(a) e.preventDefault()});</script>"""


def build_html(data: dict, focus: str, *, in_app: bool = True, theme: str = "light") -> str:
    tpl = template()
    payload = json.dumps(to_template_data(data, focus), ensure_ascii=False)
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
    extra = APP_SCRIPT if in_app else STANDALONE_SCRIPT
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1,viewport-fit=cover\">\n"
            f"{head}\n</head>\n<body>\n{body}\n{extra}\n</body>\n</html>\n")


# --------------------------------------------------------------------------- storage
def save(folder: Path, data: dict, focus: str, by: str, pages_read: int, total: int, fixes, dropped, missing) -> dict:
    info = {"focus": focus, "by": by, "created": datetime.now().isoformat(timespec="seconds"),
            "pages_read": pages_read, "pages": total, "fixes": fixes, "dropped_stats": dropped,
            "unverified": [{"node": a, "num": b} for a, b in missing],
            "counts": {"sections": len(data["sections"]), "nodes": len(data["nodes"]),
                       "relevant": sum(1 for n in data["nodes"] if n["rel"]),
                       "high": sum(1 for n in data["nodes"] if n["rel"] and n["rel"]["level"] == "high"),
                       "flags": len(data["flags"]), "glossary": len(data["glossary"])}}
    (folder / "roadmap.json").write_text(json.dumps({"info": info, "data": data}, ensure_ascii=False), encoding="utf-8")
    return info


def load(folder: Path) -> dict | None:
    try:
        return json.loads((folder / "roadmap.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def add_app_flags(data: dict, dropped: list[str], missing: list[tuple[str, str]], pages_read: int, total: int) -> None:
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
    if pages_read < total:
        app_note += f" Only pages 1-{pages_read} of {total} fitted the AI's limit."
    data["flagsNote"] = (note + " " + app_note).strip()
