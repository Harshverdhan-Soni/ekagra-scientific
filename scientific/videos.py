"""Explainer videos for a paper (ekagra. Scientific, step 5a).

Finds YouTube videos for a paper with at most two searches (each costs ~1% of a key's free daily
quota): the paper's title, then its topic. The AI then judges every candidate against the paper's
title and abstract and labels it honestly:
  talk   - a talk on this paper (authors, conference)
  paper  - a walkthrough of this paper
  topic  - explains the topic or method, not this exact paper
A video is only allowed to claim the paper (talk/paper) if its title or description shares the
paper's distinctive title words and it was not published before the paper.
"""
from __future__ import annotations

import json
import re

KINDS = ("talk", "paper", "topic")
LANGS = ("en", "hi", "any")
MAX_PICKS = 4

STOP = set("""a an the of for and or in on to with by from at as via is are be using use towards toward into
over under we our new its it this that study analysis approach method methods based paper""".split())

SYSTEM = """You pick YouTube videos that help a researcher understand one research paper.

You get the paper (title, authors, year, abstract) and numbered candidate videos. For each candidate decide:
- "talk": a talk or presentation of THIS paper (by its authors, or at a conference/seminar).
- "paper": a walkthrough or review of THIS paper by someone else.
- "topic": not about this paper, but clearly explains its main topic or method.
- leave it out: off-topic, clickbait, shorts, news, ads, music, reactions, or too shallow to help.
Only call a video "talk" or "paper" when its title or description makes clear it is about this exact paper.

Choose at most {n}, best first: prefer "talk"/"paper" over "topic", then clear explanations from credible
educators, then reasonable length. Language wanted: {lang}.
For each pick write "why": one short line (max 16 words) on what the viewer gets from it, in {why_lang}.

Return ONLY JSON: {{"picks": [{{"i": 3, "kind": "paper", "why": "..."}}]}}  (empty list if nothing helps)"""

LANG_NAMES = {"en": "English (prefer English audio)", "hi": "Hindi (prefer Hindi audio; English is acceptable)",
              "any": "any language"}


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9\-+]*", (text or "").lower()) if w not in STOP and len(w) > 2}


def overlap(paper_title: str, text: str) -> float:
    """Share of the paper's distinctive title words found in the text."""
    tw = words(paper_title)
    if not tw:
        return 0.0
    return len(tw & words(text)) / len(tw)


def short_title(title: str) -> str:
    """The title without a long subtitle, for searching."""
    t = " ".join((title or "").split())
    head = re.split(r"[:?]\s", t, maxsplit=1)[0]
    return head if len(head) >= 12 else t[:120]


def topic_of(paper: dict) -> str:
    for b in paper.get("branches") or []:
        if isinstance(b, dict) and (b.get("topic") or b.get("name")):
            return b.get("topic") or b.get("name")
    return ""


def queries(paper: dict, lang: str) -> list[str]:
    """First query: the paper itself. Second (only used when needed): its topic."""
    title = " ".join((paper.get("title") or "").split())
    q1 = title[:150]
    topic = topic_of(paper) or short_title(title)
    q2 = f"{topic} explained" + (" in Hindi" if lang == "hi" else "")
    return [q1, q2]


def enough_on_paper(paper: dict, videos: list[dict]) -> bool:
    """True when the title search already found several videos that look like they are about the paper."""
    hits = [v for v in videos if overlap(paper.get("title", ""), v["title"] + " " + v.get("description", "")) >= 0.6]
    return len(hits) >= 3


def build_prompt(paper: dict, cands: list[dict]) -> str:
    au = ", ".join((paper.get("authors") or [])[:6])
    ab = " ".join((paper.get("abstract") or "").split())[:1200] or "(no abstract)"
    lines = []
    for i, v in enumerate(cands):
        lines.append(f"{i}. {v['title']} | channel: {v['channel']} | {v.get('duration', '')} | {v.get('views', 0):,} views"
                     f" | published {v.get('published', '')} | audio: {v.get('audio_lang') or 'unknown'}\n"
                     f"   {(v.get('description') or '')[:220].replace(chr(10), ' ')}")
    return (f"PAPER\nTitle: {paper.get('title', '')}\nAuthors: {au or 'unknown'}\nYear: {paper.get('year') or 'unknown'}\n"
            f"Abstract: {ab}\n\nCANDIDATE VIDEOS\n" + "\n".join(lines))


def system_prompt(lang: str, ui: str = "en") -> str:
    return SYSTEM.format(n=MAX_PICKS, lang=LANG_NAMES.get(lang, LANG_NAMES["en"]),
                         why_lang="Hindi (Devanagari)" if ui == "hi" else "English")


def parse_picks(text: str, n: int) -> list[dict]:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("no JSON")
    data = json.loads(m.group(0))
    out, seen = [], set()
    picks = data.get("picks") or data.get("videos") or data.get("selected") or []
    for p in picks if isinstance(picks, list) else []:
        if isinstance(p, (int, str)):                    # some models answer with bare numbers
            p = {"i": p}
        if not isinstance(p, dict):
            continue
        i = next((p[k] for k in ("i", "index", "idx", "id", "n", "number", "video") if k in p), None)
        if isinstance(i, str) and i.isdigit():
            i = int(i)
        if not isinstance(i, int) or not 0 <= i < n or i in seen:
            continue
        seen.add(i)
        kind = p.get("kind") if p.get("kind") in KINDS else "topic"
        out.append({"i": i, "kind": kind, "why": " ".join(str(p.get("why") or "").split())[:160]})
    return out[:MAX_PICKS]


def _year(s) -> int | None:
    try:
        return int(str(s)[:4])
    except (TypeError, ValueError):
        return None


def guard(paper: dict, video: dict, kind: str) -> str:
    """Keep a talk/paper claim only when the video plausibly is about this exact paper."""
    if kind == "topic":
        return kind
    ov = max(overlap(paper.get("title", ""), video["title"]),
             overlap(paper.get("title", ""), video["title"] + " " + video.get("description", "")) * 0.9)
    py, vy = _year(paper.get("year")), _year(video.get("published"))
    if ov < 0.34:
        return "topic"
    if py and vy and vy < py - 1:          # explained before the paper existed
        return "topic"
    return kind


def fallback_picks(paper: dict, cands: list[dict], lang: str) -> list[dict]:
    """Without the AI: closest titles first, then the most watched."""
    def score(v):
        ov = overlap(paper.get("title", ""), v["title"] + " " + v.get("description", ""))
        lang_ok = lang == "any" or (v.get("audio_lang") or "").startswith(lang) or not v.get("audio_lang")
        return (ov >= 0.6, lang_ok, ov, v.get("views", 0))
    order = sorted(range(len(cands)), key=lambda i: score(cands[i]), reverse=True)
    out = []
    for i in order[:MAX_PICKS]:
        ov = overlap(paper.get("title", ""), cands[i]["title"] + " " + cands[i].get("description", ""))
        out.append({"i": i, "kind": "paper" if ov >= 0.6 else "topic", "why": ""})
    return out


def finish(paper: dict, cands: list[dict], picks: list[dict]) -> list[dict]:
    out = []
    for p in picks:
        v = dict(cands[p["i"]])
        v["kind"] = guard(paper, v, p["kind"])
        v["why"] = p["why"]
        v.pop("yt_rank", None)
        out.append(v)
    rank = {"talk": 0, "paper": 0, "topic": 1}
    out.sort(key=lambda v: rank[v["kind"]])           # stable: keeps the AI's order within a kind
    return out


def dedupe(videos: list[dict]) -> list[dict]:
    seen, out = set(), []
    for v in videos:
        if v["id"] not in seen:
            seen.add(v["id"])
            out.append(v)
    return out


def identity(paper: dict) -> str:
    """The same paper gets the same saved videos, found from search or from the library."""
    if paper.get("doi"):
        return "doi:" + paper["doi"].lower()
    if paper.get("arxiv"):
        return "arxiv:" + re.sub(r"v\d+$", "", paper["arxiv"].lower())
    return "title:" + " ".join(sorted(words(paper.get("title", ""))))


def youtube_problem(e: Exception) -> tuple[str, str]:
    """(code, message) for a failed YouTube search."""
    t = str(e)
    resp = getattr(e, "response", None)
    body = ""
    try:
        body = resp.text if resp is not None else ""
    except Exception:  # noqa: BLE001
        body = ""
    low = (t + " " + body).lower()
    if "proxy" in low or "tunnel" in low or "connection" in low or "timed out" in low:
        return "net", "Could not reach YouTube (network or firewall). Check the internet connection and try again."
    if "missing" in low and "key" in low:
        return "key", "Add a YouTube API key in Settings (⚙) to find videos. It is free from Google Cloud."
    if "quotaexceeded" in low or "dailylimitexceeded" in low:
        return "quota", ("Your YouTube key's free daily search quota is used up. It resets at midnight Pacific time "
                         "(about 1:30 pm in India). Saved videos still open.")
    if "keyinvalid" in low or "api key not valid" in low or "400" in t:
        return "key", "YouTube rejected the API key. Check the YouTube key in Settings (⚙)."
    if "403" in t:
        return "key", "YouTube refused the request (403). Check that the YouTube Data API is enabled for your key."
    return "net", "Could not reach YouTube. Check the internet connection and try again."


# --------------------------------------------------------------------------- 5b: video times <-> paper sections
HEAD_RE = re.compile(r"^(?P<num>(?P<ar>\d{1,2})(?P<sub>\.\d{1,2})?\.?|(?P<ro>[IVX]{1,5})\.|(?P<le>[A-Z])\.)\s+"
                     r"(?P<title>[A-Z][\w ,:;&'’\-–/()+?]{2,80})$")
NAMED = re.compile(r"^(abstract|introduction|related work|background|preliminaries|method|methods|methodology|approach|"
                   r"experiments?|experimental setup|evaluation|results|results and discussion|discussion|analysis|"
                   r"conclusions?|limitations|future work|case stud(y|ies))$", re.I)
GENERIC = ["Introduction and problem", "Method / approach", "Experiments and results", "Conclusion and limitations"]


def paper_headings(pages: list[str], limit: int = 45) -> list[dict]:
    """Section headings found in the paper's text: [{title, page, level}] in reading order, up to References."""
    out, seen, last_roman = [], set(), 0
    for pno, text in enumerate(pages, start=1):
        for line in text.splitlines():
            line = " ".join(line.split())
            if not line or len(line) > 90 or line.endswith((".", ",")) or len(line.split()) > 11:
                continue
            low = line.lower()
            if re.fullmatch(r"(\d{1,2}\.?|[ivx]{1,5}\.)?\s*(references|bibliography|acknowledg(e)?ments?)", low):
                return _trim(out, limit)
            m = HEAD_RE.match(line)
            level = 0
            if m:
                level = 1 if (m.group("ro") or (m.group("ar") and not m.group("sub"))) else 2
                if m.group("ar") and int(m.group("ar")) > 30:
                    continue
                if m.group("ro"):
                    val = roman(m.group("ro"))
                    if val <= last_roman:          # "I. Limitations" after "VII.": a lettered sub-heading
                        level = 2
                    else:
                        last_roman = val
            elif NAMED.match(line):
                level = 1
            if not level:
                continue
            key = low
            if key in seen:
                continue
            seen.add(key)
            out.append({"title": line, "page": pno, "level": level})
    return _trim(out, limit)


def roman(r: str) -> int:
    vals = {"I": 1, "V": 5, "X": 10}
    total = 0
    for i, ch in enumerate(r):
        v = vals[ch]
        total += -v if i + 1 < len(r) and vals[r[i + 1]] > v else v
    return total


def _trim(heads: list[dict], limit: int) -> list[dict]:
    """All main headings; sub-headings only while there is room."""
    if len(heads) <= limit:
        return heads
    room = limit - sum(1 for h in heads if h["level"] == 1)
    out = []
    for h in heads:
        if h["level"] == 1:
            out.append(h)
        elif room > 0:
            out.append(h)
            room -= 1
    return out


MATCH_SYSTEM = """You link a video about a research paper to the paper's own sections.

You get the paper's section headings (numbered H0, H1, ...) and the video's transcript in blocks that start
with [mm:ss] times. For every heading the video really discusses, give the time where that discussion starts
and where it ends, and one short line (max 18 words, in {lang}) on what the video says there.
- Use only times that appear in the transcript blocks.
- Leave out headings the video does not discuss. Do not guess.
- A heading may be covered in a different order than in the paper; that is fine.
- Prefer main headings; add a sub-heading only when the video spends real time on it.

Return ONLY JSON: {{"sections": [{{"h": 3, "start": "12:40", "end": "18:05", "note": "..."}}],
 "summary": "one sentence (in {lang}) on how closely the video follows the paper"}}"""


def match_prompt(paper_title: str, heads: list[dict], blocks: list[str], limit: int) -> tuple[str, bool]:
    hl = "\n".join(f"H{i}: {h['title']}" + (f" (page {h['page']})" if h.get("page") else "") for i, h in enumerate(heads))
    text, cut = "", False
    for b in blocks:
        if len(text) + len(b) + 1 > limit:
            cut = True
            break
        text += b + "\n"
    return f"PAPER: {paper_title}\n\nSECTION HEADINGS\n{hl}\n\nVIDEO TRANSCRIPT\n{text}", cut


def to_seconds(ts) -> int | None:
    if isinstance(ts, (int, float)):
        return int(ts)
    m = re.fullmatch(r"\s*\[?(?:(\d{1,2}):)?(\d{1,3}):(\d{2})\]?\s*", str(ts or ""))
    if not m:
        return None
    h, mi, s = int(m.group(1) or 0), int(m.group(2)), int(m.group(3))
    return h * 3600 + mi * 60 + s


def block_starts(blocks: list[str]) -> list[int]:
    out = []
    for b in blocks:
        s = to_seconds(b.split("]", 1)[0] + "]") if b.startswith("[") else None
        if s is not None:
            out.append(s)
    return out


def snap(t: int, starts: list[int]) -> int:
    """The transcript block time at or just before t (so a jump never lands mid-sentence past the point)."""
    best = starts[0] if starts else t
    for s in starts:
        if s <= t + 2:
            best = s
        else:
            break
    return best


def parse_matches(text: str, heads: list[dict], blocks: list[str], seconds: int) -> tuple[list[dict], str]:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("no JSON")
    data = json.loads(m.group(0))
    starts = block_starts(blocks)
    last = (starts[-1] + 60) if starts else seconds
    limit = max(seconds or 0, last) + 5
    found = {}
    for x in data.get("sections") or []:
        if not isinstance(x, dict):
            continue
        h = x.get("h")
        if isinstance(h, str):
            h = int(re.sub(r"\D", "", h) or -1)
        if not isinstance(h, int) or not 0 <= h < len(heads) or h in found:
            continue
        st = to_seconds(x.get("start"))
        if st is None or st > limit:
            continue
        st = snap(st, starts)
        en = to_seconds(x.get("end"))
        if en is None or en <= st or en > limit:
            en = None
        found[h] = {"start": st, "end": en, "note": " ".join(str(x.get("note") or "").split())[:200]}
    out = []
    for i, hd in enumerate(heads):
        f = found.get(i)
        if f is None and hd["level"] > 1:
            continue                       # uncovered sub-headings are not listed
        out.append({"title": hd["title"], "page": hd.get("page"), "level": hd["level"], "covered": f is not None,
                    **(f or {"start": None, "end": None, "note": ""})})
    return out, " ".join(str(data.get("summary") or "").split())[:300]


def near_misses(paper: dict, cands: list[dict], exclude: set, k: int = 3) -> list[dict]:
    """When the AI finds nothing helpful: the closest titles, shown apart and clearly not recommended."""
    scored = []
    for v in cands:
        if v["id"] in exclude:
            continue
        ov = overlap(paper.get("title", ""), v["title"] + " " + v.get("description", ""))
        if ov >= 0.25:
            scored.append((ov, v.get("views", 0), v))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    out = []
    for _, _, v in scored[:k]:
        v = dict(v)
        v.pop("yt_rank", None)
        v["kind"], v["why"] = "topic", ""
        out.append(v)
    return out
