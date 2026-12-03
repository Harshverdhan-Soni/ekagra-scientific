"""Paper search for ekagra. Scientific: by topic, or by problem (one domain or interdisciplinary).

Sources: OpenAlex (keyword and semantic search, citation counts, field-normalised impact,
open-access PDF links, the topic/field/subfield hierarchy for domain filters) and arXiv (the
newest preprints). For a problem, the AI first turns it into searches, then judges every
candidate paper against the problem and says in one line how it addresses it.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path

import requests

OPENALEX = "https://api.openalex.org/works"
ARXIV = "https://export.arxiv.org/api/query"
TIMEOUT = 25
SHOW = 15                      # papers per list

# --------------------------------------------------------------------------- domains
# OpenAlex field ids are two digits (11-36), subfield ids four digits (ASJC codes). "hint" words are
# added to searches where a domain has no subfield of its own.
DOMAINS = [
    {"id": "ai", "label": "Artificial Intelligence & Machine Learning", "f": "topics.subfield.id:1702"},
    {"id": "nlp", "label": "Natural Language Processing", "f": "topics.subfield.id:1702", "hint": "language"},
    {"id": "cv", "label": "Computer Vision & Image Processing", "f": "topics.subfield.id:1707"},
    {"id": "net", "label": "Computer Networks & Communications", "f": "topics.subfield.id:1705"},
    {"id": "sec", "label": "Cybersecurity & Privacy", "f": "topics.field.id:17", "hint": "security"},
    {"id": "is", "label": "Information Systems & Databases", "f": "topics.subfield.id:1710"},
    {"id": "se", "label": "Software Engineering", "f": "topics.subfield.id:1712"},
    {"id": "hci", "label": "Human-Computer Interaction", "f": "topics.subfield.id:1709"},
    {"id": "sp", "label": "Signal Processing", "f": "topics.subfield.id:1711"},
    {"id": "hw", "label": "Computer Hardware & Architecture", "f": "topics.subfield.id:1708"},
    {"id": "cs", "label": "Computer Science (all)", "f": "topics.field.id:17"},
    {"id": "quantum", "label": "Quantum Computing & Information", "f": "topics.field.id:31", "hint": "quantum"},
    {"id": "robot", "label": "Robotics & Control Systems", "f": "topics.subfield.id:2207"},
    {"id": "ee", "label": "Electrical & Electronic Engineering", "f": "topics.subfield.id:2208"},
    {"id": "eng", "label": "Engineering (all)", "f": "topics.field.id:22"},
    {"id": "hinf", "label": "Health Informatics & Digital Health", "f": "topics.subfield.id:2718"},
    {"id": "med", "label": "Medicine & Healthcare", "f": "topics.field.id:27"},
    {"id": "neuro", "label": "Neuroscience", "f": "topics.field.id:28"},
    {"id": "bio", "label": "Biology, Genetics & Bioinformatics", "f": "topics.field.id:13"},
    {"id": "chem", "label": "Chemistry", "f": "topics.field.id:16"},
    {"id": "mat", "label": "Materials Science", "f": "topics.field.id:25"},
    {"id": "phys", "label": "Physics & Astronomy", "f": "topics.field.id:31"},
    {"id": "math", "label": "Mathematics", "f": "topics.field.id:26"},
    {"id": "stat", "label": "Statistics & Probability", "f": "topics.subfield.id:2613"},
    {"id": "earth", "label": "Earth Sciences & Remote Sensing", "f": "topics.field.id:19"},
    {"id": "env", "label": "Environmental Science & Climate", "f": "topics.field.id:23"},
    {"id": "agri", "label": "Agriculture & Food", "f": "topics.field.id:11"},
    {"id": "energy", "label": "Energy", "f": "topics.field.id:21"},
    {"id": "econ", "label": "Economics & Finance", "f": "topics.field.id:20"},
    {"id": "biz", "label": "Business & Management", "f": "topics.field.id:14"},
    {"id": "edu", "label": "Education", "f": "topics.subfield.id:3304"},
    {"id": "soc", "label": "Social Sciences & Policy", "f": "topics.field.id:33"},
    {"id": "psy", "label": "Psychology", "f": "topics.field.id:32"},
]
DOMAIN_BY_ID = {d["id"]: d for d in DOMAINS}


class SearchError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------- OpenAlex
SELECT = ("id,doi,display_name,publication_date,publication_year,type,cited_by_count,fwci,"
          "citation_normalized_percentile,authorships,primary_location,best_oa_location,open_access,"
          "abstract_inverted_index,relevance_score,topics")


def openalex(params: dict, key: str = "", email: str = "") -> list[dict]:
    p = {"select": SELECT, **params}
    if key:
        p["api_key"] = key
    elif email:
        p["mailto"] = email
    try:
        r = requests.get(OPENALEX, params=p, timeout=TIMEOUT,
                         headers={"User-Agent": "ekagra-Scientific (C-DAC CINE research companion)"})
    except requests.Timeout as e:
        raise SearchError("net", "OpenAlex did not answer in time. Try again.") from e
    except requests.ConnectionError as e:
        raise SearchError("net", "Could not reach OpenAlex. Check your internet connection (or office proxy).") from e
    if r.status_code == 429:
        reason = ""
        try:
            reason = json.dumps(r.json())
        except ValueError:
            reason = r.text[:300]
        if "budget" in reason.lower() or "daily" in reason.lower() or not key:
            raise SearchError("budget", "OpenAlex's free daily allowance is used up for today (it resets at 5:30 am IST). "
                              + ("" if key else "Add a free OpenAlex key in Settings (⚙) for about 10 times more searches."))
        raise SearchError("busy", "OpenAlex is busy right now. Try again in a minute.")
    if r.status_code in (401, 403):
        raise SearchError("key", "OpenAlex rejected the API key. Check the OpenAlex key in Settings (⚙).")
    if r.status_code >= 400:
        raise SearchError("bad", f"OpenAlex could not run this search ({r.status_code}).")
    return r.json().get("results") or []


def branches_from_topics(topics: list | None) -> list[dict]:
    """A paper's research branches: the subfields of its OpenAlex topics, primary first (at most 3),
    each with its field and the most specific topic."""
    out, seen = [], set()
    for tp in sorted(topics or [], key=lambda x: -(x.get("score") or 0)):
        sub = (tp.get("subfield") or {}).get("display_name")
        if not sub or sub in seen:
            continue
        seen.add(sub)
        out.append({"name": sub, "field": (tp.get("field") or {}).get("display_name", ""),
                    "topic": tp.get("display_name", ""), "score": round(tp.get("score") or 0, 3)})
    return out[:3]


# arXiv categories -> branch names (for preprints that only arXiv knows)
ARXIV_CATS = {
    "cs.AI": "Artificial Intelligence", "cs.LG": "Machine Learning", "cs.CL": "Computation and Language (NLP)",
    "cs.CV": "Computer Vision and Pattern Recognition", "cs.CR": "Cryptography and Security", "cs.SE": "Software Engineering",
    "cs.IR": "Information Retrieval", "cs.DB": "Databases", "cs.DC": "Distributed, Parallel and Cluster Computing",
    "cs.NI": "Networking and Internet Architecture", "cs.RO": "Robotics", "cs.HC": "Human-Computer Interaction",
    "cs.MA": "Multiagent Systems", "cs.NE": "Neural and Evolutionary Computing", "cs.PL": "Programming Languages",
    "cs.DS": "Data Structures and Algorithms", "cs.CY": "Computers and Society", "cs.SI": "Social and Information Networks",
    "cs.AR": "Hardware Architecture", "cs.ET": "Emerging Technologies", "cs.GT": "Computer Science and Game Theory",
    "cs.MM": "Multimedia", "cs.SD": "Sound", "cs.SY": "Systems and Control", "cs.IT": "Information Theory",
    "cs.LO": "Logic in Computer Science", "cs.CE": "Computational Engineering", "cs.DL": "Digital Libraries",
    "stat.ML": "Machine Learning (Statistics)", "stat.ME": "Statistical Methodology", "stat.AP": "Applied Statistics",
    "quant-ph": "Quantum Physics", "eess.AS": "Audio and Speech Processing", "eess.IV": "Image and Video Processing",
    "eess.SP": "Signal Processing", "eess.SY": "Systems and Control", "math.OC": "Optimization and Control",
    "math.ST": "Statistics Theory", "math.NA": "Numerical Analysis", "math.PR": "Probability", "math.CO": "Combinatorics",
    "q-bio.QM": "Quantitative Methods (Biology)", "q-bio.NC": "Neurons and Cognition", "q-bio.GN": "Genomics",
    "physics.med-ph": "Medical Physics", "physics.ao-ph": "Atmospheric and Oceanic Physics",
    "econ.EM": "Econometrics", "q-fin.CP": "Computational Finance", "astro-ph.IM": "Astrophysics Instrumentation",
}


def branches_from_arxiv(cats: list[str]) -> list[dict]:
    out, seen = [], set()
    for c in cats:
        name = ARXIV_CATS.get(c) or ARXIV_CATS.get(c.split(".")[0])
        if name and name not in seen:
            seen.add(name)
            out.append({"name": name, "field": "arXiv " + c, "topic": "", "score": 0})
    return out[:3]


def lookup_branches(doi: str, arxiv: str, key: str = "", email: str = "") -> list[dict]:
    """Branches of one paper from OpenAlex (a single-work lookup, which is free)."""
    ref = f"doi:{doi}" if doi else (f"doi:10.48550/arxiv.{arxiv}" if arxiv else "")
    if not ref:
        return []
    p = {"select": "id,topics"}
    if key:
        p["api_key"] = key
    elif email:
        p["mailto"] = email
    try:
        r = requests.get(f"{OPENALEX}/{ref}", params=p, timeout=TIMEOUT)
        if r.status_code != 200:
            return []
        return branches_from_topics(r.json().get("topics"))
    except (requests.RequestException, ValueError):
        return []


def abstract_text(inv: dict | None, limit: int = 1800) -> str:
    if not inv:
        return ""
    pos = {}
    for word, idxs in inv.items():
        for i in idxs:
            pos[i] = word
    return " ".join(pos[i] for i in sorted(pos))[:limit]


ARXIV_IN_URL = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Za-z]{2})?/\d{7})(v\d+)?", re.I)
ARXIV_DOI = re.compile(r"10\.48550/arxiv\.(\d{4}\.\d{4,5})", re.I)


def work_item(w: dict) -> dict:
    doi = (w.get("doi") or "").replace("https://doi.org/", "").lower()
    pl, oa = w.get("primary_location") or {}, w.get("best_oa_location") or {}
    urls = " ".join(str(x.get(k) or "") for x in (pl, oa) for k in ("landing_page_url", "pdf_url"))
    m = ARXIV_IN_URL.search(urls) or ARXIV_DOI.search(doi)
    auth = [a.get("author", {}).get("display_name", "") for a in (w.get("authorships") or [])]
    pct = w.get("citation_normalized_percentile") or {}
    return {
        "key": w.get("id", "").rsplit("/", 1)[-1], "title": " ".join((w.get("display_name") or "").split()),
        "authors": [a for a in auth if a][:12], "n_authors": len(auth),
        "year": w.get("publication_year"), "date": w.get("publication_date") or "",
        "venue": ((pl.get("source") or {}).get("display_name") or ""), "type": w.get("type") or "",
        "cited": w.get("cited_by_count") or 0, "fwci": w.get("fwci"),
        "top1": bool(pct.get("is_in_top_1_percent")), "top10": bool(pct.get("is_in_top_10_percent")),
        "doi": doi, "arxiv": m.group(1) if m else "",
        "pdf": oa.get("pdf_url") or "", "oa": bool((w.get("open_access") or {}).get("is_oa")),
        "url": f"https://doi.org/{doi}" if doi else (pl.get("landing_page_url") or w.get("id", "")),
        "abstract": abstract_text(w.get("abstract_inverted_index")), "src": ["OpenAlex"],
        "rel": w.get("relevance_score") or 0, "branches": branches_from_topics(w.get("topics")),
    }


# --------------------------------------------------------------------------- arXiv
ATOM = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


def arxiv_latest(terms: list[str], n: int = 30, email: str = "") -> list[dict]:
    words = [w for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]{2,}", " ".join(terms))][:6]
    if not words:
        return []
    q = " AND ".join(f'all:"{w}"' for w in words)
    try:
        r = requests.get(ARXIV, params={"search_query": q, "sortBy": "submittedDate", "sortOrder": "descending",
                                        "max_results": n}, timeout=TIMEOUT,
                         headers={"User-Agent": f"ekagra-Scientific (C-DAC CINE; mailto:{email})" if email else "ekagra-Scientific"})
        r.raise_for_status()
        return parse_arxiv_feed(r.text)
    except Exception:  # noqa: BLE001  (arXiv is a bonus source; the search still works without it)
        return []


def parse_arxiv_feed(xml_text: str) -> list[dict]:
    out = []
    sp = lambda s: re.sub(r"\s+", " ", s or "").strip()  # noqa: E731
    for e in ET.fromstring(xml_text).findall("a:entry", ATOM):
        eid = sp(e.findtext("a:id", "", ATOM))
        m = ARXIV_IN_URL.search(eid)
        if not m:
            continue
        pub = e.findtext("a:published", "", ATOM)[:10]
        prim = e.find("arxiv:primary_category", ATOM)
        cats = ([prim.get("term")] if prim is not None else []) + [x.get("term") for x in e.findall("a:category", ATOM)]
        doi = (e.findtext("arxiv:doi", "", ATOM) or "").lower()
        out.append({
            "key": "arxiv:" + m.group(1), "title": sp(e.findtext("a:title", "", ATOM)),
            "authors": [sp(a.findtext("a:name", "", ATOM)) for a in e.findall("a:author", ATOM)][:12],
            "n_authors": len(e.findall("a:author", ATOM)), "year": int(pub[:4]) if pub[:4].isdigit() else None,
            "date": pub, "venue": "arXiv preprint", "type": "preprint", "cited": None, "fwci": None,
            "top1": False, "top10": False, "doi": doi, "arxiv": m.group(1),
            "pdf": f"https://arxiv.org/pdf/{m.group(1)}", "oa": True, "url": f"https://arxiv.org/abs/{m.group(1)}",
            "abstract": sp(e.findtext("a:summary", "", ATOM))[:1800], "src": ["arXiv"], "rel": 0,
            "branches": branches_from_arxiv([c for c in cats if c]),
        })
    return out


# --------------------------------------------------------------------------- merging
def _tkey(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())[:80]


def merge(*lists) -> list[dict]:
    """One entry per paper (same DOI, arXiv id or title), keeping OpenAlex's data and adding arXiv's."""
    out, seen = [], {}
    for lst in lists:
        for it in lst:
            keys = [k for k in (it["doi"] and "doi:" + it["doi"], it["arxiv"] and "ax:" + it["arxiv"],
                                "t:" + _tkey(it["title"])) if k and k != "t:"]
            hit = next((seen[k] for k in keys if k in seen), None)
            if hit is None:
                it = dict(it)
                out.append(it)
                for k in keys:
                    seen[k] = it
                continue
            for f in ("arxiv", "pdf", "abstract", "doi", "venue", "branches", "date", "s2", "infl", "tldr"):
                if not hit.get(f) and it.get(f):
                    hit[f] = it[f]
            hit["src"] = sorted(set(hit["src"]) | set(it["src"]))
            hit["oa"] = hit["oa"] or it["oa"]
            for k in keys:
                seen[k] = hit
    return out


def since_date(months: int) -> str:
    return (date.today() - timedelta(days=int(months * 30.44))).isoformat()


def split_lists(items: list[dict], since: str, n: int = SHOW) -> dict:
    latest = sorted([x for x in items if (x.get("date") or "") >= since], key=lambda x: x["date"], reverse=True)[:n]
    impact = sorted([x for x in items if (x.get("cited") or 0) > 0],
                    key=lambda x: (x["cited"], x.get("fwci") or 0), reverse=True)[:n]
    return {"latest": latest, "impact": impact}


# --------------------------------------------------------------------------- AI: plan + judge
PLAN_SYSTEM = """You help a researcher find papers that solve a research problem.
Turn the problem into searches for a scholarly database. Return JSON:
{"restated": "the problem in one plain sentence",
 "queries": ["3-4 keyword searches of 2-6 words each, from different angles: the task itself, the main
             families of methods that could solve it, and the application setting. Use the words papers
             would use in their titles and abstracts. No boolean operators."],
 "arxiv_terms": ["2-4 single words or short terms that any solving paper would contain"]}"""

JUDGE_SYSTEM = """You judge whether research papers address a stated problem, using only each paper's title and
abstract. For EVERY candidate give:
- score: 3 = directly solves or proposes a method for this problem; 2 = solves a close variant or a key
  sub-problem, or is a strong baseline/survey for it; 1 = related background only; 0 = unrelated.
- how: for score 2-3, one sentence (max 25 words) saying how the paper addresses the problem, based only on
  its abstract; "" otherwise. Do not invent results.
Return JSON: {"r":[{"id":"c1","score":3,"how":"..."}]}"""


def plan(problem: str, domains_text: str, llm) -> dict:
    prompt = f"Problem: {problem}\nDomain scope: {domains_text or 'any relevant domain'}\n\nReturn the JSON."
    d = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", llm(PLAN_SYSTEM, prompt, max_tokens=1200, json_mode=True).strip()))
    qs = [" ".join(str(q).split())[:120] for q in (d.get("queries") or []) if str(q).strip()][:4]
    terms = [" ".join(str(q).split())[:40] for q in (d.get("arxiv_terms") or []) if str(q).strip()][:4]
    return {"restated": " ".join(str(d.get("restated") or problem).split())[:300], "queries": qs or [problem[:120]],
            "arxiv_terms": terms}


def judge(problem: str, items: list[dict], llm, batch: int = 25) -> None:
    """Adds "score" and "how" to each item (in place). Batches keep each AI call small."""
    for start in range(0, len(items), batch):
        chunk = items[start:start + batch]
        lines = "\n".join(f'c{k}: {x["title"]} ({x.get("year") or ""}). {x.get("abstract", "")[:320]}'
                          for k, x in enumerate(chunk))
        prompt = f"Problem: {problem}\n\nCandidates:\n{lines}\n\nReturn the JSON for all {len(chunk)} candidates."
        try:
            raw = llm(JUDGE_SYSTEM, prompt, max_tokens=4000, json_mode=True).strip()
            got = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)).get("r") or []
        except Exception:  # noqa: BLE001
            got = []
        for g in got:
            try:
                k = int(str(g.get("id", "")).lstrip("c"))
                s = max(0, min(3, int(g.get("score", 0))))
            except (TypeError, ValueError):
                continue
            if 0 <= k < len(chunk):
                chunk[k]["score"] = s
                chunk[k]["how"] = " ".join(str(g.get("how") or "").split())[:300] if s >= 2 else ""


# --------------------------------------------------------------------------- the two searches
def _ev(kind, **d):
    return json.dumps({"type": kind, **d}, ensure_ascii=False) + "\n"


def domain_filters(scope: str, ids: list[str]) -> tuple[list[str], str, list[str]]:
    """-> (OpenAlex filters, text for the AI, hint words)."""
    ds = [DOMAIN_BY_ID[i] for i in ids if i in DOMAIN_BY_ID]
    if scope == "any" or not ds:
        return [], "", []
    return list(dict.fromkeys(d["f"] for d in ds)), ", ".join(d["label"] for d in ds), [d["hint"] for d in ds if d.get("hint")]


def topic_events(topic: str, months: int, key: str, email: str, s2key: str = ""):
    since = since_date(months)
    yield _ev("step", step="search")
    notes = []
    # Semantic Scholar runs alongside OpenAlex (it is paced to ~1 request/second, so start it first)
    from . import s2 as S2
    s2box = {"items": [], "err": None}

    def s2run():
        try:
            s2box["items"] = S2.search(topic, s2key, 60)
        except Exception as e:  # noqa: BLE001  (a bonus source: never blocks the search)
            s2box["err"] = e
    th = threading.Thread(target=s2run, daemon=True)
    th.start()
    try:
        rec = openalex({"search": topic, "filter": f"from_publication_date:{since}", "per_page": 50}, key, email)
        top = openalex({"search": topic, "per_page": 100}, key, email)
    except SearchError as e:
        rec, top = [], []
        notes.append(str(e))
        code = e.code
    else:
        code = ""
    ax = arxiv_latest([topic], 30, email)
    th.join(timeout=35)
    if s2box["err"] is not None and s2key and getattr(s2box["err"], "code", "") in ("key", "busy"):
        notes.append(str(s2box["err"]))
    items = merge([work_item(w) for w in rec + top], ax, s2box["items"])
    lists = split_lists(items, since)
    if not lists["latest"] and not lists["impact"]:
        if code:
            yield _ev("error", code=code, message=notes[0])
            return
        yield _ev("error", code="none", message="No papers found. Try fewer or more general words.")
        return
    yield _ev("done", mode="topic", query=topic, since=since, notes=notes, **lists)


def problem_events(problem: str, scope: str, domain_ids: list[str], other: str, months: int, key: str, email: str, llm, who: str):
    since = since_date(months)
    filters, dom_text, hints = domain_filters(scope, domain_ids)
    if other:
        dom_text = (dom_text + ", " if dom_text else "") + other
    notes = []
    yield _ev("step", step="plan", by=who)
    try:
        pl = plan(problem, dom_text, llm)
    except Exception:  # noqa: BLE001  (search with the problem itself)
        pl = {"restated": problem, "queries": [problem[:150]], "arxiv_terms": []}
        notes.append(f"{who} could not plan the search, so the problem text was searched directly.")
    yield _ev("plan", restated=pl["restated"], queries=pl["queries"])
    yield _ev("step", step="search")
    extra = " ".join([other] + hints).strip()

    def run(filt: str):
        found, err = [], None
        base = {"per_page": 50}
        if filt:
            base["filter"] = filt
        for q in pl["queries"]:
            try:
                found += openalex({**base, "search": f"{q} {extra}".strip()}, key, email)
            except SearchError as e:
                err = e
                if e.code in ("budget", "key", "net"):
                    break
        try:                                       # meaning-based search: a bonus source
            found += openalex({**base, "search.semantic": problem[:500]}, key, email)
        except SearchError as e:
            if e.code in ("budget", "key", "net"):
                err = err or e
        return found, err

    strict = ",".join(filters)                     # all chosen domains (comma = AND)
    found, err = run(strict)
    if scope == "multi" and len(filters) > 1 and len(found) < 15 and (not err or err.code not in ("budget", "key", "net")):
        same = {f.split(":")[0] for f in filters}
        loose = f'{same.pop()}:{"|".join(f.split(":")[1] for f in filters)}' if len(same) == 1 else ""
        more, err2 = run(loose)
        found += more
        err = err or err2
        notes.append("Few papers span all the chosen domains, so the search was widened to papers from any of them.")
    if err and not found:
        yield _ev("error", code=err.code, message=str(err))
        return
    if err:
        notes.append(str(err))
    items = merge([work_item(w) for w in found], arxiv_latest(pl["arxiv_terms"] or pl["queries"][:1], 25, email))
    # judge the most promising candidates first: OpenAlex relevance, then newest
    items.sort(key=lambda x: (x.get("rel") or 0, x.get("date") or ""), reverse=True)
    pool = items[:120]
    yield _ev("step", step="judge", by=who, n=len(pool))
    judge(pl["restated"] or problem, pool, llm)
    judged = [x for x in pool if "score" in x]
    if not judged:
        notes.append(f"{who} could not judge relevance, so papers are ranked by search relevance only.")
        rel = pool[:60]
    else:
        rel = [x for x in judged if x["score"] >= 2]
    rel.sort(key=lambda x: (x.get("score", 0), x.get("rel") or 0), reverse=True)
    lists = split_lists(rel, since)
    if not lists["latest"] and not lists["impact"]:
        yield _ev("error", code="none", message="No papers that address this problem were found. Try describing it more generally, or widen the domain scope.")
        return
    yield _ev("done", mode="problem", query=problem, restated=pl["restated"], queries=pl["queries"], since=since,
              notes=notes, judged=len(judged), relevant=len(rel), **lists)


# --------------------------------------------------------------------------- cache
def cache_key(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]


def cached(folder: Path, key: str, max_age: int = 24 * 3600):
    f = folder / f"{key}.json"
    try:
        if time.time() - f.stat().st_mtime < max_age:
            return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return None


def store_cache(folder: Path, key: str, data: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{key}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


# --------------------------------------------------------------------------- domain suggestions for a problem
SUGGEST_SYSTEM = """A researcher describes a problem. From the numbered list of research domains, pick the 1-3
domains where papers solving it are most likely published, best first. Return ONLY JSON:
{"ids": ["nlp", "ai"]}"""

_SUGGEST_CACHE: dict[str, list[str]] = {}


def suggest_domains(problem: str, llm=None) -> tuple[list[str], str]:
    """(domain ids best first, 'ai' or 'words'). The AI picks; simple word overlap is the fallback."""
    key = " ".join(problem.lower().split())[:600]
    if key in _SUGGEST_CACHE:
        return _SUGGEST_CACHE[key], "ai"
    valid = {d["id"] for d in DOMAINS}
    if llm:
        try:
            lst = "\n".join(f'{d["id"]}: {d["label"]}' for d in DOMAINS)
            out = llm(SUGGEST_SYSTEM, f"DOMAINS\n{lst}\n\nPROBLEM\n{problem[:1500]}")
            m = re.search(r"\{.*\}", out or "", re.S)
            ids = [i for i in dict.fromkeys(json.loads(m.group(0)).get("ids") or []) if i in valid][:3] if m else []
            if ids:
                _SUGGEST_CACHE[key] = ids
                return ids, "ai"
        except Exception:  # noqa: BLE001  (fall back to words)
            pass
    words = set(re.findall(r"[a-z]{4,}", key))
    scored = []
    for d in DOMAINS:
        dw = set(re.findall(r"[a-z]{4,}", (d["label"] + " " + d.get("hint", "")).lower()))
        n = len(words & dw)
        if n:
            scored.append((n, d["id"]))
    scored.sort(key=lambda x: -x[0])
    return [i for _, i in scored[:3]], "words"
