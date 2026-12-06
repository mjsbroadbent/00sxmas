import re,json,sys
from datetime import datetime,timedelta
moves=json.loads(sys.argv[1])  # [[title, after_title],...]
s=open('index.html').read()
def block(title):
    i=s.index(f'<h3>{title}'); a=s.rindex('<a class="film"',0,i); d=s.rfind('<div class="film',0,i); st=max(a,d)
    e=s.index('</a>\n',i)+5 if st==a else s.index('</div>\n</div>\n',i)+14
    return st,e
for t,after in moves:
    st,e=block(t); b=s[st:e]; s=s[:st]+s[e:]
    _,ae=block(after); s=s[:ae]+b+s[ae:]
open('index.html','w').write(s)
