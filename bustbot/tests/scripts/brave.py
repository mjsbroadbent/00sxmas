"""Web-search candidates: text filters, year evidence, duplicates, when to stop, and list builders."""
import asyncio, datetime as dt, io, os, sys, tempfile
os.environ.update(CACHE_FILE=tempfile.mktemp(), FEEDBACK_FILE=tempfile.mktemp())
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
import sources as S
from PIL import Image
Y = dt.date.today().year
def jpg(v):
    b = io.BytesIO(); Image.new("RGB", (600, 800), (v, v, v)).save(b, "JPEG"); return b.getvalue()
LOOKS = {}                                 # grey level -> apparent age
def age(img, face): return float(LOOKS.get(Image.open(io.BytesIO(img)).getpixel((5, 5))[0] // 10 * 10, 40))
S.apparent_age = age
def res(title, v, url="https://site.com/a"): return {"title": title, "url": url, "properties": {"url": f"https://img/{v}.jpg"}}

async def main():
    s = S.Sources(None, "k", "bravekey")
    queries = []
    pages = {}
    async def bq(q): queries.append(q); return {"results": pages.get(q, [])}
    async def gb(url, limit=0): return jpg(int(url.rsplit("/", 1)[1].split(".")[0]))
    async def face(mem, j, what, strict=False): return (.5, .5, .3)
    s._brave_query, s._get_bytes, s._face = bq, gb, face
    async def noref(mem): return None
    async def ref(mem): return ["feature"]
    s._ref = noref                             # no headshot: nothing to check faces against, so no paid search
    assert await s._brave_recent(S.CastMember("No Face", born=Y - 60)) == [] and not queries, queries
    s._ref = ref
    m = S.CastMember("Jane Doe", born=Y - 60)
    LOOKS.update({10: 30, 20: 31, 30: 58})
    a, b = [q for q in dict.fromkeys([f"Jane Doe red carpet {Y}", f"Jane Doe spotted {Y}"])]
    order = None
    # first query asked (order is shuffled per person): find which, then fill pages
    await s._brave_recent(m); first, second = queries[0], queries[1]
    assert len(queries) == 2, queries          # nothing about her twice in a row: stop paying
    queries.clear()
    # results about her that only fail the date check are not "nothing": the walk back goes on
    old = [res("Jane Doe 1995 premiere", 97), res("Jane Doe at a gala", 96)]
    async def bq_old(q): queries.append(q); return {"results": old}
    s._brave_query = bq_old
    assert await s._brave_recent(m) == [] and len(queries) == 6, queries
    queries.clear(); s._brave_query = bq
    pages[first] = [res(f"Jane Doe poster {Y}", 99), res(f"Someone else {Y}", 98), res("Jane Doe 1995 premiere", 97),
                    res("Jane Doe at a gala", 96), res(f"Jane Doe gala {Y}", 10), res(f"Jane Doe again {Y}", 10),
                    res(f"Jane Doe more {Y}", 20)]
    pages[second] = [res(f"Jane Doe out and about {Y}", 30)]
    got = await s._brave_recent(m)
    assert [round(p.looks) for p in got] == [30, 31, 58], [p.looks for p in got]     # junk, no-name, old year, no year, dup all skipped
    assert queries == [first, second], queries                                       # stopped once one looked her age
    assert all(p.likely_year == Y for p in got)
    assert s._pick([(s.recent_score(m, p), p) for p in got]).looks == 58

    # peak search: year in window, decade word, no date (age model), other-era year
    queries.clear(); pages.clear()
    m2 = S.CastMember("John Roe", born=1962)
    pages["John Roe 1980s"] = [res("John Roe 1975 school photo", 40), res("John Roe in 1986", 50),
                               res("John Roe 1994 vs 2024", 41), res("John Roe portrait", 60)]
    pages["John Roe 1980s movie still"] = [res("John Roe 80s still", 70), res("John Roe now", 80)]
    LOOKS.update({50: 25, 60: 27, 70: 26, 80: 59})
    got = await s._brave_prime(m2, 1980, 1981, 1989, 1981, 1997)
    kinds = [(p.likely_year, p.era, round(p.looks)) for p in got]
    assert (1986, "", 25) in kinds and (None, "", 27) in kinds, kinds
    ok = [p for p in got if s.prime_score(m2, p, 1981, 1989) is not None]
    assert s._pick([(s.prime_score(m2, p, 1981, 1989), p) for p in got]).likely_year == 1986
    assert all(round(p.looks) != 59 for p in ok)

    # list builders keep only matched faces and stop at the limit
    async def cands(mem): return [{"year": y, "named": True, "size": 900, "page": {"_ii": {"thumburl": f"https://upload.wikimedia.org/{v}.jpg", "extmetadata": {}}}}
                                  for y, v in ((2025, 110), (2024, 120), (2023, 130), (2022, 140))]
    async def face2(mem, j, what, strict=False): return None if Image.open(io.BytesIO(j)).getpixel((5, 5))[0] // 10 * 10 == 110 else (.5, .5, .3)
    s._commons_candidates, s._face = cands, face2
    got = await s._commons_list(m, limit=2); assert [p.year for p in got] == [2024, 2023]
    assert (await s.commons_photo(m)).year == 2024
    async def tagged(mem): return [{"year": 2024, "type": "still", "path": "/150.jpg", "title": "T", "votes": 1}, {"year": 2010, "type": "still", "path": "/160.jpg", "title": "Old", "votes": 9}]
    s._tmdb_tagged = tagged
    got = await s._stills_list(m, limit=2); assert [p.from_title for p in got] == ["T"]
    print("ok")
asyncio.run(main())
