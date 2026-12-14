import asyncio, sys, os, tempfile
os.environ.update(CACHE_FILE=tempfile.mktemp(), FEEDBACK_FILE=tempfile.mktemp())
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
import sources
async def main():
    s = sources.Sources.__new__(sources.Sources); s._disk = {}; s._disk_dirty = False; s._disk_saved = 0.0; s._photo_cache = {}; s._disk_path = sources.Path(os.environ["CACHE_FILE"])
    async def fm(*a): return (9, "Tokyo Godfathers", 2003)
    async def tmdb(path, **kw): return {"genres": [{"id": 16}, {"id": 35}]}
    async def mi(mid): return {"title": "x"}
    async def cast(*a): raise AssertionError("cast fetched")
    s.find_movie, s.tmdb, s.movie_info, s.movie_cast = fm, tmdb, mi, cast
    m = await s.movie_with_photos("Tokyo Godfathers", with_info=True, skip_animated=True)
    assert m.animated and m.cast == [] and m.info, m
    async def cast2(*a): return []
    s.movie_cast = cast2
    m = await s.movie_with_photos("Tokyo Godfathers", with_info=True)
    assert not m.animated
    print("ok")
asyncio.run(main())
