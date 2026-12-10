#!/usr/bin/env python3
"""Build run.html: the whole channel run (80s reruns, 90s reruns, then the 00s marathon).
Rerun rows come from tools/run_rows.json; the 00s rows are read from the lineup in index.html."""
import html, json, re, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
rows = json.load(open(os.path.join(ROOT, 'tools/run_rows.json')))
idx = open(os.path.join(ROOT, 'index.html')).read()
esc = lambda s: html.escape(str(s), quote=True)

def hm(m):
    return f"{m // 60} hours {m % 60} min"

def link(r):
    if r.get('lb'):
        return f"https://letterboxd.com/film/{r['lb']}/"
    if r.get('tmdb'):
        return f"https://letterboxd.com/tmdb/{r['tmdb']}/"
    return None

def row(n, r):
    meta = [str(r['year'])] if r.get('year') else []
    if r.get('mins'):
        meta.append(f"{r['mins']} min")
    t = esc(r['title'])
    u = link(r)
    title = f'<a href="{u}" target="_blank" rel="noopener">{t}</a>' if u else t
    return (f'<li class="row k-{r["kind"].lower()}"><span class="n">{n}</span>'
            f'<span class="t">{title}<span class="m">{" · ".join(meta)}</span></span>'
            f'<span class="tag">{esc(r["kind"])}</span></li>')

def decade(dec):
    out, n, mins = [], 0, 0
    for r in rows[dec]:
        if 'moments' in r:
            out.append('<li class="row gap"><span class="t">Christmas moments and music videos</span></li>')
            continue
        n += 1
        mins += r.get('mins') or 0
        out.append(row(n, r))
    return '\n'.join(out), n, mins

# 00s marathon rows from the main page lineup
lu = idx[idx.index('<section id="lineup">'):]
lu = lu[:lu.index('</section>')]
marathon = []
for body in re.findall(r'<(?:a|div) class="film[^"]*"(.*?)</(?:a|div)>\s*(?=<(?:a|div) class="film|$)', lu + '<a class="film', re.S):
    when = re.search(r'class="when">(.*?)</span>', body)
    h3 = re.search(r'<h3>(.*?)</h3>', body, re.S)
    href = re.search(r'href="([^"]+)"', body)
    meta = re.findall(r'<span>(.*?)</span>', (re.search(r'class="meta">(.*?)</div>', body) or [None, ''])[1] if re.search(r'class="meta">(.*?)</div>', body) else '')
    if not h3:
        continue
    title = re.sub(r'<span class="botw".*?</span>', '', h3.group(1)).strip()
    w = re.sub(r'<[^>]+>', ' ', when.group(1)).split() if when else []
    marathon.append((' '.join(w), title, ' · '.join(meta), href.group(1) if href else None))
mrows = []
i = 0
for (w, t, m, u) in marathon:
    if t == 'Interlude':
        mrows.append(f'<li class="row gap"><span class="t">Interlude · {esc(w)}</span></li>')
        continue
    i += 1
    tt = f'<a href="{esc(u)}" target="_blank" rel="noopener">{t}</a>' if u else t
    mrows.append(f'<li class="row"><span class="n">{i}</span><span class="t">{tt}<span class="m">{m}</span></span><span class="at">{esc(w)}</span></li>')

r80, n80, m80 = decade('80s')
r90, n90, m90 = decade('90s')
head = idx[:idx.index('<style>')]
head = re.sub(r'<title>.*?</title>', '<title>The Full Run · The 00s Christmas Marathon</title>', head)
head = re.sub(r'(<meta name="description" content=")[^"]*', r'\1Everything on the channel: the 80s and 90s Christmas marathon reruns, then the 00s marathon.', head)
style = idx[idx.index('<style>'):idx.index('</style>')] + '''
.back{display:inline-block;margin-top:18px;color:var(--ice);text-decoration:none;font-weight:600}
.back:hover{color:var(--gold)}
.part{margin-top:56px}
.part .when-note{text-align:center;color:var(--gold);font-weight:600;margin:-12px 0 18px}
ol.run{list-style:none;margin:0;padding:0;background:var(--card);border:1px solid var(--line);border-radius:16px;overflow:hidden}
ol.run .row{display:grid;grid-template-columns:44px 1fr auto;gap:10px;align-items:center;padding:9px 16px;border-top:1px solid var(--line)}
ol.run .row:first-child{border-top:0}
ol.run .n{color:var(--muted);font-variant-numeric:tabular-nums;font-size:.85rem;text-align:right}
ol.run .t{font-weight:600}
ol.run .t a{color:inherit;text-decoration:none}
ol.run .t a:hover{color:var(--gold)}
ol.run .m{display:block;font-weight:400;font-size:.82rem;color:var(--muted)}
ol.run .tag{font-size:.68rem;text-transform:uppercase;letter-spacing:.12em;color:var(--ice);border:1px solid rgba(154,208,255,.35);border-radius:6px;padding:2px 7px;white-space:nowrap}
ol.run .k-film .tag{color:var(--gold);border-color:rgba(242,193,78,.4)}
ol.run .k-ads .tag,ol.run .k-promo .tag{color:var(--muted);border-color:var(--line)}
ol.run .gap{grid-template-columns:1fr;padding:7px 16px;background:rgba(255,255,255,.03)}
ol.run .gap .t{font-weight:400;font-size:.8rem;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);text-align:center}
ol.run .at{font-size:.82rem;color:var(--gold);font-weight:600;white-space:nowrap}
.handoff{text-align:center;margin:40px 0 0;color:var(--muted)}
.handoff b{display:block;font-family:"Mountains of Christmas",cursive;font-size:1.8rem;color:var(--snow)}
@media (max-width:640px){ol.run .row{grid-template-columns:30px 1fr auto;padding:9px 10px;gap:8px}}
'''
snow = idx[idx.index('<script>'):]
snow = snow[:snow.index('// Light string')] + '</script>\n</body>\n</html>\n'

page = f'''{head}{style}</style>
</head>
<body>
<canvas id="snow"></canvas>
<main>
  <section class="hero">
    <div class="kicker">Channel 1 · December 8 – 20</div>
    <h1>The Full Run</h1>
    <p class="sub">Everything on the channel, start to finish. The 80s and 90s marathons rerun on a loop until Friday, December 18. At 8:12 PM the loop stops for the pre-show, and the 00s marathon starts at 9 PM.</p>
    <a class="back" href="./">← Back to the 00s marathon</a>
  </section>

  <section class="part" id="reruns80">
    <h2 class="sec">Part 1: The 80s Reruns</h2>
    <p class="secsub">The 80s marathon from 2022, plus a few new finds. {n80} entries, about {hm(m80)}. Every feature gets a vintage ad break and a Feature Presentation bumper first.</p>
    <ol class="run">
{r80}
    </ol>
  </section>

  <section class="part" id="reruns90">
    <h2 class="sec">Part 2: The 90s Reruns</h2>
    <p class="secsub">The 90s marathon follows straight on. {n90} entries, about {hm(m90)}. When it ends, the loop goes back to the 80s.</p>
    <ol class="run">
{r90}
    </ol>
  </section>

  <p class="handoff"><b>Friday, December 18</b>The loop stops at 8:12 PM for the pre-show.</p>

  <section class="part" id="marathon">
    <h2 class="sec">Part 3: The 00s Marathon</h2>
    <p class="secsub">This year. Starts Friday, December 18 at 9 PM. <a href="./#lineup" style="color:var(--ice)">Full details on the main page.</a></p>
    <ol class="run">
{chr(10).join(mrows)}
    </ol>
  </section>
  <footer>Click a film to open it on Letterboxd.</footer>
</main>

{snow}'''
open(os.path.join(ROOT, 'run.html'), 'w').write(page)
print(n80, hm(m80), n90, hm(m90), len(marathon))
