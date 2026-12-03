"""Comparison table of 2-4 papers for ekagra. Scientific.

Each paper is read from its full text when it is in the user's papers, otherwise from its abstract
(marked as such). The AI fills a fixed set of headings plus up to three headings specific to these
papers, then a short summary and "which to choose when". Numbers in each cell are checked against
that paper's own text.
"""
from __future__ import annotations

import json
import re

from .qa import LANG_RULES, NUM, _norm, _sig
from .roadmap import salvage_json

CORE_HEADS = [
    ("problem", "Problem addressed"),
    ("approach", "Approach / key idea"),
    ("method", "Methodology & techniques"),
    ("models", "Models, architecture & tools"),
    ("data", "Data & datasets"),
    ("evaluation", "Evaluation (metrics & baselines)"),
    ("results", "Key results"),
    ("novelty", "Novelty / contribution"),
    ("limits", "Limitations"),
    ("suited", "Best suited for"),
]

SYSTEM = """You compare research papers side by side for a researcher, as a table.

For EACH paper fill EVERY heading below with a short cell (at most 40 words; a few phrases or one or two
sentences). Write in your own words. Use only what the given text of that paper says. If its text does not
say (for example, only an abstract is given), write "Not stated" rather than guessing. Copy numbers exactly.

Headings (keys): {heads}

Also add 0-3 EXTRA headings that matter for comparing THESE particular papers and are not covered above
(e.g. "Threat model", "Languages covered", "Compute cost"), each with a short label and a cell per paper.

Then write:
- "summary": 2-4 sentences on how the papers relate and differ (shared goal, main differences).
- "choose": 2-4 short bullets, "Use <paper short name> when ..." , to help pick between them.
{focus}
LANGUAGE: {lang} (headings' labels in "extra" also in this language; keep paper titles, method and dataset
names in their original form).

Return ONLY JSON:
{{"cells": {{"P1": {{"problem": "...", "approach": "...", ...every key...}}, "P2": {{...}}}},
 "extra": [{{"label": "...", "cells": {{"P1": "...", "P2": "..."}}}}],
 "summary": "...", "choose": ["...", "..."]}}"""


def paper_block(i: int, p: dict, text: str) -> str:
    who = ", ".join((p.get("authors") or [])[:3])
    return (f"=== P{i}: {p.get('title','')} ({p.get('year') or ''}; {who}) — "
            f"{'FULL TEXT' if p.get('full') else 'ABSTRACT ONLY'} ===\n{text}\n")


def fit_text(full: str, share: int) -> str:
    """Keep a long paper within its share: the start (abstract, intro, method) and the end
    (results, conclusion)."""
    if len(full) <= share:
        return full
    head = int(share * 0.62)
    return full[:head] + "\n[... middle of the paper omitted ...]\n" + full[-(share - head):]


def build_prompt(papers: list[dict], focus: str, lang: str, limit: int) -> str:
    share = max(limit // max(len(papers), 1), 2000)
    blocks = "\n".join(paper_block(i + 1, p, fit_text(p["text"], share)) for i, p in enumerate(papers))
    return f"Papers to compare:\n\n{blocks}\nNow return the JSON for P1-P{len(papers)}."


def system_prompt(lang: str, focus: str) -> str:
    heads = ", ".join(f"{k} ({label})" for k, label in CORE_HEADS)
    fl = (f"- The researcher's interest: {focus}. Where it matters, say in the cells and in \"choose\" how each "
          "paper serves it.\n") if focus else ""
    return SYSTEM.format(heads=heads, focus=fl, lang=LANG_RULES.get(lang, LANG_RULES["en"]))


def _cell(x) -> str:
    return " ".join(str(x or "").split())[:500] or "Not stated"


def normalise(raw: dict, n: int) -> dict:
    cells = raw.get("cells") if isinstance(raw.get("cells"), dict) else {}
    rows = []
    for key, label in CORE_HEADS:
        rows.append({"key": key, "label": label, "core": True,
                     "cells": [_cell((cells.get(f"P{i + 1}") or {}).get(key)) for i in range(n)]})
    for e in (raw.get("extra") or [])[:3]:
        if not isinstance(e, dict) or not str(e.get("label") or "").strip():
            continue
        c = e.get("cells") if isinstance(e.get("cells"), dict) else {}
        rows.append({"key": "x" + str(len(rows)), "label": " ".join(str(e["label"]).split())[:60], "core": False,
                     "cells": [_cell(c.get(f"P{i + 1}")) for i in range(n)]})
    choose = [" ".join(str(x).split())[:300] for x in (raw.get("choose") or []) if str(x).strip()][:5]
    return {"rows": rows, "summary": " ".join(str(raw.get("summary") or "").split())[:1200], "choose": choose}


THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def check(table: dict, papers: list[dict]) -> None:
    """Mark cells whose numbers do not appear in that paper's text."""
    hays = []
    for p in papers:
        found = set(NUM.findall(THOUSANDS.sub("", _norm(p["text"]))))
        hays.append(found | {x.rstrip("%") for x in found})
    for r in table["rows"]:
        r["flags"] = []
        for i, cell in enumerate(r["cells"]):
            nums = [x for x in NUM.findall(THOUSANDS.sub("", _norm(re.sub(r"\\\(.+?\\\)", " ", cell)))) if _sig(x)]
            miss = [x for x in nums if x not in hays[i] and x.rstrip("%") not in hays[i]]
            r["flags"].append(miss)


def salvage(text: str):
    return salvage_json(text)


LABELS = {
    "en": {"problem": "Problem addressed", "approach": "Approach / key idea", "method": "Methodology & techniques",
           "models": "Models, architecture & tools", "data": "Data & datasets",
           "evaluation": "Evaluation (metrics & baselines)", "results": "Key results",
           "novelty": "Novelty / contribution", "limits": "Limitations", "suited": "Best suited for",
           "_title": "Comparison of {n} papers", "_heading": "Heading", "_summary": "How they differ",
           "_choose": "Which to choose when", "_full": "full text", "_abs": "abstract only",
           "_ns": "Not stated", "_flag": "⚑ marks numbers not found in the paper's text; check them.",
           "_by": "Made by {by} on {d}", "_read": "Read from", "_extra": "specific"},
    "hi": {"problem": "समस्या", "approach": "दृष्टिकोण / मुख्य विचार", "method": "कार्यप्रणाली और तकनीकें",
           "models": "मॉडल, आर्किटेक्चर और टूल", "data": "डेटा और डेटासेट",
           "evaluation": "मूल्यांकन (मेट्रिक्स और बेसलाइन)", "results": "मुख्य परिणाम",
           "novelty": "नवीनता / योगदान", "limits": "सीमाएँ", "suited": "किसके लिए सबसे उपयुक्त",
           "_title": "{n} पेपरों की तुलना", "_heading": "शीर्षक", "_summary": "वे कैसे भिन्न हैं",
           "_choose": "कब कौन-सा चुनें", "_full": "पूरा पाठ", "_abs": "केवल सार",
           "_ns": "नहीं बताया", "_flag": "⚑ पेपर के पाठ में न मिली संख्याएँ दर्शाता है; जाँच लें।",
           "_by": "{by} द्वारा, {d}", "_read": "स्रोत", "_extra": "विशेष"},
}


def _L(lang: str) -> dict:
    return LABELS["hi" if lang == "hi" else "en"]


def _label(r: dict, L: dict) -> str:
    return L.get(r.get("key"), r.get("label", "")) if r.get("core") else r.get("label", "")


def _cell_text(c: str, L: dict) -> str:
    return L["_ns"] if c == "Not stated" else c


def _plain(s: str) -> str:
    """Maths delimiters removed, for Excel cells."""
    s = re.sub(r"\\\(|\\\)|\\\[|\\\]", "", str(s))
    return " ".join(s.split())


def _flags(r: dict, i: int) -> list:
    f = r.get("flags") or []
    return f[i] if i < len(f) and f[i] else []


def _date(iso: str) -> str:
    return str(iso or "")[:10]


def to_markdown(table: dict, papers: list[dict], lang: str = "en") -> str:
    L = _L(lang)
    head = f"| {L['_heading']} | " + " | ".join(p.get("title", "").replace("|", "/") for p in papers) + " |"
    sep = "|---|" + "---|" * len(papers)
    src = f"| *{L['_read']}* | " + " | ".join(L["_full"] if p.get("full") else L["_abs"] for p in papers) + " |"
    rows = []
    for r in table["rows"]:
        cells = []
        for i, c in enumerate(r["cells"]):
            t = _cell_text(c, L).replace("|", "/").replace("\n", " ")
            fl = _flags(r, i)
            cells.append(t + (f" ⚑ {', '.join(fl)}" if fl else ""))
        rows.append(f"| **{_label(r, L)}** | " + " | ".join(cells) + " |")
    out = [f"# {L['_title'].format(n=len(papers))}", ""]
    if table.get("focus"):
        out += [f"*{table['focus']}*", ""]
    out += [head, sep, src] + rows
    out += ["", f"## {L['_summary']}", "", table.get("summary", "")]
    if table.get("choose"):
        out += ["", f"## {L['_choose']}", ""] + [f"- {c}" for c in table["choose"]]
    if any(_flags(r, i) for r in table["rows"] for i in range(len(papers))):
        out += ["", f"*{L['_flag']}*"]
    if table.get("by"):
        out += ["", f"*{L['_by'].format(by=table['by'], d=_date(table.get('created')))}*"]
    return "\n".join(out) + "\n"


def _x(s) -> str:
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(s))
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _col(i: int) -> str:
    out = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out


def to_xlsx(table: dict, papers: list[dict], lang: str = "en") -> bytes:
    """A small, dependency-free .xlsx: the table on sheet 1, with wrapped text and a frozen header."""
    import io
    import zipfile
    L = _L(lang)
    n = len(papers)
    grid = []          # (cells, style per cell) ; styles: 0 normal, 1 wrap, 2 header, 3 row head, 4 note, 5 title
    grid.append(([L["_title"].format(n=n)], [5]))
    grid.append(([L["_heading"]] + [p.get("title", "") for p in papers], [2] * (n + 1)))
    grid.append(([L["_read"]] + [L["_full"] if p.get("full") else L["_abs"] for p in papers], [3] + [4] * n))
    for r in table["rows"]:
        cells = []
        for i, c in enumerate(r["cells"]):
            fl = _flags(r, i)
            cells.append(_plain(_cell_text(c, L)) + (f"  ⚑ {', '.join(fl)}" if fl else ""))
        lab = _label(r, L) + ("" if r.get("core") else f" ({L['_extra']})")
        grid.append(([lab] + cells, [3] + [1] * n))
    grid.append(([], []))
    grid.append(([L["_summary"], _plain(table.get("summary", ""))], [3, 1]))
    for k, c in enumerate(table.get("choose") or []):
        grid.append(([L["_choose"] if k == 0 else "", _plain(c)], [3, 1]))
    if any(_flags(r, i) for r in table["rows"] for i in range(n)):
        grid.append(([], []))
        grid.append(([L["_flag"]], [4]))
    if table.get("by"):
        grid.append(([L["_by"].format(by=table["by"], d=_date(table.get("created")))], [4]))
    last = _col(n)
    first_tail = 3 + len(table["rows"])
    width = max(34, 110 // n)
    spans, heights = [], {}
    for i, (c, _) in enumerate(grid, start=1):
        if i <= first_tail or not c:
            continue
        if len(c) == 2 and c[1]:                  # label + text across B..last
            if n > 1:
                spans.append(f"B{i}:{last}{i}")
            chars = width * n
        else:                                     # a note across A..last
            spans.append(f"A{i}:{last}{i}")
            chars = width * n + 30
        heights[i] = 15 * max(1, -(-len(c[-1]) * 11 // 10 // chars))
    merges = (f'<mergeCells count="{len(spans)}">' + "".join(f'<mergeCell ref="{r}"/>' for r in spans) + "</mergeCells>") if spans else ""
    rows_xml = []
    for ri, (cells, styles) in enumerate(grid, start=1):
        cx = "".join(f'<c r="{_col(ci)}{ri}" t="inlineStr" s="{styles[ci]}"><is><t xml:space="preserve">{_x(v)}</t></is></c>'
                     for ci, v in enumerate(cells) if v != "")
        ht = f' ht="{heights[ri]}" customHeight="1"' if ri in heights else ""
        rows_xml.append(f'<row r="{ri}"{ht}>{cx}</row>')
    cols = '<cols><col min="1" max="1" width="30" customWidth="1"/>' + \
           f'<col min="2" max="{n + 1}" width="{width}" customWidth="1"/></cols>'
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
             'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
             '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr><sheetViews><sheetView workbookViewId="0"><pane xSplit="1" ySplit="2" topLeftCell="B3" '
             'activePane="bottomRight" state="frozen"/></sheetView></sheetViews>'
             f'{cols}<sheetData>{"".join(rows_xml)}</sheetData>{merges}'
             '<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/></worksheet>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<fonts count="4"><font><sz val="11"/><name val="Calibri"/></font>'
              '<font><b/><sz val="11"/><name val="Calibri"/></font>'
              '<font><i/><sz val="10"/><color rgb="FF666666"/><name val="Calibri"/></font>'
              '<font><b/><sz val="14"/><name val="Calibri"/></font></fonts>'
              '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
              '<fill><patternFill patternType="solid"><fgColor rgb="FFE8EEF7"/><bgColor indexed="64"/></patternFill></fill></fills>'
              '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>'
              '<border><left style="thin"><color rgb="FFCCCCCC"/></left><right style="thin"><color rgb="FFCCCCCC"/></right>'
              '<top style="thin"><color rgb="FFCCCCCC"/></top><bottom style="thin"><color rgb="FFCCCCCC"/></bottom><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="6"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
              '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
              '<xf numFmtId="0" fontId="1" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
              '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
              '<xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Comparison" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": sheet,
        "xl/styles.xml": styles,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


PRINT_CSS = """
@page { size: A4 landscape; margin: 12mm; }
* { box-sizing: border-box; }
body { font: 10.5pt/1.4 "Segoe UI", "Nirmala UI", "Noto Sans", "Noto Sans Devanagari", Arial, sans-serif;
       color: #1a1a1a; margin: 0; }
h1 { font-size: 16pt; margin: 0 0 2mm; } .focus { color: #555; font-style: italic; margin: 0 0 3mm; }
table { width: 100%; border-collapse: collapse; table-layout: fixed; }
th, td { border: 1px solid #c9ced6; padding: 5px 7px; vertical-align: top; text-align: left; overflow-wrap: anywhere; }
thead th { background: #e8eef7; font-size: 10pt; }
thead th .src { display: block; font-weight: normal; font-size: 8.5pt; color: #555; margin-top: 2px; }
tbody th { background: #f6f7f9; width: 17%; font-size: 9.5pt; }
tr { break-inside: avoid; } thead { display: table-header-group; }
td.ns { color: #888; font-style: italic; }
.xtag { font-weight: normal; font-size: 8pt; color: #7a5a00; }
.flag { color: #a35a00; font-size: 8.5pt; white-space: nowrap; }
h2 { font-size: 12pt; margin: 5mm 0 1.5mm; } p, li { margin: 0 0 1.5mm; }
.foot { color: #666; font-size: 8.5pt; margin-top: 4mm; }
.katex { font-size: 1em; }
"""

PRINT_JS = r"""
(function(){
  function go(){
    document.querySelectorAll('.m').forEach(function(el){
      var s = el.textContent, out = '', re = /\\\((.+?)\\\)|\\\[(.+?)\\\]/g, last = 0, m;
      if (!window.katex || !re.test(s)) return; re.lastIndex = 0;
      var esc = function(x){ var d = document.createElement('div'); d.textContent = x; return d.innerHTML; };
      while ((m = re.exec(s))) {
        out += esc(s.slice(last, m.index));
        try { out += katex.renderToString(m[1] || m[2], {displayMode: !!m[2], throwOnError: false, strict: 'ignore'}); }
        catch (e) { out += esc(m[0]); }
        last = re.lastIndex;
      }
      el.innerHTML = out + esc(s.slice(last));
    });
    document.body.setAttribute('data-ready', '1');
    if (/[?&]auto=1/.test(location.search)) setTimeout(function(){ window.print(); }, 150);
  }
  if (document.readyState === 'complete') go(); else window.addEventListener('load', go);
})();
"""


def to_print_html(table: dict, papers: list[dict], lang: str = "en", static: str = "/static") -> str:
    """A print-ready page (A4 landscape) used for the PDF."""
    import html as H
    e = H.escape
    L = _L(lang)
    n = len(papers)
    heads = "".join(f'<th>{e(p.get("title", ""))}<span class="src">{e(L["_full"] if p.get("full") else L["_abs"])}</span></th>'
                    for p in papers)
    body = []
    for r in table["rows"]:
        tds = []
        for i, c in enumerate(r["cells"]):
            fl = _flags(r, i)
            tds.append(f'<td class="{"ns" if c == "Not stated" else ""}"><span class="m">{e(_cell_text(c, L))}</span>'
                       + (f' <span class="flag">⚑ {e(", ".join(fl))}</span>' if fl else "") + "</td>")
        xt = "" if r.get("core") else f' <span class="xtag">{e(L["_extra"])}</span>'
        body.append(f"<tr><th>{e(_label(r, L))}{xt}</th>{''.join(tds)}</tr>")
    choose = "".join(f'<li class="m">{e(c)}</li>' for c in table.get("choose") or [])
    flagged = any(_flags(r, i) for r in table["rows"] for i in range(n))
    foot = " · ".join(x for x in [L["_by"].format(by=table.get("by", ""), d=_date(table.get("created"))) if table.get("by") else "",
                                  L["_flag"] if flagged else ""] if x)
    title = L["_title"].format(n=n)
    return f"""<!DOCTYPE html><html lang="{'hi' if lang == 'hi' else 'en'}"><head><meta charset="utf-8"><title>{e(title)}</title>
<link rel="stylesheet" href="{static}/katex/katex.min.css"><script src="{static}/katex/katex.min.js"></script>
<style>{PRINT_CSS}</style></head><body>
<h1>{e(title)}</h1>{f'<p class="focus">{e(table["focus"])}</p>' if table.get("focus") else ""}
<table><thead><tr><th style="width:17%">{e(L["_heading"])}</th>{heads}</tr></thead><tbody>{''.join(body)}</tbody></table>
<h2>{e(L["_summary"])}</h2><p class="m">{e(table.get("summary", ""))}</p>
{f'<h2>{e(L["_choose"])}</h2><ul>{choose}</ul>' if choose else ""}
{f'<p class="foot">{e(foot)}</p>' if foot else ""}
<script>{PRINT_JS}</script></body></html>"""


def json_dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False)
