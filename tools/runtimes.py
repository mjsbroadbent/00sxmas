import re,json
from datetime import datetime,timedelta
F=json.load(open('tools/durations.json'))
s=open('index.html').read()
L=s.index('id="lineup"')
whens=[m for m in re.finditer(r'<span class="when"><b>\w+</b> [^<]+</span>',s) if m.start()>L]
starts=[max(s.rfind('<a class="film"',0,m.start()),s.rfind('<div class="film',0,m.start())) for m in whens]
t=datetime(2026,12,18,22,0); times=[]; durs=[]; bi=0; BUMP=[26.037,10.027,10.027,10.027,10.027,10.027]
for k,st in enumerate(starts):
    dd=re.match(r'<div class="film interlude" data-dur="([\d.]+)"',s[st:])
    if dd: d=float(dd.group(1))
    else:
        title=re.search(r'<h3>([^<]+)',s[st:]).group(1).strip()
        d=F[max((x for x in F if title==x or title.startswith(x+' ') or title.startswith(x+':')),key=len)]
    if s.startswith('<a class="film"',st): d=d+BUMP[bi%len(BUMP)]/60; bi+=1
    times.append(t); durs.append(d); t+=timedelta(minutes=d)
# rewrite runtimes (back to front)
for st,d in sorted(zip(starts,durs),key=lambda x:-x[0]):
    seg_end=s.find('</h3>',st)
    m=re.compile(r'(<div class="meta"><span>\d{4}</span><span>)(\d+)( min</span>)').match(s,s.find('<div class="meta">',seg_end)) if s.find('<div class="meta">',seg_end)-seg_end<40 else None
    if m: s=s[:m.start(2)]+str(round(d))+s[m.end(2):]
it=iter(times)
def rep(m):
    if m.start()<L: return m.group(0)
    d=next(it); return f'<span class="when"><b>{d.strftime("%a")}</b> {d.strftime("%-I:%M %p")}</span>'
s=re.sub(r'<span class="when"><b>\w+</b> [^<]+</span>',rep,s)
s=re.sub(r'until Elf ends on Sunday, December 20 at [0-9:]+ [AP]M',f'until Elf ends on Sunday, December 20 at {t.strftime("%-I:%M %p")}',s)
s=re.sub(r"new Date\('2026-12-20T[0-9:]+-07:00'\)",f"new Date('2026-12-20T{t.strftime('%H:%M')}:00-07:00')",s)
open('index.html','w').write(s)
json.dump({'times':[d.strftime('%a %-I:%M %p') for d in times],'durs':durs},open('tools/rt.json','w'))
print('end',t)
