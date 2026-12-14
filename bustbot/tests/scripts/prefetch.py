import asyncio, sys, time, tempfile, os
os.environ["CACHE_FILE"]=tempfile.mktemp(); os.environ["FEEDBACK_FILE"]=tempfile.mktemp()
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
import sources
async def main():
    s = sources.Sources.__new__(sources.Sources)
    s._disk={}; s._disk_dirty=False; s._disk_saved=0.0; s._photo_cache={}; s._disk_path=sources.Path(os.environ["CACHE_FILE"])
    calls=[]
    scores=[{"imdb_score":None,"letterboxd_score":"3.5"},{"imdb_score":"7.0","letterboxd_score":None}]
    async def mi(tid, known_wiki=None):
        calls.append(tid); return {"title":"Elf", **scores[len(calls)-1]} if len(calls)<=2 else {}
    s._movie_info=mi
    a=await s.movie_info(1); b=await s.movie_info(1); c=await s.movie_info(1)
    print(a, b, c, calls)
    assert b["imdb_score"]=="7.0" and b["letterboxd_score"]=="3.5"
    assert c["imdb_score"]=="7.0"   # cached, no 3rd call
    assert calls==[1,1]
    async def fm(*a): return (1,"Elf",2003)
    s.find_movie=fm
    async def cast(mid,top): return []
    s.movie_cast=cast
    m=await s.movie_with_photos("Elf"); assert m.info=={}, m.info
    m=await s.movie_with_photos("Elf", with_info=True); assert m.info["imdb_score"]=="7.0"
    print("ok")
asyncio.run(main())
