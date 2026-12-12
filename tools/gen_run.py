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
_cp = os.path.join(ROOT, 'tools/run_crops.json')
CROPS = json.load(open(_cp)) if os.path.exists(_cp) else {}     # poster file stem -> {pos} crop or {ext:[top,bottom],y}, checked by eye
_lp = os.path.join(ROOT, 'tools/run_logos.json')
LOGOS = json.load(open(_lp)) if os.path.exists(_lp) else {}     # row key -> [TMDB logo path, mean luminance]
LOGO_MAX = 50   # rows this short sit at (or near) the text's minimum height (~62 px), so they show a title logo, not a poster

def logo_band(key, mins):
    lp = LOGOS.get(key)
    if not lp or not mins or mins > LOGO_MAX:   # any short row with a logo (ads and promos have none)
        return None
    cls = 'band logo' + (' dark' if lp[1] < 0.35 else '')   # dark logos get a light card behind them
    return f'<span class="{cls}" style="--m:{mins:g};background-image:url(\'{lp[0] if lp[0].startswith('img/') else 'https://image.tmdb.org/t/p/w300' + lp[0]}\')"></span>'

def band(mins=None, img=None):
    # poster band on the right: 96 px wide, 1.5 px per minute (the average film = the main page's 144 px poster);
    # under 20 min, or no poster, gets the Christmas pattern instead
    st = []
    if mins: st.append(f'--m:{mins:g}')
    if img and mins and mins >= 20:
        cr = CROPS.get(img.rsplit('/', 1)[-1].rsplit('.', 1)[0], {})
        img = cr.get('src', img)   # a poster Chief supplied replaces the TMDB one
        if 'ext' in cr:   # solid poster edge: show the whole poster across the width, extend its edge colours
            t, b = cr['ext']
            if t.startswith('linear-gradient'):   # a patterned top edge (e.g. Love Actually's ribbon) repeats down the top half
                st.append(f"background:url('{img}') 50% {cr['y']}%/100% auto no-repeat,{t} top/100% 50% no-repeat,{b}")
            else:
                st.append(f"background:url('{img}') 50% {cr['y']}%/100% auto no-repeat,linear-gradient({t} 0 50%,{b} 50% 100%)")
        elif 'box' in cr:   # short row: fit a horizontal slice (y0..y1 of the poster, e.g. its title) to the band height, sides filled with the poster's edge colour
            y0, y1, fill = cr['box']
            k = y1 - y0
            st.append(f"background:url('{img}') 50% {100 * y0 / (1 - k):.1f}%/auto {100 / k:.1f}% no-repeat,{fill}")
        elif 'f' in cr:   # focus point (fraction of poster width/height) + zoom (poster width / band width), clamped to the poster's edges
            fx, fy, z = cr['f']
            a = cr.get('a', 1.5)
            z = max(z, mins * 1.503 / 96 / a)   # never smaller than cover (px/min to band width is the same on mobile)
            h = 'var(--m)*var(--pm)'
            st.append(f"background-image:url('{img}');background-size:calc(var(--bw)*{z:.3f}) auto;"
                      f"background-position:clamp(calc(var(--bw)*{1 - z:.3f}),calc(var(--bw)*{0.5 - fx * z:.3f}),0px) "
                      f"clamp(calc({h} - var(--bw)*{z * a:.3f}),calc({h}/2 - var(--bw)*{fy * z * a:.3f}),0px)")
        else:
            st.append(f"background-image:url('{img}')")
            if 'pos' in cr:
                st.append(f"background-position:{cr['pos']}")
        cls = 'band'
    else:
        cls = 'band pat'
    return f'<span class="{cls}"' + (f' style="{";".join(st)}"' if st else '') + '></span>'

def rt(mins):
    # narrow runtime strip on the far left, text turned so the tops of the numbers face left
    return f'<span class="rt">{mins}</span>' if mins else '<span class="rt"></span>'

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
    yr = f'<span class="y">{r["year"]}</span>' if r.get('year') else ''
    return (f'<li class="row k-{r["kind"].lower()}">{rt(r.get("mins"))}'
            f'<span class="t">{title}{yr}</span>'
            f'<span class="at">{clock(r["start"])}</span>'
            f'{logo_band(r["key"], r.get("mins")) or band(None if r["kind"] in ("Ads", "Promo") else r.get("mins"), IMG + POSTERS[r["key"]] if POSTERS.get(r["key"]) and r["kind"] not in ("Ads", "Promo") else None)}</li>')

def decade(dec):
    out, n, mins = [], 0, 0
    for r in rows[dec]:
        if 'moments' in r:
            at = f'<span class="at">{clock(r["start"])}</span>' if r.get('start') else ''
            out.append(f'<li class="row gap">{rt(r.get("mins"))}<span class="t">Christmas Interlude</span>{at}{band(r.get("mins"))}</li>')
            continue
        if r.get('hide'):   # shown as part of the row before it (e.g. the two B&B Season's Greetings promos)
            continue
        if not r.get('start'):
            continue  # not on the server yet, so it doesn't air
        n += 1
        mins += r.get('mins') or 0
        out.append(row(r))
    return '\n'.join(out), n, mins

def header(text, sub):
    # no header row: an invisible marker starts the decade strip on the far left, so every strip runs unbroken
    return f'<li class="decmark" data-dec="{text}" hidden></li>'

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
        wi = w.replace('Fri ', 'Fri Dec 18, ').replace('Sat ', 'Sat Dec 19, ').replace('Sun ', 'Sun Dec 20, ')
        at = f'<span class="at">{esc(wi)}</span>' if wi else ''
        mrows.append(f'<li class="row gap">{rt(mn)}<span class="t">Christmas Interlude</span>{at}{band(mn)}</li>')
        continue
    i += 1
    w = w.replace('Fri ', 'Fri Dec 18, ').replace('Sat ', 'Sat Dec 19, ').replace('Sun ', 'Sun Dec 20, ')
    tt = f'<a href="{esc(u)}" target="_blank" rel="noopener">{t}</a>' if u else t
    yy = re.search(r'\b(19|20)\d\d\b', m)
    yr = f'<span class="y">{yy.group(0)}</span>' if yy else ''
    mrows.append(f'<li class="row">{rt(mn)}<span class="t">{tt}{yr}</span><span class="at">{esc(w)}</span>{(logo_band(img.rsplit("/", 1)[-1].rsplit(".", 1)[0], mn) if img else None) or band(mn, img)}</li>')

r80, n80, m80 = decade('80s')
r90, n90, m90 = decade('90s')
head = idx[:idx.index('<style>')]
head = re.sub(r'<title>.*?</title>', '<title>The Full Run · The 00s Christmas Marathon</title>', head)
head = re.sub(r'(<meta name="description" content=")[^"]*', r'\1Everything on the channel: the 80s and 90s Christmas marathon reruns, then the 00s marathon.', head)
# its own share card (run-og.jpg, 1200x630: lights, title, 80s/90s/00s poster columns)
RUN_DESC = 'The 80s and 90s Christmas marathons, then the 00s. Every minute on channel 1, start to finish.'
head = head.replace('https://mjsbroadbent.github.io/00sxmas/og.jpg?v=2', 'https://mjsbroadbent.github.io/00sxmas/run-og.jpg?v=2')
head = head.replace('content="https://mjsbroadbent.github.io/00sxmas/"', 'content="https://mjsbroadbent.github.io/00sxmas/run.html"')
head = re.sub(r'(<meta (?:property="og:title"|name="twitter:title") content=")[^"]*', r'\1The Full Run · The 00s Christmas Marathon', head)
head = re.sub(r'(<meta (?:property="og:description"|name="twitter:description") content=")[^"]*', r'\1' + RUN_DESC, head)
head = re.sub(r'(<meta property="og:image:alt" content=")[^"]*', r'\1The Full Run: a string of Christmas lights over the title and three columns of posters for the 80s, 90s and 00s, including Gremlins, Batman Returns and Bad Santa.', head)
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
ol.run .at{display:inline-flex;align-items:center;gap:8px;justify-content:flex-start;width:108px;box-sizing:border-box;color:#fff;font-weight:700;font-variant-numeric:tabular-nums;background:none;padding:4px 0}
.ic{display:inline-flex}
.ic svg{width:16px;height:16px;display:block}
ol.run .day{grid-template-columns:1fr;padding:8px 16px;background:rgba(255,255,255,.06);border-top:1px solid rgba(255,255,255,.18)}
ol.run .day .t{font-size:.78rem;letter-spacing:.16em;text-transform:uppercase;color:var(--snow);font-weight:700}
.legend{display:flex;flex-wrap:wrap;justify-content:center;gap:8px;margin-top:18px}
.legend .lg{display:inline-flex;align-items:center;gap:7px;font-size:.8rem;font-weight:600;color:#fff;padding:4px 6px}
/* time-of-day bar: a thin strip just inside the day strip, a continuous gradient following the clock (night blue, sunrise orange, day gold, dusk purple) */
ol.run .todbar{position:absolute;top:0;bottom:0;right:var(--dw);width:6px;pointer-events:none}
ol.run .todbar div{position:absolute;left:0;width:100%}
/* poster band: one continuous strip down the left edge, height follows running time.
   The Christmas pattern is painted once on the list itself, so filler sections next to each other join up seamlessly. */
ol.run{--cw:24px;--dw:24px;--rw:22px;--bw:96px;--pm:1.503px;position:relative;background:linear-gradient(#0a1526,#0a1526) 100% 0/var(--dw) 100% no-repeat,linear-gradient(90deg,#3a1420,#14301f) 0 0/var(--cw) 100% no-repeat,repeating-linear-gradient(135deg,#b3172f 0 9px,#f3ede2 9px 13px,#1f7a4c 13px 22px,#f3ede2 22px 26px) calc(var(--cw) + var(--rw)) 0/var(--bw) 100% no-repeat,var(--card)}
ol.run .row{grid-template-columns:var(--rw) var(--bw) 1fr auto;padding:0 calc(16px + var(--dw)) 0 var(--cw);column-gap:0;border-top:0;position:relative}
ol.run .row::after{content:"";position:absolute;top:0;left:calc(var(--cw) + var(--rw) + var(--bw));right:var(--dw);border-top:1px solid var(--line)}
ol.run .row::before{content:"";position:absolute;top:0;left:var(--cw);width:var(--rw);border-top:1px solid var(--line)}
/* day strip: one segment per day down the far right; the label follows the middle of the part you can see */
ol.run .days{position:absolute;top:0;right:0;bottom:0;width:var(--dw);pointer-events:none}
ol.run .row.playing .t{color:#fff}
ol.run .row.playing{background:linear-gradient(rgba(255,77,94,.1),rgba(255,77,94,.1)) calc(var(--cw) + var(--rw) + var(--bw)) 0/calc(100% - var(--cw) - var(--rw) - var(--bw) - var(--dw)) 100% no-repeat}
ol.run .decs{position:absolute;top:0;left:0;bottom:0;width:var(--cw);pointer-events:none}
ol.run .decs .dseg{border-top:2px solid var(--gold)}
ol.run .decs .dseg:first-child{border-top:0}
ol.run .decs .dl{color:var(--gold);font-size:.7rem}
ol.run .dseg{position:absolute;left:0;width:100%;overflow:hidden;border-top:1px solid rgba(255,255,255,.22)}
ol.run .dl{position:absolute;left:0;width:100%;display:flex;align-items:center;justify-content:center;writing-mode:vertical-rl;transform:rotate(180deg);font-size:.66rem;letter-spacing:.14em;text-transform:uppercase;font-weight:700;color:var(--snow);white-space:nowrap;line-height:1}
ol.run .row:first-child::after,ol.run .row:first-child::before,ol.run .day::before,ol.run .decade::before{display:none}
ol.run .row>.rt{order:-2;align-self:stretch;display:flex;align-items:center;justify-content:center;writing-mode:vertical-rl;transform:rotate(180deg);font-size:.66rem;line-height:1;white-space:nowrap;color:var(--muted);font-variant-numeric:tabular-nums;background:rgba(0,0,0,.18)}
ol.run .row>.rt{position:relative;z-index:1}
ol.run .prog{position:absolute;left:var(--cw);width:var(--rw);top:0;height:0;z-index:0;pointer-events:none;background:#cfae62}
ol.run .row>.rt.dk{color:#2d2210;font-weight:700;background:none}
ol.run .row>.band{order:-1}
ol.run .row>.t{margin-left:14px;margin-right:12px}
ol.run .y{font-weight:400;font-size:.82rem;color:var(--muted);margin-left:8px}
ol.run .row>.t{padding:9px 0}
ol.run .gap{grid-template-columns:var(--rw) var(--bw) 1fr auto}
ol.run .gap{background:linear-gradient(rgba(255,255,255,.03),rgba(255,255,255,.03)) calc(var(--cw) + var(--rw) + var(--bw)) 0/calc(100% - var(--cw) - var(--dw) - var(--rw) - var(--bw)) 100% no-repeat}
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
ol.run .band.logo{background:#10233b center/contain no-repeat content-box padding-box;padding:5px 8px;box-sizing:border-box}
ol.run .band.logo.dark{background-color:#efe7d6}
@media (max-width:640px){ol.run{--cw:20px;--dw:20px;--rw:18px;--bw:78px;--pm:1.221px}ol.run .row{padding:0 calc(10px + var(--dw)) 0 var(--cw)}ol.run .row>.t{margin-left:10px;margin-right:8px}ol.run .decade,ol.run .day{padding:0 10px}}
'''
DAYJS = r'''
// Side strips: days on the right, decades on the left. Each label stays centred in the visible part of its section
(function(){const ol=document.querySelector('ol.run');if(!ol)return;const all=[];
function strip(cls,key,variants){const box=document.createElement('div');box.className=cls;ol.appendChild(box);const st={box:box,segs:[]};all.push(st);
st.build=function(){box.innerHTML='';const segs=st.segs=[];let cur=null,dec=null;for(const li of ol.children){if(li.tagName!=='LI')continue;if(li.dataset.dec){dec=li.dataset.dec;continue}
const d=key(li,dec);if(!d){cur=null;continue}if(!cur||cur.d!==d){cur={d:d,top:li.offsetTop,bot:0};segs.push(cur)}cur.bot=li.offsetTop+li.offsetHeight}
for(const s of segs){const e=document.createElement('div');e.className='dseg';e.style.top=s.top+'px';e.style.height=(s.bot-s.top)+'px';const l=document.createElement('span');l.className='dl';e.appendChild(l);box.appendChild(e);s.l=l;
for(const t of variants(s.d)){l.textContent=t;if(l.offsetHeight<=s.bot-s.top-12)break}}}}
// "Now" marker: the schedule is fixed, so the page places it from the clock (no server call); refreshed every 30 s
// Progress band: one candy-cane stripe down the runtime strip from the first item to the current minute.
// The schedule is fixed, so it's placed from the clock (no server call), refreshed every 30 s
const prog=document.createElement('div');prog.className='prog';prog.hidden=true;ol.appendChild(prog);
function mark(){const rows=[...ol.querySelectorAll('li[data-t]')],t=Date.now();prog.hidden=true;for(let i=0;i<rows.length;i++){const a=Date.parse(rows[i].dataset.t),b=rows[i+1]?Date.parse(rows[i+1].dataset.t):a+90*60000;
if(t>=a&&t<b){const f=(t-a)/(b-a),y=rows[i].offsetTop+rows[i].offsetHeight*f;prog.style.top=rows[0].offsetTop+'px';prog.style.height=(y-rows[0].offsetTop)+'px';prog.hidden=false;
rows.forEach((r,j)=>{r.classList.toggle('playing',j===i);const rt=r.querySelector('.rt');if(rt)rt.classList.toggle('dk',j<i||(j===i&&f>=.5))});break}}}
setInterval(mark,30000);
// time-of-day bar: colour for each minute of the day, interpolated between these stops (hour, colour)
const STOPS=[[0,[22,40,110]],[4.5,[29,58,148]],[6.5,[224,98,13]],[9,[240,180,41]],[13,[247,214,110]],[16.5,[232,140,45]],[18.5,[123,63,196]],[21,[45,50,145]],[24,[22,40,110]]];
function col(h){h=((h%24)+24)%24;for(let i=1;i<STOPS.length;i++)if(h<=STOPS[i][0]){const[a,ca]=STOPS[i-1],[b,cb]=STOPS[i],f=(h-a)/(b-a);return'rgb('+ca.map((v,k)=>Math.round(v+(cb[k]-v)*f)).join(',')+')'}return'rgb(22,40,110)'}
const tb=document.createElement('div');tb.className='todbar';ol.appendChild(tb);
function hourOf(ms){const d=new Date(ms+(new Date(ms).getTimezoneOffset()-420)*60000);return d.getHours()+d.getMinutes()/60}   // Pacific (UTC-7) wall clock
function buildTod(){tb.innerHTML='';const rows=[...ol.querySelectorAll('li[data-t]')];rows.forEach((r,i)=>{const a=Date.parse(r.dataset.t),b=rows[i+1]?Date.parse(rows[i+1].dataset.t):a+60*60000;
const n=Math.max(2,Math.ceil((b-a)/1800000)+1),st=[];for(let k=0;k<n;k++){const t=a+(b-a)*k/(n-1);st.push(col(hourOf(t))+' '+(100*k/(n-1)).toFixed(1)+'%')}
const e=document.createElement('div');e.style.top=r.offsetTop+'px';e.style.height=r.offsetHeight+'px';e.style.background='linear-gradient('+st.join(',')+')';tb.appendChild(e)})}
strip('days',(li)=>li.dataset.day,d=>[d,d.replace('December','Dec'),d.replace(/^(\w{3})\w*/,'$1').replace('December','Dec'),d.replace(/^(\w{3})\w*, December/,'$1')]);
strip('decs',(li,dec)=>li.classList.contains('row')?dec:null,d=>[d,d.replace(/^The /,''),d.replace(/^The (\S+).*/,'$1')]);
function place(){const vt=-ol.getBoundingClientRect().top,vb=vt+innerHeight;for(const st of all)for(const s of st.segs){const a=Math.max(s.top,vt),b=Math.min(s.bot,vb),h=s.l.offsetHeight,H=s.bot-s.top;
let c=(a<b?(a+b)/2:(s.top+s.bot)/2)-s.top-h/2;c=Math.max(6,Math.min(c,H-h-6));s.l.style.top=c+'px'}}
function build(){for(const st of all)st.build();buildTod();place();mark()}
addEventListener('scroll',place,{passive:true});addEventListener('resize',build);addEventListener('load',build);document.fonts&&document.fonts.ready.then(build);build()})();
'''
snow = idx[idx.index('<script>'):]
snow = snow[:snow.index('// Light string')] + DAYJS + '</script>\n</body>\n</html>\n'

page = f'''{head}{style}</style>
</head>
<body>
<canvas id="snow"></canvas>
<main>
  <section class="hero">
    <div class="kicker">Channel 1 · December 12 – 20</div>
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
<li class="row k-ads">{rt(48)}<span class="t">00s Marathon Preshow</span><span class="at">Fri Dec 18, 8:12 PM</span>{band(48)}</li>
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
    hh = int(mm.group(3))
    return (f'<li class="row {cls} tod-{key}" data-day="{FULL[d]}, December {day}" data-t="2026-12-{int(day):02d}T{h:02d}:{mi}:00-07:00">{rest}<span class="at"><span class="ic" title="{name}">{icon}</span>'
                  f'{hh}:{mi} {ap}</span>{bd}</li>')
page = re.sub(r'<li class="row ?([^"]*)">(.*?)<span class="at">([^<]*)</span>(<span class="band[^>]*></span>)</li>', tod, page)
legend = ''.join(f'<span class="lg tod-{k}"><span class="ic">{i}</span>{n}</span>' for _, k, i, n in PERIODS)
page = page.replace('<a class="back" href="./">', f'<div class="legend">{legend}</div>\n    <a class="back" href="./">')
open(os.path.join(ROOT, 'run.html'), 'w').write(page)
print(n80, hm(m80), n90, hm(m90), len(marathon))
