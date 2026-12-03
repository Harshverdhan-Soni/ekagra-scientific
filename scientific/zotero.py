"""Zotero import for ekagra. Scientific.

Reads what Zotero exports (File → Export Library / right-click a collection → Export Collection…):
- BibTeX (.bib)   — Zotero writes each attachment in a `file` field with its full path on this computer,
                     so PDFs are picked up directly when the app runs on the same PC.
- RIS (.ris)      — attachments in L1/L4 lines (file:// paths).
- CSL JSON (.json)
- a .zip of an export made with "Export Files" ticked (the .bib/.ris plus its files/ folder).
Every entry becomes {title, authors, year, doi, arxiv, venue, abstract, url, tags, note, files}.
"""
from __future__ import annotations

import html
import io
import json
import re
import zipfile
from pathlib import Path, PureWindowsPath
from urllib.parse import unquote, urlparse

MAX_ENTRIES = 1000
MAX_FILE = 80 * 1024 * 1024

# --------------------------------------------------------------------------- small LaTeX clean-up
ACCENTS = {
    '"': {"a": "ä", "o": "ö", "u": "ü", "A": "Ä", "O": "Ö", "U": "Ü", "e": "ë", "i": "ï", "y": "ÿ"},
    "'": {"a": "á", "e": "é", "i": "í", "o": "ó", "u": "ú", "y": "ý", "c": "ć", "n": "ń", "s": "ś", "z": "ź",
          "A": "Á", "E": "É", "I": "Í", "O": "Ó", "U": "Ú"},
    "`": {"a": "à", "e": "è", "i": "ì", "o": "ò", "u": "ù", "A": "À", "E": "È"},
    "^": {"a": "â", "e": "ê", "i": "î", "o": "ô", "u": "û"},
    "~": {"a": "ã", "n": "ñ", "o": "õ", "N": "Ñ"},
    "c": {"c": "ç", "C": "Ç", "s": "ş"},
    "v": {"c": "č", "s": "š", "z": "ž", "r": "ř", "e": "ě", "C": "Č", "S": "Š", "Z": "Ž"},
    "=": {"a": "ā", "e": "ē", "i": "ī", "o": "ō", "u": "ū"},
    "u": {"g": "ğ", "a": "ă"}, "H": {"o": "ő", "u": "ű"}, ".": {"z": "ż", "I": "İ"},
}
SYMBOLS = {r"\ss": "ß", r"\o": "ø", r"\O": "Ø", r"\ae": "æ", r"\AE": "Æ", r"\aa": "å", r"\AA": "Å",
           r"\l": "ł", r"\L": "Ł", r"\i": "ı", r"\&": "&", r"\%": "%", r"\$": "$", r"\#": "#", r"\_": "_",
           r"\textendash": "–", r"\textemdash": "—", r"\textquoteright": "’", r"\textquoteleft": "‘", "--": "–"}


def detex(s: str) -> str:
    s = str(s or "")
    s = re.sub(r"\\(['\"`^~=.])\s*\{?\\?([A-Za-z])\}?", lambda m: ACCENTS.get(m.group(1), {}).get(m.group(2), m.group(2)), s)
    s = re.sub(r"\\([cvuH])\s*\{([A-Za-z])\}", lambda m: ACCENTS.get(m.group(1), {}).get(m.group(2), m.group(2)), s)
    for k in sorted(SYMBOLS, key=len, reverse=True):
        s = re.sub(re.escape(k) + r"(?![A-Za-z])", lambda _m, v=SYMBOLS[k]: v, s)
    s = re.sub(r"\\(?:textit|textbf|emph|textrm|textsc|mathrm|url|texttt)\s*\{([^{}]*)\}", r"\1", s)
    s = s.replace("{", "").replace("}", "")
    return " ".join(s.split())


def person(name: str) -> str:
    """'Last, First' -> 'First Last'."""
    n = detex(name)
    if "," in n:
        last, _, first = n.partition(",")
        n = f"{first.strip()} {last.strip()}".strip()
    return n


ARXIV_RE = re.compile(r"(?:arxiv[:/ ]|abs/|pdf/|10\.48550/arxiv\.)(\d{4}\.\d{4,5})(v\d+)?", re.I)
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"<>{}]+", re.I)


def find_arxiv(*texts) -> str:
    for t in texts:
        m = ARXIV_RE.search(str(t or ""))
        if m:
            return m.group(1)
    return ""


def clean_doi(d: str) -> str:
    m = DOI_RE.search(str(d or ""))
    return m.group(0).rstrip(".").lower() if m else ""


def strip_html(s: str) -> str:
    s = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", str(s or ""), flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return "\n".join(" ".join(x.split()) for x in html.unescape(s).splitlines() if x.strip())


def _year(s) -> int | None:
    m = re.search(r"(1[89]\d\d|20\d\d)", str(s or ""))
    return int(m.group(1)) if m else None


def _entry(**kw) -> dict:
    e = {"title": "", "authors": [], "year": None, "doi": "", "arxiv": "", "venue": "", "abstract": "", "url": "",
         "tags": [], "note": "", "files": []}
    e.update({k: v for k, v in kw.items() if v not in (None, "", [])})
    e["title"] = " ".join(str(e["title"]).split())[:400]
    e["tags"] = [t for t in dict.fromkeys(" ".join(str(x).split()).lower()[:40] for x in e["tags"]) if t][:20]
    e["files"] = [f for f in dict.fromkeys(e["files"]) if f.lower().endswith(".pdf")]
    return e


# --------------------------------------------------------------------------- BibTeX
def _bib_value(text: str, i: int) -> tuple[str, int]:
    """Read one field value starting at text[i] (braced, quoted, number or macro, joined with #)."""
    parts = []
    while i < len(text):
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            break
        ch = text[i]
        if ch == "{":
            depth, j = 0, i
            while j < len(text):
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == "{":
                    depth += 1
                elif text[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            parts.append(text[i + 1:j])
            i = j + 1
        elif ch == '"':
            j, depth = i + 1, 0
            while j < len(text) and not (text[j] == '"' and depth == 0):
                if text[j] == "{":
                    depth += 1
                elif text[j] == "}":
                    depth -= 1
                j += 1
            parts.append(text[i + 1:j])
            i = j + 1
        else:
            m = re.match(r"[^,}#\s]+", text[i:])
            tok = m.group(0) if m else ""
            parts.append(tok)
            i += len(tok) or 1
        while i < len(text) and text[i].isspace():
            i += 1
        if i < len(text) and text[i] == "#":
            i += 1
            continue
        break
    return "".join(parts), i


def bib_files(raw: str) -> list[str]:
    """Zotero's file field: 'Full Text PDF:C\\:\\\\path\\\\x.pdf:application/pdf;Snapshot:…'."""
    out = []
    for chunk in re.split(r"(?<!\\);", raw or ""):
        chunk = chunk.strip()
        if not chunk:
            continue
        bits = re.split(r"(?<!\\):", chunk)
        path = bits[1] if len(bits) >= 3 else bits[0] if len(bits) == 1 else bits[1]
        path = path.replace("\\:", ":").replace("\\\\", "\\").replace("\\;", ";").strip()
        if path.lower().endswith(".pdf"):
            out.append(path)
    return out


def parse_bibtex(text: str) -> list[dict]:
    out = []
    for m in re.finditer(r"@(\w+)\s*\{", text):
        kind = m.group(1).lower()
        if kind in ("comment", "preamble", "string"):
            continue
        i = m.end()
        km = re.match(r"\s*([^,\s]*)\s*,", text[i:])
        if not km:
            continue
        i += km.end()
        fields = {}
        while i < len(text):
            fm = re.match(r"\s*([A-Za-z][\w\-:.]*)\s*=\s*", text[i:])
            if not fm:
                break
            name = fm.group(1).lower()
            val, i = _bib_value(text, i + fm.end())
            fields[name] = val
            while i < len(text) and text[i] in " \t\r\n,":
                i += 1
            if i < len(text) and text[i] == "}":
                break
        if not fields:
            continue
        authors = [person(a) for a in re.split(r"\s+and\s+", fields.get("author", "")) if a.strip()]
        kw = re.split(r"[;,]", detex(fields.get("keywords", ""))) if fields.get("keywords") else []
        ax = (fields.get("eprint", "") if "arxiv" in fields.get("archiveprefix", "arxiv").lower() and re.match(r"\d{4}\.\d{4,5}", fields.get("eprint", "")) else "") \
            or find_arxiv(fields.get("journal", ""), fields.get("url", ""), fields.get("doi", ""), fields.get("note", ""))
        if ax:
            ax = re.sub(r"v\d+$", "", ax)
        out.append(_entry(
            title=detex(fields.get("title", "")), authors=authors, year=_year(fields.get("year") or fields.get("date")),
            doi=clean_doi(fields.get("doi", "")), arxiv=ax,
            venue=detex(fields.get("journal") or fields.get("booktitle") or fields.get("journaltitle") or fields.get("publisher") or ""),
            abstract=detex(fields.get("abstract", ""))[:4000], url=fields.get("url", ""), tags=kw,
            note=strip_html(detex(fields.get("annote") or fields.get("annotation") or ""))[:4000],
            files=bib_files(fields.get("file", "")), kind=kind))
        if len(out) >= MAX_ENTRIES:
            break
    return out


# --------------------------------------------------------------------------- RIS
def _file_url(u: str) -> str:
    u = u.strip()
    if u.lower().startswith("file://"):
        p = unquote(urlparse(u).path)
        if re.match(r"^/[A-Za-z]:/", p):
            p = p[1:]
        return p
    if u.lower().startswith("internal-pdf://"):
        return ""
    return u


def parse_ris(text: str) -> list[dict]:
    out, cur = [], None
    for line in text.splitlines():
        m = re.match(r"^([A-Z][A-Z0-9])  - ?(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            cur = {"au": [], "kw": [], "files": [], "notes": []}
            continue
        if cur is None:
            continue
        if tag == "ER":
            ax = find_arxiv(cur.get("UR", ""), cur.get("JO", ""), cur.get("DO", ""), cur.get("T2", ""))
            out.append(_entry(title=cur.get("TI") or cur.get("T1", ""), authors=cur["au"],
                              year=_year(cur.get("PY") or cur.get("Y1") or cur.get("DA")), doi=clean_doi(cur.get("DO", "")),
                              arxiv=ax, venue=cur.get("T2") or cur.get("JO") or cur.get("JF") or cur.get("BT") or "",
                              abstract=(cur.get("AB") or cur.get("N2") or "")[:4000], url=cur.get("UR", ""), tags=cur["kw"],
                              note=strip_html("\n".join(cur["notes"]))[:4000], files=cur["files"]))
            cur = None
            if len(out) >= MAX_ENTRIES:
                break
            continue
        if tag in ("AU", "A1", "A2") and tag != "A2":
            cur["au"].append(person(val))
        elif tag == "KW":
            cur["kw"].append(val)
        elif tag in ("L1", "L4"):
            f = _file_url(val)
            if f:
                cur["files"].append(f)
        elif tag == "N1":
            cur["notes"].append(val)
        elif tag not in cur:
            cur[tag] = val
        elif tag == "AB":
            cur[tag] += " " + val
    return out


# --------------------------------------------------------------------------- CSL JSON
def parse_csl(text: str) -> list[dict]:
    data = json.loads(text)
    if isinstance(data, dict):
        data = data.get("items") or [data]
    out = []
    for it in data[:MAX_ENTRIES]:
        if not isinstance(it, dict):
            continue
        au = []
        for a in it.get("author") or []:
            if isinstance(a, dict):
                au.append(" ".join(x for x in (a.get("given"), a.get("family")) if x) or a.get("literal", ""))
        dp = ((it.get("issued") or {}).get("date-parts") or [[None]])[0]
        out.append(_entry(title=it.get("title", ""), authors=[a for a in au if a], year=_year(dp[0] if dp else it.get("issued")),
                          doi=clean_doi(it.get("DOI", "")), arxiv=find_arxiv(it.get("URL", ""), it.get("DOI", ""), it.get("number", "")),
                          venue=it.get("container-title", "") or it.get("publisher", ""), abstract=str(it.get("abstract", ""))[:4000],
                          url=it.get("URL", ""), tags=[k.strip() for k in str(it.get("keyword", "")).split(",") if k.strip()],
                          note=strip_html(it.get("note", ""))[:4000]))
    return out


# --------------------------------------------------------------------------- one entry point
class ImportError_(ValueError):
    pass


def parse_upload(name: str, data: bytes) -> tuple[list[dict], dict]:
    """(entries, zip members by lower-case relative path) for an uploaded export."""
    members = {}
    low = (name or "").lower()
    if low.endswith(".zip") or data[:4] == b"PK\x03\x04":
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise ImportError_("That zip file could not be opened.") from None
        names = z.namelist()
        ref = next((n for n in names if n.lower().endswith((".bib", ".ris", ".json")) and not n.startswith("__MACOSX")), None)
        if not ref:
            raise ImportError_("No .bib, .ris or .json file was found inside the zip.")
        base = ref.rsplit("/", 1)[0] + "/" if "/" in ref else ""
        for n in names:
            if n.lower().endswith(".pdf"):
                rel = n[len(base):] if n.startswith(base) else n
                members[rel.lower()] = n
                members[Path(n).name.lower()] = n
        entries, _ = parse_upload(ref, z.read(ref))
        return entries, {"_zip": data, **members}
    text = data.decode("utf-8-sig", errors="replace")
    if low.endswith(".ris") or re.search(r"^TY  - ", text, re.M):
        entries = parse_ris(text)
    elif low.endswith(".json") or text.lstrip().startswith(("[", "{")):
        try:
            entries = parse_csl(text)
        except (ValueError, TypeError):
            raise ImportError_("That JSON file is not a Zotero (CSL JSON) export.") from None
    elif "@" in text:
        entries = parse_bibtex(text)
    else:
        raise ImportError_("This file is not a Zotero export. Use BibTeX (.bib), RIS (.ris), CSL JSON (.json) or a .zip.")
    if not entries:
        raise ImportError_("No references were found in this file.")
    return entries, members


def read_attachment(path: str, members: dict) -> bytes | None:
    """The PDF for an entry: from the uploaded zip, or from this computer's disk (Zotero storage)."""
    if members.get("_zip"):
        key = path.replace("\\", "/").lower()
        hit = members.get(key) or members.get(Path(key).name)
        if hit:
            try:
                with zipfile.ZipFile(io.BytesIO(members["_zip"])) as z:
                    info = z.getinfo(hit)
                    if info.file_size <= MAX_FILE:
                        return z.read(hit)
            except (KeyError, zipfile.BadZipFile):
                return None
    p = Path(path)
    if not p.is_absolute():
        wp = PureWindowsPath(path)
        if not wp.is_absolute():
            return None
    try:
        if p.suffix.lower() == ".pdf" and p.is_file() and p.stat().st_size <= MAX_FILE:
            data = p.read_bytes()
            return data if data.startswith(b"%PDF") else None
    except OSError:
        return None
    return None
