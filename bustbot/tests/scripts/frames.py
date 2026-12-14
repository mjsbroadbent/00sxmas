import asyncio, sys, os, tempfile, io
os.environ.update(CACHE_FILE=tempfile.mktemp(), FEEDBACK_FILE=tempfile.mktemp())
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
import sources
from PIL import Image
def jpg(c):
    b = io.BytesIO(); Image.new("RGB", (1280, 720), c).save(b, "JPEG"); return b.getvalue()
async def main():
    s = sources.Sources(None, "k", None)
    calls = {"img": 0, "dl": 0}
    async def tmdb(path, **kw):
        calls["img"] += 1
        return {"backdrops": [{"file_path": "/a.jpg", "vote_count": 1}, {"file_path": "/t.jpg", "iso_639_1": "en"}, {"file_path": "/b.jpg"}]}
    async def gb(url, limit=0):
        calls["dl"] += 1; return jpg("red" if "a.jpg" in url else "blue")
    async def face(m, j, what, strict=False):
        assert strict
        return (0.5, 0.5, 0.3) if m.name == "B" and Image.open(io.BytesIO(j)).getpixel((5, 5))[2] > 200 else None
    async def best(m): return sources.Photo(jpg("white"), 2024, "brave")
    async def life(m): pass
    async def none(*a, **k): return []
    async def est(p): pass
    s._commons_list = s._stills_list = s._brave_prime = none
    s.tmdb, s._get_bytes, s._face, s.best_photo, s._tmdb_life, s.estimate_age = tmdb, gb, face, best, life, est
    a, b = sources.CastMember("A", born=1960), sources.CastMember("B", born=1962)
    await asyncio.gather(s.fill(a, (5, "SNDN2", 1987)), s.fill(b, (5, "SNDN2", 1987)))
    assert a.then is None and b.then and b.then.from_title == "SNDN2" and b.then.year == 1987
    assert calls == {"img": 1, "dl": 2}, calls
    kid = sources.CastMember("B", tmdb_id=99, born=1975); await s.fill(kid, (5, "SNDN2", 1987)); assert kid.then is None
    print("ok")
asyncio.run(main())
