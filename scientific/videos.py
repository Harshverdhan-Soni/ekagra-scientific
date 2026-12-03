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
    for p in data.get("picks") or []:
        if not isinstance(p, dict):
            continue
        i = p.get("i")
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
