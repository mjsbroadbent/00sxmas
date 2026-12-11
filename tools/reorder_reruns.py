#!/usr/bin/env python3
"""Reorder the reruns pass by time of day: cartoons/kids in the morning, horror and
late-night items at night, everything else in between. The 80s stay before the 90s.
Rewrites ersatztv/reruns.yaml (playout only) and the row order in tools/run_rows.json.
usage: reorder_reruns.py PASS_START_ISO"""
import yaml, json, sys, os, datetime as dt, re
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
start = dt.datetime.fromisoformat(sys.argv[1] if len(sys.argv) > 1 else '2026-12-13T01:21:00')
MORNING = (6, 12)      # cartoons
NIGHT = (21, 6)        # horror / late night (wraps midnight)
PRE = 220              # average ad break + bumper before a feature, seconds
CART = set('''garfield snowman mickeycarol heman rerun23 rerun24 rerun25 rerun26 rerun27 rerun28 muppetfamily rerun01
rerun29 rerun30 rerun31 rerun32 rerun33 rerun34 ghostbusters ernest santamovie
xmaslight xmastree christy brigade rerun03 rerun04 rerun09 rerun12 rerun35 rerun13 rerun14 rerun36 rerun15
rerun16 rerun17 goof muppet nightmare rerun05 rerun07 munsters rex'''.split())
LATE = set('''xmasevil toalla dontopen sndn1 sndn2 sndn3 elves crypt darkside gremlins
jackfrost97 santaclaws sndn4 sndn5 feeders2 beast xfiles mst3kmartians mst3ksanta darkangel abraxas hardware
eyeswide rerun18 renstimpy rerun22 rerun06 rerun08 rerun19 rerun21 rerun37 rerun10 rerun20'''.split())
FIRST = {'ads90'}      # stays at the top of the 90s

y = yaml.safe_load(open(P('ersatztv/reruns.yaml')))
D = json.load(open(P('tools/run_durations.json')))
# flatten the playout into items with their pre-roll sequence
items, pre, dec = {'80s': [], '90s': []}, None, '80s'
seen90 = False
for e in y['playout']:
    if 'pre_roll' in e:
        pre = e.get('sequence') if e['pre_roll'] else None
        if pre == 'feature_bumper90': dec = '90s'
        continue
    k = e['content']
    if k.startswith('moments'):
        continue
    if k == 'ads90': dec = '90s'
    it = dict(e); it['_pre'] = pre
    items[dec].append(it)

def window(t):
    h = t.hour + t.minute / 60
    if MORNING[0] <= h < MORNING[1]: return 'cart'
    if h >= NIGHT[0] or h < NIGHT[1]: return 'late'
    return 'gen'

t = start
out = []
for dec in ('80s', '90s'):
    q = {'cart': [], 'late': [], 'gen': []}
    head = []
    for it in items[dec]:
        k = it['content']
        (head if k in FIRST else q['cart' if k in CART else 'late' if k in LATE else 'gen']).append(it)
    order = head[:]
    for it in head: t += dt.timedelta(seconds=D.get(it['content'], 0))
    last = None
    while any(q.values()):
        w = window(t)
        pref = {'cart': ['cart', 'gen', 'late'], 'late': ['late', 'gen', 'cart'], 'gen': ['gen', 'cart', 'late']}[w]
        cat = next(c for c in pref if q[c])
        it = q[cat].pop(0)
        if last and cat != last and cat in ('cart', 'late'):   # moments open each morning and night block
            order.append({'_moments': True}); t += dt.timedelta(seconds=690)
        last = cat
        order.append(it)
        k = it['content']
        t += dt.timedelta(seconds=D.get(k, 0) + (PRE if it['_pre'] and k in D else 0))
    out.append((dec, order))

# write playout
play = []
cur = 'unset'
for dec, order in out:
    mk = 'moments80' if dec == '80s' else 'moments90'
    play.append({'_comment': f"===== {'80s' if dec == '80s' else '90s'} Christmas marathon ====="})
    for it in order:
        if it.get('_moments'):
            if cur is not None: play.append({'pre_roll': False}); cur = None
            play.append({'count': 3, 'content': mk}); continue
        if it['_pre'] != cur:
            play.append({'pre_roll': True, 'sequence': it['_pre']} if it['_pre'] else {'pre_roll': False}); cur = it['_pre']
        play.append({k: v for k, v in it.items() if not k.startswith('_')})
if cur is not None: play.append({'pre_roll': False})
y['playout'] = [p for p in play if '_comment' not in p]

src = open(P('ersatztv/reruns.yaml')).read()
headtxt = src[:src.index('content:')]
headtxt = headtxt.replace("# Order: by time of day for the timed final pass (tools/reorder_reruns.py): cartoons in the\n# morning, horror and late-night items at night, films and sitcoms in between.\n", "")
body = yaml.safe_dump({k: y[k] for k in ('content', 'sequence', 'playout')}, sort_keys=False, allow_unicode=True, width=10000)
open(P('ersatztv/reruns.yaml'), 'w').write(headtxt + "# Order: by time of day for the timed final pass (tools/reorder_reruns.py): cartoons in the\n# morning, horror and late-night items at night, films and sitcoms in between.\n" + re.sub(r"^(\s*-?\s*)search: null$", r"\1search:", body, flags=re.M))

rows = json.load(open(P('tools/run_rows.json')))
for dec, order in out:
    by = {r['key']: r for r in rows[dec] if 'key' in r}
    new = []
    for it in order:
        if it.get('_moments'): new.append({'moments': 3})
        elif it['content'] in by: new.append(by[it['content']])
    rows[dec] = new
json.dump(rows, open(P('tools/run_rows.json'), 'w'), ensure_ascii=False, indent=0)
print('estimated end', t)
