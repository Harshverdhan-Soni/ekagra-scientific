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
/* ---------- print: A4 pages, running header, page numbers ---------- */
@page { size: A4; margin: 22mm 20mm 22mm 22mm;
  @top-right { content: "__RUN__"; font: 8pt Cambria, Georgia, serif; color: #6b7686; }
  @bottom-center { content: counter(page); font: 9pt Cambria, Georgia, serif; color: #6b7686; } }
@page :first { @top-right { content: none; } @bottom-center { content: none; } }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font: 10.5pt/1.62 Cambria, "Cambria Math", Georgia, "Nirmala UI", "Noto Serif Devanagari", "Times New Roman", serif;
  color: #1d2430; margin: 0; hyphens: auto; text-align: justify; }
h1, h2, h3, h4, .kick, .num, .k, .toc-h, .meta-t td:first-child, .label { font-family: "Segoe UI", "Nirmala UI", Arial, sans-serif; text-align: left; }
a { color: inherit; text-decoration: none; }
.mute { color: #6b7686; }
/* ---------- cover ---------- */
.cover { height: 247mm; display: flex; flex-direction: column; page-break-after: always; text-align: left; }
.cover .band { border-top: 5px solid #10233f; border-bottom: 1px solid #10233f; padding: 3mm 0; display: flex; justify-content: space-between;
  font: 600 8.5pt "Segoe UI", Arial, sans-serif; letter-spacing: .16em; text-transform: uppercase; color: #10233f; }
.cover .mid { margin: auto 0; }
.cover .kick { font-size: 9pt; letter-spacing: .22em; text-transform: uppercase; color: #9a6b12; font-weight: 700; }
.cover h1 { font: 700 32pt/1.12 Cambria, Georgia, serif; color: #10233f; margin: 5mm 0 6mm; letter-spacing: -.01em; }
.cover .rule { width: 34mm; height: 2.5px; background: #9a6b12; margin: 0 0 7mm; }
.cover .desc { font-size: 12.5pt; color: #3a4556; max-width: 140mm; font-style: italic; margin: 0 0 10mm; }
.cover table.meta { border-collapse: collapse; font: 10pt "Segoe UI", Arial, sans-serif; }
.cover table.meta td { padding: 1.6mm 8mm 1.6mm 0; border-bottom: 1px solid #e2e6ec; vertical-align: top; }
.cover table.meta td:first-child { color: #6b7686; text-transform: uppercase; letter-spacing: .1em; font-size: 8pt; padding-top: 2.2mm; }
.cover .foot { border-top: 1px solid #10233f; padding-top: 3mm; font: 8.5pt "Segoe UI", Arial, sans-serif; color: #6b7686; display: flex; justify-content: space-between; }
/* ---------- contents ---------- */
.toc { page-break-after: always; }
.toc h2 { font: 700 20pt Cambria, Georgia, serif; color: #10233f; margin: 0 0 2mm; }
.toc .rule { width: 22mm; height: 2px; background: #9a6b12; margin: 0 0 8mm; }
.toc-h { font-size: 8pt; letter-spacing: .18em; text-transform: uppercase; color: #9a6b12; font-weight: 700; margin: 7mm 0 2mm; }
.toc-row { display: grid; grid-template-columns: 11mm 1fr auto; align-items: baseline; column-gap: 2mm; padding: 2mm 0; border-bottom: 1px dotted #c3cad4; text-align: left; }
.toc-row .n { font: 600 10pt "Segoe UI", Arial, sans-serif; color: #10233f; }
.toc-row .t { font-size: 11pt; color: #1d2430; }
.toc-row .t small { display: block; font-size: 8.5pt; color: #6b7686; font-style: italic; margin-top: .5mm; }
.toc-row .y { font: 9pt "Segoe UI", Arial, sans-serif; color: #6b7686; white-space: nowrap; }
/* ---------- chapters ---------- */
.chapter { page-break-before: always; }
.chap-head { border-bottom: 1.5px solid #10233f; padding-bottom: 4mm; margin-bottom: 6mm; }
.num { font-size: 8.5pt; letter-spacing: .2em; text-transform: uppercase; color: #9a6b12; font-weight: 700; }
.chapter h2 { font: 700 19pt/1.2 Cambria, Georgia, serif; color: #10233f; margin: 2mm 0 2.5mm; }
.byline { margin: 0; font-style: italic; color: #3a4556; text-align: left; }
table.meta-t { border-collapse: collapse; width: 100%; margin: 0 0 5mm; font-size: 9.5pt; }
table.meta-t td { padding: 1.4mm 3mm; border-bottom: 1px solid #e6eaf0; vertical-align: top; text-align: left; }
table.meta-t td:first-child { width: 26mm; color: #6b7686; font-size: 8pt; letter-spacing: .08em; text-transform: uppercase; padding-top: 1.9mm; }
.chips span { display: inline-block; border: 1px solid #c8d3e3; border-radius: 99px; padding: 0 2.4mm; font: 8.5pt "Segoe UI", Arial, sans-serif; margin: 0 1mm .6mm 0; color: #2b4a75; }
h3.sec { font: 700 12.5pt Cambria, Georgia, serif; color: #10233f; margin: 7mm 0 2.5mm; display: flex; gap: 3mm; align-items: baseline; }
h3.sec .sn { font: 600 9.5pt "Segoe UI", Arial, sans-serif; color: #9a6b12; }
.box { border-left: 3px solid #10233f; background: #f5f7fa; padding: 3mm 4.5mm; margin: 3mm 0; break-inside: avoid; }
.box.gold { border-left-color: #9a6b12; background: #fbf7ee; }
.box .k { font-size: 7.8pt; letter-spacing: .14em; text-transform: uppercase; color: #10233f; font-weight: 700; margin-bottom: 1.2mm; }
.box.gold .k { color: #9a6b12; }
.md h2 { font: 700 11.5pt Cambria, Georgia, serif; color: #10233f; margin: 5mm 0 1.5mm; padding-bottom: 1mm; border-bottom: 1px solid #e3e8ef; }
.md h3 { font: 700 10.5pt Cambria, Georgia, serif; margin: 4mm 0 1mm; }
.md ul, .md ol { padding-left: 6mm; } .md li { margin: .8mm 0; }
.md table { border-collapse: collapse; margin: 3mm 0; font-size: 9pt; width: 100%; } .md td, .md th { border: 1px solid #ccd5e1; padding: 1.2mm 2mm; text-align: left; }
.md th { background: #f0f3f7; }
.md p, .md li { orphans: 2; widows: 2; }
.cite { font: 7.5pt "Segoe UI", Arial, sans-serif; color: #9a6b12; vertical-align: super; white-space: nowrap; }
.outline .sec2 { font: 700 10.5pt "Segoe UI", Arial, sans-serif; color: #10233f; margin-top: 3mm; }
.outline ul { margin: 1mm 0 1mm 2mm; padding-left: 5mm; } .outline li { margin: .8mm 0; }
.q { break-inside: avoid; margin: 5mm 0; padding: 0 0 0 5mm; border-left: 2.5px solid #9a6b12; }
.q h3 { font: 700 11.5pt Cambria, Georgia, serif; color: #10233f; margin: 0 0 1mm; }
.q .t { font: 8pt "Segoe UI", Arial, sans-serif; color: #6b7686; letter-spacing: .06em; text-transform: uppercase; }
.q ul { margin: 1.5mm 0; padding-left: 5mm; font-size: 9.5pt; }
table.gl { border-collapse: collapse; width: 100%; font-size: 9.5pt; }
table.gl th { font: 700 8pt "Segoe UI", Arial, sans-serif; letter-spacing: .1em; text-transform: uppercase; color: #6b7686; text-align: left; border-bottom: 1.5px solid #10233f; padding: 1.5mm 2mm; }
table.gl td { border-bottom: 1px solid #e6eaf0; padding: 1.5mm 2mm; vertical-align: top; text-align: left; }
table.gl td:first-child { font-weight: 700; color: #10233f; width: 30mm; }
ol.refs { padding-left: 0; list-style: none; counter-reset: r; font-size: 9.8pt; text-align: left; }
ol.refs li { counter-increment: r; display: grid; grid-template-columns: 9mm 1fr; margin: 0 0 2.2mm; }
ol.refs li::before { content: "[" counter(r) "]"; color: #6b7686; font: 9pt "Segoe UI", Arial, sans-serif; }
ol.refs.plain li { grid-template-columns: 1fr; } ol.refs.plain li::before { content: none; }
.none { color: #6b7686; font-style: italic; }
.katex { font-size: 1.04em; }
/* ---------- on screen (preview): show it as sheets of paper ---------- */
@media screen {
  html { background: #e8ebf0; }
  body { max-width: 210mm; margin: 0 auto; padding: 10mm 0 20mm; background: transparent; }
  .cover, .toc, .chapter { background: #fff; padding: 22mm 20mm 22mm 22mm; margin: 0 0 8mm; box-shadow: 0 2px 10px rgba(16,35,63,.12); border-radius: 2px; }
  .cover { height: 297mm; }
}
"""

JS = r"""
(function(){
  var esc = function(s){ var d = document.createElement('div'); d.textContent = s; return d.innerHTML; };
  function math(text){
    var stash = [];
    text = text.replace(/\\\[([\s\S]+?)\\\]|\$\$([\s\S]+?)\$\$/g, function(m, a, b){ stash.push([a || b, true]); return '@@M' + (stash.length-1) + '@@'; });
    text = text.replace(/\\\(([\s\S]+?)\\\)/g, function(m, a){ stash.push([a, false]); return '@@M' + (stash.length-1) + '@@'; });
    text = text.replace(/(^|[^\\$\w])\$(?=[^\s$])([^$\n]{1,200}?[^\s$\\])\$(?![\w$])/g, function(m, pre, a){ stash.push([a, false]); return pre + '@@M' + (stash.length-1) + '@@'; });
    text = text.replace(/\[p(\d+)\s*¶\s*\d+(?:\s*[,;]\s*p?\d+\s*¶\s*\d+)*\]/g, function(m){ return '@@C' + m.replace(/[\[\]]/g,'').replace(/\s+/g,'') + '@@'; });
    return [text, stash];
  }
  function unstash(h, stash){
    h = h.replace(/@@C([^@]+)@@/g, '<span class="cite">$1</span>');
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
    var r = math(el.textContent); el.innerHTML = unstash(esc(r[0]), r[1]);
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
        parts.append(f'<div class="sec2 tm">{E(s.get("sec", ""))} {E(s.get("title", ""))}</div><ul>')
        for n in by_sec.get(s.get("id"), [])[:8]:
            body = " ".join((n.get("body") or [])[:1])
            more = f' — <span class="tm">{E(body[:300])}</span>' if body else ""
            page = f' <span class="cite">p{n["p"]}</span>' if n.get("p") else ""
            parts.append(f'<li><b class="tm">{E(n.get("label", ""))}</b>{more}{page}</li>')
        parts.append("</ul>")
    parts.append("</div>")
    return "".join(parts)


def _sec(num: str, title: str) -> str:
    return f'<h3 class="sec"><span class="sn">{E(num)}</span><span>{E(title)}</span></h3>'


STATUS = {"to-read": "To read", "reading": "Reading", "read": "Read"}


def build_html(project: dict, papers: list[dict], opts: dict, gaps: dict | None, rel: dict | None,
               static: str = "/static", lang: str = "en") -> str:
    """papers: [{meta, entry (library), notes_md, roadmap}] in the order they are printed."""
    n = len(papers)
    when = opts.get("date", "")
    chapters, toc, glossary = [], [], {}
    for i, p in enumerate(papers, 1):
        m, e = p["meta"], p.get("entry") or {}
        au = ", ".join(m.get("authors") or [])
        rows = [("Published", " · ".join(x for x in [m.get("venue") or "", str(m.get("year") or "")] if x)),
                ("DOI", f'<a href="https://doi.org/{E(m["doi"])}">{E(m["doi"])}</a>' if m.get("doi") else ""),
                ("arXiv", f'<a href="https://arxiv.org/abs/{E(m["arxiv_id"])}">{E(m["arxiv_id"])}</a>' if m.get("arxiv_id") else ""),
                ("Length", f'{m["pages"]} pages' if m.get("pages") else ""),
                ("Citations", f'{m["s2_cited"]} ({m["infl"]} influential, Semantic Scholar)' if m.get("s2_cited") and m.get("infl") is not None else ""),
                ("Status", STATUS.get(e.get("status"), "") if e.get("status") and e.get("status") != "to-read" else ""),
                ("Tags", "".join(f"<span>#{E(t)}</span>" for t in e.get("tags", [])))]
        meta_rows = "".join(f'<tr><td>{k}</td><td{" class=chips" if k == "Tags" else ""}>{v if k in ("DOI", "arXiv", "Tags") else E(v)}</td></tr>'
                            for k, v in rows if v)
        body = [f'<section class="chapter" id="p{i}"><div class="chap-head"><div class="num">Chapter {i}</div>'
                f'<h2 class="tm">{E(m.get("title") or "Untitled")}</h2>{f"<p class=byline>{E(au)}</p>" if au else ""}</div>',
                f'<table class="meta-t">{meta_rows}</table>' if meta_rows else ""]
        k = 0

        def nxt(title):
            nonlocal k
            k += 1
            return _sec(f"{i}.{k}", title)
        if e.get("note") and opts.get("mynotes", True):
            body.append(f'<div class="box"><div class="k">My note</div><div class="tm">{E(e["note"])}</div></div>')
        if m.get("tldr"):
            body.append(f'<div class="box gold"><div class="k">In one line · Semantic Scholar TLDR</div><div class="tm">{E(m["tldr"])}</div></div>')
        if opts.get("abstract", True) and m.get("abstract"):
            body.append(nxt("Abstract") + f'<div class="tm">{E(m.get("abstract_tex") or m["abstract"])}</div>')
        shown = False
        if opts.get("notes", True) and p.get("notes_md"):
            body.append(nxt("Notes") + _md_block(p["notes_md"]))
            shown = True
        if opts.get("roadmap", True) and p.get("roadmap") and (not shown or opts.get("both")):
            body.append(nxt("Roadmap outline") + _roadmap_outline(p["roadmap"]))
            shown = True
        if not shown:
            body.append(nxt("Notes") + '<p class="none">No notes or roadmap have been made for this paper yet.</p>')
        if p.get("roadmap"):
            for g in (p["roadmap"].get("data") or {}).get("glossary") or []:
                ab = (g.get("abbr") or "").strip()
                if ab:
                    glossary.setdefault(ab.upper(), {"abbr": ab, "full": g.get("full", ""), "papers": set()})["papers"].add(i)
        body.append("</section>")
        chapters.append("".join(body))
        short_au = ", ".join((m.get("authors") or [])[:3]) + (" et al." if len(m.get("authors") or []) > 3 else "")
        toc.append(f'<a class="toc-row" href="#p{i}"><span class="n">{i}</span><span class="t"><span class="tm">{E(m.get("title") or "Untitled")}</span>'
                   f'{f"<small>{E(short_au)}</small>" if short_au else ""}</span><span class="y">{E(str(m.get("year") or ""))}</span></a>')
    back_toc, extras = [], []
    letter = iter("ABCDEFG")
    if gaps and opts.get("gaps", True):
        L = next(letter)
        qs = []
        for j, q in enumerate(gaps.get("questions") or [], 1):
            ev = "".join(f'<li>{E(gaps["papers"][x["paper"]]["title"] if x["paper"] < len(gaps.get("papers", [])) else "")}'
                         f'{" (" + E(x["cite"]) + ")" if x.get("cite") else ""}: <span class="tm">{E(x.get("says", ""))}</span></li>'
                         for x in q.get("evidence", []))
            qs.append(f'<div class="q"><h3 class="tm">{L}.{j} {E(q["q"])}</h3><div class="t">{E(q.get("type", ""))} · difficulty {E(q.get("difficulty", ""))}</div>'
                      f'<p class="tm">{E(q.get("why", ""))}</p><ul>{ev}</ul>'
                      f'{"<p><b>How to study it.</b> <span class=tm>" + E(q["approach"]) + "</span></p>" if q.get("approach") else ""}</div>')
        extras.append(f'<section class="chapter" id="gaps"><div class="chap-head"><div class="num">Appendix {L}</div><h2>Research gaps</h2>'
                      f'<p class="byline">Open questions across the papers{" · focus: " + E(gaps["focus"]) if gaps.get("focus") else ""}</p></div>'
                      f'<p class="tm">{E(gaps.get("summary", ""))}</p>{"".join(qs)}</section>')
        back_toc.append((L, "Research gaps", "#gaps"))
    if rel and opts.get("related", True):
        L = next(letter)
        style = opts.get("style", "numeric")
        extras.append(f'<section class="chapter" id="related"><div class="chap-head"><div class="num">Appendix {L}</div><h2>Related work</h2>'
                      f'<p class="byline">A draft written from the papers in this project; check every sentence before use</p></div>'
                      f'{_md_block(rel["text"][style])}{_sec(L, "References")}<ol class="refs plain">'
                      + "".join(f'<li><span>{_ref(r)}</span></li>' for r in rel["refs"][style]) + "</ol></section>")
        back_toc.append((L, "Related work (draft)", "#related"))
    if glossary and opts.get("glossary", True):
        L = next(letter)
        rows = "".join(f'<tr><td>{E(g["abbr"])}</td><td class="tm">{E(g["full"])}</td><td>{", ".join(str(x) for x in sorted(g["papers"]))}</td></tr>'
                       for g in sorted(glossary.values(), key=lambda g: g["abbr"].lower()))
        extras.append(f'<section class="chapter" id="glossary"><div class="chap-head"><div class="num">Appendix {L}</div><h2>Glossary</h2>'
                      f'<p class="byline">Terms and abbreviations from the papers\' roadmaps</p></div>'
                      f'<table class="gl"><tr><th>Term</th><th>Meaning</th><th>Chapters</th></tr>{rows}</table></section>')
        back_toc.append((L, "Glossary", "#glossary"))
    refs = "".join(f'<li><span>{_ref(relwork.ref_line(p["meta"]))}</span></li>' for p in papers)
    extras.append(f'<section class="chapter" id="refs"><div class="chap-head"><div class="num">References</div><h2>Bibliography</h2>'
                  f'<p class="byline">The papers in this project, in chapter order</p></div><ol class="refs">{refs}</ol>'
                  f'<p class="none">The matching BibTeX file is available from the app (Book export → BibTeX).</p></section>')
    back_toc.append(("", "Bibliography", "#refs"))
    desc = project.get("description") or ""
    years = [p["meta"].get("year") for p in papers if p["meta"].get("year")]
    span = (f"{min(years)}–{max(years)}" if min(years) != max(years) else str(years[0])) if years else ""
    meta = [("Papers", str(n)), ("Years covered", span), ("Prepared", when)]
    cover = (f'<section class="cover"><div class="band"><span>Research compendium</span><span>{E(when)}</span></div>'
             f'<div class="mid"><div class="kick">Project</div><h1 class="tm">{E(project["name"])}</h1><div class="rule"></div>'
             f'{f"<p class=desc>{E(desc)}</p>" if desc else ""}'
             f'<table class="meta">{"".join(f"<tr><td>{k}</td><td>{E(v)}</td></tr>" for k, v in meta if v)}</table></div>'
             f'<div class="foot"><span>ekagra. Scientific</span><span>C-DAC Centre in North East</span></div></section>')
    toc_html = (f'<section class="toc"><h2>Contents</h2><div class="rule"></div><div class="toc-h">Papers</div>{"".join(toc)}'
                f'<div class="toc-h">Back matter</div>'
                + "".join(f'<a class="toc-row" href="{h}"><span class="n">{L}</span><span class="t">{E(t)}</span><span class="y"></span></a>'
                          for L, t, h in back_toc) + "</section>")
    run = re.sub(r'["\\\\]', "", project["name"])[:70]
    return (f'<!DOCTYPE html><html lang="{E(lang)}"><head><meta charset="utf-8"><title>{E(project["name"])} — research compendium</title>'
            f'<link rel="stylesheet" href="{static}/katex/katex.min.css"><script src="{static}/katex/katex.min.js"></script>'
            f'<script src="{static}/marked.min.js"></script><script src="{static}/purify.min.js"></script>'
            f'<style>{CSS.replace("__RUN__", run)}</style></head><body>{cover}{toc_html}{"".join(chapters)}{"".join(extras)}'
            f'<script>{JS}</script></body></html>')


def opts_from(args) -> dict:
    yes = lambda k, d=True: (args.get(k, "1" if d else "0") not in ("0", "false", "no"))
    return {"notes": yes("notes"), "roadmap": yes("roadmap"), "both": yes("both", False), "abstract": yes("abstract"),
            "mynotes": yes("mynotes"), "gaps": yes("gaps"), "related": yes("related"), "glossary": yes("glossary"),
            "style": "author-year" if args.get("style") == "author-year" else "numeric"}

