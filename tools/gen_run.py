#!/usr/bin/env python3
"""Build run.html: the whole channel run (80s reruns, 90s reruns, then the 00s marathon).
Rerun rows come from tools/run_rows.json; the 00s rows are read from the lineup in index.html."""
import html, json, re, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
rows = json.load(open(os.path.join(ROOT, 'tools/run_rows.json')))
idx = open(os.path.join(ROOT, 'index.html')).read()
esc = lambda s: html.escape(str(s), quote=True)
_pp = os.path.join(ROOT, 'tools/run_posters.json')
POSTERS = json.load(open(_pp)) if os.path.exists(_pp) else {}   # row key -> TMDB poster path
IMG = 'https://image.tmdb.org/t/p/w342'

def band(mins=None, img=None):
    # poster band on the right: 96 px wide, 1.5 px per minute (the average film = the main page's 144 px poster);
    # under 20 min, or no poster, gets the Christmas pattern instead
    st = []
    if mins: st.append(f'--m:{mins:g}')
    if img and mins and mins >= 20:
        st.append(f"background-image:url('{img}')")
        cls = 'band'
    else:
        cls = 'band pat'
    return f'<span class="{cls}"' + (f' style="{";".join(st)}"' if st else '') + '></span>'

def hm(m):
    return f"{m // 60} hours {m % 60} min"

def link(r):
    if r.get('lb'):
        return f"https://letterboxd.com/film/{r['lb']}/"
    if r.get('tmdb'):
        return f"https://letterboxd.com/tmdb/{r['tmdb']}/"
    return None

DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

def clock(iso):
    import datetime as dt
    t = dt.datetime.fromisoformat(iso)
    h = t.hour % 12 or 12
    return f"{DAYS[t.weekday()]} Dec {t.day}, {h}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"

def row(r):
    meta = [str(r['year'])] if r.get('year') else []
    if r.get('mins'):
        meta.append(f"{r['mins']} min")
    meta.append(r['kind'])
    t = esc(r['title'])
    u = link(r)
    title = f'<a href="{u}" target="_blank" rel="noopener">{t}</a>' if u else t
    return (f'<li class="row k-{r["kind"].lower()}">'
            f'<span class="t">{title}<span class="m">{" · ".join(esc(x) for x in meta)}</span></span>'
            f'<span class="at">{clock(r["start"])}</span>'
            f'{band(r.get("mins"), IMG + POSTERS[r["key"]] if POSTERS.get(r["key"]) else None)}</li>')

def decade(dec):
    out, n, mins = [], 0, 0
    for r in rows[dec]:
        if 'moments' in r:
            out.append(f'<li class="row gap"><span class="t">Christmas moments and music videos</span>{band()}</li>')
            continue
        if not r.get('start'):
            continue  # not on the server yet, so it doesn't air
        n += 1
        mins += r.get('mins') or 0
        out.append(row(r))
    return '\n'.join(out), n, mins

def header(text, sub):
    return f'<li class="row decade"><span class="t">{text}<span class="m">{sub}</span></span></li>'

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
    img = re.search(r'<img class="poster" src="([^"]+)"', body)
    mins = re.search(r'(\d+) min', ' '.join(meta))
    dd = re.search(r'data-dur="([\d.]+)"', body)
    mn = int(mins.group(1)) if mins else (round(float(dd.group(1))) if dd else None)
    marathon.append((' '.join(w), title, ' · '.join(meta), href.group(1) if href else None, img.group(1) if img else None, mn))
mrows = []
i = 0
for (w, t, m, u, img, mn) in marathon:
    if t == 'Interlude':
        mrows.append(f'<li class="row gap"><span class="t">Interlude</span>{band(mn)}</li>')
        continue
    i += 1
    w = w.replace('Fri ', 'Fri Dec 18, ').replace('Sat ', 'Sat Dec 19, ').replace('Sun ', 'Sun Dec 20, ')
    tt = f'<a href="{esc(u)}" target="_blank" rel="noopener">{t}</a>' if u else t
    mrows.append(f'<li class="row"><span class="t">{tt}<span class="m">{m}</span></span><span class="at">{esc(w)}</span>{band(mn, img)}</li>')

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
ol.run .row{display:grid;grid-template-columns:1fr auto;gap:10px;align-items:center;padding:9px 16px;border-top:1px solid var(--line)}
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
ol.run .decade{grid-template-columns:1fr;padding:18px 16px 12px;background:linear-gradient(90deg,rgba(215,38,61,.28),rgba(47,158,98,.18));border-top:1px solid rgba(242,193,78,.45)}
ol.run .decade .t{font-family:"Mountains of Christmas",cursive;font-size:1.9rem;line-height:1.1;color:var(--gold);font-weight:700}
ol.run .decade .m{font-family:Inter,system-ui,sans-serif;font-size:.85rem;color:#f3dca0}
ol.run .tag{display:none}
.tod-morning{--tod:#e0620d}
.tod-afternoon{--tod:#c99a00}
.tod-evening{--tod:#7b3fc4}
.tod-night{--tod:#1d3a94}
ol.run .at{display:inline-flex;align-items:center;gap:8px;justify-content:flex-start;width:108px;box-sizing:border-box;color:#fff;font-weight:700;font-variant-numeric:tabular-nums;background:var(--tod,transparent);border-radius:999px;padding:4px 12px 4px 9px}
.ic{display:inline-flex}
.ic svg{width:16px;height:16px;display:block}
ol.run .day{grid-template-columns:1fr;padding:8px 16px;background:rgba(255,255,255,.06);border-top:1px solid rgba(255,255,255,.18)}
ol.run .day .t{font-size:.78rem;letter-spacing:.16em;text-transform:uppercase;color:var(--snow);font-weight:700}
.legend{display:flex;flex-wrap:wrap;justify-content:center;gap:8px;margin-top:18px}
.legend .lg{display:inline-flex;align-items:center;gap:8px;font-size:.8rem;font-weight:600;color:#fff;background:var(--tod);border-radius:999px;padding:4px 12px 4px 9px}
/* poster band: one continuous strip down the left edge, height follows running time.
   The Christmas pattern is painted once on the list itself, so filler sections next to each other join up seamlessly. */
ol.run{--bw:96px;--pm:1.503px;background:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='96' height='520' viewBox='0 0 96 520'%3E%3Crect width='96' height='520' fill='%237a1426'/%3E%3Cg transform='translate(34.6 367.6) rotate(146) scale(0.78)'%3E%3Cpath d='M0 0 C6 -6 14 -4 18 -10 C16 -2 20 2 14 6 C10 4 4 6 0 0Z' fill='%232f9e62'/%3E%3Cpath d='M0 0 C-6 -6 -14 -4 -18 -10 C-16 -2 -20 2 -14 6 C-10 4 -4 6 0 0Z' fill='%23257d4e'/%3E%3Ccircle cx='0' cy='-2' r='3' fill='%23d7263d'/%3E%3Ccircle cx='4' cy='1' r='3' fill='%23e8394f'/%3E%3Ccircle cx='-4' cy='1' r='3' fill='%23c21d33'/%3E%3C/g%3E%3Cg transform='translate(44.8 86.5) rotate(37)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.91'%3E%3Cline x1='-5.4' y1='-0.0' x2='5.4' y2='0.0'/%3E%3Cline x1='-2.7' y1='-4.6' x2='2.7' y2='4.6'/%3E%3Cline x1='2.7' y1='-4.6' x2='-2.7' y2='4.6'/%3E%3C/g%3E%3Cpolygon points='79.5,229.8 80.9,233.1 84.5,233.4 81.8,235.8 82.6,239.3 79.5,237.4 76.5,239.3 77.3,235.8 74.6,233.4 78.2,233.1' fill='%23f2c14e' transform='rotate(-16 79.5 235.0)'/%3E%3Cg transform='translate(83.0 406.8) rotate(-39) scale(1.00)'%3E%3Cpath d='M0 18 V-6 A6 6 0 0 1 12 -6' fill='none' stroke='%23f4f1ea' stroke-width='4.5' stroke-linecap='round'/%3E%3Cpath d='M0 18 V-6 A6 6 0 0 1 12 -6' fill='none' stroke='%23d7263d' stroke-width='4.5' stroke-dasharray='3 3' stroke-linecap='butt'/%3E%3C/g%3E%3Cg transform='translate(8.3 184.9) rotate(159) scale(0.85)'%3E%3Cpath d='M0 0 C6 -6 14 -4 18 -10 C16 -2 20 2 14 6 C10 4 4 6 0 0Z' fill='%232f9e62'/%3E%3Cpath d='M0 0 C-6 -6 -14 -4 -18 -10 C-16 -2 -20 2 -14 6 C-10 4 -4 6 0 0Z' fill='%23257d4e'/%3E%3Ccircle cx='0' cy='-2' r='3' fill='%23d7263d'/%3E%3Ccircle cx='4' cy='1' r='3' fill='%23e8394f'/%3E%3Ccircle cx='-4' cy='1' r='3' fill='%23c21d33'/%3E%3C/g%3E%3Cpolygon points='8.8,275.7 9.8,278.2 12.5,278.5 10.4,280.2 11.1,282.8 8.8,281.4 6.5,282.8 7.1,280.2 5.0,278.5 7.7,278.2' fill='%23f2c14e' transform='rotate(-7 8.8 279.7)'/%3E%3Cg%3E%3Ccircle cx='64.0' cy='104.2' r='5.5' fill='%232f9e62'/%3E%3Crect x='62.3' y='96.8' width='3.3' height='2.2' fill='%23d9b44a'/%3E%3Ccircle cx='62.0' cy='102.3' r='1.4' fill='%23fff' opacity='.45'/%3E%3C/g%3E%3Cg transform='translate(17.7 140.8) rotate(14)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.59'%3E%3Cline x1='-4.5' y1='-0.0' x2='4.5' y2='0.0'/%3E%3Cline x1='-2.2' y1='-3.9' x2='2.2' y2='3.9'/%3E%3Cline x1='2.2' y1='-3.9' x2='-2.2' y2='3.9'/%3E%3C/g%3E%3Cg transform='translate(76.9 38.9) rotate(53)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.57'%3E%3Cline x1='-4.1' y1='-0.0' x2='4.1' y2='0.0'/%3E%3Cline x1='-2.1' y1='-3.6' x2='2.1' y2='3.6'/%3E%3Cline x1='2.1' y1='-3.6' x2='-2.1' y2='3.6'/%3E%3C/g%3E%3Cpolygon points='44.0,403.4 44.9,405.7 47.4,405.9 45.5,407.5 46.1,410.0 44.0,408.7 41.8,410.0 42.4,407.5 40.5,405.9 43.0,405.7' fill='%23f2c14e' transform='rotate(-22 44.0 407.0)'/%3E%3Cg transform='translate(52.2 493.7) rotate(293) scale(0.70)'%3E%3Cpath d='M0 0 C6 -6 14 -4 18 -10 C16 -2 20 2 14 6 C10 4 4 6 0 0Z' fill='%232f9e62'/%3E%3Cpath d='M0 0 C-6 -6 -14 -4 -18 -10 C-16 -2 -20 2 -14 6 C-10 4 -4 6 0 0Z' fill='%23257d4e'/%3E%3Ccircle cx='0' cy='-2' r='3' fill='%23d7263d'/%3E%3Ccircle cx='4' cy='1' r='3' fill='%23e8394f'/%3E%3Ccircle cx='-4' cy='1' r='3' fill='%23c21d33'/%3E%3C/g%3E%3Cg transform='translate(52.2 -26.3) rotate(150) scale(0.70)'%3E%3Cpath d='M0 0 C6 -6 14 -4 18 -10 C16 -2 20 2 14 6 C10 4 4 6 0 0Z' fill='%232f9e62'/%3E%3Cpath d='M0 0 C-6 -6 -14 -4 -18 -10 C-16 -2 -20 2 -14 6 C-10 4 -4 6 0 0Z' fill='%23257d4e'/%3E%3Ccircle cx='0' cy='-2' r='3' fill='%23d7263d'/%3E%3Ccircle cx='4' cy='1' r='3' fill='%23e8394f'/%3E%3Ccircle cx='-4' cy='1' r='3' fill='%23c21d33'/%3E%3C/g%3E%3Cg%3E%3Ccircle cx='36.8' cy='252.3' r='7.7' fill='%23d7263d'/%3E%3Crect x='34.5' y='241.9' width='4.6' height='3.1' fill='%23d9b44a'/%3E%3Ccircle cx='34.1' cy='249.6' r='1.9' fill='%23fff' opacity='.45'/%3E%3C/g%3E%3Cg transform='translate(42.9 209.6) rotate(7)' stroke='%23f4f1ea' stroke-width='1.1' stroke-linecap='round' opacity='0.72'%3E%3Cline x1='-6.7' y1='-0.0' x2='6.7' y2='0.0'/%3E%3Cline x1='-3.4' y1='-5.8' x2='3.4' y2='5.8'/%3E%3Cline x1='3.4' y1='-5.8' x2='-3.4' y2='5.8'/%3E%3C/g%3E%3Cg transform='translate(77.9 370.1) rotate(54)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.72'%3E%3Cline x1='-4.4' y1='-0.0' x2='4.4' y2='0.0'/%3E%3Cline x1='-2.2' y1='-3.8' x2='2.2' y2='3.8'/%3E%3Cline x1='2.2' y1='-3.8' x2='-2.2' y2='3.8'/%3E%3C/g%3E%3Cg transform='translate(61.5 186.8) rotate(18)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.66'%3E%3Cline x1='-6.1' y1='-0.0' x2='6.1' y2='0.0'/%3E%3Cline x1='-3.0' y1='-5.3' x2='3.0' y2='5.3'/%3E%3Cline x1='3.0' y1='-5.3' x2='-3.0' y2='5.3'/%3E%3C/g%3E%3Cg transform='translate(25.2 427.7) rotate(-30) scale(0.99)'%3E%3Cpath d='M0 18 V-6 A6 6 0 0 1 12 -6' fill='none' stroke='%23f4f1ea' stroke-width='4.5' stroke-linecap='round'/%3E%3Cpath d='M0 18 V-6 A6 6 0 0 1 12 -6' fill='none' stroke='%23d7263d' stroke-width='4.5' stroke-dasharray='3 3' stroke-linecap='butt'/%3E%3C/g%3E%3Cg%3E%3Ccircle cx='42.5' cy='131.7' r='4.6' fill='%23d9b44a'/%3E%3Crect x='41.1' y='125.5' width='2.8' height='1.8' fill='%23d9b44a'/%3E%3Ccircle cx='40.9' cy='130.1' r='1.2' fill='%23fff' opacity='.45'/%3E%3C/g%3E%3Cg transform='translate(64.3 423.7) rotate(52)' stroke='%23f4f1ea' stroke-width='1.1' stroke-linecap='round' opacity='0.62'%3E%3Cline x1='-6.5' y1='-0.0' x2='6.5' y2='0.0'/%3E%3Cline x1='-3.2' y1='-5.6' x2='3.2' y2='5.6'/%3E%3Cline x1='3.2' y1='-5.6' x2='-3.2' y2='5.6'/%3E%3C/g%3E%3Cg transform='translate(70.3 74.5) rotate(5)' stroke='%23f4f1ea' stroke-width='1.1' stroke-linecap='round' opacity='0.61'%3E%3Cline x1='-6.4' y1='-0.0' x2='6.4' y2='0.0'/%3E%3Cline x1='-3.2' y1='-5.5' x2='3.2' y2='5.5'/%3E%3Cline x1='3.2' y1='-5.5' x2='-3.2' y2='5.5'/%3E%3C/g%3E%3Cpolygon points='84.7,203.1 85.8,205.9 88.8,206.1 86.5,208.0 87.2,211.0 84.7,209.4 82.1,211.0 82.8,208.0 80.6,206.1 83.5,205.9' fill='%23f2c14e' transform='rotate(17 84.7 207.4)'/%3E%3Cg transform='translate(60.1 266.1) rotate(59)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.61'%3E%3Cline x1='-2.5' y1='-0.0' x2='2.5' y2='0.0'/%3E%3Cline x1='-1.3' y1='-2.2' x2='1.3' y2='2.2'/%3E%3Cline x1='1.3' y1='-2.2' x2='-1.3' y2='2.2'/%3E%3C/g%3E%3Cg%3E%3Ccircle cx='33.9' cy='308.2' r='7.0' fill='%232f9e62'/%3E%3Crect x='31.8' y='298.7' width='4.2' height='2.8' fill='%23d9b44a'/%3E%3Ccircle cx='31.4' cy='305.7' r='1.8' fill='%23fff' opacity='.45'/%3E%3C/g%3E%3Cg transform='translate(40.3 47.3) rotate(23)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.94'%3E%3Cline x1='-3.1' y1='-0.0' x2='3.1' y2='0.0'/%3E%3Cline x1='-1.5' y1='-2.7' x2='1.5' y2='2.7'/%3E%3Cline x1='1.5' y1='-2.7' x2='-1.5' y2='2.7'/%3E%3C/g%3E%3Cg transform='translate(29.5 48.6) rotate(14)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.57'%3E%3Cline x1='-3.5' y1='-0.0' x2='3.5' y2='0.0'/%3E%3Cline x1='-1.7' y1='-3.0' x2='1.7' y2='3.0'/%3E%3Cline x1='1.7' y1='-3.0' x2='-1.7' y2='3.0'/%3E%3C/g%3E%3Cg transform='translate(50.7 239.1) rotate(7)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.83'%3E%3Cline x1='-4.3' y1='-0.0' x2='4.3' y2='0.0'/%3E%3Cline x1='-2.1' y1='-3.7' x2='2.1' y2='3.7'/%3E%3Cline x1='2.1' y1='-3.7' x2='-2.1' y2='3.7'/%3E%3C/g%3E%3Cpolygon points='83.4,252.5 84.5,255.1 87.2,255.3 85.1,257.1 85.8,259.7 83.4,258.3 81.1,259.7 81.7,257.1 79.6,255.3 82.4,255.1' fill='%23f2c14e' transform='rotate(-11 83.4 256.5)'/%3E%3Cg transform='translate(37.1 147.4) rotate(28)' stroke='%23f4f1ea' stroke-width='1.1' stroke-linecap='round' opacity='0.79'%3E%3Cline x1='-6.6' y1='-0.0' x2='6.6' y2='0.0'/%3E%3Cline x1='-3.3' y1='-5.8' x2='3.3' y2='5.8'/%3E%3Cline x1='3.3' y1='-5.8' x2='-3.3' y2='5.8'/%3E%3C/g%3E%3Cg transform='translate(79.2 348.1) rotate(20)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.85'%3E%3Cline x1='-4.0' y1='-0.0' x2='4.0' y2='0.0'/%3E%3Cline x1='-2.0' y1='-3.4' x2='2.0' y2='3.4'/%3E%3Cline x1='2.0' y1='-3.4' x2='-2.0' y2='3.4'/%3E%3C/g%3E%3Cpolygon points='62.2,296.2 63.4,298.9 66.3,299.1 64.1,301.1 64.8,303.9 62.2,302.4 59.7,303.9 60.4,301.1 58.1,299.1 61.1,298.9' fill='%23f2c14e' transform='rotate(-24 62.2 300.5)'/%3E%3Cpolygon points='87.0,474.6 88.1,477.3 91.0,477.5 88.8,479.4 89.5,482.2 87.0,480.7 84.5,482.2 85.2,479.4 83.0,477.5 85.9,477.3' fill='%23f2c14e' transform='rotate(-28 87.0 478.8)'/%3E%3Cg%3E%3Ccircle cx='20.1' cy='229.8' r='5.5' fill='%23d7263d'/%3E%3Crect x='18.5' y='222.4' width='3.3' height='2.2' fill='%23d9b44a'/%3E%3Ccircle cx='18.2' cy='227.8' r='1.4' fill='%23fff' opacity='.45'/%3E%3C/g%3E%3Cg%3E%3Ccircle cx='20.8' cy='403.2' r='5.9' fill='%23d7263d'/%3E%3Crect x='19.1' y='395.3' width='3.5' height='2.3' fill='%23d9b44a'/%3E%3Ccircle cx='18.8' cy='401.2' r='1.5' fill='%23fff' opacity='.45'/%3E%3C/g%3E%3Cg transform='translate(8.5 301.5) rotate(53) scale(0.72)'%3E%3Cpath d='M0 18 V-6 A6 6 0 0 1 12 -6' fill='none' stroke='%23f4f1ea' stroke-width='4.5' stroke-linecap='round'/%3E%3Cpath d='M0 18 V-6 A6 6 0 0 1 12 -6' fill='none' stroke='%23d7263d' stroke-width='4.5' stroke-dasharray='3 3' stroke-linecap='butt'/%3E%3C/g%3E%3Cpolygon points='9.4,336.2 10.9,339.8 14.9,340.2 11.9,342.7 12.8,346.6 9.4,344.5 6.0,346.6 7.0,342.7 3.9,340.2 7.9,339.8' fill='%23f2c14e' transform='rotate(4 9.4 341.9)'/%3E%3Cg transform='translate(40.9 172.8) rotate(34) scale(0.70)'%3E%3Cpath d='M0 0 C6 -6 14 -4 18 -10 C16 -2 20 2 14 6 C10 4 4 6 0 0Z' fill='%232f9e62'/%3E%3Cpath d='M0 0 C-6 -6 -14 -4 -18 -10 C-16 -2 -20 2 -14 6 C-10 4 -4 6 0 0Z' fill='%23257d4e'/%3E%3Ccircle cx='0' cy='-2' r='3' fill='%23d7263d'/%3E%3Ccircle cx='4' cy='1' r='3' fill='%23e8394f'/%3E%3Ccircle cx='-4' cy='1' r='3' fill='%23c21d33'/%3E%3C/g%3E%3Cg transform='translate(32.4 461.0) rotate(58)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.94'%3E%3Cline x1='-5.7' y1='-0.0' x2='5.7' y2='0.0'/%3E%3Cline x1='-2.8' y1='-4.9' x2='2.8' y2='4.9'/%3E%3Cline x1='2.8' y1='-4.9' x2='-2.8' y2='4.9'/%3E%3C/g%3E%3Cg transform='translate(25.6 98.0) rotate(41)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.73'%3E%3Cline x1='-5.6' y1='-0.0' x2='5.6' y2='0.0'/%3E%3Cline x1='-2.8' y1='-4.9' x2='2.8' y2='4.9'/%3E%3Cline x1='2.8' y1='-4.9' x2='-2.8' y2='4.9'/%3E%3C/g%3E%3Cg transform='translate(77.7 150.8) rotate(316) scale(0.55)'%3E%3Cpath d='M0 0 C6 -6 14 -4 18 -10 C16 -2 20 2 14 6 C10 4 4 6 0 0Z' fill='%232f9e62'/%3E%3Cpath d='M0 0 C-6 -6 -14 -4 -18 -10 C-16 -2 -20 2 -14 6 C-10 4 -4 6 0 0Z' fill='%23257d4e'/%3E%3Ccircle cx='0' cy='-2' r='3' fill='%23d7263d'/%3E%3Ccircle cx='4' cy='1' r='3' fill='%23e8394f'/%3E%3Ccircle cx='-4' cy='1' r='3' fill='%23c21d33'/%3E%3C/g%3E%3Cg transform='translate(36.0 9.5) rotate(-6) scale(0.90)'%3E%3Cpath d='M0 18 V-6 A6 6 0 0 1 12 -6' fill='none' stroke='%23f4f1ea' stroke-width='4.5' stroke-linecap='round'/%3E%3Cpath d='M0 18 V-6 A6 6 0 0 1 12 -6' fill='none' stroke='%23d7263d' stroke-width='4.5' stroke-dasharray='3 3' stroke-linecap='butt'/%3E%3C/g%3E%3Cg transform='translate(36.0 529.5) rotate(43) scale(0.90)'%3E%3Cpath d='M0 18 V-6 A6 6 0 0 1 12 -6' fill='none' stroke='%23f4f1ea' stroke-width='4.5' stroke-linecap='round'/%3E%3Cpath d='M0 18 V-6 A6 6 0 0 1 12 -6' fill='none' stroke='%23d7263d' stroke-width='4.5' stroke-dasharray='3 3' stroke-linecap='butt'/%3E%3C/g%3E%3Cg transform='translate(58.1 222.9) rotate(14)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.94'%3E%3Cline x1='-3.9' y1='-0.0' x2='3.9' y2='0.0'/%3E%3Cline x1='-1.9' y1='-3.4' x2='1.9' y2='3.4'/%3E%3Cline x1='1.9' y1='-3.4' x2='-1.9' y2='3.4'/%3E%3C/g%3E%3Cg transform='translate(17.7 489.6) rotate(69) scale(0.73)'%3E%3Cpath d='M0 0 C6 -6 14 -4 18 -10 C16 -2 20 2 14 6 C10 4 4 6 0 0Z' fill='%232f9e62'/%3E%3Cpath d='M0 0 C-6 -6 -14 -4 -18 -10 C-16 -2 -20 2 -14 6 C-10 4 -4 6 0 0Z' fill='%23257d4e'/%3E%3Ccircle cx='0' cy='-2' r='3' fill='%23d7263d'/%3E%3Ccircle cx='4' cy='1' r='3' fill='%23e8394f'/%3E%3Ccircle cx='-4' cy='1' r='3' fill='%23c21d33'/%3E%3C/g%3E%3Cg transform='translate(86.9 56.4) rotate(28)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.70'%3E%3Cline x1='-4.2' y1='-0.0' x2='4.2' y2='0.0'/%3E%3Cline x1='-2.1' y1='-3.6' x2='2.1' y2='3.6'/%3E%3Cline x1='2.1' y1='-3.6' x2='-2.1' y2='3.6'/%3E%3C/g%3E%3Cg%3E%3Ccircle cx='15.2' cy='120.6' r='6.9' fill='%23d9b44a'/%3E%3Crect x='13.1' y='111.3' width='4.1' height='2.7' fill='%23d9b44a'/%3E%3Ccircle cx='12.8' cy='118.2' r='1.7' fill='%23fff' opacity='.45'/%3E%3C/g%3E%3Cg transform='translate(77.2 118.9) rotate(31)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.69'%3E%3Cline x1='-3.9' y1='-0.0' x2='3.9' y2='0.0'/%3E%3Cline x1='-2.0' y1='-3.4' x2='2.0' y2='3.4'/%3E%3Cline x1='2.0' y1='-3.4' x2='-2.0' y2='3.4'/%3E%3C/g%3E%3Cg%3E%3Ccircle cx='79.4' cy='291.8' r='7.7' fill='%23d9b44a'/%3E%3Crect x='77.1' y='281.5' width='4.6' height='3.1' fill='%23d9b44a'/%3E%3Ccircle cx='76.7' cy='289.1' r='1.9' fill='%23fff' opacity='.45'/%3E%3C/g%3E%3Cpolygon points='78.9,493.5 80.3,496.9 84.0,497.2 81.2,499.6 82.0,503.2 78.9,501.2 75.7,503.2 76.6,499.6 73.8,497.2 77.5,496.9' fill='%23f2c14e' transform='rotate(25 78.9 498.8)'/%3E%3Cpolygon points='78.9,-26.5 80.3,-23.1 84.0,-22.8 81.2,-20.4 82.0,-16.8 78.9,-18.8 75.7,-16.8 76.6,-20.4 73.8,-22.8 77.5,-23.1' fill='%23f2c14e' transform='rotate(-30 78.9 -21.2)'/%3E%3Cg transform='translate(76.0 444.9) rotate(30)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.70'%3E%3Cline x1='-5.5' y1='-0.0' x2='5.5' y2='0.0'/%3E%3Cline x1='-2.7' y1='-4.7' x2='2.7' y2='4.7'/%3E%3Cline x1='2.7' y1='-4.7' x2='-2.7' y2='4.7'/%3E%3C/g%3E%3Cg transform='translate(20.6 76.5) rotate(27)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.81'%3E%3Cline x1='-3.9' y1='-0.0' x2='3.9' y2='0.0'/%3E%3Cline x1='-1.9' y1='-3.4' x2='1.9' y2='3.4'/%3E%3Cline x1='1.9' y1='-3.4' x2='-1.9' y2='3.4'/%3E%3C/g%3E%3Cpolygon points='10.9,506.6 11.8,508.9 14.3,509.1 12.4,510.7 13.0,513.1 10.9,511.8 8.8,513.1 9.4,510.7 7.5,509.1 9.9,508.9' fill='%23f2c14e' transform='rotate(4 10.9 510.2)'/%3E%3Cpolygon points='10.9,-13.4 11.8,-11.1 14.3,-10.9 12.4,-9.3 13.0,-6.9 10.9,-8.2 8.8,-6.9 9.4,-9.3 7.5,-10.9 9.9,-11.1' fill='%23f2c14e' transform='rotate(-6 10.9 -9.8)'/%3E%3Cg%3E%3Ccircle cx='66.4' cy='314.2' r='4.6' fill='%23d7263d'/%3E%3Crect x='65.0' y='308.0' width='2.7' height='1.8' fill='%23d9b44a'/%3E%3Ccircle cx='64.8' cy='312.6' r='1.1' fill='%23fff' opacity='.45'/%3E%3C/g%3E%3Cg transform='translate(82.3 11.0) rotate(59)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.64'%3E%3Cline x1='-4.3' y1='-0.0' x2='4.3' y2='0.0'/%3E%3Cline x1='-2.2' y1='-3.7' x2='2.2' y2='3.7'/%3E%3Cline x1='2.2' y1='-3.7' x2='-2.2' y2='3.7'/%3E%3C/g%3E%3Cg transform='translate(82.3 531.0) rotate(28)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.56'%3E%3Cline x1='-4.3' y1='-0.0' x2='4.3' y2='0.0'/%3E%3Cline x1='-2.2' y1='-3.7' x2='2.2' y2='3.7'/%3E%3Cline x1='2.2' y1='-3.7' x2='-2.2' y2='3.7'/%3E%3C/g%3E%3Cpolygon points='69.0,218.4 70.0,220.8 72.7,221.0 70.7,222.8 71.3,225.4 69.0,224.0 66.7,225.4 67.3,222.8 65.3,221.0 68.0,220.8' fill='%23f2c14e' transform='rotate(1 69.0 222.3)'/%3E%3Cg transform='translate(43.8 105.7) rotate(23)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.74'%3E%3Cline x1='-2.8' y1='-0.0' x2='2.8' y2='0.0'/%3E%3Cline x1='-1.4' y1='-2.4' x2='1.4' y2='2.4'/%3E%3Cline x1='1.4' y1='-2.4' x2='-1.4' y2='2.4'/%3E%3C/g%3E%3Cg transform='translate(31.8 279.1) rotate(-37) scale(0.91)'%3E%3Cpath d='M0 18 V-6 A6 6 0 0 1 12 -6' fill='none' stroke='%23f4f1ea' stroke-width='4.5' stroke-linecap='round'/%3E%3Cpath d='M0 18 V-6 A6 6 0 0 1 12 -6' fill='none' stroke='%23d7263d' stroke-width='4.5' stroke-dasharray='3 3' stroke-linecap='butt'/%3E%3C/g%3E%3Cg transform='translate(40.1 445.0) rotate(32)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.69'%3E%3Cline x1='-5.1' y1='-0.0' x2='5.1' y2='0.0'/%3E%3Cline x1='-2.5' y1='-4.4' x2='2.5' y2='4.4'/%3E%3Cline x1='2.5' y1='-4.4' x2='-2.5' y2='4.4'/%3E%3C/g%3E%3Cg transform='translate(81.8 517.3) rotate(59)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.78'%3E%3Cline x1='-4.0' y1='-0.0' x2='4.0' y2='0.0'/%3E%3Cline x1='-2.0' y1='-3.5' x2='2.0' y2='3.5'/%3E%3Cline x1='2.0' y1='-3.5' x2='-2.0' y2='3.5'/%3E%3C/g%3E%3Cg transform='translate(81.8 -2.7) rotate(39)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.67'%3E%3Cline x1='-4.0' y1='-0.0' x2='4.0' y2='0.0'/%3E%3Cline x1='-2.0' y1='-3.5' x2='2.0' y2='3.5'/%3E%3Cline x1='2.0' y1='-3.5' x2='-2.0' y2='3.5'/%3E%3C/g%3E%3Cg transform='translate(86.6 461.8) rotate(17)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.81'%3E%3Cline x1='-2.5' y1='-0.0' x2='2.5' y2='0.0'/%3E%3Cline x1='-1.3' y1='-2.2' x2='1.3' y2='2.2'/%3E%3Cline x1='1.3' y1='-2.2' x2='-1.3' y2='2.2'/%3E%3C/g%3E%3Cg transform='translate(64.2 7.3) rotate(23)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.90'%3E%3Cline x1='-2.7' y1='-0.0' x2='2.7' y2='0.0'/%3E%3Cline x1='-1.4' y1='-2.4' x2='1.4' y2='2.4'/%3E%3Cline x1='1.4' y1='-2.4' x2='-1.4' y2='2.4'/%3E%3C/g%3E%3Cg transform='translate(64.2 527.3) rotate(14)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.78'%3E%3Cline x1='-2.7' y1='-0.0' x2='2.7' y2='0.0'/%3E%3Cline x1='-1.4' y1='-2.4' x2='1.4' y2='2.4'/%3E%3Cline x1='1.4' y1='-2.4' x2='-1.4' y2='2.4'/%3E%3C/g%3E%3Cg transform='translate(9.1 105.4) rotate(13)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.67'%3E%3Cline x1='-4.5' y1='-0.0' x2='4.5' y2='0.0'/%3E%3Cline x1='-2.2' y1='-3.9' x2='2.2' y2='3.9'/%3E%3Cline x1='2.2' y1='-3.9' x2='-2.2' y2='3.9'/%3E%3C/g%3E%3Cg transform='translate(67.0 30.7) rotate(57)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.56'%3E%3Cline x1='-5.0' y1='-0.0' x2='5.0' y2='0.0'/%3E%3Cline x1='-2.5' y1='-4.3' x2='2.5' y2='4.3'/%3E%3Cline x1='2.5' y1='-4.3' x2='-2.5' y2='4.3'/%3E%3C/g%3E%3Cg transform='translate(42.2 72.1) rotate(2)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.79'%3E%3Cline x1='-6.0' y1='-0.0' x2='6.0' y2='0.0'/%3E%3Cline x1='-3.0' y1='-5.2' x2='3.0' y2='5.2'/%3E%3Cline x1='3.0' y1='-5.2' x2='-3.0' y2='5.2'/%3E%3C/g%3E%3Cg transform='translate(14.9 27.5) rotate(0)' stroke='%23f4f1ea' stroke-width='1.1' stroke-linecap='round' opacity='0.84'%3E%3Cline x1='-6.6' y1='-0.0' x2='6.6' y2='0.0'/%3E%3Cline x1='-3.3' y1='-5.7' x2='3.3' y2='5.7'/%3E%3Cline x1='3.3' y1='-5.7' x2='-3.3' y2='5.7'/%3E%3C/g%3E%3Cg transform='translate(14.9 547.5) rotate(56)' stroke='%23f4f1ea' stroke-width='1.1' stroke-linecap='round' opacity='0.62'%3E%3Cline x1='-6.6' y1='-0.0' x2='6.6' y2='0.0'/%3E%3Cline x1='-3.3' y1='-5.7' x2='3.3' y2='5.7'/%3E%3Cline x1='3.3' y1='-5.7' x2='-3.3' y2='5.7'/%3E%3C/g%3E%3Cg transform='translate(61.0 445.4) rotate(18)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.56'%3E%3Cline x1='-2.8' y1='-0.0' x2='2.8' y2='0.0'/%3E%3Cline x1='-1.4' y1='-2.4' x2='1.4' y2='2.4'/%3E%3Cline x1='1.4' y1='-2.4' x2='-1.4' y2='2.4'/%3E%3C/g%3E%3Cg transform='translate(52.5 389.2) rotate(22)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.57'%3E%3Cline x1='-5.2' y1='-0.0' x2='5.2' y2='0.0'/%3E%3Cline x1='-2.6' y1='-4.5' x2='2.6' y2='4.5'/%3E%3Cline x1='2.6' y1='-4.5' x2='-2.6' y2='4.5'/%3E%3C/g%3E%3Cg%3E%3Ccircle cx='60.3' cy='339.9' r='8.0' fill='%23d7263d'/%3E%3Crect x='57.9' y='329.1' width='4.8' height='3.2' fill='%23d9b44a'/%3E%3Ccircle cx='57.5' cy='337.1' r='2.0' fill='%23fff' opacity='.45'/%3E%3C/g%3E%3Cg%3E%3Ccircle cx='86.0' cy='192.8' r='4.9' fill='%23d7263d'/%3E%3Crect x='84.5' y='186.1' width='3.0' height='2.0' fill='%23d9b44a'/%3E%3Ccircle cx='84.2' cy='191.0' r='1.2' fill='%23fff' opacity='.45'/%3E%3C/g%3E%3Cg transform='translate(17.5 45.4) rotate(46)' stroke='%23f4f1ea' stroke-width='1.0' stroke-linecap='round' opacity='0.72'%3E%3Cline x1='-5.2' y1='-0.0' x2='5.2' y2='0.0'/%3E%3Cline x1='-2.6' y1='-4.5' x2='2.6' y2='4.5'/%3E%3Cline x1='2.6' y1='-4.5' x2='-2.6' y2='4.5'/%3E%3C/g%3E%3Cpolygon points='55.3,137.0 57.0,141.0 61.2,141.3 58.0,144.1 59.0,148.2 55.3,146.0 51.7,148.2 52.7,144.1 49.5,141.3 53.7,141.0' fill='%23f2c14e' transform='rotate(-4 55.3 143.2)'/%3E%3Cg transform='translate(25.2 182.5) rotate(294) scale(0.68)'%3E%3Cpath d='M0 0 C6 -6 14 -4 18 -10 C16 -2 20 2 14 6 C10 4 4 6 0 0Z' fill='%232f9e62'/%3E%3Cpath d='M0 0 C-6 -6 -14 -4 -18 -10 C-16 -2 -20 2 -14 6 C-10 4 -4 6 0 0Z' fill='%23257d4e'/%3E%3Ccircle cx='0' cy='-2' r='3' fill='%23d7263d'/%3E%3Ccircle cx='4' cy='1' r='3' fill='%23e8394f'/%3E%3Ccircle cx='-4' cy='1' r='3' fill='%23c21d33'/%3E%3C/g%3E%3Cg transform='translate(11.2 250.8) rotate(0) scale(0.81)'%3E%3Cpath d='M0 18 V-6 A6 6 0 0 1 12 -6' fill='none' stroke='%23f4f1ea' stroke-width='4.5' stroke-linecap='round'/%3E%3Cpath d='M0 18 V-6 A6 6 0 0 1 12 -6' fill='none' stroke='%23d7263d' stroke-width='4.5' stroke-dasharray='3 3' stroke-linecap='butt'/%3E%3C/g%3E%3C/svg%3E") left top/var(--bw) auto repeat-y,var(--card)}
ol.run .row{grid-template-columns:var(--bw) 1fr auto;padding:0 16px 0 0;column-gap:14px;border-top:0;position:relative}
ol.run .row::after{content:"";position:absolute;top:0;left:var(--bw);right:0;border-top:1px solid var(--line)}
ol.run .row:first-child::after{display:none}
ol.run .row>.band{order:-1}
ol.run .row>.t{padding:9px 0}
ol.run .gap{grid-template-columns:var(--bw) 1fr}
ol.run .gap{background:linear-gradient(rgba(255,255,255,.03),rgba(255,255,255,.03)) right/calc(100% - var(--bw)) 100% no-repeat}
ol.run .day{grid-template-columns:1fr;padding:0 16px;background:linear-gradient(rgba(255,255,255,.06),rgba(255,255,255,.06)),#0f1d31;border-top:1px solid rgba(255,255,255,.18)}
ol.run .day::after{display:none}
ol.run .gap>.t{padding:7px 0}
ol.run .day>.t{padding:8px 0}
ol.run .decade{grid-template-columns:1fr;padding:0 16px;background:linear-gradient(90deg,rgba(215,38,61,.28),rgba(47,158,98,.18)),#0f1d31;border-top:1px solid rgba(242,193,78,.45)}
ol.run .decade::after{display:none}
ol.run .decade:first-child{border-top:0}
ol.run .decade>.t{padding:18px 0 12px}
ol.run .band{align-self:stretch;width:var(--bw);min-height:calc(var(--m,0) * var(--pm));background:#10233b center/cover no-repeat}
ol.run .band.pat{background:none}
@media (max-width:640px){ol.run{--bw:78px;--pm:1.221px}ol.run .row{padding:0 10px 0 0;column-gap:10px}ol.run .decade,ol.run .day{padding:0 10px}}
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
    <p class="sub">Everything on the channel, start to finish: one last full run of the 80s and 90s marathons, timed to finish just before this year's pre-show on Friday, December 18 at 8:12 PM. Every feature gets a vintage ad break and a Feature Presentation bumper first. All times Pacific.</p>
    <a class="back" href="./">← Back to the 00s marathon</a>
  </section>

  <section class="part" id="run">
    <ol class="run">
{header('The 80s Reruns', f'The 80s marathon from 2022, plus a few new finds. {n80} entries.')}
{r80}
{header('The 90s Reruns', f'{n90} entries.')}
{r90}
{header('The 00s Marathon', 'This year. Pre-show Friday at 8:12 PM, first film at 9 PM.')}
<li class="row k-ads"><span class="t">Pre-show<span class="m">Yule log, then the pre-show</span></span><span class="at">Fri Dec 18, 8:12 PM</span>{band(48)}</li>
{chr(10).join(mrows)}
    </ol>
  </section>
  <footer>Click a film to open it on Letterboxd.</footer>
</main>

{snow}'''
# ---- time of day: colour band + icon per row, and a divider at each new day ----
import datetime as _dt
ICONS = {'morning': '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 17a7 7 0 0 1 14 0z" fill="#fff"/><g stroke="#fff" stroke-width="1.8" stroke-linecap="round"><path d="M12 4v3M5.6 7.6l1.9 1.9M18.4 7.6l-1.9 1.9M2.5 13.5h2.5M19 13.5h2.5M2 20h20M5 23h14"/></g></svg>', 'afternoon': '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="5" fill="#fff"/><g stroke="#fff" stroke-width="1.8" stroke-linecap="round"><path d="M12 1.5v3M12 19.5v3M1.5 12h3M19.5 12h3M4.6 4.6l2.1 2.1M17.3 17.3l2.1 2.1M4.6 19.4l2.1-2.1M17.3 6.7l2.1-2.1"/></g></svg>', 'evening': '<svg viewBox="0 0 24 24" aria-hidden="true"><defs><clipPath id="sd"><circle cx="12" cy="12" r="9.5"/></clipPath></defs><g clip-path="url(#sd)"><rect x="0" y="0" width="24" height="12.5" fill="#fff"/><g fill="#fff"><rect x="0" y="14" width="24" height="1.6"/><rect x="0" y="17" width="24" height="1.6"/><rect x="0" y="20" width="24" height="1.6"/></g></g></svg>', 'night': '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15.5 2.5A9.5 9.5 0 1 0 21.5 17 8 8 0 0 1 15.5 2.5z" fill="#fff"/></svg>'}
PERIODS = [(6, 'morning', ICONS['morning'], 'Morning'), (12, 'afternoon', ICONS['afternoon'], 'Afternoon'), (17, 'evening', ICONS['evening'], 'Evening'), (21, 'night', ICONS['night'], 'Night')]
def period(h):
    if h < 6: return PERIODS[3]
    return [p for p in PERIODS if p[0] <= h][-1]
FULL = {'Mon': 'Monday', 'Tue': 'Tuesday', 'Wed': 'Wednesday', 'Thu': 'Thursday', 'Fri': 'Friday', 'Sat': 'Saturday', 'Sun': 'Sunday'}
last_day = [None]
def tod(m):
    li, cls, rest, at, bd = m.group(0), m.group(1), m.group(2), m.group(3), m.group(4)
    mm = re.match(r'(\w{3}) Dec (\d+), (\d+):(\d\d) (AM|PM)', at)
    if not mm: return li
    d, day, h, mi, ap = mm.groups(); h = int(h) % 12 + (12 if ap == 'PM' else 0)
    _, key, icon, name = period(h)
    out = ''
    if day != last_day[0]:
        last_day[0] = day
        out = f'<li class="row day"><span class="t">{FULL[d]}, December {day}</span></li>\n'
    hh = int(mm.group(3))
    return out + (f'<li class="row {cls} tod-{key}">{rest}<span class="at"><span class="ic" title="{name}">{icon}</span>'
                  f'{hh}:{mi} {ap}</span>{bd}</li>')
page = re.sub(r'<li class="row ?([^"]*)">(.*?)<span class="at">([^<]*)</span>(<span class="band[^>]*></span>)</li>', tod, page)
legend = ''.join(f'<span class="lg tod-{k}"><span class="ic">{i}</span>{n}</span>' for _, k, i, n in PERIODS)
page = page.replace('<a class="back" href="./">', f'<div class="legend">{legend}</div>\n    <a class="back" href="./">')
open(os.path.join(ROOT, 'run.html'), 'w').write(page)
print(n80, hm(m80), n90, hm(m90), len(marathon))
