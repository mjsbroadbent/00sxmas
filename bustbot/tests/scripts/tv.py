import asyncio, sys, os, tempfile, types, datetime as dt
os.environ.update(CACHE_FILE=tempfile.mktemp(), FEEDBACK_FILE=tempfile.mktemp(), DISCORD_TOKEN="x", TMDB_API_KEY="x", DISCORD_CHANNEL_ID="111111111111111111")
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
import sources as S, bot
xml = '''<tv><programme start="20261214010000 +0000" stop="20261214012400 +0000" channel="1"><title>Tales from the Crypt</title><sub-title>And All Through the House</sub-title><category>Series</category><episode-num system="onscreen">S01E02</episode-num><episode-num system="xmltv_ns">0.1.0/1</episode-num></programme>
<programme start="20261214012400 +0000" stop="20261214012430 +0000" channel="1"><title>Xmas Ephemera</title><category>Series</category><episode-num system="onscreen">S00E05</episode-num></programme>
<programme start="20261214013000 +0000" stop="20261214030000 +0000" channel="1"><title>Elf</title><category>Movie</category><date>2003</date></programme>
<programme start="20261214030000 +0000" stop="20261214033000 +0000" channel="1"><title>Friends</title><episode-num system="xmltv_ns">0.9.0/1</episode-num></programme></tv>'''
g = bot.parse_guide(xml)
print([(p["title"], p["is_tv"], p["is_movie"], p["season"], p["episode"], bot.BustBot._tv_ok(p)) for p in g])
assert [bot.BustBot._tv_ok(p) for p in g] == [True, False, False, True] and (g[3]["season"], g[3]["episode"]) == (1, 10)
assert bot.BustBot._prefetch_key(g[0]) == "tales from the crypt|1|2" and bot.BustBot._prefetch_key(g[2]) == "elf"
async def main():
    s = S.Sources(None, "k", None); calls = []
    async def tmdb(path, **kw):
        calls.append(path)
        if path == "/search/tv":
            return {"results": [{"id": 1, "name": "Tales from the Cryptkeeper", "vote_count": 900},
                                {"id": 4607, "name": "Tales from the Crypt", "vote_count": 500, "first_air_date": "1989-06-10"}]} if "Crypt" in kw["query"] else {"results": [{"id": 9, "name": "Xmas Something"}]}
        if path == "/tv/4607":
            return {"name": "Tales from the Crypt", "first_air_date": "1989-06-10", "last_air_date": "1996-07-19", "status": "Ended",
                    "created_by": [{"id": 5, "name": "William Gaines"}], "networks": [{"name": "HBO"}], "number_of_seasons": 7, "number_of_episodes": 93,
                    "production_countries": [{"name": "United States of America"}], "genres": [{"id": 9648}],
                    "external_ids": {"imdb_id": "tt0096708", "wikidata_id": "Q1"},
                    "aggregate_credits": {"cast": [{"id": 7, "name": "John Kassir", "order": 0}]}}
        return {"name": "And All Through the House", "air_date": "1989-06-10", "crew": [{"id": 8, "name": "Robert Zemeckis", "job": "Director", "department": "Directing"}, {"id": 9, "name": "Fred Dekker", "job": "Teleplay", "department": "Writing"}],
                "guest_stars": [{"id": 10, "name": "Mary Ellen Trainor", "order": 1}, {"id": 11, "name": "Larry Drake", "order": 2}]}
    n = {"imdb": 0, "wiki": 0}
    async def imdb(i): n["imdb"] += 1; return "8.0"
    async def wiki(q, t, y, kind="film"): n["wiki"] += 1; return "https://en.wikipedia.org/wiki/Tales_from_the_Crypt_%28TV_series%29"
    s.tmdb, s._imdb_score, s._wikipedia_url = tmdb, imdb, wiki
    i = await s.tv_info("Tales from the Crypt", 1, 2)
    assert i["tmdb_id"] == 4607 and i["episode"]["directors"][0]["name"] == "Robert Zemeckis"
    await s.tv_info("Tales from the Crypt", 1, 3); assert n == {"imdb": 1, "wiki": 1}, n      # show-level reuse
    c0 = len(calls); await s.tv_info("Tales from the Crypt", 1, 2); assert len(calls) == c0 + 1   # cached: search only
    assert await s.tv_info("Xmas Ephemera", 0, 5) == {}
    e = bot.tv_embed(i); print(e.title, "|", e.description)
    for f in e.fields: print("##", f.name, "|", f.value[:110])
    # post
    sent = []
    b = bot.BustBot.__new__(bot.BustBot); b.posted = set(); b.src = s
    async def send(content=None, embed=None): sent.append(content)
    await b._post_tv(types.SimpleNamespace(send=send), g[0], "k"); print(sent)
    assert "k" in b.posted and sent[0] == "📺 Now playing: **Tales from the Crypt** · S1E2 “And All Through the House”"
    print("ok")
bot.STATE_FILE = __import__("pathlib").Path("/tmp/posted-tv.json")
asyncio.run(main())
