import sys, os, asyncio, types, datetime as dt; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
now = dt.datetime.now(dt.timezone.utc)
os.environ.update(DISCORD_TOKEN="x", TMDB_API_KEY="x", DISCORD_CHANNEL_ID="111111111111111111", POLL_SECONDS="0",
                  STATE_FILE="/tmp/posted-test.json", ACTIVE_FROM=(now - dt.timedelta(hours=1)).isoformat(),
                  ACTIVE_UNTIL=(now + dt.timedelta(minutes=30)).isoformat())
import bot
from sources import Movie
f = lambda t: t.strftime("%Y%m%d%H%M%S +0000")
def prog(title, start, mins=90): return f'<programme channel="1" start="{f(start)}" stop="{f(start + dt.timedelta(minutes=mins))}"><title>{title}</title><category>Movie</category></programme>'
xml = "<tv>" + prog("Now Movie", now - dt.timedelta(minutes=2)) + prog("Old Movie", now - dt.timedelta(minutes=40), 30) \
    + prog("Soon Movie", now + dt.timedelta(minutes=5)) + prog("After Window", now + dt.timedelta(minutes=35)) \
    .replace("After Window", "After Window") + "</tv>"
xml = xml.replace(prog("After Window", now + dt.timedelta(minutes=35)), "") + ""
xml = xml[:-5] + prog("After Window", now + dt.timedelta(minutes=95)) + "</tv>" if False else xml
class Resp:
    async def __aenter__(s): return s
    async def __aexit__(s, *a): pass
    async def text(s): return xml
b = bot.BustBot.__new__(bot.BustBot)
b.posted=set(); b.warm=set(); b.prefetched={}; b.tasks=set(); b.prefetch_task=None; b.overrides={}; b.blank_warned=False; b.shown={}; b.owner={}
b.http_session = types.SimpleNamespace(get=lambda *a, **k: Resp())
polls = {"n": 0}; builds = []; sent = []
b.is_closed = lambda: polls["n"] >= 4
async def ready(): pass
b.wait_until_ready = ready
b.get_channel = lambda i: types.SimpleNamespace(name="x")
type(b).loop = property(lambda s: asyncio.get_running_loop())
async def build(p, with_info=False, auto=False):
    builds.append(p["title"])
    if p["title"] == "Now Movie" and builds.count("Now Movie") == 1: raise RuntimeError("tmdb down")
    return Movie(p["title"], 2000, 1)
b._build = build
async def sm(ch, movie, intro): sent.append(movie.title); return []
bot.send_movie = sm
class Src:
    def flush_disk(s, force=False): polls["n"] += 1
    async def prefetch_info(s, *a): return {"imdb_score": "1", "letterboxd_score": "1"}
b.src = Src()
asyncio.run(b.guide_loop())
print(builds, sent)
assert sent == ["Now Movie"], sent                      # failed once, retried, posted once
assert builds.count("Soon Movie") == 1                   # warmed once
assert "Old Movie" not in builds
# the same showing listed again with a shifted start is not a new post; a rerun days later is
t0 = dt.datetime(2026, 12, 13, 20, 0, tzinfo=dt.timezone.utc)
b.posted = {f"Lethal Weapon|{t0.isoformat()}", f"Cheers S6E12 Christmas Cheers|{t0.isoformat()}"}
k = lambda name, mins: f"{name}|{(t0 + dt.timedelta(minutes=mins)).isoformat()}"
assert b._was_posted(k("Lethal Weapon", 0)) and b._was_posted(k("Lethal Weapon", 3)) and b._was_posted(k("Lethal Weapon", -1))
assert not b._was_posted(k("Lethal Weapon", 60 * 30)) and not b._was_posted(k("Lethal Weapon 2", 3))
assert b._was_posted(k("Cheers S6E12 Christmas Cheers", 2)) and not b._was_posted(k("Cheers S6E13 Woody for Hire", 25))
print("ok")
