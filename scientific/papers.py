"""Paper store for ekagra. Scientific.

A paper comes in as an uploaded PDF or an arXiv link. It is stored as
    cache/sci/papers/<id>/paper.pdf     the PDF itself
    cache/sci/papers/<id>/pages.json    extracted text, one entry per page (page numbers start at 1)
    cache/sci/papers/<id>/meta.json     title, authors, year, abstract, source, ids ...
and listed in cache/sci/papers.json. Everything under cache/ is personal data and git-ignored.

Metadata comes from the best source available: arXiv (for arXiv links, or a PDF carrying an
arXiv stamp), then Crossref (a DOI found on the first page), then the PDF itself.
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import re
import shutil
import threading
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import requests

MAX_PDF_BYTES = 80 * 1024 * 1024          # 80 MB
TIMEOUT = 25
SCANNED_CHARS_PER_PAGE = 200              # below this on average: probably a scanned PDF (no text layer)

# --------------------------------------------------------------------------- identifiers
ARXIV_NEW = re.compile(r"(\d{4}\.\d{4,5})(v\d+)?")
ARXIV_OLD = re.compile(r"([a-z\-]+(?:\.[A-Za-z]{2})?/\d{7})(v\d+)?")
ARXIV_STAMP = re.compile(r"arXiv:\s*(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Za-z]{2})?/\d{7})(v\d+)?", re.I)
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.I)


def parse_arxiv(text: str):
    """'2401.12345', 'arXiv:2401.12345v2', 'https://arxiv.org/abs/2401.12345', '.../pdf/2401.12345v1.pdf',
    'hep-th/9901001' -> ('2401.12345', 'v2') ; anything else -> None."""
    t = (text or "").strip()
    m = re.search(r"arxiv\.org/(?:abs|pdf|html)/([^\s?#]+)", t, re.I)
    if m:
        t = m.group(1)
    t = re.sub(r"^arxiv:\s*", "", t, flags=re.I)
    t = re.sub(r"\.pdf$", "", t, flags=re.I).strip("/ ")
    for rx in (ARXIV_NEW, ARXIV_OLD):
        m = rx.fullmatch(t)
        if m:
            return m.group(1), (m.group(2) or "")
    return None


def clean_doi(d: str) -> str:
    return d.rstrip(".,;)]}").lower()


# --------------------------------------------------------------------------- text extraction
TEXT_VERSION = 3          # bump when extraction improves; older papers are re-read when opened

LINE_HYPHEN = re.compile(r"([A-Za-z][A-Za-z'-]*)-\n([a-z][A-Za-z]*)")
SUFFIX = re.compile(r"^(tion|tions|ation|ations|tation|tations|cation|cations|ization|izations|isation|ically|tional|ing|ings|ment|ments|ity|ities|ness|ance|ances|ence|ences|ous|ive|ives|"
                    r"ize|ized|izes|ise|ised|ism|ist|ists|able|ible|ably|ally|ual|ial|ed|ly|er|ers|est|al|als|ic|ics|"
                    r"ure|ures|age|ant|ants|ent|ents|ory|ary|ies)$")


def fix_hyphens(pages: list[str]) -> list[str]:
    """Words broken across lines ("multi-\nmodal", "end-to-\nend"). Re-join only when the paper
    itself spells the word unbroken somewhere, or the second part is a word ending ("-tion");
    otherwise keep the hyphen, which is right for compounds like "provenance-rich"."""
    vocab = {w.lower() for p in pages for w in re.findall(r"[A-Za-z]{3,}", LINE_HYPHEN.sub(" ", p))}

    def join(m):
        a, b = m.group(1), m.group(2)
        if "-" not in a and ((a + b).lower() in vocab or SUFFIX.match(b.lower())):
            return a + b
        return f"{a}-{b}"
    return [LINE_HYPHEN.sub(join, p) for p in pages]


def _tidy(text: str) -> str:
    text = text.replace("\x00", "").replace("\r", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_pages(pdf: bytes) -> list[str]:
    """Text of every page, read with pypdf. (Poppler's pdftotext is not used: it deletes
    line-end hyphens itself, which turns "end-to-end" into "end-toend" before fix_hyphens
    can decide, and it is rarely installed on Windows anyway.)"""
    import pypdf
    reader = pypdf.PdfReader(io.BytesIO(pdf))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as e:  # noqa: BLE001
            raise ValueError("This PDF is password-protected.") from e
    pages = []
    for page in reader.pages:
        try:
            pages.append(_tidy(page.extract_text() or ""))
        except Exception:  # noqa: BLE001  (one bad page should not lose the paper)
            pages.append("")
    return fix_hyphens(pages)


def pdf_info(pdf: bytes) -> dict:
    try:
        import pypdf
        md = pypdf.PdfReader(io.BytesIO(pdf)).metadata or {}
        return {"title": str(md.get("/Title") or "").strip(), "author": str(md.get("/Author") or "").strip()}
    except Exception:  # noqa: BLE001
        return {}


# --------------------------------------------------------------------------- metadata guesses
BAD_TITLES = re.compile(r"^(microsoft word|untitled|document\d*|paper\d*|main|arxiv|title)\b|\.(docx?|tex|pdf)$", re.I)


def guess_title(pages: list[str], info: dict, filename: str) -> str:
    t = (info.get("title") or "").strip()
    if 8 <= len(t) <= 300 and not BAD_TITLES.search(t):
        return t
    first = pages[0] if pages else ""
    for line in first.splitlines()[:25]:
        s = line.strip()
        words = s.split()
        if 3 <= len(words) <= 30 and not re.search(r"arxiv|proceedings|journal|conference|©|copyright|doi|http|@", s, re.I) \
                and sum(c.isalpha() for c in s) > 0.6 * len(s):
            return s
    return Path(filename or "paper.pdf").stem.replace("_", " ").replace("-", " ").strip() or "Untitled paper"


JUNK_AUTHORS = re.compile(r"^(anonymous|unknown|admin(istrator)?|user|owner|author|authors|default|pc|hp|dell|lenovo|"
                          r"microsoft( office)? user|windows user|latex|pdftex|.*@.*)$", re.I)


def pdf_authors(raw: str) -> list[str]:
    """Authors from the PDF's own metadata, minus the placeholders tools put there."""
    out = []
    for a in re.split(r"[;,]|\band\b", raw or ""):
        a = " ".join(a.split())
        if len(a) > 2 and not JUNK_AUTHORS.match(a) and any(ch.isalpha() for ch in a):
            out.append(a)
    return out[:30]


def guess_abstract(pages: list[str]) -> str:
    text = "\n".join(pages[:2])
    m = re.search(r"\babstract\b[\s.:—–-]*(.{60,3000}?)(?:\n\s*\n\s*(?:\d\.?\s*|I\.?\s+)?(?:introduction|keywords|index terms)\b"
                  r"|\n\s*(?:keywords|index terms)\b|\n\s*(?:1\.?|I\.)\s+introduction\b)", text, re.I | re.S)
    if not m:
        return ""
    return re.sub(r"\s+", " ", m.group(1)).strip()


# --------------------------------------------------------------------------- maths in abstracts
MATH_HINT = re.compile(r"[=<>≤≥≈∑∏∫√∞±×÷∈∉∀∃∂∇λμσθαβγδεπφψωΩΔΣ^_|]|\bO\(|\b\d\s+\d\s*\(|\d/[a-z]\b|\b[a-z]\s*\(\s*[a-z]")
TEX_IN = re.compile(r"\$\$.+?\$\$|\$[^$]+\$|\\\(.+?\\\)|\\\[.+?\\\]", re.S)

MATH_SYSTEM = """You repair text copied out of a research paper's PDF. Copying from a PDF breaks mathematical
notation: superscripts and subscripts fall onto the line, fractions turn into "1 2", symbols lose their spacing.
Your only job is to restore that notation.

Rules:
- Keep every word, number and sentence exactly as written, in the same order. Do not summarise, explain,
  translate, correct or add anything.
- Write every mathematical expression as LaTeX between single dollar signs, for example
  $O(|V|^2 \\log |V|)$ or $\\frac{1}{2}(1 - 1/e)$. A lone variable or symbol used as maths (k, n, ε) also goes
  in dollar signs.
- Plain numbers, percentages, years, and names of models, methods and datasets stay as plain text.
- Use the first page (given for context) to see how an expression is really written.
- Output only the repaired abstract: no title, quotes, notes or preamble."""


def needs_math(text: str) -> bool:
    return bool(MATH_HINT.search(text or ""))


def _content_words(text: str) -> list[str]:
    plain = TEX_IN.sub(" ", text)
    return [w.lower() for w in re.findall(r"[A-Za-z]{3,}", plain.replace("-", " "))]


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?%?", TEX_IN.sub(" ", text)))


def same_wording(original: str, repaired: str) -> bool:
    """True when the repair kept the author's words and numbers (only notation changed)."""
    from collections import Counter
    a, b = Counter(_content_words(original)), Counter(_content_words(repaired))
    total = max(sum(a.values()), sum(b.values()), 1)
    overlap = sum((a & b).values()) / total
    # every decimal number or percentage of the original must survive somewhere in the repair
    must = {n for n in _numbers(original) if "." in n or n.endswith("%")}
    have = set(re.findall(r"\d+(?:\.\d+)?%?", repaired))
    length_ok = 0.8 <= len(repaired) / max(len(original), 1) <= 1.35
    return overlap >= 0.9 and must <= have and length_ok


def format_abstract(abstract: str, first_page: str, llm) -> tuple[str, str]:
    """-> (abstract with LaTeX maths, "ai") or (original, "kept") if the AI changed the wording."""
    prompt = (f"First page of the paper, for context:\n<page>\n{first_page[:6000]}\n</page>\n\n"
              f"Abstract to repair:\n<abstract>\n{abstract}\n</abstract>")
    out = llm(MATH_SYSTEM, prompt, max_tokens=2500).strip()
    out = re.sub(r"^```\w*\s*|\s*```$", "", out).strip()
    out = re.sub(r"^<abstract>\s*|\s*</abstract>$", "", out).strip().strip('"').strip()
    out = re.sub(r"^(abstract\s*[—:.-]\s*)", "", out, flags=re.I)
    if out and same_wording(abstract, out):
        return out, "ai"
    return abstract, "kept"


# --------------------------------------------------------------------------- remote metadata
def _headers(email: str) -> dict:
    who = f"; mailto:{email}" if email else ""
    return {"User-Agent": f"ekagra-Scientific/0.3 (C-DAC CINE research companion{who})"}


ATOM = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


def arxiv_meta(aid: str, ver: str, email: str = "") -> dict:
    r = requests.get("https://export.arxiv.org/api/query", params={"id_list": aid + ver, "max_results": 1},
                     headers=_headers(email), timeout=TIMEOUT)
    r.raise_for_status()
    return parse_arxiv_atom(r.text, aid)


def parse_arxiv_atom(xml_text: str, aid: str) -> dict:
    root = ET.fromstring(xml_text)
    e = root.find("a:entry", ATOM)
    if e is None or e.find("a:title", ATOM) is None:
        raise LookupError(f"arXiv has no paper with the ID {aid}.")
    sp = lambda s: re.sub(r"\s+", " ", s or "").strip()  # noqa: E731
    entry_id = sp(e.findtext("a:id", "", ATOM))
    if "/api/errors" in entry_id:
        raise LookupError(f"arXiv has no paper with the ID {aid}.")
    vm = re.search(r"(v\d+)$", entry_id)
    published = e.findtext("a:published", "", ATOM)
    cat = e.find("arxiv:primary_category", ATOM)
    return {
        "title": sp(e.findtext("a:title", "", ATOM)),
        "abstract": sp(e.findtext("a:summary", "", ATOM)),
        "authors": [sp(a.findtext("a:name", "", ATOM)) for a in e.findall("a:author", ATOM)],
        "year": int(published[:4]) if published[:4].isdigit() else None,
        "published": published[:10],
        "arxiv_id": aid, "arxiv_version": vm.group(1) if vm else "",
        "category": cat.get("term") if cat is not None else "",
        "doi": clean_doi(e.findtext("arxiv:doi", "", ATOM) or ""),
        "venue": sp(e.findtext("arxiv:journal_ref", "", ATOM)),
        "url": f"https://arxiv.org/abs/{aid}",
    }


def arxiv_pdf(aid: str, ver: str, email: str = "", on_progress=None) -> bytes:
    url = f"https://arxiv.org/pdf/{aid}{ver}"
    with requests.get(url, headers=_headers(email), timeout=TIMEOUT, stream=True) as r:
        r.raise_for_status()
        total = int(r.headers.get("Content-Length") or 0)
        buf = bytearray()
        for chunk in r.iter_content(64 * 1024):
            buf += chunk
            if len(buf) > MAX_PDF_BYTES:
                raise ValueError("This PDF is larger than 80 MB.")
            if on_progress and total:
                on_progress(len(buf) / total)
    return bytes(buf)


def crossref_meta(doi: str, email: str = "") -> dict:
    params = {"mailto": email} if email else None
    r = requests.get(f"https://api.crossref.org/works/{requests.utils.quote(doi)}", params=params,
                     headers=_headers(email), timeout=TIMEOUT)
    r.raise_for_status()
    m = r.json().get("message", {})
    year = None
    for k in ("published-print", "published-online", "issued", "created"):
        parts = (m.get(k) or {}).get("date-parts") or [[None]]
        if parts[0] and parts[0][0]:
            year = parts[0][0]
            break
    abstract = re.sub(r"<[^>]+>", " ", m.get("abstract") or "")
    return {
        "title": " ".join((m.get("title") or [""])[0].split()),
        "authors": [" ".join(x for x in (a.get("given"), a.get("family")) if x) or a.get("name", "")
                    for a in m.get("author") or []],
        "year": year,
        "venue": (m.get("container-title") or [""])[0],
        "abstract": " ".join(html.unescape(abstract).split()),
        "doi": clean_doi(doi), "url": m.get("URL") or f"https://doi.org/{doi}",
    }


# --------------------------------------------------------------------------- store
class Store:
    def __init__(self, cache_dir: Path):
        self.root = Path(cache_dir) / "sci" / "papers"
        self.index = Path(cache_dir) / "sci" / "papers.json"
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()

    # index
    def _load(self) -> list[dict]:
        try:
            return json.loads(self.index.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict]) -> None:
        tmp = self.index.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.index)

    def list(self) -> list[dict]:
        return sorted(self._load(), key=lambda p: p.get("added", ""), reverse=True)

    def get(self, pid: str) -> dict | None:
        if not re.fullmatch(r"[0-9a-f]{16}", pid or ""):
            return None
        return next((p for p in self._load() if p["id"] == pid), None)

    def find_doi(self, doi: str) -> dict | None:
        doi = (doi or "").lower()
        return next((p for p in self._load() if doi and (p.get("doi") or "").lower() == doi), None)

    def find_arxiv(self, aid: str, ver: str = "") -> dict | None:
        hits = [p for p in self._load() if p.get("arxiv_id") == aid and (not ver or p.get("arxiv_version") == ver)]
        return hits[0] if hits else None

    def folder(self, pid: str) -> Path:
        return self.root / pid

    def pages(self, pid: str) -> list[str]:
        return json.loads((self.folder(pid) / "pages.json").read_text(encoding="utf-8"))

    def add(self, pdf: bytes, pages: list[str], meta: dict) -> dict:
        pid = hashlib.sha256(pdf).hexdigest()[:16]
        with self.lock:
            existing = self.get(pid)
            if existing:
                return existing | {"existed": True}
            d = self.folder(pid)
            d.mkdir(parents=True, exist_ok=True)
            (d / "paper.pdf").write_bytes(pdf)
            (d / "pages.json").write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
            chars = sum(len(p) for p in pages)
            meta = {
                "id": pid, "title": "", "authors": [], "year": None, "abstract": "", "venue": "",
                "doi": "", "arxiv_id": "", "arxiv_version": "", "category": "", "url": "",
                **{k: v for k, v in meta.items() if v not in (None, "", [])},
                "pages": len(pages), "chars": chars, "size": len(pdf),
                "scanned": bool(pages) and chars / len(pages) < SCANNED_CHARS_PER_PAGE,
                "added": datetime.now().isoformat(timespec="seconds"), "text_v": TEXT_VERSION,
            }
            meta["id"] = pid
            (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            items = [p for p in self._load() if p["id"] != pid] + [meta]
            self._save(items)
            return meta

    def update(self, pid: str, **fields) -> dict | None:
        with self.lock:
            items = self._load()
            for i, p in enumerate(items):
                if p["id"] == pid:
                    items[i] = {**p, **fields}
                    self._save(items)
                    (self.folder(pid) / "meta.json").write_text(json.dumps(items[i], ensure_ascii=False, indent=1),
                                                                encoding="utf-8")
                    return items[i]
        return None

    def refresh_text(self, pid: str) -> dict | None:
        """Re-read a paper saved by an older version of the text extraction."""
        p = self.get(pid)
        if not p or p.get("text_v", 1) >= TEXT_VERSION:
            return p
        try:
            pages = extract_pages((self.folder(pid) / "paper.pdf").read_bytes())
        except Exception:  # noqa: BLE001
            return self.update(pid, text_v=TEXT_VERSION)
        (self.folder(pid) / "pages.json").write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
        chars = sum(len(x) for x in pages)
        fields = {"text_v": TEXT_VERSION, "chars": chars, "pages": len(pages),
                  "scanned": bool(pages) and chars / len(pages) < SCANNED_CHARS_PER_PAGE}
        if p.get("meta_from") == "PDF":
            fields["abstract"] = guess_abstract(pages) or p.get("abstract", "")
            fields.update(abstract_tex="", abstract_fmt="", abstract_by="")
        return self.update(pid, **fields) if fields else p

    def delete(self, pid: str) -> bool:
        with self.lock:
            items = self._load()
            keep = [p for p in items if p["id"] != pid]
            if len(keep) == len(items):
                return False
            self._save(keep)
            shutil.rmtree(self.folder(pid), ignore_errors=True)
            return True


def unpaywall_pdf(doi: str, email: str) -> str:
    """A legal open-access PDF link for a DOI, from Unpaywall (needs an e-mail address)."""
    if not (doi and email):
        return ""
    try:
        r = requests.get(f"https://api.unpaywall.org/v2/{requests.utils.quote(doi)}", params={"email": email},
                         headers=_headers(email), timeout=TIMEOUT)
        if r.status_code != 200:
            return ""
        best = r.json().get("best_oa_location") or {}
        return best.get("url_for_pdf") or ""
    except (requests.RequestException, ValueError):
        return ""


def _public_url(url: str) -> bool:
    """Only fetch from the public internet: never from this computer or a private network."""
    import ipaddress
    import socket
    from urllib.parse import urlparse
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        return False
    try:
        for info in socket.getaddrinfo(u.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
    except (OSError, ValueError):
        return False
    return True


def download_pdf(url: str, email: str = "") -> bytes:
    if not _public_url(url):
        raise requests.ConnectionError("not a public address")
    with requests.get(url, headers={**_headers(email), "Accept": "application/pdf,*/*;q=0.5"},
                      timeout=TIMEOUT, stream=True, allow_redirects=True) as r:
        r.raise_for_status()
        buf = bytearray()
        for chunk in r.iter_content(64 * 1024):
            buf += chunk
            if len(buf) > MAX_PDF_BYTES:
                raise ValueError("This PDF is larger than 80 MB.")
    return bytes(buf)


# --------------------------------------------------------------------------- pipelines (yield events)
def _ev(kind, **data):
    return json.dumps({"type": kind, **data}, ensure_ascii=False) + "\n"


def _network_msg(e: Exception, what: str) -> str:
    if isinstance(e, requests.Timeout):
        return f"{what} did not answer in time. Check your internet connection and try again."
    if isinstance(e, requests.ConnectionError):
        return f"Could not reach {what}. Check your internet connection (or office proxy) and try again."
    if isinstance(e, requests.HTTPError) and e.response is not None:
        return f"{what} returned an error ({e.response.status_code}). Try again in a minute."
    return f"{what}: {e}"


def _enrich(pages: list[str], meta: dict, email: str):
    """For uploads: look for an arXiv stamp or a DOI and fetch better metadata. Never fails."""
    head = "\n".join(pages[:2])
    m = ARXIV_STAMP.search(head)
    if m:
        try:
            return arxiv_meta(m.group(1), m.group(2) or "", email) | {"source": "upload"}, "arXiv"
        except Exception:  # noqa: BLE001
            meta["arxiv_id"], meta["arxiv_version"] = m.group(1), m.group(2) or ""
    d = DOI_RE.search(pages[0] if pages else "")
    if d:
        doi = clean_doi(d.group(1))
        meta["doi"] = doi
        try:
            cr = crossref_meta(doi, email)
            if cr.get("title"):
                return {**meta, **{k: v for k, v in cr.items() if v}}, "Crossref"
        except Exception:  # noqa: BLE001
            pass
    return meta, ""


def upload_events(store: Store, pdf: bytes, filename: str, email: str = ""):
    try:
        if not pdf.startswith(b"%PDF"):
            yield _ev("error", code="notpdf", message="That file is not a PDF.")
            return
        if len(pdf) > MAX_PDF_BYTES:
            yield _ev("error", code="toobig", message="This PDF is larger than 80 MB.")
            return
        pid = hashlib.sha256(pdf).hexdigest()[:16]
        if store.get(pid):
            yield _ev("done", paper=store.get(pid) | {"existed": True})
            return
        yield _ev("step", step="extract")
        pages = extract_pages(pdf)
        yield _ev("step", step="meta")
        info = pdf_info(pdf)
        meta = {"title": guess_title(pages, info, filename), "abstract": guess_abstract(pages),
                "authors": pdf_authors(info.get("author", "")),
                "source": "upload", "filename": filename}
        meta, via = _enrich(pages, meta, email)
        meta["meta_from"] = via or "PDF"
        meta["source"], meta["filename"] = "upload", filename
        yield _ev("step", step="save")
        yield _ev("done", paper=store.add(pdf, pages, meta))
    except ValueError as e:
        yield _ev("error", code="pdf", message=str(e))
    except Exception as e:  # noqa: BLE001
        yield _ev("error", code="pdf", message=f"Could not read this PDF ({type(e).__name__}).")


def arxiv_events(store: Store, link: str, email: str = ""):
    parsed = parse_arxiv(link)
    if not parsed:
        yield _ev("error", code="badid", message="That doesn't look like an arXiv link or ID (e.g. 2401.12345).")
        return
    aid, ver = parsed
    have = store.find_arxiv(aid, ver)
    if have:
        yield _ev("done", paper=have | {"existed": True})
        return
    yield _ev("step", step="fetch")
    try:
        meta = arxiv_meta(aid, ver, email)
    except LookupError as e:
        yield _ev("error", code="notfound", message=str(e))
        return
    except Exception as e:  # noqa: BLE001
        yield _ev("error", code="net", message=_network_msg(e, "arXiv"))
        return
    ver = ver or meta.get("arxiv_version", "")
    have = store.find_arxiv(aid, ver)
    if have:
        yield _ev("done", paper=have | {"existed": True})
        return
    yield _ev("step", step="download")
    got = []
    try:
        pdf = arxiv_pdf(aid, ver, email, on_progress=lambda f: got.append(f))
    except ValueError as e:
        yield _ev("error", code="toobig", message=str(e))
        return
    except Exception as e:  # noqa: BLE001
        yield _ev("error", code="net", message=_network_msg(e, "arXiv"))
        return
    if not pdf.startswith(b"%PDF"):
        yield _ev("error", code="net", message="arXiv did not send a PDF for this paper. Try again later.")
        return
    yield _ev("step", step="extract")
    try:
        pages = extract_pages(pdf)
    except Exception as e:  # noqa: BLE001
        yield _ev("error", code="pdf", message=f"Could not read the PDF ({type(e).__name__}).")
        return
    yield _ev("step", step="save")
    meta |= {"source": "arxiv", "meta_from": "arXiv", "filename": f"{aid}{ver}.pdf"}
    yield _ev("done", paper=store.add(pdf, pages, meta))


def link_events(store: Store, item: dict, email: str = ""):
    """Add a paper found by search: arXiv when it has an arXiv id, else its open-access PDF
    (from OpenAlex, or Unpaywall by DOI). The search result supplies the details."""
    if item.get("arxiv"):
        yield from arxiv_events(store, item["arxiv"], email)
        return
    have = store.find_doi(item.get("doi", ""))
    if have:
        yield _ev("done", paper=have | {"existed": True})
        return
    yield _ev("step", step="download")
    url = item.get("pdf") or ""
    if not url:
        url = unpaywall_pdf(item.get("doi", ""), email)
    if not url:
        yield _ev("error", code="nopdf", message="No free, legal PDF of this paper was found. Open its page to read it "
                  "there, or download the PDF yourself and upload it." + ("" if email else
                  " (Adding your e-mail for Unpaywall in Settings finds more free PDFs.)"))
        return
    try:
        pdf = download_pdf(url, email)
    except ValueError as e:
        yield _ev("error", code="toobig", message=str(e))
        return
    except Exception as e:  # noqa: BLE001
        yield _ev("error", code="net", message=_network_msg(e, "The PDF's website"))
        return
    if not pdf.startswith(b"%PDF"):
        yield _ev("error", code="notpdf", message="That link gave a web page, not a PDF (the publisher may need a login). "
                  "Open the paper's page instead, or download the PDF yourself and upload it.")
        return
    pid = hashlib.sha256(pdf).hexdigest()[:16]
    if store.get(pid):
        yield _ev("done", paper=store.get(pid) | {"existed": True})
        return
    yield _ev("step", step="extract")
    try:
        pages = extract_pages(pdf)
    except Exception as e:  # noqa: BLE001
        yield _ev("error", code="pdf", message=f"Could not read the PDF ({type(e).__name__}).")
        return
    yield _ev("step", step="save")
    meta = {"title": item.get("title"), "authors": item.get("authors") or [], "year": item.get("year"),
            "published": item.get("date"), "venue": item.get("venue"), "doi": item.get("doi"),
            "abstract": item.get("abstract"), "url": item.get("url"), "source": "search",
            "branches": item.get("branches") or [],
            "meta_from": "OpenAlex", "filename": _safe_name(item.get("title") or "paper") + ".pdf"}
    yield _ev("done", paper=store.add(pdf, pages, meta))


def _safe_name(t: str) -> str:
    return re.sub(r"[^A-Za-z0-9 _.-]", "", t)[:80].strip() or "paper"
