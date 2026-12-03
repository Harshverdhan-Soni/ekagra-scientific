"""Research-gap finder for ekagra. Scientific (Phase 2).

Combines, for every paper in a project, what is known to be open or weak — the roadmap's flags (open problems,
missing details, contradictions), the notes' "Limitations and open questions", and the paper's own passages on
limitations and future work — into candidate research questions. Every question must cite its papers
([P2 p7¶3]); evidence that does not point at a real paper and passage is dropped, and so is a question left
without evidence.
"""
from __future__ import annotations

import re

from .qa import LANG_RULES
from .roadmap import salvage_json

CUES = re.compile(r"\b(limitation|limited|future work|future research|open (?:problem|question|challenge)|remain[s]? "
                  r"(?:open|unclear|unexplored|challenging)|we leave|left for future|beyond the scope|not (?:address|consider|"
                  r"evaluate|explore)|does not (?:address|consider|generali[sz]e|scale)|fail(?:s|ed)? to|challenge[s]?|"
                  r"drawback|shortcoming|caveat|threat[s]? to validity|however,|unfortunately|cannot|restricted to|only (?:on|for|"
                  r"evaluated)|small(?:er)? (?:dataset|sample)|lack(?:s|ing)? of)\b", re.I)
TYPES = ("open problem", "contradiction", "missing evaluation", "unexplored combination", "scaling", "generalisation",
         "reproducibility", "data gap")
LEVELS = ("low", "medium", "high")

SYSTEM = """You help a researcher find research gaps across a set of papers (P1, P2, ...).

For each paper you get: its title and year, flags from its roadmap (open problems, missing details,
contradictions), its notes on limitations, and passages from the paper itself, each marked like [p7¶3].

Find 4-8 candidate RESEARCH QUESTIONS that the papers together leave open. Good questions:
- come from real limitations, open problems, contradictions between papers, missing evaluations, or methods
  never combined with a setting another paper studies;
- are specific and answerable in a thesis or paper (not "improve accuracy");
- prefer gaps that span two or more papers.
Every question MUST cite its evidence as {{"paper": "P2", "cite": "p7¶3", "says": "what the passage says, in your words"}}.
Use only passage marks that were given for that paper (or "flag" / "notes" when the evidence is a flag or the notes).
Do not invent results or papers. If the papers support fewer questions, give fewer.
{focus}
LANGUAGE: {lang}

Return ONLY JSON:
{{"summary": "2-3 sentences on what the papers cover and where they stop",
 "themes": ["3-6 short theme labels"],
 "questions": [{{"q": "the research question", "type": "{types}",
   "why": "2-3 sentences: what is missing and why it matters",
   "evidence": [{{"paper": "P1", "cite": "p7¶3", "says": "..."}}],
   "approach": "1-2 sentences on how one might study it", "novelty": "one sentence on what would be new",
   "difficulty": "low|medium|high"}}]}}"""


def evidence_passages(ps: list[dict], k: int = 8, limit: int = 3800) -> list[dict]:
    """The paper's own passages about limitations and future work (plus its conclusion), best first."""
    scored = []
    n = len(ps)
    for i, p in enumerate(ps):
        hits = len(CUES.findall(p["text"]))
        late = 1 if i > n * 0.6 else 0
        if hits or (late and re.search(r"\bconclu", p["text"], re.I)):
            scored.append((hits * 2 + late, i))
    scored.sort(key=lambda x: (-x[0], x[1]))
    out, size = [], 0
    for _, i in scored[:k * 2]:
        t = ps[i]["text"]
        if size + len(t) > limit:
            continue
        out.append(ps[i])
        size += len(t)
        if len(out) >= k:
            break
    return sorted(out, key=lambda p: (p["p"], p["n"]))


def notes_limits(md: str, limit: int = 900) -> str:
    m = re.search(r"^##\s*Limitations[^\n]*\n(.*?)(?=^##\s|\Z)", md or "", re.S | re.M)
    return " ".join(m.group(1).split())[:limit] if m else ""


def paper_block(i: int, p: dict, cap: int) -> str:
    lines = [f"=== P{i}: {p['title']} ({p.get('year') or 'n.d.'}) ==="]
    if p.get("flags"):
        lines.append("Roadmap flags:")
        lines += [f"- [{f['kind']}] {f['title']}: {f['body'][:300]}" for f in p["flags"][:8]]
    if p.get("limits"):
        lines.append("Notes (limitations): " + p["limits"])
    lines.append("Passages:")
    used = sum(len(x) for x in lines)
    for x in p["passages"]:
        line = f"[p{x['p']}¶{x['n']}] {x['text']}"
        if used + len(line) > cap:
            break
        lines.append(line)
        used += len(line)
    return "\n".join(lines)


def build_prompt(papers: list[dict], limit: int) -> str:
    cap = max(1500, min(4500, (limit - 3000) // max(1, len(papers))))
    return "\n\n".join(paper_block(i, p, cap) for i, p in enumerate(papers, 1)) + "\n\nNow find the research questions."


def system_prompt(lang: str, focus: str) -> str:
    f = (f"\nThe researcher's own focus: \"{focus}\". Prefer questions that serve this focus, and say how in 'why'.\n"
         if focus else "")
    return SYSTEM.format(focus=f, lang=LANG_RULES.get(lang, LANG_RULES["en"]), types="|".join(TYPES))


def _s(x, n=600) -> str:
    return " ".join(str(x or "").split())[:n]


def normalise(raw: dict, papers: list[dict]) -> tuple[dict, int]:
    """Clean the AI's answer; drop evidence that does not point at a real paper/passage. -> (result, dropped)."""
    keys = [{f"p{x['p']}¶{x['n']}" for x in p["passages"]} for p in papers]
    pages = [p.get("pages") or 0 for p in papers]
    dropped = 0
    qs = []
    for q in (raw.get("questions") or [])[:10]:
        if not isinstance(q, dict) or not _s(q.get("q")):
            continue
        ev = []
        for e in q.get("evidence") or []:
            if not isinstance(e, dict):
                continue
            m = re.fullmatch(r"\s*P?(\d+)\s*", str(e.get("paper") or ""))
            if not m or not 1 <= int(m.group(1)) <= len(papers):
                dropped += 1
                continue
            k = int(m.group(1)) - 1
            cite = str(e.get("cite") or "").strip().lower().replace(" ", "").replace("[", "").replace("]", "")
            cite = cite.replace("para", "¶").replace("§", "¶")
            page = None
            if cite in ("flag", "notes", "roadmap"):
                pass
            elif cite in keys[k]:
                page = int(re.match(r"p(\d+)", cite).group(1))
            else:
                pm = re.match(r"p\.?(\d+)", cite)
                if pm and 1 <= int(pm.group(1)) <= max(1, pages[k]):
                    page, cite = int(pm.group(1)), f"p{pm.group(1)}"
                else:
                    dropped += 1
                    continue
            ev.append({"paper": k, "cite": cite, "page": page, "says": _s(e.get("says"), 300)})
        if not ev:
            dropped += 1
            continue
        qs.append({"q": _s(q.get("q"), 400), "type": q.get("type") if q.get("type") in TYPES else "open problem",
                   "why": _s(q.get("why"), 900), "evidence": ev[:6], "approach": _s(q.get("approach"), 600),
                   "novelty": _s(q.get("novelty"), 400),
                   "difficulty": q.get("difficulty") if q.get("difficulty") in LEVELS else "medium",
                   "spans": len({x["paper"] for x in ev})})
    themes = [_s(t, 60) for t in (raw.get("themes") or [])[:6] if _s(t)]
    return {"summary": _s(raw.get("summary"), 800), "themes": themes, "questions": qs}, dropped


def salvage(text: str):
    return salvage_json(text)


def to_markdown(res: dict, papers: list[dict]) -> str:
    out = [f"# Research gaps: {res.get('project', '')}", ""]
    if res.get("focus"):
        out += [f"*Focus: {res['focus']}*", ""]
    out += [res.get("summary", ""), ""]
    if res.get("themes"):
        out += ["**Themes:** " + " · ".join(res["themes"]), ""]
    for i, q in enumerate(res["questions"], 1):
        out += [f"## {i}. {q['q']}", "", f"*{q['type']} · difficulty: {q['difficulty']}*", "", q["why"], "", "**Evidence**"]
        for e in q["evidence"]:
            p = papers[e["paper"]]
            where = f", {e['cite']}" if e.get("page") else (f" ({e['cite']})" if e["cite"] in ("flag", "notes") else "")
            out.append(f"- {p['title']} ({p.get('year') or 'n.d.'}{where}): {e['says']}")
        if q.get("approach"):
            out += ["", f"**How to study it:** {q['approach']}"]
        if q.get("novelty"):
            out += [f"**What would be new:** {q['novelty']}"]
        out.append("")
    return "\n".join(out)
