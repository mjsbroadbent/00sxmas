#!/usr/bin/env python3
"""Build ersatztv/channel1.yaml: one sequential schedule for channel 1 that runs
   1. the tail of the 80s/90s reruns loop, from the reset until the timed final run,
   2. a Yule log pad until PASS_START (time of day),
   3. one full timed pass of the reruns (80s then 90s), ending just before 8:12 PM on Dec 18,
   4. the 00s marathon (marathon.yaml playout, keys prefixed m_).
Also simulates the playout from file runtimes (tools/run_durations.json) and writes each
rerun's start time into tools/run_rows.json for run.html.

usage: build_channel1.py RESET_ISO [PASS_START_ISO]   (local Pacific times)"""
import yaml, json, re, sys, os, copy, datetime as dt
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
reset = dt.datetime.fromisoformat(sys.argv[1])
pass_start = dt.datetime.fromisoformat(sys.argv[2] if len(sys.argv) > 2 else '2026-12-13T01:21:00')
MARGIN = dt.timedelta(minutes=45)          # tail must end at least this long before the pass starts
PRESHOW = dt.datetime(2026, 12, 18, 20, 12)

R = yaml.safe_load(open(P('ersatztv/reruns.yaml')))
M = yaml.safe_load(open(P('ersatztv/marathon.yaml')))
D = json.load(open(P('tools/run_durations.json')))   # key or "SxE" (Xmas Reruns) -> seconds

# ---------- simulation ----------
def pools(doc):
    out = {}
    for c in doc['content']:
        q = c.get('query', '')
        if 'Xmas Reruns' in q and c['key'].startswith(('adbreak', 'moments', 'bumper')):
            s = int(re.search(r'season_number:(\d+)', q).group(1))
            out[c['key']] = [f'{s}x{n}' for n in map(int, re.findall(r'episode_number:(\d+)', q)) if f'{s}x{n}' in D]
    return out
POOL = pools(R)
SEQ = {s['key']: s['items'] for s in R['sequence']}

def simulate(entries, t, state, log=None, stop_at_marathon=True):
    pre = None
    for e in entries:
        if e.get('_marathon') and stop_at_marathon:
            break
        if 'pre_roll' in e:
            pre = e.get('sequence') if e['pre_roll'] else None
            continue
        if 'pad_until' in e:
            hh, mm = map(int, e['pad_until'].split(':'))
            target = t.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if target < t:
                if str(e.get('tomorrow')) != 'true':
                    raise SystemExit(f'pad {e["pad_until"]} reached late at {t}')
                target += dt.timedelta(days=1)
            if log is not None: log.append(('pad', e['pad_until'], t, target))
            t = target
            continue
        k = e['content']
        t0 = t
        for _ in range(e.get('count', 1)):
            if k in POOL:
                x = POOL[k][state.get(k, 0) % len(POOL[k])]; state[k] = state.get(k, 0) + 1
                t += dt.timedelta(seconds=D[x]); continue
            if k not in D:
                continue                                   # empty search: ErsatzTV skips it
            if pre:
                for it in SEQ[pre]:
                    c = it['content']; x = POOL[c][state.get(c, 0) % len(POOL[c])]; state[c] = state.get(c, 0) + 1
                    t += dt.timedelta(seconds=D[x])
            if log is not None: log.append(('item', k, t))
            t += dt.timedelta(seconds=D[k])
        if k in POOL and log is not None: log.append(('block', k, t0, t))
    return t

# ---------- choose the tail ----------
play = R['playout']
idx = [i for i, e in enumerate(play) if 'content' in e]
def tail_from(i):
    pre = None
    for e in play[:i]:
        if 'pre_roll' in e: pre = e
    head = [copy.deepcopy(pre)] if pre else []
    return head + copy.deepcopy(play[i:])
best = None
for i in idx:                              # earliest start (longest tail) that still ends in time
    end = simulate(tail_from(i), reset, {})
    if end <= pass_start - MARGIN:
        best = i; break
tail = tail_from(best)
pad = [{'pre_roll': False},
       {'pad_until': pass_start.strftime('%H:%M'), 'tomorrow': 'true', 'content': 'yulelog',
        'trim': True, 'custom_title': 'WPIX Yule Log'}]
full = copy.deepcopy(play)

# ---------- marathon part (keys prefixed) ----------
ren = lambda k: k if k == 'yulelog' else 'm_' + k
mcontent = [dict(c, key=ren(c['key'])) for c in M['content'] if c['key'] != 'yulelog']
mseq = [{'key': 'm_' + s['key'], 'items': [dict(it, content=ren(it['content'])) for it in s['items']]} for s in M['sequence']]
mplay = []
for e in M['playout']:
    e = dict(e)
    if 'content' in e: e['content'] = ren(e['content'])
    if e.get('sequence'): e['sequence'] = 'm_' + e['sequence']
    mplay.append(e)

# ---------- simulate the whole thing ----------
state, log = {}, []
t = simulate(tail, reset, state)
tail_end = t
t = simulate(pad + full, t, state, log)
pass_end = t
print('PASS_TOTAL', (pass_end - pass_start).total_seconds())
if os.environ.get('PLAN_ONLY'): sys.exit(0)
assert pass_end <= PRESHOW - dt.timedelta(minutes=3), f'final pass ends too late: {pass_end}'
starts = {}
for x in log:
    if x[0] == 'item': starts.setdefault(x[1], x[2].strftime('%Y-%m-%dT%H:%M:%S'))
blocks = [x for x in log if x[0] == 'block' and x[1].startswith('moments')]   # Christmas moments blocks, in order
rows = json.load(open(P('tools/run_rows.json')))
bi = 0
for dec in rows:
    for r in rows[dec]:
        if 'key' in r: r['start'] = starts.get(r['key'])
        elif 'moments' in r and bi < len(blocks):
            r['start'] = blocks[bi][2].strftime('%Y-%m-%dT%H:%M:%S')
            r['mins'] = round((blocks[bi][3] - blocks[bi][2]).total_seconds() / 60)
            bi += 1
json.dump(rows, open(P('tools/run_rows.json'), 'w'), ensure_ascii=False, indent=0)

# ---------- write yaml ----------
doc = {'content': R['content'] + mcontent, 'sequence': R['sequence'] + mseq,
       'playout': tail + pad + full + [{'pre_roll': False}] + mplay}
hdr = (f"# Channel 1 - generated by tools/build_channel1.py for a reset at {reset:%a %b %d %I:%M %p}.\n"
       f"# 1) reruns loop from '{play[best]['content']}' (ends ~{tail_end:%a %b %d %I:%M %p})\n"
       f"# 2) Yule log until {pass_start:%a %b %d %I:%M %p}\n"
       f"# 3) final timed reruns pass, ends ~{pass_end:%a %b %d %I:%M %p} (Yule log until the 8:12 PM pre-show)\n"
       f"# 4) the 00s marathon (from marathon.yaml, keys prefixed m_)\n"
       f"# Reset ch1 no later than {reset + (pass_start - tail_end) - dt.timedelta(minutes=10):%a %b %d %I:%M %p}, or rebuild with a new reset time.\n")
body = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=10000)
body = re.sub(r"pad_until: '?(\d\d:\d\d)'?$", r"pad_until: '\1'", body, flags=re.M)   # 01:21 unquoted is a YAML 1.1 number
body = re.sub(r"^(\s*-?\s*)search: null$", r"\1search:", body, flags=re.M)   # ErsatzTV rejects 'search: null' (reads it as the string "null"); it needs a bare 'search:'
open(P('ersatztv/channel1.yaml'), 'w').write(hdr + body)
chk = yaml.safe_load(open(P('ersatztv/channel1.yaml')))
assert all(isinstance(e['pad_until'], str) for e in chk['playout'] if 'pad_until' in e)
print('tail from', play[best]['content'], '| tail ends', tail_end, '| pass', pass_start, '->', pass_end)
