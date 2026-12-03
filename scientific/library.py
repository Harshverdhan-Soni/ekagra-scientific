"""Research library for ekagra. Scientific (step 6): projects, reading status, tags, notes, BibTeX.

Stored in cache/sci/library.json (git-ignored; kept apart from ekagra's own library.json of books):
{"projects": [{"id", "name", "description", "created"}],
 "papers": {"<pid>": {"status": "to-read|reading|read", "projects": [ids], "tags": [...], "note": "...",
                     "updated": iso}}}
A paper with no entry counts as "to-read" in no project. Deleting a project never deletes papers.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import unicodedata
from datetime import datetime
from pathlib import Path

import requests

STATUSES = ("to-read", "reading", "read")
MAX_TAGS = 20
MAX_NOTE = 4000


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def clean_tag(t: str) -> str:
    t = " ".join(str(t or "").replace(",", " ").split()).strip("#").lower()
    return t[:40]


class Library:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()

    def _load(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                d.setdefault("projects", [])
                d.setdefault("papers", {})
                return d
        except (OSError, ValueError):
            pass
        return {"projects": [], "papers": {}}

    def _save(self, d: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def data(self) -> dict:
        with self.lock:
            return self._load()

    # ---- projects
    def add_project(self, name: str, description: str = "") -> dict:
        name = " ".join(str(name or "").split())[:80]
        if not name:
            raise ValueError("Give the project a name.")
        with self.lock:
            d = self._load()
            if any(p["name"].lower() == name.lower() for p in d["projects"]):
                raise ValueError("A project with this name already exists.")
            p = {"id": secrets.token_hex(5), "name": name, "description": str(description or "").strip()[:500], "created": now()}
            d["projects"].append(p)
            self._save(d)
            return p

    def edit_project(self, prid: str, name: str | None = None, description: str | None = None) -> dict:
        with self.lock:
            d = self._load()
            p = next((x for x in d["projects"] if x["id"] == prid), None)
            if not p:
                raise KeyError(prid)
            if name is not None:
                name = " ".join(str(name).split())[:80]
                if not name:
                    raise ValueError("Give the project a name.")
                if any(x["name"].lower() == name.lower() and x["id"] != prid for x in d["projects"]):
                    raise ValueError("A project with this name already exists.")
                p["name"] = name
            if description is not None:
                p["description"] = str(description).strip()[:500]
            self._save(d)
            return p

    def delete_project(self, prid: str) -> bool:
        with self.lock:
            d = self._load()
            before = len(d["projects"])
            d["projects"] = [x for x in d["projects"] if x["id"] != prid]
            for e in d["papers"].values():
                e["projects"] = [x for x in e.get("projects", []) if x != prid]
            self._save(d)
            return len(d["projects"]) < before

    # ---- paper entries
    @staticmethod
    def blank() -> dict:
        return {"status": "to-read", "projects": [], "tags": [], "note": ""}

    def entry(self, pid: str) -> dict:
        return {**self.blank(), **self.data()["papers"].get(pid, {})}

    def update(self, pid: str, *, status=None, projects=None, tags=None, note=None,
               add_projects=(), remove_projects=(), add_tags=(), remove_tags=()) -> dict:
        with self.lock:
            d = self._load()
            valid = {p["id"] for p in d["projects"]}
            e = {**self.blank(), **d["papers"].get(pid, {})}
            if status is not None:
                if status not in STATUSES:
                    raise ValueError("Unknown reading status.")
                e["status"] = status
            if projects is not None:
                e["projects"] = [p for p in dict.fromkeys(projects) if p in valid]
            for p in add_projects:
                if p in valid and p not in e["projects"]:
                    e["projects"].append(p)
            e["projects"] = [p for p in e["projects"] if p not in set(remove_projects)]
            if tags is not None:
                e["tags"] = [t for t in dict.fromkeys(clean_tag(x) for x in tags) if t][:MAX_TAGS]
            for t in add_tags:
                t = clean_tag(t)
                if t and t not in e["tags"] and len(e["tags"]) < MAX_TAGS:
                    e["tags"].append(t)
            rm = {clean_tag(t) for t in remove_tags}
            e["tags"] = [t for t in e["tags"] if t not in rm]
            if note is not None:
                e["note"] = str(note)[:MAX_NOTE]
            e["updated"] = now()
            d["papers"][pid] = e
            self._save(d)
            return e

    def forget(self, pid: str) -> None:
        with self.lock:
            d = self._load()
            if d["papers"].pop(pid, None) is not None:
                self._save(d)

    def tags(self) -> list[dict]:
        counts: dict[str, int] = {}
        for e in self.data()["papers"].values():
            for t in e.get("tags", []):
                counts[t] = counts.get(t, 0) + 1
        return [{"tag": t, "n": n} for t, n in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]


# --------------------------------------------------------------------------- BibTeX
TEX_ESC = {"&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_"}
STOP = {"a", "an", "the", "on", "of", "for", "in", "to", "and", "with", "towards", "toward", "is", "are", "via"}


def tex(s: str) -> str:
    s = " ".join(str(s or "").split())
    out = []
    for ch in s:
        out.append(TEX_ESC.get(ch, ch))
    return "".join(out).replace("{", r"\{").replace("}", r"\}")


def ascii_word(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]", "", s)


def surname(author: str) -> str:
    a = " ".join(str(author or "").split())
    if "," in a:
        return a.split(",")[0].strip()
    parts = a.split(" ")
    return parts[-1] if parts else ""


def cite_key(meta: dict) -> str:
    au = (meta.get("authors") or [""])[0]
    last = ascii_word(surname(au)).lower() or "anon"
    year = str(meta.get("year") or "")[:4] or "nd"
    words = [w for w in re.findall(r"[A-Za-z0-9]+", ascii_word_keep_spaces(meta.get("title", ""))) if w.lower() not in STOP]
    first = words[0].lower() if words else "paper"
    return f"{last}{year}{first}"


def ascii_word_keep_spaces(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()


def unique_keys(keys: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for k in keys:
        if k not in seen:
            seen[k] = 0
            out.append(k)
            continue
        seen[k] += 1
        nk = k + "abcdefghijklmnopqrstuvwxyz"[min(seen[k], 25)]
        while nk in seen:
            seen[k] += 1
            nk = k + "abcdefghijklmnopqrstuvwxyz"[min(seen[k], 25)] + (str(seen[k]) if seen[k] > 25 else "")
        seen[nk] = 0
        out.append(nk)
    return out


def built_entry(meta: dict, key: str) -> str:
    """A BibTeX entry from the paper's own details (no network)."""
    fields = []
    title = meta.get("title") or "Untitled"
    authors = " and ".join(tex(a) for a in (meta.get("authors") or []) if a)
    ax = meta.get("arxiv_id") or ""
    doi = meta.get("doi") or ""
    venue = meta.get("venue") or ""
    if ax and not doi:
        kind = "misc"
    elif venue and re.search(r"proc|conference|symposium|workshop|meeting", venue, re.I):
        kind = "inproceedings"
    elif venue:
        kind = "article"
    else:
        kind = "misc"
    fields.append(("title", "{" + tex(title) + "}"))
    if authors:
        fields.append(("author", authors))
    if venue and kind == "article":
        fields.append(("journal", tex(venue)))
    if venue and kind == "inproceedings":
        fields.append(("booktitle", tex(venue)))
    if meta.get("year"):
        fields.append(("year", str(meta["year"])[:4]))
    if doi:
        fields.append(("doi", doi))
    if ax:
        fields += [("eprint", ax), ("archivePrefix", "arXiv")]
        if meta.get("category"):
            fields.append(("primaryClass", meta["category"]))
        fields.append(("url", f"https://arxiv.org/abs/{ax}"))
    elif doi:
        fields.append(("url", f"https://doi.org/{doi}"))
    elif meta.get("url"):
        fields.append(("url", meta["url"]))
    body = ",\n".join(f"  {k:<13} = {{{v}}}" for k, v in fields)
    return f"@{kind}{{{key},\n{body}\n}}"


ENTRY_HEAD = re.compile(r"^\s*@(\w+)\s*\{\s*([^,\s]*)\s*,", re.S)


def rekey(bib: str, key: str) -> str:
    """Crossref's entry with our citation key, tidied to one field per line."""
    m = ENTRY_HEAD.match(bib or "")
    if not m:
        return ""
    rest = bib[m.end():].strip()
    if rest.endswith("}"):
        rest = rest[:-1]
    # split top-level fields
    fields, depth, cur = [], 0, ""
    for ch in rest:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if ch == "," and depth == 0:
            if cur.strip():
                fields.append(cur.strip())
            cur = ""
            continue
        cur += ch
    if cur.strip():
        fields.append(cur.strip())
    lines = []
    for f in fields:
        k, _, v = f.partition("=")
        if not _:
            continue
        k = k.strip()
        if k.lower() in ("abstract",):
            continue
        lines.append(f"  {k:<13} = {v.strip()}")
    return f"@{m.group(1).lower()}{{{key},\n" + ",\n".join(lines) + "\n}"


def crossref_bibtex(doi: str, email: str = "", timeout: int = 15):
    """The publisher's BibTeX for a DOI via DOI content negotiation: the text, '' when the DOI has none,
    None when it could not be asked (offline, server error) so it is tried again next time."""
    if not doi:
        return ""
    ua = "ekagra-scientific/1.0" + (f" (mailto:{email})" if email else "")
    try:
        r = requests.get(f"https://doi.org/{doi}", headers={"Accept": "application/x-bibtex; charset=utf-8", "User-Agent": ua},
                         timeout=timeout, allow_redirects=True)
    except requests.RequestException:
        return None
    if r.status_code >= 500 or r.status_code == 429:
        return None
    if r.status_code != 200:
        return ""
    r.encoding = "utf-8"
    text = (r.text or "").strip()
    return text if text.startswith("@") and len(text) < 20000 else ""


def bibtex_for(metas: list[dict], fetch=None, keys: list[str] | None = None) -> tuple[str, dict]:
    """BibTeX for several papers. fetch(meta) -> Crossref text or '' (may be cached by the caller).
    keys: citation keys to use (e.g. the ones a draft cites); made unique when not given.
    Returns (text, counts by source)."""
    keys = keys or unique_keys([cite_key(m) for m in metas])
    out, counts = [], {"publisher": 0, "arxiv": 0, "built": 0}
    for m, k in zip(metas, keys):
        src = fetch(m) if (fetch and m.get("doi")) else ""
        e = rekey(src, k) if src else ""
        if e:
            counts["publisher"] += 1
        else:
            e = built_entry(m, k)
            counts["arxiv" if m.get("arxiv_id") and not m.get("doi") else "built"] += 1
        out.append(e)
    head = f"% BibTeX from ekagra. Scientific, {now()[:10]}: {len(metas)} paper(s)\n\n"
    return head + "\n\n".join(out) + "\n", counts
