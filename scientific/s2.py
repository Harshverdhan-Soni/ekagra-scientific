"""Semantic Scholar for ekagra. Scientific (step 5c).

Used for: a third source in topic search (/paper/search), one-line TLDRs and influential-citation counts
for search results and library papers (/paper/batch, one request for up to 100 papers), and a paper's
details by DOI / arXiv id (/paper/{id}).

Polite by design: one request at a time with at least ~1.1 s between requests (the key's introductory
rate is 1 request per second), exponential backoff on 429/5xx honouring Retry-After, and local caching.
Works without a key (shared, often busy pool) and faster with SEMANTIC_SCHOLAR_API_KEY.
Data shown in the app links back to semanticscholar.org with utm_source=api, as the API asks.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import requests

BASE = "https://api.semanticscholar.org/graph/v1"
UA = "ekagra-scientific/1.0 (C-DAC; research paper companion)"
GAP = 1.1                  # seconds between requests
TRIES = 4                  # 1 + 3 retries
MAX_WAIT = 20              # never sleep longer than this for one retry
SEARCH_FIELDS = ("paperId,title,year,publicationDate,venue,authors,citationCount,influentialCitationCount,"
                 "externalIds,openAccessPdf,abstract,publicationTypes,url")
ENRICH_FIELDS = "paperId,tldr,influentialCitationCount,citationCount,externalIds,url"

_lock = threading.Lock()
_last = [0.0]


class S2Error(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def page_url(paper_id: str) -> str:
    return f"https://www.semanticscholar.org/paper/{paper_id}?utm_source=api"


def _sleep_until_gap():
    wait = _last[0] + GAP - time.time()
    if wait > 0:
        time.sleep(wait)


def call(method: str, path: str, key: str = "", params: dict | None = None, body: dict | None = None,
         timeout: int = 25, sleep=time.sleep, tries: int = TRIES):
    """One API request, paced and retried. Returns the decoded JSON."""
    headers = {"User-Agent": UA}
    if key:
        headers["x-api-key"] = key
    delay = 1.5
    last_err = None
    for attempt in range(tries):
        with _lock:
            _sleep_until_gap()
            try:
                if method == "POST":
                    r = requests.post(BASE + path, params=params, json=body, headers=headers, timeout=timeout)
                else:
                    r = requests.get(BASE + path, params=params, headers=headers, timeout=timeout)
            except requests.RequestException as e:
                last_err = S2Error("net", "Could not reach Semantic Scholar. Check the internet connection.")
                r = None
                _ = e
            finally:
                _last[0] = time.time()
        if r is None:
            if attempt + 1 < tries:
                sleep(min(delay, MAX_WAIT))
            delay *= 2
            continue
        if r.status_code == 200:
            try:
                return r.json()
            except ValueError:
                raise S2Error("bad", "Semantic Scholar sent an unreadable answer.") from None
        if r.status_code == 404:
            return None
        if r.status_code in (401, 403):
            raise S2Error("key", "Semantic Scholar rejected the API key. Check it in Settings (⚙), or remove it to use the shared pool.")
        if r.status_code == 400:
            raise S2Error("bad", f"Semantic Scholar did not accept the request ({r.text[:160]}).")
        if r.status_code == 429 or r.status_code >= 500:
            last_err = S2Error("busy", "Semantic Scholar is busy right now" +
                               ("." if key else " (without a key everyone shares one pool; a free key in Settings helps)."))
            try:
                ra = float(r.headers.get("Retry-After") or 0)
            except ValueError:
                ra = 0
            if attempt + 1 < tries:
                sleep(min(max(ra, delay), MAX_WAIT))
            delay *= 2
            continue
        raise S2Error("bad", f"Semantic Scholar answered {r.status_code}.")
    raise last_err or S2Error("busy", "Semantic Scholar is busy right now.")


# --------------------------------------------------------------------------- items
def _ext(p: dict) -> dict:
    return p.get("externalIds") or {}


def item(p: dict) -> dict:
    """A /paper/search hit in the same shape as an OpenAlex search item."""
    ext = _ext(p)
    doi = (ext.get("DOI") or "").lower()
    ax = ext.get("ArXiv") or ""
    auth = [a.get("name", "") for a in (p.get("authors") or []) if a.get("name")]
    oa = (p.get("openAccessPdf") or {}).get("url") or ""
    types = p.get("publicationTypes") or []
    return {
        "key": "s2:" + (p.get("paperId") or ""), "title": " ".join((p.get("title") or "").split()),
        "authors": auth[:12], "n_authors": len(auth), "year": p.get("year"), "date": p.get("publicationDate") or "",
        "venue": p.get("venue") or "", "type": "preprint" if (ax and not doi) else ("article" if "JournalArticle" in types else ""),
        "cited": p.get("citationCount") or 0, "fwci": None, "top1": False, "top10": False,
        "doi": doi, "arxiv": ax, "pdf": oa, "oa": bool(oa),
        "url": f"https://doi.org/{doi}" if doi else (f"https://arxiv.org/abs/{ax}" if ax else page_url(p.get("paperId", ""))),
        "abstract": " ".join((p.get("abstract") or "").split())[:1800], "src": ["Semantic Scholar"], "rel": 0,
        "branches": [], "infl": p.get("influentialCitationCount"), "s2": p.get("paperId") or "",
    }


def search(query: str, key: str = "", limit: int = 50, year_from: int | None = None) -> list[dict]:
    params = {"query": query[:300], "limit": max(1, min(limit, 100)), "fields": SEARCH_FIELDS}
    if year_from:
        params["year"] = f"{year_from}-"
    data = call("GET", "/paper/search", key, params=params, tries=2) or {}   # interactive: one retry only
    return [item(p) for p in data.get("data") or [] if p.get("title")]


def ref_id(doi: str = "", arxiv: str = "") -> str:
    if doi:
        return "DOI:" + doi.lower()
    if arxiv:
        return "ARXIV:" + re.sub(r"v\d+$", "", arxiv)
    return ""


def facts(p: dict | None) -> dict:
    """What we keep from Semantic Scholar about one paper."""
    if not p:
        return {}
    tl = (p.get("tldr") or {}).get("text") if isinstance(p.get("tldr"), dict) else None
    return {"s2": p.get("paperId") or "", "tldr": " ".join((tl or "").split())[:400],
            "infl": p.get("influentialCitationCount"), "s2_cited": p.get("citationCount")}


def batch(ids: list[str], key: str = "") -> list[dict | None]:
    """Facts for up to 100 DOI:/ARXIV: ids, in order (empty dict when not found)."""
    out = []
    for i in range(0, len(ids), 100):
        chunk = ids[i:i + 100]
        try:
            data = call("POST", "/paper/batch", key, params={"fields": ENRICH_FIELDS}, body={"ids": chunk})
        except S2Error as e:
            if e.code != "bad":
                raise
            data = call("POST", "/paper/batch", key, params={"fields": ENRICH_FIELDS.replace("tldr,", "")}, body={"ids": chunk})
        data = data or []
        out += [facts(p) for p in data] + [{}] * (len(chunk) - len(data))
    return out


def paper(doi: str = "", arxiv: str = "", key: str = "") -> dict:
    rid = ref_id(doi, arxiv)
    if not rid:
        return {}
    return facts(call("GET", "/paper/" + rid, key, params={"fields": ENRICH_FIELDS}))


# --------------------------------------------------------------------------- small local cache (per paper id)
def cache_get(folder: Path, rid: str, max_age: int = 14 * 24 * 3600):
    f = folder / (re.sub(r"[^A-Za-z0-9._-]", "_", rid) + ".json")
    try:
        if time.time() - f.stat().st_mtime < max_age:
            return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return None


def cache_put(folder: Path, rid: str, data: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (re.sub(r"[^A-Za-z0-9._-]", "_", rid) + ".json")).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
