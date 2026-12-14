"""Candidate scoring: the latest photo for "now", the right era for "peak"."""
import asyncio, datetime as dt, os, sys, tempfile
os.environ.update(CACHE_FILE=tempfile.mktemp(), FEEDBACK_FILE=tempfile.mktemp())
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
import sources as S
Y = dt.date.today().year
s = S.Sources(None, "k", "bravekey")
n = [0]
def ph(source, year=None, likely=None, era="", looks=None, match=0.5, px=600, title=""):
    n[0] += 1
    return S.Photo(b"img%d" % n[0], year, source, likely_year=likely, era=era, looks=looks, match=match, px=px,
                   face=(.5, .5, .3), from_title=title)
best = lambda m, ps, f: max((x for x in ((f(m, p), i) for i, p in enumerate(ps)) if x[0] is not None))[1]

# ---- recent, living, age 66
m = S.CastMember("A B", born=Y - 66)
r = lambda m, p: s.recent_score(m, p)
c2020, web_now, web_old, head, still = ph("commons", 2020, looks=58), ph("brave", likely=Y, looks=60), \
    ph("brave", looks=30), ph("tmdb", looks=40), ph("tmdb_still", Y - 1, looks=62)
assert r(m, web_old) is None                                   # looks 36 years too young: dropped
assert best(m, [c2020, web_now, head], r) == 1                 # a web photo from this year beats Commons 2020
assert best(m, [ph("commons", Y, looks=60), web_now], r) == 0  # a dated photo from this year beats "likely"
assert best(m, [c2020, head], r) == 0
assert best(m, [still, ph("commons", Y - 1, looks=62)], r) == 1   # real-life photo over a film still, same year
assert best(m, [head, ph("commons", 2012, looks=52)], r) == 1     # nothing recent: the later-looking one
# two undated web photos: the older-looking one is the later one, however sharp and well-matched the other is
assert best(m, [ph("brave", looks=46, match=0.9, px=800), ph("brave", looks=60, match=0.35, px=420)], r) == 1
assert best(m, [ph("brave", likely=Y, looks=44, match=0.9, px=800), ph("brave", looks=61, match=0.35)], r) == 1  # a throwback in a new article
y = S.CastMember("E F", born=Y - 50)
assert r(y, ph("brave", looks=29)) is None and r(y, ph("brave", looks=38)) is not None   # under 60: 20+ years too young is out
# ---- recent, died 1995 aged 70: as late as possible
d = S.CastMember("C D", born=1925, died=1995)
assert best(d, [ph("commons", 1960, looks=36), ph("commons", 1988, looks=60), ph("tmdb", looks=45)], r) == 1
assert best(d, [ph("tmdb", looks=45), ph("brave", looks=66)], r) == 1

# ---- peak, born 1962 (decade 1980s: 1981-1989)
m = S.CastMember("E F", born=1962)
decade, lo, hi = S.prime_window(1962, None); assert (decade, lo, hi) == (1980, 1981, 1989)
p = lambda m, x: s.prime_score(m, x, lo, hi)
assert p(m, ph("brave", likely=1978)) is None                  # age 16
assert p(m, ph("brave", likely=1985, looks=12)) is None        # looks like a child
assert p(m, ph("brave", looks=29)) is not None                 # undated but looks the part
assert p(m, ph("brave", looks=55)) is None and p(m, ph("brave")) is None
young = S.CastMember("G H", born=Y - 45)
assert s.prime_score(young, ph("brave", looks=36), Y - 25, Y - 16) is None   # a current photo, not their peak
order = [ph("commons", 1986, looks=25), ph("commons", 1993, looks=30), ph("brave", era="1980s", looks=26),
         ph("brave", looks=28), ph("tmdb_still", 2010, looks=47, title="Late Movie")]
scores = [p(m, x) for x in order]
assert scores == sorted(scores, reverse=True), scores         # decade > early 30s... > frame from a late movie
assert p(m, ph("brave", likely=1986, looks=58)) < p(m, ph("brave", looks=28))   # "1986" but looks 58: mislabelled

# ---- flows
async def flows():
    calls = []
    async def commons(mem, lo=None, hi=None, target=None, limit=1):
        calls.append(("commons", lo, hi)); mem.born = mem.born or Y - 66
        return [ph("commons", 2021, looks=57)] if lo is None else []
    async def stills(mem, lo=None, hi=None, target=None, limit=1): return []
    async def brave(mem): calls.append("brave"); return [ph("brave", likely=Y, looks=61)]
    async def life(mem): pass
    async def head(mem): return ph("tmdb", looks=40)
    s._commons_list, s._stills_list, s._brave_recent, s._tmdb_life, s.tmdb_photo = commons, stills, brave, life, head
    a = S.CastMember("A B", tmdb_id=1)
    got = await s.best_photo(a); assert got.source == "brave" and "brave" in calls, got
    assert await s.best_photo(a) is got                         # cached
    # a fresh dated Commons photo: no web search
    async def commons2(mem, lo=None, hi=None, target=None, limit=1):
        mem.born = Y - 66; return [ph("commons", Y, looks=60)]
    s._commons_list = commons2; calls.clear()
    got = await s.best_photo(S.CastMember("A B", tmdb_id=2)); assert got.source == "commons" and "brave" not in calls
    # nothing recent anywhere: headshot
    async def none(*a, **k): return []
    s._commons_list = s._brave_recent = none
    got = await s.best_photo(S.CastMember("A B", tmdb_id=3, born=Y - 66)); assert got.source == "tmdb"
    # Commons down: result isn't cached
    async def boom(*a, **k): raise RuntimeError("throttled")
    s._commons_list = boom
    got = await s.best_photo(S.CastMember("A B", tmdb_id=4, born=Y - 66)); assert got.source == "tmdb" and "4" not in s._photo_cache

    # peak: Commons has only an early-30s photo, so the web is searched and its in-decade find wins
    async def pc(mem, lo=None, hi=None, target=None, limit=1): return [ph("commons", 1994, looks=31)]
    bq = []
    async def bp(mem, decade, lo, hi, lo2, hi2): bq.append(decade); return [ph("brave", likely=1985, looks=24)]
    async def frame(mem, mid, title, year): return ph("tmdb_still", year, looks=48, title=title)
    s._commons_list, s._brave_prime, s.movie_frame_photo = pc, bp, frame
    e = S.CastMember("E F", tmdb_id=5, born=1962)
    got = await s.prime_photo(e, (9, "Late Movie", 2010)); assert got.likely_year == 1985 and bq == [1980], (got, bq)
    # nothing but the movie itself
    s._commons_list = none
    async def bp0(mem, decade, lo, hi, lo2, hi2): bq.append(decade); return []
    s._brave_prime = bp0; bq.clear()
    got = await s.prime_photo(S.CastMember("E F", tmdb_id=6, born=1962), (9, "Late Movie", 2010))
    assert got.from_title == "Late Movie" and bq == [1980, 1990], (got, bq)
    # cached "nothing" + a movie later: the frame fills in
    got = await s.prime_photo(S.CastMember("E F", tmdb_id=7, born=1962)); assert got is None
    got = await s.prime_photo(S.CastMember("E F", tmdb_id=7, born=1962), (9, "Late Movie", 2010)); assert got.from_title
    # same image can't be both
    same = ph("brave", likely=Y, looks=60)
    async def b1(mem): return same
    async def p1(mem, movie=None): return S.Photo(same.image, None, "brave")
    async def est(pp): pass
    s.best_photo, s.prime_photo, s.estimate_age = b1, p1, est
    x = S.CastMember("A B", tmdb_id=8, born=1960); await s.fill(x); assert x.photo is same and x.then is None
asyncio.run(flows())
# died at 38: an undated photo looking 33 is a fine peak photo (nothing later exists to confuse it with)
g = S.CastMember("G S", born=1955, died=1993)
assert s.prime_score(g, ph("brave", looks=33), 1980, 1989) is not None
assert s.prime_score(S.CastMember("H I", born=Y - 70), ph("brave", looks=58), Y - 50, Y - 41) is None
# ---- the pair is as far apart as the photos allow
o = S.CastMember("J K", born=Y - 72)
head, other = ph("tmdb", looks=30), ph("brave", likely=Y - 30, looks=44)
o.photo, o.then = head, other; s._arrange(o, []); assert o.photo is other and o.then is head and other.peak   # headshot is the younger one
o.photo, o.then = ph("tmdb", looks=50), ph("brave", looks=28); keep = (o.photo, o.then); s._arrange(o, []); assert (o.photo, o.then) == keep
web, t30 = ph("brave", looks=25), ph("brave", looks=30)
o.photo, o.then = web, t30; s._arrange(o, [ph("brave", looks=60)]); assert o.photo is web and o.then is t30      # a web "recent" pick and a peak pick stay
# nothing recent and no peak: oldest found goes right, youngest adult goes left; minors never
kid, mid, old = ph("brave", looks=14), ph("brave", looks=45), ph("brave", looks=58)
o.photo, o.then = ph("tmdb", looks=47), None; s._arrange(o, [kid, mid, old]); assert o.photo is old and o.then is mid, (o.photo.looks, o.then and o.then.looks)
o.photo, o.then = ph("commons", Y - 1, looks=66), None; s._arrange(o, [mid, kid]); assert o.then is mid and o.photo.year == Y - 1   # dated recent stays, peak filled
solo = ph("tmdb", looks=40); o.photo, o.then = solo, None; s._arrange(o, [ph("brave", looks=38)]); assert o.photo is solo and o.then is None   # too close to be a pair
print("ok")
