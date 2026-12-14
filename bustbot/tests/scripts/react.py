import sys, os, asyncio, types, contextlib; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
os.environ.update(DISCORD_TOKEN="x", TMDB_API_KEY="x", FEEDBACK_LOG="/tmp/fl2.jsonl", DISCORD_CHANNEL_ID="1")
import bot
from sources import CastMember, Photo
bot.photo_file=lambda c,i:(None,None); bot.person_embed=lambda c,f: types.SimpleNamespace(title=c.name)
log=[]
class Msg:
    reactions=[]
    async def edit(s, **k): log.append("MSGEDIT")
class PM:
    async def delete(s): log.append("DELETE")
    async def edit(s, **k): log.append("EDIT")
    async def reply(s, *a, **k): log.append("REPLY " + a[0][:20])
    async def remove_reaction(s, *a): log.append("UNREACT")
async def fm(i): return Msg()
ch = types.SimpleNamespace(fetch_message=fm, get_partial_message=lambda i: PM(), typing=lambda: contextlib.AsyncExitStack())
b = bot.BustBot.__new__(bot.BustBot); b.shown={}; b.owner={}; b.msg_locks={}; b.get_channel=lambda i: ch
type(b).user = property(lambda s: types.SimpleNamespace(id=1))
banned=[]
class Src:
    def ban(s, c, p, slot): banned.append(slot)
    def forget(s, c): pass
    async def best_photo(s, m): return Photo(b"new", 2025, "brave")
    async def _tmdb_life(s, m): pass
    async def estimate_age(s, p): pass
    async def prime_photo(s, m): return None
b.src = Src()
class E:
    def __init__(s,n): s.name=n
    def __str__(s): return s.name
def ev(name): return types.SimpleNamespace(user_id=2, message_id=5, emoji=E(name), member=types.SimpleNamespace(display_name="u"), channel_id=9)
async def go():
    c = CastMember("Joe", photo=Photo(b"x",2024,"brave"), then=Photo(b"y",1990,"commons")); b._remember(types.SimpleNamespace(id=5),[c])
    await b.on_raw_reaction_add(ev("👍")); assert log == [] and "up" in open("/tmp/fl2.jsonl").read(); 
    await b.on_raw_reaction_add(ev("▶️")); assert log == ["EDIT", "UNREACT"] and banned == ["recent"], (log, banned)
    assert b.shown[5][0].photo.image == b"new" and b.shown[5][0].then.image == b"y"
    log.clear(); await b.on_raw_reaction_add(ev("◀️")); assert log[0].startswith("REPLY I'm out"), log
    log.clear(); await b.on_raw_reaction_add(ev("❌")); assert log == ["DELETE"] and 5 not in b.shown
    print("ok")
open("/tmp/fl2.jsonl","w").close(); asyncio.run(go())
