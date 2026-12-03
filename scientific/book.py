"""Scientific book export for ekagra. Scientific (Phase 2).

A project becomes one printable compendium (A4): a cover, contents, one chapter per paper (details, TLDR,
abstract, the reader's notes or a roadmap outline, the reader's own note), then the project's research gaps
and related-work draft when they exist, a combined glossary and the reference list. The page is HTML; notes
(Markdown + maths) are rendered in the page with the app's bundled marked/KaTeX, then printed to PDF.
"""
from __future__ import annotations

import html
import re

from . import relwork

E = html.escape

CSS = """
@page { size: A4; margin: 18mm 16mm 18mm 16mm; }
* { box-sizing: border-box; }
body { font: 10.5pt/1.55 "Segoe UI", "Nirmala UI", "Noto Sans", "Noto Sans Devanagari", Arial, sans-serif; color: #1b1b1b; margin: 0; }
h1, h2, h3, h4 { font-family: "Segoe UI Semibold", "Segoe UI", Arial, sans-serif; color: #10233f; line-height: 1.25; }
.cover { height: 250mm; display: flex; flex-direction: column; justify-content: center; page-break-after: always; }
.cover .kick { letter-spacing: .14em; text-transform: uppercase; font-size: 9pt; color: #1857b6; font-weight: 700; }
.cover h1 { font-size: 30pt; margin: 6mm 0 4mm; }
.cover .desc { font-size: 12pt; color: #444; max-width: 150mm; }
.cover .meta { margin-top: 14mm; font-size: 10pt; color: #555; }
.cover .brand { margin-top: auto; font-size: 9pt; color: #777; }
.toc { page-break-after: always; }
.toc h2 { font-size: 18pt; }
.toc ol { padding-left: 6mm; } .toc li { margin: 1.4mm 0; } .toc .sub { color: #666; font-size: 9pt; }
.chapter { page-break-before: always; }
.chapter > .num { font-size: 9pt; letter-spacing: .12em; text-transform: uppercase; color: #1857b6; font-weight: 700; }
.chapter > h2 { font-size: 17pt; margin: 2mm 0 2mm; }
.byline { color: #444; margin: 0 0 1mm; } .ids { color: #666; font-size: 9pt; margin: 0 0 4mm; }
.chips span { display: inline-block; border: 1px solid #c8d3e3; border-radius: 99px; padding: 0 2.4mm; font-size: 8.5pt; margin: 0 1mm 1mm 0; color: #2b4a75; }
.box { border: 1px solid #d9e0ea; background: #f6f8fb; border-radius: 2mm; padding: 3mm 4mm; margin: 3mm 0; break-inside: avoid; }
.box .k { font-size: 8.5pt; letter-spacing: .08em; text-transform: uppercase; color: #1857b6; font-weight: 700; margin-bottom: 1mm; }
.md h2 { font-size: 13pt; margin: 5mm 0 1.5mm; border-bottom: 1px solid #e3e8ef; padding-bottom: 1mm; }
.md h3 { font-size: 11.5pt; margin: 4mm 0 1mm; }
.md table { border-collapse: collapse; margin: 2mm 0; font-size: 9pt; } .md td, .md th { border: 1px solid #ccd5e1; padding: 1mm 2mm; }
.md p, .md li { orphans: 2; widows: 2; }
.cite { color: #1857b6; font-size: 8.5pt; }
.outline .sec { font-weight: 700; margin-top: 3mm; } .outline ul { margin: 1mm 0 1mm 5mm; padding-left: 4mm; }
.q { break-inside: avoid; margin: 4mm 0; padding-left: 3mm; border-left: 2.5px solid #1857b6; }
.q h3 { font-size: 11.5pt; margin: 0 0 1mm; } .q .t { font-size: 8.5pt; color: #666; }
.q ul { margin: 1mm 0; padding-left: 5mm; font-size: 9.5pt; }
table.gl { border-collapse: collapse; width: 100%; font-size: 9.5pt; } table.gl td { border-bottom: 1px solid #e3e8ef; padding: 1.2mm 2mm; vertical-align: top; }
table.gl td:first-child { font-weight: 700; width: 28mm; }
ol.refs { padding-left: 6mm; font-size: 9.5pt; } ol.refs li { margin: 1.5mm 0; }
.none { color: #888; font-style: italic; }
.katex { font-size: 1.02em; }
"""

JS = r"""
(function(){
  var esc = function(s){ var d = document.createElement('div'); d.textContent = s; return d.innerHTML; };
  function math(text){
    var stash = [];
    text = text.replace(/\\\[([\s\S]+?)\\\]|\$\$([\s\S]+?)\$\$/g, function(m, a, b){ stash.push([a || b, true]); return '@@M' + (stash.length-1) + '@@'; });
    text = text.replace(/\\\(([\s\S]+?)\\\)/g, function(m, a){ stash.push([a, false]); return '@@M' + (stash.length-1) + '@@'; });
    text = text.replace(/\[p(\d+)\s*¶\s*\d+(?:\s*[,;]\s*p?\d+\s*¶\s*\d+)*\]/g, function(m){ return '<span class="cite">' + m.replace(/[\[\]]/g,'') + '</span>'; });
    return [text, stash];
  }
  function unstash(h, stash){
    return h.replace(/@@M(\d+)@@/g, function(m, i){ var s = stash[+i];
      try { return window.katex ? katex.renderToString(s[0], {displayMode: s[1], throwOnError: false, strict: 'ignore'}) : esc(s[0]); }
      catch(e){ return esc(s[0]); } });
  }
  document.querySelectorAll('script[type="text/markdown"]').forEach(function(sc){
    var r = math(sc.textContent), h = window.marked ? marked.parse(r[0]) : '<pre>' + esc(r[0]) + '</pre>';
    if (window.DOMPurify) h = DOMPurify.sanitize(h);
    var div = document.createElement('div'); div.className = 'md'; div.innerHTML = unstash(h, r[1]);
    sc.parentNode.replaceChild(div, sc);
  });
  document.querySelectorAll('.tm').forEach(function(el){
    var r = math(el.textContent); el.innerHTML = unstash(esc(r[0]).replace(/&lt;span class="cite"&gt;(.*?)&lt;\/span&gt;/g, '<span class="cite">$1</span>'), r[1]);
  });
  document.body.setAttribute('data-ready', '1');
  if (/[?&]auto=1/.test(location.search)) setTimeout(function(){ window.print(); }, 300);
})();
"""


def _ref(r: str) -> str:
    return re.sub(r"\*([^*]+)\*", r"<i>\1</i>", E(r))


def _md_block(md: str) -> str:
    return '<script type="text/markdown">' + md.replace("</script", "<\\/script") + "</script>"


def _roadmap_outline(rm: dict) -> str:
    d = rm.get("data") or {}
    by_sec = {}
    for n in d.get("nodes") or []:
        by_sec.setdefault(n.get("s"), []).append(n)
    parts = ['<div class="outline">']
    if d.get("thesis"):
        parts.append(f'<p class="tm">{E(d["thesis"])}</p>')
    for s in d.get("sections") or []:
        parts.append(f'<div class="sec tm">{E(s.get("sec", ""))} {E(s.get("title", ""))}</div><ul>')
        for n in by_sec.get(s.get("id"), [])[:8]:
            body = " ".join((n.get("body") or [])[:1])
            more = f' — <span class="tm">{E(body[:300])}</span>' if body else ""
            page = f' <span class="cite">p{n["p"]}</span>' if n.get("p") else ""
            parts.append(f'<li><b class="tm">{E(n.get("label", ""))}</b>{more}{page}</li>')
        parts.append("</ul>")
    parts.append("</div>")
    return "".join(parts)


def build_html(project: dict, papers: list[dict], opts: dict, gaps: dict | None, rel: dict | None,
               static: str = "/static", lang: str = "en") -> str:
    """papers: [{meta, entry (library), notes_md, roadmap, key}] in project order."""
    n = len(papers)
    when = opts.get("date", "")
    chapters, toc, glossary = [], [], {}
    for i, p in enumerate(papers, 1):
        m, e = p["meta"], p.get("entry") or {}
        au = ", ".join(m.get("authors") or [])
        ids = " · ".join(x for x in [m.get("venue") or "", str(m.get("year") or ""),
                                     f"doi:{m['doi']}" if m.get("doi") else "", f"arXiv:{m['arxiv_id']}" if m.get("arxiv_id") else "",
                                     f"{m.get('pages')} pages" if m.get("pages") else ""] if x)
        chips = "".join(f"<span>{E(x)}</span>" for x in ([{"to-read": "To read", "reading": "Reading", "read": "Read"}.get(e.get("status"), "")]
                                                        + [f"#{t}" for t in e.get("tags", [])]) if x)
        body = [f'<section class="chapter" id="p{i}"><div class="num">Paper {i} of {n}</div><h2 class="tm">{E(m.get("title") or "Untitled")}</h2>',
                f'<p class="byline">{E(au)}</p><p class="ids">{E(ids)}</p>', f'<div class="chips">{chips}</div>' if chips else ""]
        if m.get("tldr"):
            body.append(f'<div class="box"><div class="k">TLDR (Semantic Scholar)</div><div class="tm">{E(m["tldr"])}</div></div>')
        if opts.get("abstract", True) and m.get("abstract"):
            body.append(f'<div class="box"><div class="k">Abstract</div><div class="tm">{E(m.get("abstract_tex") or m["abstract"])}</div></div>')
        if e.get("note") and opts.get("mynotes", True):
            body.append(f'<div class="box"><div class="k">My note</div><div class="tm">{E(e["note"])}</div></div>')
        shown = False
        if opts.get("notes", True) and p.get("notes_md"):
            body.append('<h3>Notes</h3>' + _md_block(p["notes_md"]))
            shown = True
        if opts.get("roadmap", True) and p.get("roadmap") and (not shown or opts.get("both")):
            body.append('<h3>Roadmap outline</h3>' + _roadmap_outline(p["roadmap"]))
            shown = True
        if not shown:
            body.append('<p class="none">No notes or roadmap yet for this paper. Open it in the app to make them.</p>')
        if p.get("roadmap"):
            for g in (p["roadmap"].get("data") or {}).get("glossary") or []:
                k = (g.get("abbr") or "").strip()
                if k:
                    glossary.setdefault(k.upper(), {"abbr": k, "full": g.get("full", ""), "papers": set()})["papers"].add(i)
        body.append("</section>")
        chapters.append("".join(body))
        toc.append(f'<li><a href="#p{i}" class="tm">{E(m.get("title") or "Untitled")}</a> <span class="sub">{E(str(m.get("year") or ""))}</span></li>')
    extra_toc, extras = [], []
    if gaps and opts.get("gaps", True):
        qs = []
        for j, q in enumerate(gaps.get("questions") or [], 1):
            ev = "".join(f'<li>{E(gaps["papers"][x["paper"]]["title"] if x["paper"] < len(gaps.get("papers", [])) else "")}'
                         f'{" (" + E(x["cite"]) + ")" if x.get("cite") else ""}: <span class="tm">{E(x.get("says", ""))}</span></li>'
                         for x in q.get("evidence", []))
            qs.append(f'<div class="q"><h3 class="tm">{j}. {E(q["q"])}</h3><div class="t">{E(q.get("type", ""))} · difficulty {E(q.get("difficulty", ""))}</div>'
                      f'<p class="tm">{E(q.get("why", ""))}</p><ul>{ev}</ul>'
                      f'{"<p><b>How to study it:</b> <span class=tm>" + E(q["approach"]) + "</span></p>" if q.get("approach") else ""}</div>')
        extras.append(f'<section class="chapter" id="gaps"><div class="num">Research gaps</div><h2>Open questions across the papers</h2>'
                      f'<p class="tm">{E(gaps.get("summary", ""))}</p>{"".join(qs)}</section>')
        extra_toc.append('<li><a href="#gaps">Research gaps</a></li>')
    if rel and opts.get("related", True):
        style = opts.get("style", "numeric")
        extras.append(f'<section class="chapter" id="related"><div class="num">Draft</div><h2>Related work</h2>'
                      f'{_md_block(rel["text"][style])}<h3>References</h3><ol class="refs" style="list-style:none;padding-left:0">'
                      + "".join(f'<li>{_ref(r)}</li>' for r in rel["refs"][style]) + "</ol></section>")
        extra_toc.append('<li><a href="#related">Related work (draft)</a></li>')
    if glossary and opts.get("glossary", True):
        rows = "".join(f'<tr><td>{E(g["abbr"])}</td><td class="tm">{E(g["full"])}</td><td>{", ".join(str(x) for x in sorted(g["papers"]))}</td></tr>'
                       for g in sorted(glossary.values(), key=lambda g: g["abbr"].lower()))
        extras.append(f'<section class="chapter" id="glossary"><div class="num">Glossary</div><h2>Combined glossary</h2>'
                      f'<table class="gl"><tr><td>Term</td><td>Meaning</td><td>Papers</td></tr>{rows}</table></section>')
        extra_toc.append('<li><a href="#glossary">Combined glossary</a></li>')
    refs = "".join(f'<li>{_ref(relwork.ref_line(p["meta"]))}</li>' for p in papers)
    extras.append(f'<section class="chapter" id="refs"><div class="num">References</div><h2>Papers in this project</h2><ol class="refs">{refs}</ol>'
                  f'<p class="none">A BibTeX file for these papers is available from the app (Library → Export BibTeX).</p></section>')
    extra_toc.append('<li><a href="#refs">References</a></li>')
    desc = project.get("description") or ""
    cover = (f'<section class="cover"><div class="kick">Research compendium</div><h1 class="tm">{E(project["name"])}</h1>'
             f'{f"<p class=desc>{E(desc)}</p>" if desc else ""}<p class="meta">{n} paper{"s" if n != 1 else ""} · {E(when)}</p>'
             f'<div class="brand">Made with ekagra. Scientific — C-DAC Centre in North East</div></section>')
    toc_html = f'<section class="toc"><h2>Contents</h2><ol>{"".join(toc)}</ol><ol style="list-style:none;padding-left:0">{"".join(extra_toc)}</ol></section>'
    return (f'<!DOCTYPE html><html lang="{E(lang)}"><head><meta charset="utf-8"><title>{E(project["name"])} — compendium</title>'
            f'<link rel="stylesheet" href="{static}/katex/katex.min.css"><script src="{static}/katex/katex.min.js"></script>'
            f'<script src="{static}/marked.min.js"></script><script src="{static}/purify.min.js"></script>'
            f'<style>{CSS}</style></head><body>{cover}{toc_html}{"".join(chapters)}{"".join(extras)}'
            f'<script>{JS}</script></body></html>')


def opts_from(args) -> dict:
    yes = lambda k, d=True: (args.get(k, "1" if d else "0") not in ("0", "false", "no"))
    return {"notes": yes("notes"), "roadmap": yes("roadmap"), "both": yes("both", False), "abstract": yes("abstract"),
            "mynotes": yes("mynotes"), "gaps": yes("gaps"), "related": yes("related"), "glossary": yes("glossary"),
            "style": "author-year" if args.get("style") == "author-year" else "numeric"}

