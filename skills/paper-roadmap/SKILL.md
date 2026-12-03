---
name: paper-roadmap
description: Turn any research paper (PDF or text) into an interactive roadmap.sh-style HTML mind map with relevance markers for the user's own research, a reuse kit, consistency flags and a glossary; also updates an existing roadmap when a new version of the paper arrives.
---

# Paper Roadmap

Converts a research paper into a single interactive HTML page in the style of roadmap.sh: a vertical spine of the paper's sections (yellow nodes) with methods, models/tools, equations, datasets/metrics and results branching left and right. Clicking a node opens a drawer with a plain-language explanation, rendered equations (MathJax), result tables, cross-links to related nodes, and a "how this helps your research" box.

The page always includes:
- **Relevance markers**: Claude pre-tags nodes ★ High / ☆ Medium against the user's research focus; the user can mark (✚) or unmark any node; a filter shows "Relevant to me" or "High only".
- **Reuse kit** panel: every relevant node grouped by what would be reused (methods, equations, datasets, hyperparameters, baselines, tools, metrics), with copyable snippets, the citation, and open problems; one button copies it all as Markdown.
- **Flags & gaps** panel: contradictions, numbers that don't reconcile, missing reproducibility details, reference issues, formatting problems, and open problems/opportunities.
- **Glossary**: every acronym, expanded, linked to its node.
- **NEW tags** (when updating a roadmap for a new version of the same paper): nodes for material added in that version.
- Light mode (roadmap.sh yellow on white) by default, dark mode (indigo) via a toggle; search, type filters, "mark as remembered" progress, arrow-key navigation, phone layout.

## Step 1: Ask for the research focus (every time)

Before reading deeply, ask ONE question (AskUserQuestion if available, else plain text): "What should I read this paper against? Your current research question, project, or what you hope to borrow from it." Offer 2-3 short options drawn from what you know of the user's current work, plus free text. Do not use a stored profile silently; the user chose to be asked each time.

Exception: when the user asks to **update an existing roadmap** for a new version of the same paper, keep the focus shown on that roadmap unless they name a new one.

If nobody answers (unattended run), use a neutral focus ("general understanding of the paper"), tag relevance only for the paper's core contributions, and say so in the reply.

## Step 2: Read the whole paper

Read every page. For a long PDF, extract the text first (`pdftotext -layout file.pdf out.txt`) and read the text file in large chunks; render a page as an image only to check a figure or a table layout. Build an inventory before writing anything:
- sections and the logical flow of the method (pipeline stages become their own spine sections)
- contributions and what is novel vs. reused
- every numbered equation and algorithm (keep the paper's numbering)
- every model, encoder, library, tool, hardware detail, hyperparameter
- datasets, splits and sizes (n), baselines, metrics, statistical tests
- every result table/figure with exact numbers
- limitations, threats to validity, ethics, data/code availability, future work, case studies
- every acronym and its expansion

## Step 3: Map the paper to the data schema

Fill the `PAPER` object (schema in the template's demo data). Rules:
- **Sections (spine)**: 8-16 main nodes following the paper's reasoning: problem → questions/contributions → prior art → formulation → each method stage → theory → setup → results (split into 2-3 sections if the results are large) → limits/future. Use the paper's section refs in `sec` (e.g. `§4.6`). Mark sections that hold the paper's own new contribution with `novel:true`.
- **Leaves**: 3-9 per section, split roughly evenly between `side:'L'` and `side:'R'`. Labels short (2-7 words). Types: `concept`, `method`, `model` (model/tool/library), `eq`, `data` (dataset/metric), `result`.
- **Bodies**: plain-language explanation in 2-5 sentences, in your own words. Equations through `eq('Eq. N', R\`TeX\`)`; inline math as `\\( ... \\)` inside `R\`...\`` strings. Tables through `tbl(headers, rows, highlightRowIndex)`. Optional `hook('...')` memory hook for the 5-10 most important ideas. Never use `${` inside `R\`\`` strings.
- **Links**: every leaf links to at least one other node by id: equation ↔ the method that uses it, research question ↔ the result that answers it, dataset ↔ result, limitation ↔ the component it qualifies. Links must point to existing ids.
- **pipeline**: 4-7 section ids that form the memorable flow (e.g. Encode → Recall → Connect → Weigh → Fit → Answer), with short `mn` labels on those sections.
- **stats**: 3-5 headline numbers that are the paper's point, copied exactly.
- **Accuracy**: every number, name and equation must come from the paper. Do not invent results or details. Where the paper is ambiguous, say so in the node.

## Step 4: Tag relevance against the focus

Add `rel:{level, why, kind, snippet}` to leaves that matter for the focus:
- `level:'high'` = directly reusable in the user's work as-is or with small changes; `level:'med'` = adjacent, inspiration, or a useful baseline/dataset.
- `why`: one or two concrete sentences on HOW the user could use it in their focus, not generic praise.
- `kind`: the reuse group shown in the kit, e.g. `Methods`, `Equations to reuse`, `Datasets`, `Metrics`, `Baselines`, `Hyperparameters`, `Tools & models`, `Results to cite`, `Reusable assets`, `Experiments to add`, `Fix before submission`, `Core contributions to extend`.
- `snippet` (optional but preferred): a copyable item: the equation in plain text, a hyperparameter set, a dataset + split, a pseudo-code step, a headline result.
- Tag honestly: usually 15-35% of leaves. If the paper has little to offer the focus, tag less and say so.

## Step 5: Flags & gaps

Check the paper against itself and add `flags:[{kind, title, body, links}]`. `kind` is one of `contradiction`, `numbers`, `missing`, `reference`, `format`, `opportunity`. Optionally set `flagsNote` (one sentence shown at the top of the panel, e.g. what was checked).
- Recompute deltas, ratios, sums, averages and reductions from the tables by running the arithmetic in code; flag claims that don't match.
- Check derived quantities for plausibility (e.g. tokens per candidate implied by an average and K; latency implied by stated throughputs; whether a worked example's dropped items would have fit the budget anyway).
- Compare method vs. implementation sections, abstract vs. results, theory claims vs. what is deployed, section pointers, reference years vs. arXiv IDs, and placeholders left in the text (`<hash>`, `<ANON>`, "pending", "–").
- For formatting, look at rendered pages of the tables and figures: overlaps, overflow into margins or page numbers, duplicated words in cross-references.
- Note missing reproducibility details (seeds, splits, hardware, chunk sizes, where evaluation models ran, code availability).
- Add `opportunity` flags: open problems and limitations that the user's focus could address. These also appear at the end of the copied reuse kit.
- Report only what you verified. Phrase flags neutrally.

## Step 6: Glossary

`glossary:[{abbr, full, node}]` for every acronym in the paper, `node` = the id where it is best explained (or `''`).

## Step 7: Build, check and publish

1. Load the `artifact-design` skill (the Artifact tool requires it before writing the page). The template already satisfies its contract; keep its palette, fonts and layout so every paper roadmap looks the same.
2. Write the template below to `<scratchpad>/<short>-roadmap.html`, replacing everything between `/*__PAPER_DATA_START__*/` and `/*__PAPER_DATA_END__*/` with the filled `PAPER` object, and `__SHORT__` in the `<title>` with the paper's short name. Keep `short` unique per paper (it namespaces the saved marks and theme).
   - The template is page content (no doctype). If the publishing tool requires a complete document, wrap it in `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">…</head><body>…</body></html>`, moving `<title>`, the font links and `<style>` into the head.
   - Keep the `[hidden]{display:none!important}` rule. Without it the drawer and scrim stay visible on load and the close button does nothing.
3. Check before publishing:
   - Extract the last `<script>` block and run `node --check` on it.
   - Run the page once headlessly (jsdom: `npm i jsdom@24.1.0`), with the MathJax script tag removed and `matchMedia`/`scrollIntoView` stubbed. Confirm: no script errors; every id in `links`, `pipeline`, `glossary[].node` and `flags[].links` exists; no duplicate node ids; clicking every node and all three panels throws nothing; the drawer and scrim carry the `hidden` attribute on load and again after the close button is clicked. Check the attribute, not `getComputedStyle`: jsdom ignores `!important`, so it reports the drawer as visible even when a browser hides it. Confirm separately that the CSS contains the `[hidden]` rule.
4. Publish with the Artifact tool: icon `map`, description one sentence naming the paper.
5. Reply in a few lines: what the page covers, the top 3 High-relevance items for the user's focus, and the number of flags (name the most important one). Don't paste the URL or restate the page.

## Updating an existing roadmap (new version of the same paper)

1. Read the new version in full (Step 2) and recompute its tables (Step 5).
2. Rebuild the `PAPER` data from the new version. Keep the same `short` and, where a node still exists, the same `id`, so the user's saved marks stay attached. Mark nodes for material added in this version with `isnew:true`.
3. Re-tag relevance against the same focus: drop tags for issues that are now fixed, add tags for new strengths and remaining gaps.
4. Replace the flags with the ones that hold for the new version; say in `flagsNote` that earlier issues were re-checked.
5. Republish to the same artifact (same file path in this session, or pass its URL), and tell the user in one line if any node ids changed.

## Template

````html
<title>__SHORT__ Roadmap</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,700;12..96,800&family=IBM+Plex+Sans:wght@400;500;600&family=JetBrains+Mono:wght@400;600&display=swap">
<style>
/* Layout: one vertical spine of paper sections with leaves branching left/right (roadmap.sh style); detail drawer from the right. Light = roadmap yellow, dark = indigo. */
:root{
  --bg:#ffffff; --dot:#eeeeee; --ink:#111111; --muted:#5c5c5c; --surface:#ffffff; --line:#d4d4d4;
  --main:#fdff00; --main-ink:#000000; --sub:#ffe599; --sub-ink:#000000; --mborder:#000000; --sborder:#000000;
  --spine:#2b78e4; --twig:#2b78e4; --dash:1 6; --r-main:6px; --r-sub:5px;
  --novel:#e8590c; --focus:#2b78e4; --rel:#d6336c; --flag:#c2410c;
  --t-concept:#4b5563; --t-method:#0e7a6e; --t-model:#6d3fd6; --t-eq:#b0560c; --t-data:#1867a8; --t-result:#22803f;
  --done:#22803f; --shadow:none;
  --f-display:"Bricolage Grotesque","Segoe UI",system-ui,sans-serif;
  --f-body:"IBM Plex Sans","Segoe UI",system-ui,sans-serif;
  --f-mono:"JetBrains Mono",ui-monospace,Consolas,monospace;
  color-scheme:light;
  padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px);
}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){
  --bg:#11121b; --dot:#262839; --ink:#e6e7f2; --muted:#9ea2bd; --surface:#1a1c29; --line:#3a3e5a;
  --main:#9aa1ff; --main-ink:#10122a; --sub:#1a1c29; --sub-ink:#e6e7f2; --mborder:#9aa1ff; --sborder:#3a3e5a;
  --spine:#9aa1ff; --twig:#9ea2bd; --dash:4 4; --r-main:12px; --r-sub:8px;
  --novel:#f0b84a; --focus:#f0b84a; --rel:#ff6b9a; --flag:#ff9b5a;
  --t-concept:#a6abc6; --t-method:#3cc7b3; --t-model:#b393ff; --t-eq:#f29a4a; --t-data:#5fb0f2; --t-result:#5fd384;
  --done:#5fd384; --shadow:0 1px 0 rgba(0,0,0,.3),0 8px 20px -12px rgba(0,0,0,.7); color-scheme:dark}}
:root[data-theme="dark"]{
  --bg:#11121b; --dot:#262839; --ink:#e6e7f2; --muted:#9ea2bd; --surface:#1a1c29; --line:#3a3e5a;
  --main:#9aa1ff; --main-ink:#10122a; --sub:#1a1c29; --sub-ink:#e6e7f2; --mborder:#9aa1ff; --sborder:#3a3e5a;
  --spine:#9aa1ff; --twig:#9ea2bd; --dash:4 4; --r-main:12px; --r-sub:8px;
  --novel:#f0b84a; --focus:#f0b84a; --rel:#ff6b9a; --flag:#ff9b5a;
  --t-concept:#a6abc6; --t-method:#3cc7b3; --t-model:#b393ff; --t-eq:#f29a4a; --t-data:#5fb0f2; --t-result:#5fd384;
  --done:#5fd384; --shadow:0 1px 0 rgba(0,0,0,.3),0 8px 20px -12px rgba(0,0,0,.7); color-scheme:dark}
*{box-sizing:border-box}
[hidden]{display:none!important}
html,body{margin:0}
body{background:var(--bg);color:var(--ink);font-family:var(--f-body);font-size:15px;line-height:1.55;background-image:radial-gradient(var(--dot) 1px,transparent 1.2px);background-size:22px 22px;overflow-x:clip}
.wrap{max-width:1180px;margin:0 auto;padding-inline:20px;padding-block:28px 80px}
h1,h2,h3{font-family:var(--f-display);text-wrap:balance;margin:0}
button,select{font:inherit;color:inherit}
:focus-visible{outline:2.5px solid var(--focus);outline-offset:2px}
header.top{display:grid;gap:16px;margin-bottom:22px}
.eyebrow{font-family:var(--f-mono);font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
h1{font-size:clamp(28px,4.6vw,46px);font-weight:800;letter-spacing:-.02em;line-height:1.08}
.thesis{max-width:70ch;color:var(--muted);margin:0}
.focusline{font-size:13.5px;border:1.5px dashed var(--rel);border-radius:8px;padding:8px 12px;max-width:80ch}
.focusline b{color:var(--rel);font-family:var(--f-mono);font-size:11px;letter-spacing:.06em;text-transform:uppercase;margin-right:6px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}
.stat{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.stat b{display:block;font-family:var(--f-display);font-size:25px;font-weight:700;font-variant-numeric:tabular-nums}
.stat span{font-size:12.5px;color:var(--muted)}
.mnemo{display:flex;flex-wrap:wrap;align-items:center;gap:6px;font-family:var(--f-mono);font-size:12.5px}
.mnemo .lbl{color:var(--muted);margin-right:4px}
.mnemo button{border:1px solid var(--line);background:var(--surface);border-radius:999px;padding:4px 11px;cursor:pointer}
.mnemo button:hover{border-color:var(--spine)}
.mnemo i{font-style:normal;color:var(--muted)}
.panels{display:flex;flex-wrap:wrap;gap:8px}
.pbtn{border:1.5px solid var(--line);background:var(--surface);border-radius:8px;padding:7px 13px;cursor:pointer;font-weight:500;font-size:13.5px}
.pbtn.rel{border-color:var(--rel);color:var(--rel)}
.pbtn.flag{border-color:var(--flag);color:var(--flag)}
.toolbar{position:sticky;top:env(safe-area-inset-top,0px);z-index:5;display:flex;flex-wrap:wrap;gap:10px;align-items:center;background:color-mix(in srgb,var(--bg) 90%,transparent);backdrop-filter:blur(6px);padding-block:10px;margin-bottom:10px;border-bottom:1px solid var(--line)}
.search{flex:1 1 200px;min-width:0;border:1px solid var(--line);background:var(--surface);border-radius:8px;padding:8px 12px;font:inherit;color:var(--ink)}
.relsel{border:1.5px solid var(--rel);background:var(--surface);border-radius:8px;padding:7px 10px;font-size:13px}
.chips{display:flex;flex-wrap:wrap;gap:6px}
.chip{display:inline-flex;gap:6px;align-items:center;border:1px solid var(--line);background:var(--surface);border-radius:999px;padding:4px 10px;font-size:12.5px;cursor:pointer}
.chip[aria-pressed="false"]{opacity:.45}
.chip .g{color:var(--c);font-weight:600}
.theme{border:1px solid var(--line);background:var(--surface);border-radius:8px;padding:6px 11px;font-size:12.5px;cursor:pointer;white-space:nowrap}
.progress{display:flex;align-items:center;gap:8px;font-size:12.5px;color:var(--muted);font-variant-numeric:tabular-nums}
.bar{width:100px;height:6px;border-radius:3px;background:var(--line);overflow:hidden}
.bar i{display:block;height:100%;background:var(--done);width:0;transition:width .3s}
.map{position:relative}
svg.links{position:absolute;inset:0;pointer-events:none;overflow:visible}
svg.links .spine{stroke:var(--spine);stroke-width:3.5;fill:none}
svg.links .twig{stroke:var(--twig);stroke-width:2;stroke-dasharray:var(--dash);stroke-linecap:round;fill:none}
.row{display:grid;grid-template-columns:minmax(0,1fr) minmax(220px,270px) minmax(0,1fr);gap:28px 56px;align-items:center;padding-block:26px}
.col{display:flex;flex-direction:column;gap:9px;min-width:0}
.col.L{align-items:flex-end}.col.R{align-items:flex-start}
.node{position:relative;cursor:pointer;text-align:left;transition:transform .15s,opacity .2s,box-shadow .15s}
.node.main{background:var(--main);color:var(--main-ink);border:2.5px solid var(--mborder);border-radius:var(--r-main);padding:12px 16px;z-index:1;width:100%;text-align:center;box-shadow:var(--shadow)}
.node.main .sec{display:block;font-family:var(--f-mono);font-size:11px;letter-spacing:.06em;opacity:.75}
.node.main h2{font-size:19px;font-weight:700;line-height:1.2}
.node.main.novel{box-shadow:0 0 0 3px var(--novel)}
.node.main .relcount{position:absolute;top:-10px;right:-10px;background:var(--rel);color:#fff;border-radius:999px;font-size:11px;font-family:var(--f-mono);padding:1px 7px}
.node.sub{display:flex;gap:9px;align-items:center;background:var(--sub);color:var(--sub-ink);border:2px solid var(--sborder);border-radius:var(--r-sub);padding:7px 12px;max-width:300px;font-size:14px;z-index:1}
.node.sub .g{flex:none;width:20px;height:20px;border-radius:5px;display:grid;place-items:center;font-size:12px;font-weight:600;color:var(--surface);background:var(--c)}
.node.sub:hover{background:color-mix(in srgb,var(--sub) 80%,var(--main))}
.node.sub:hover,.node.main:hover{transform:translateY(-1px)}
.node .star{font-family:var(--f-mono);font-size:10px;letter-spacing:.06em;color:var(--novel);border:1px solid var(--novel);border-radius:4px;padding:0 4px;margin-left:2px}
.node .newtag{font-family:var(--f-mono);font-size:10px;letter-spacing:.06em;color:var(--t-data);border:1px solid var(--t-data);border-radius:4px;padding:0 4px;margin-left:2px}
.node.isrel.sub{outline:2.5px solid var(--rel);outline-offset:2px}
.node .rpin{flex:none;margin-left:auto;color:var(--rel);font-size:14px;line-height:1}
.node .fpin{flex:none;color:var(--flag);font-size:12px}
.node.done.sub{opacity:.75}
.node.done.sub .lbl{text-decoration:line-through;text-decoration-thickness:1.5px}
.node.done.sub::after{content:"✓";position:absolute;right:-8px;top:-8px;width:18px;height:18px;border-radius:50%;background:var(--done);color:var(--surface);font-size:11px;display:grid;place-items:center}
.node.dim{opacity:.18}
.node.hit{box-shadow:0 0 0 3px color-mix(in srgb,var(--focus) 55%,transparent)}
.node.active{box-shadow:0 0 0 3px var(--focus)}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:var(--muted);margin-bottom:6px}
.legend span b{color:var(--rel)}
.endcap{text-align:center;font-family:var(--f-mono);font-size:12px;color:var(--muted);padding-top:10px}
.scrim{position:fixed;inset:0;background:rgba(10,12,25,.35);z-index:20}
aside.drawer{position:fixed;top:0;right:0;bottom:0;width:min(520px,100%);background:var(--surface);border-left:1px solid var(--line);z-index:21;display:flex;flex-direction:column;box-shadow:-20px 0 40px -20px rgba(0,0,0,.35);padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}
.d-head{display:flex;justify-content:space-between;gap:12px;padding:18px 22px 12px;border-bottom:1px solid var(--line)}
.d-head h3{font-size:22px;line-height:1.2;margin-top:6px}
.pill{display:inline-flex;gap:6px;align-items:center;font-family:var(--f-mono);font-size:11px;letter-spacing:.05em;text-transform:uppercase;color:var(--c)}
.x{border:1px solid var(--line);background:transparent;border-radius:8px;width:34px;height:34px;cursor:pointer;flex:none}
.d-body{padding:16px 22px 24px;overflow-y:auto;min-width:0}
.d-body p{margin:0 0 12px}
.d-body ul,.d-body ol{margin:0 0 12px;padding-left:18px}
.d-body li{margin-bottom:4px}
.d-body code{font-family:var(--f-mono);font-size:12.5px;background:color-mix(in srgb,var(--line) 40%,transparent);padding:1px 5px;border-radius:4px}
.eq{background:color-mix(in srgb,var(--t-eq) 9%,var(--surface));border:1px solid color-mix(in srgb,var(--t-eq) 35%,var(--line));border-radius:8px;padding:10px 12px;margin:0 0 14px;overflow-x:auto;font-size:15px}
.eq .tag{display:block;font-family:var(--f-mono);font-size:11px;color:var(--t-eq);margin-bottom:2px}
.tbl{overflow-x:auto;margin:0 0 14px}
table{border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums;width:100%}
th,td{padding:5px 8px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th:first-child,td:first-child{text-align:left}
th{font-weight:600;color:var(--muted);font-size:12px}
tr.us td{font-weight:600;color:var(--t-result)}
.hook{border-left:3px solid var(--novel);padding:6px 12px;margin:0 0 14px;font-size:14px;background:color-mix(in srgb,var(--novel) 8%,transparent)}
.hook b{font-family:var(--f-mono);font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--novel);display:block}
.relbox{border:1.5px solid var(--rel);border-radius:8px;padding:10px 12px;margin:0 0 14px;background:color-mix(in srgb,var(--rel) 7%,var(--surface))}
.relbox b.k{display:block;font-family:var(--f-mono);font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--rel);margin-bottom:4px}
.snip{display:block;white-space:pre-wrap;font-family:var(--f-mono);font-size:12.5px;margin-top:8px;padding:8px;border-radius:6px;background:color-mix(in srgb,var(--line) 35%,transparent)}
.flagbox{border:1.5px solid var(--flag);border-radius:8px;padding:10px 12px;margin:0 0 12px}
.flagbox b.k{display:block;font-family:var(--f-mono);font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--flag);margin-bottom:2px}
.flagbox h4{margin:0 0 4px;font-size:15px}
.d-sec{font-family:var(--f-mono);font-size:11px;letter-spacing:.07em;text-transform:uppercase;color:var(--muted);margin:16px 0 8px}
.rel{display:flex;flex-wrap:wrap;gap:6px}
.rel button{display:inline-flex;gap:6px;align-items:center;border:1px solid var(--line);background:var(--bg);border-radius:6px;padding:4px 9px;font-size:13px;cursor:pointer}
.rel button .g{color:var(--c);font-weight:600}
.kitem{border-bottom:1px solid var(--line);padding:10px 0}
.kitem h4{margin:0 0 4px;font-size:15px;display:flex;gap:8px;align-items:center}
.kitem h4 button{border:none;background:none;padding:0;cursor:pointer;text-align:left;font-weight:600;text-decoration:underline;text-decoration-color:var(--line)}
.lvl{font-family:var(--f-mono);font-size:10px;border-radius:4px;padding:1px 5px;border:1px solid var(--rel);color:var(--rel)}
.copyarea{width:100%;min-height:160px;font-family:var(--f-mono);font-size:12px;background:var(--bg);color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:8px}
.d-foot{border-top:1px solid var(--line);padding:12px 22px;display:flex;flex-wrap:wrap;gap:8px;justify-content:space-between;align-items:center}
.btn{border:1px solid var(--line);background:var(--bg);border-radius:8px;padding:8px 13px;cursor:pointer;font-weight:500}
.btn.on{background:var(--done);border-color:var(--done);color:var(--surface)}
.btn.relon{background:var(--rel);border-color:var(--rel);color:#fff}
.nav{display:flex;gap:6px}
@media (max-width:820px){
  .row{grid-template-columns:minmax(0,1fr);gap:10px;padding-block:14px;border-left:3px solid var(--spine);padding-left:16px;margin-left:4px}
  .mainwrap{order:-1}
  .col.L,.col.R{flex-direction:row;flex-wrap:wrap;align-items:flex-start}
  .node.sub{max-width:100%}
  svg.links{display:none}
}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
</style>

<div class="wrap">
  <header class="top">
    <div class="eyebrow" id="h-eyebrow"></div>
    <h1 id="h-title"></h1>
    <p class="thesis" id="h-thesis"></p>
    <div class="focusline" id="h-focus"></div>
    <div class="stats" id="h-stats"></div>
    <div class="mnemo" id="mnemo"></div>
    <div class="panels">
      <button class="pbtn rel" data-panel="kit" id="kitbtn">★ Reuse kit</button>
      <button class="pbtn flag" data-panel="flags" id="flagbtn">⚑ Flags &amp; gaps</button>
      <button class="pbtn" data-panel="gloss" id="glossbtn">Glossary</button>
    </div>
  </header>
  <div class="toolbar">
    <input id="q" class="search" type="search" placeholder="Search nodes, equations, acronyms…" aria-label="Search the roadmap">
    <select id="relsel" class="relsel" aria-label="Relevance filter">
      <option value="all">All nodes</option><option value="rel">★ Relevant to me</option><option value="high">★ High only</option>
    </select>
    <div class="chips" id="chips"></div>
    <button class="theme" id="theme" aria-label="Switch colour theme"></button>
    <div class="progress"><div class="bar"><i id="pbar"></i></div><span id="ptext"></span></div>
  </div>
  <div class="legend"><span><b>★</b> high relevance</span><span><b>☆</b> medium</span><span><b>✚</b> marked by you</span><span style="color:var(--flag)">⚑ has a flag</span><span style="color:var(--t-data)">NEW = added in this version</span><span>outlined pink = relevant to your focus</span></div>
  <div class="map" id="map"><svg class="links" id="links" aria-hidden="true"></svg><div id="rows"></div><div class="endcap">end of paper · click any node for details</div></div>
</div>

<div class="scrim" id="scrim" hidden></div>
<aside class="drawer" id="drawer" hidden aria-labelledby="d-title" role="dialog">
  <div class="d-head"><div><span class="pill" id="d-pill"></span><h3 id="d-title"></h3></div><button class="x" id="d-close" aria-label="Close details">✕</button></div>
  <div class="d-body" id="d-body"></div>
  <div class="d-foot" id="d-foot">
    <div class="nav"><button class="btn" id="d-done">Mark as remembered</button><button class="btn" id="d-rel">✚ Relevant to me</button></div>
    <div class="nav"><button class="btn" id="d-prev" aria-label="Previous node">←</button><button class="btn" id="d-next" aria-label="Next node">→</button></div>
  </div>
</aside>

<script>
window.MathJax={tex:{inlineMath:[['\\(','\\)']],displayMath:[['\\[','\\]']]},svg:{fontCache:'global'},options:{enableMenu:false},startup:{typeset:false}};
</script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/mathjax/3.2.2/es5/tex-svg-full.js" async></script>
<script>
{
const R=String.raw;
const eq=(tag,tex)=>`<div class="eq"><span class="tag">${tag}</span>\\[${tex}\\]</div>`;
const hook=t=>`<div class="hook"><b>Memory hook</b>${t}</div>`;
const tbl=(head,rows,us)=>`<div class="tbl"><table><tr>${head.map(h=>`<th>${h}</th>`).join('')}</tr>${rows.map((r,i)=>`<tr class="${us===i?'us':''}">${r.map(c=>`<td>${c}</td>`).join('')}</tr>`).join('')}</table></div>`;

/*__PAPER_DATA_START__*/
const PAPER={
  short:'DEMO', title:'Demo Paper', eyebrow:'Paper roadmap · Authors · Venue', thesis:'One-paragraph thesis.',
  focus:'Your research focus goes here.', citation:'Author, "Title," Venue, Year.',
  stats:[{v:'41%',l:'example headline number'}],
  pipeline:['s1','s2'],
  flagsNote:'What was checked, in one sentence.',
  sections:[
    {id:'s1',sec:'§1',title:'Problem',mn:'Problem',body:R`<p>Why the paper exists.</p>`},
    {id:'s2',sec:'§2',title:'Method',mn:'Method',novel:true,body:R`<p>Core method.</p>`}
  ],
  nodes:[
    {id:'n1',s:'s1',side:'L',t:'concept',label:'Gap in prior work',links:['n2'],body:R`<p>Text.</p>`},
    {id:'n2',s:'s2',side:'R',t:'eq',label:'Objective',novel:true,isnew:true,links:['n1'],body:eq('Eq. 1',R`\max_S U(S)\ \text{s.t.}\ c(S)\le B`),
     rel:{level:'high',why:'Directly reusable as the selection objective in your pipeline.',kind:'Equations to reuse',snippet:'max_S U(S) s.t. sum t(v) <= T_max'}}
  ],
  flags:[{kind:'contradiction',title:'Example flag',body:'Two sections disagree.',links:['n2']}],
  glossary:[{abbr:'RAG',full:'Retrieval-Augmented Generation',node:'n1'}]
};
/*__PAPER_DATA_END__*/

const TYPES={concept:{g:'◆',n:'Concept'},method:{g:'ƒ',n:'Method'},model:{g:'▣',n:'Model / tool'},eq:{g:'Σ',n:'Equation'},data:{g:'◫',n:'Dataset / metric'},result:{g:'↗',n:'Result'}};
const FLAGK={contradiction:'Contradiction',missing:'Missing detail',numbers:'Numbers don\'t reconcile',reference:'Reference issue',format:'Formatting',opportunity:'Open problem / opportunity'};
const S=PAPER.sections, N=PAPER.nodes, KEY='paperroad:'+PAPER.short+':';
const byId={}; N.forEach(n=>byId[n.id]=n); S.forEach(s=>byId[s.id]={...s,isMain:true,label:s.title,t:'concept'});
const ORDER=[]; S.forEach(s=>{ORDER.push(s.id);['L','R'].forEach(sd=>N.filter(n=>n.s===s.id&&n.side===sd).forEach(n=>ORDER.push(n.id)))});
const flagged=new Set(); (PAPER.flags||[]).forEach(f=>(f.links||[]).forEach(id=>flagged.add(id)));

const load=(k,d)=>{try{const v=localStorage.getItem(KEY+k);return v?JSON.parse(v):d}catch(e){return d}};
const store=(k,v)=>{try{localStorage.setItem(KEY+k,JSON.stringify(v))}catch(e){}};
let done=new Set(load('done',[])), manual=load('rel',{});
const relLevel=id=>{const n=byId[id]; if(!n||n.isMain) return null; if(manual[id]==='off') return null;
  if(n.rel&&n.rel.level) return n.rel.level; if(manual[id]==='on') return 'mine'; return null};
const PIN={high:'★',med:'☆',mine:'✚'};
const esc=s=>String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));

document.getElementById('h-eyebrow').textContent=PAPER.eyebrow;
document.getElementById('h-title').textContent=PAPER.title;
document.getElementById('h-thesis').textContent=PAPER.thesis;
document.getElementById('h-focus').innerHTML=`<b>Read against your focus</b>${PAPER.focus}`;
document.getElementById('h-stats').innerHTML=(PAPER.stats||[]).map(s=>`<div class="stat"><b>${s.v}</b><span>${s.l}</span></div>`).join('');
if(PAPER.pipeline&&PAPER.pipeline.length) document.getElementById('mnemo').innerHTML='<span class="lbl">Remember the flow:</span>'+PAPER.pipeline.map((id,i)=>`${i?'<i>→</i>':''}<button data-jump="${id}">${byId[id].mn||byId[id].title}</button>`).join('');
document.getElementById('flagbtn').textContent=`⚑ Flags & gaps (${(PAPER.flags||[]).length})`;
document.getElementById('glossbtn').textContent=`Glossary (${(PAPER.glossary||[]).length})`;
document.getElementById('chips').innerHTML=Object.entries(TYPES).map(([k,v])=>`<button class="chip" data-type="${k}" aria-pressed="true" style="--c:var(--t-${k})"><span class="g">${v.g}</span>${v.n}</button>`).join('');

function subBtn(n){const lv=relLevel(n.id);
  return `<button class="node sub${lv?' isrel':''}" data-id="${n.id}" style="--c:var(--t-${n.t})"><span class="g">${TYPES[n.t].g}</span><span class="lbl">${n.label}${n.novel?' <span class="star">NOVEL</span>':''}${n.isnew?' <span class="newtag">NEW</span>':''}</span>${flagged.has(n.id)?'<span class="fpin" title="Has a flag">⚑</span>':''}${lv?`<span class="rpin" title="Relevant to your focus">${PIN[lv]}</span>`:''}</button>`}
function renderRows(){
  document.getElementById('rows').innerHTML=S.map(s=>{
    const kids=N.filter(n=>n.s===s.id), rc=kids.filter(n=>relLevel(n.id)).length;
    return `<section class="row" id="row-${s.id}"><div class="col L">${kids.filter(n=>n.side==='L').map(subBtn).join('')}</div>
    <div class="mainwrap"><button class="node main${s.novel?' novel':''}" data-id="${s.id}"><span class="sec">${s.sec}</span><h2>${s.title}</h2>${rc?`<span class="relcount" title="Relevant branches">★ ${rc}</span>`:''}</button></div>
    <div class="col R">${kids.filter(n=>n.side==='R').map(subBtn).join('')}</div></section>`}).join('');
  refresh(); filter(); requestAnimationFrame(draw);
  document.getElementById('kitbtn').textContent=`★ Reuse kit (${N.filter(n=>relLevel(n.id)).length})`;
}
const svg=document.getElementById('links'), map=document.getElementById('map'), narrow=matchMedia('(max-width:820px)');
function draw(){
  if(narrow.matches){svg.innerHTML='';return}
  const b=map.getBoundingClientRect(); svg.setAttribute('width',b.width); svg.setAttribute('height',b.height);
  const rc=el=>{const r=el.getBoundingClientRect();return{l:r.left-b.left,r:r.right-b.left,t:r.top-b.top,b:r.bottom-b.top,cx:(r.left+r.right)/2-b.left,cy:(r.top+r.bottom)/2-b.top}};
  let d='',prev=null;
  S.forEach(s=>{const row=document.getElementById('row-'+s.id), m=rc(row.querySelector('.node.main'));
    if(prev) d+=`<path class="spine" d="M${prev.cx} ${prev.b} L${m.cx} ${m.t}"/>`;
    row.querySelectorAll('.node.sub').forEach(el=>{const n=rc(el), left=el.parentElement.classList.contains('L');
      const x1=left?m.l:m.r, x2=left?n.r:n.l, mx=(x1+x2)/2;
      d+=`<path class="twig" d="M${x1} ${m.cy} C${mx} ${m.cy}, ${mx} ${n.cy}, ${x2} ${n.cy}"/>`});
    prev=m});
  svg.innerHTML=d;
}
addEventListener('resize',draw); narrow.addEventListener&&narrow.addEventListener('change',draw);
if(document.fonts&&document.fonts.ready) document.fonts.ready.then(draw);

let activeTypes=new Set(Object.keys(TYPES));
function refresh(){
  document.querySelectorAll('.node').forEach(el=>el.classList.toggle('done',done.has(el.dataset.id)));
  const c=N.filter(n=>done.has(n.id)).length;
  document.getElementById('pbar').style.width=(100*c/Math.max(1,N.length))+'%';
  document.getElementById('ptext').textContent=`${c} / ${N.length} remembered`;
}
const strip=h=>(h||'').replace(/<[^>]+>/g,' ').toLowerCase();
const glossText={}; (PAPER.glossary||[]).forEach(g=>{if(g.node) glossText[g.node]=(glossText[g.node]||'')+' '+g.abbr+' '+g.full});
function filter(){
  const q=document.getElementById('q').value.trim().toLowerCase(), rs=document.getElementById('relsel').value;
  document.querySelectorAll('.node.sub').forEach(el=>{const n=byId[el.dataset.id], lv=relLevel(n.id);
    const ok=activeTypes.has(n.t) && (!q||(n.label+' '+strip(n.body)+' '+(glossText[n.id]||'')).toLowerCase().includes(q))
      && (rs==='all'||(rs==='rel'&&lv)||(rs==='high'&&lv==='high'));
    el.classList.toggle('dim',!ok); el.classList.toggle('hit',!!q&&ok)});
}
document.getElementById('q').addEventListener('input',filter);
document.getElementById('relsel').addEventListener('change',filter);
document.getElementById('chips').addEventListener('click',e=>{const c=e.target.closest('.chip'); if(!c) return;
  const t=c.dataset.type, on=c.getAttribute('aria-pressed')==='true', all=Object.keys(TYPES);
  if(on&&activeTypes.size===all.length){activeTypes=new Set([t]);document.querySelectorAll('.chip').forEach(x=>x.setAttribute('aria-pressed',x.dataset.type===t))}
  else{on?activeTypes.delete(t):activeTypes.add(t);c.setAttribute('aria-pressed',!on);
    if(!activeTypes.size){activeTypes=new Set(all);document.querySelectorAll('.chip').forEach(x=>x.setAttribute('aria-pressed','true'))}}
  filter()});

const drawer=document.getElementById('drawer'), scrim=document.getElementById('scrim'), dbody=document.getElementById('d-body');
let cur=null;
const relBtn=id=>{const n=byId[id]; if(!n) return ''; const t=n.isMain?'concept':n.t;
  return `<button data-go="${id}" style="--c:var(--t-${t})"><span class="g">${n.isMain?'●':TYPES[t].g}</span>${n.label}</button>`};
function show(pillText,pillColor,title,html,isNode){
  const p=document.getElementById('d-pill'); p.style.setProperty('--c',pillColor); p.textContent=pillText;
  document.getElementById('d-title').textContent=title; dbody.innerHTML=html; dbody.scrollTop=0;
  document.getElementById('d-foot').hidden=!isNode;
  drawer.hidden=false; scrim.hidden=false;
  if(window.MathJax&&MathJax.typesetPromise) MathJax.typesetPromise([dbody]).catch(()=>{});
}
function open(id,scroll){
  const n=byId[id]; if(!n) return; cur=id;
  document.querySelectorAll('.node.active').forEach(e=>e.classList.remove('active'));
  const el=document.querySelector(`.node[data-id="${id}"]`); if(el){el.classList.add('active'); if(scroll) el.scrollIntoView({block:'center'})}
  let html=n.body||'';
  if(n.isMain){html+=`<div class="d-sec">Branches</div><div class="rel">${N.filter(k=>k.s===id).map(k=>relBtn(k.id)).join('')}</div>`}
  else{
    const lv=relLevel(id);
    if(lv){const r=n.rel||{};
      html=`<div class="relbox"><b class="k">${PIN[lv]} ${lv==='high'?'High relevance':lv==='med'?'Medium relevance':'Marked by you'} · for your focus</b>${r.why||'You marked this as useful for your research.'}${r.snippet?`<span class="snip">${esc(r.snippet)}</span>`:''}</div>`+html}
    const fl=(PAPER.flags||[]).filter(f=>(f.links||[]).includes(id));
    fl.forEach(f=>{html+=`<div class="flagbox"><b class="k">⚑ ${FLAGK[f.kind]||f.kind}</b><h4>${f.title}</h4><div>${f.body}</div></div>`});
    const out=[...new Set(n.links||[])].filter(x=>byId[x]);
    const back=N.filter(k=>(k.links||[]).includes(id)&&!out.includes(k.id)).map(k=>k.id);
    html+=`<div class="d-sec">Connects to</div><div class="rel">${relBtn(n.s)}${out.map(relBtn).join('')}</div>`;
    if(back.length) html+=`<div class="d-sec">Referenced by</div><div class="rel">${back.map(relBtn).join('')}</div>`;
    const gl=(PAPER.glossary||[]).filter(g=>g.node===id); if(gl.length) html+=`<div class="d-sec">Acronyms here</div><p>${gl.map(g=>`<code>${g.abbr}</code> ${g.full}`).join(' · ')}</p>`;
  }
  const sec=n.isMain?n.sec:byId[n.s].sec;
  show(n.isMain?sec+(n.novel?' · novel contribution':''):`${TYPES[n.t].g} ${TYPES[n.t].n} · ${sec}${n.novel?' · novel':''}${n.isnew?' · new in this version':''}`, n.isMain?'var(--spine)':`var(--t-${n.t})`, n.label, html, true);
  const db=document.getElementById('d-done'), dr=document.getElementById('d-rel');
  db.hidden=dr.hidden=!!n.isMain;
  db.classList.toggle('on',done.has(id)); db.textContent=done.has(id)?'✓ Remembered':'Mark as remembered';
  const lv=relLevel(id); dr.classList.toggle('relon',!!lv); dr.textContent=lv?'★ Relevant (tap to unmark)':'✚ Relevant to me';
  try{history.replaceState(null,'','#'+id)}catch(e){}
}
function close(){drawer.hidden=true;scrim.hidden=true;document.querySelectorAll('.node.active').forEach(e=>e.classList.remove('active'))}
function step(k){const i=Math.max(0,ORDER.indexOf(cur)); open(ORDER[(i+k+ORDER.length)%ORDER.length],true)}

function kitItems(){return N.filter(n=>relLevel(n.id)).sort((a,b)=>({high:0,med:1,mine:2}[relLevel(a.id)]-{high:0,med:1,mine:2}[relLevel(b.id)]))}
function kitText(){
  const groups={}; kitItems().forEach(n=>{const k=(n.rel&&n.rel.kind)||TYPES[n.t].n; (groups[k]=groups[k]||[]).push(n)});
  let t=`# Reuse kit: ${PAPER.title}\nFocus: ${PAPER.focus}\nCite: ${PAPER.citation||''}\n`;
  Object.entries(groups).forEach(([k,arr])=>{t+=`\n## ${k}\n`; arr.forEach(n=>{const r=n.rel||{};
    t+=`- [${relLevel(n.id)}] ${n.label} (${byId[n.s].sec})${r.why?': '+strip(r.why).replace(/\s+/g,' ').trim():''}\n`; if(r.snippet) t+=`    ${r.snippet.replace(/\n/g,'\n    ')}\n`})});
  const opp=(PAPER.flags||[]).filter(f=>f.kind==='opportunity'); if(opp.length){t+=`\n## Open problems to build on\n`; opp.forEach(f=>t+=`- ${f.title}: ${strip(f.body).replace(/\s+/g,' ').trim()}\n`)}
  return t;
}
function openPanel(kind){
  cur=null; let html='';
  if(kind==='kit'){
    const items=kitItems(), groups={};
    items.forEach(n=>{const k=(n.rel&&n.rel.kind)||TYPES[n.t].n; (groups[k]=groups[k]||[]).push(n)});
    html=`<p>Everything marked relevant to <b>${esc(PAPER.focus)}</b>, grouped by what you would reuse. Change marks from any node's drawer.</p><button class="btn" id="copykit">Copy reuse kit as Markdown</button><div id="copyfb"></div>`;
    if(!items.length) html+=`<p style="margin-top:12px">Nothing is marked yet. Open a node and tap ✚ Relevant to me.</p>`;
    Object.entries(groups).forEach(([k,arr])=>{html+=`<div class="d-sec">${k}</div>`+arr.map(n=>{const r=n.rel||{},lv=relLevel(n.id);
      return `<div class="kitem"><h4><span class="lvl">${PIN[lv]} ${lv}</span><button data-go="${n.id}">${n.label}</button></h4><div style="font-size:13.5px">${r.why||'Marked by you.'}</div>${r.snippet?`<span class="snip">${esc(r.snippet)}</span>`:''}</div>`}).join('')});
    if(PAPER.citation) html+=`<div class="d-sec">Citation</div><span class="snip">${esc(PAPER.citation)}</span>`;
    show('★ Reuse kit','var(--rel)',`${items.length} components for your research`,html,false);
    document.getElementById('copykit').addEventListener('click',()=>{const t=kitText(), fb=document.getElementById('copyfb');
      const fallback=()=>{fb.innerHTML=`<p style="margin-top:8px">Copy blocked here. Select the text below and copy it.</p><textarea class="copyarea" id="copyta" readonly></textarea>`;const ta=document.getElementById('copyta');ta.value=t;ta.focus();ta.select()};
      try{navigator.clipboard.writeText(t).then(()=>{fb.innerHTML='<p style="margin-top:8px">Copied.</p>'},fallback)}catch(e){fallback()}});
  }
  if(kind==='flags'){
    const fl=PAPER.flags||[];
    Object.keys(FLAGK).concat([...new Set(fl.map(f=>f.kind))].filter(k=>!FLAGK[k])).forEach(k=>{const arr=fl.filter(f=>f.kind===k); if(!arr.length) return;
      html+=`<div class="d-sec">${FLAGK[k]||k} (${arr.length})</div>`+arr.map(f=>`<div class="flagbox"><h4>${f.title}</h4><div style="margin-bottom:8px">${f.body}</div><div class="rel">${(f.links||[]).map(relBtn).join('')}</div></div>`).join('')});
    if(PAPER.flagsNote) html=`<p>${PAPER.flagsNote}</p>`+html;
    show('⚑ Flags & gaps','var(--flag)','Consistency checks and open problems',html||'<p>No flags recorded.</p>',false);
  }
  if(kind==='gloss'){
    const g=[...(PAPER.glossary||[])].sort((a,b)=>a.abbr.localeCompare(b.abbr));
    html=`<div class="tbl"><table><tr><th>Acronym</th><th style="text-align:left">Expansion</th><th></th></tr>${g.map(x=>`<tr><td><code>${esc(x.abbr)}</code></td><td style="text-align:left;white-space:normal">${esc(x.full)}</td><td>${x.node&&byId[x.node]?`<button class="btn" style="padding:2px 8px" data-go="${x.node}">→</button>`:''}</td></tr>`).join('')}</table></div>`;
    show('Glossary','var(--muted)',`${g.length} acronyms`,html,false);
  }
}

document.addEventListener('click',e=>{
  const nd=e.target.closest('.node'); if(nd){open(nd.dataset.id);return}
  const go=e.target.closest('[data-go]'); if(go){open(go.dataset.go,true);return}
  const pb=e.target.closest('[data-panel]'); if(pb){openPanel(pb.dataset.panel);return}
  const j=e.target.closest('[data-jump]'); if(j){document.getElementById('row-'+j.dataset.jump).scrollIntoView({block:'center'});open(j.dataset.jump)}
});
scrim.addEventListener('click',close);
document.getElementById('d-close').addEventListener('click',close);
document.getElementById('d-prev').addEventListener('click',()=>step(-1));
document.getElementById('d-next').addEventListener('click',()=>step(1));
document.addEventListener('keydown',e=>{if(drawer.hidden) return; if(e.key==='Escape') close();
  if(cur&&!e.target.matches('input,textarea,select')){if(e.key==='ArrowRight') step(1); if(e.key==='ArrowLeft') step(-1)}});
document.getElementById('d-done').addEventListener('click',()=>{done.has(cur)?done.delete(cur):done.add(cur);store('done',[...done]);refresh();open(cur)});
document.getElementById('d-rel').addEventListener('click',()=>{const n=byId[cur], lv=relLevel(cur);
  if(lv){ manual[cur]='off' } else { manual[cur]=n.rel?undefined:'on'; if(manual[cur]===undefined) delete manual[cur] }
  store('rel',manual); const id=cur; renderRows(); open(id)});

let mode=load('theme','light'); if(mode!=='light'&&mode!=='dark') mode='light';
function applyTheme(){document.documentElement.setAttribute('data-theme',mode);document.getElementById('theme').textContent=mode==='light'?'☾ Dark mode':'☀ Light mode';requestAnimationFrame(draw)}
document.getElementById('theme').addEventListener('click',()=>{mode=mode==='light'?'dark':'light';store('theme',mode);applyTheme()});
applyTheme(); renderRows();
const h=location.hash.slice(1); if(h&&byId[h]) setTimeout(()=>open(h,true),300);
window.__PAPER=PAPER;
}
</script>
````
