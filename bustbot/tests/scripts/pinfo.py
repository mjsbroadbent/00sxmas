import asyncio, sys, os, tempfile
os.environ.update(CACHE_FILE=tempfile.mktemp(), FEEDBACK_FILE=tempfile.mktemp(), DISCORD_TOKEN="x", DISCORD_CHANNEL_ID="1", TMDB_API_KEY="x")
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
import sources, bot
def snak(v): return {"mainsnak": {"datavalue": {"value": v}}}
def item(q, **qual):
    c = snak({"id": q}); c["qualifiers"] = {p: [{"datavalue": {"value": ({"id": v} if isinstance(v, str) else {"time": f"+{v}-00-00T00:00:00Z"})}}] for p, v in qual.items()}
    return c
async def main():
    s = sources.Sources.__new__(sources.Sources)
    s._disk = {}; s._disk_dirty = False; s._disk_saved = 0.0; s._disk_path = sources.Path(os.environ["CACHE_FILE"])
    async def tmdb(path, **kw):
        if path == "/person/5":
            return {"name": "Zooey Deschanel", "birthday": "1980-01-17", "place_of_birth": "Los Angeles, California, USA",
                    "biography": "Zooey is an actress. She sings.", "external_ids": {"imdb_id": "nm0221046", "wikidata_id": "Q1"},
                    "combined_credits": {"cast": [
                        {"id": 10719, "media_type": "movie", "title": "Elf", "release_date": "2003-10-09", "character": "Jovie", "vote_count": 4000, "order": 2},
                        {"id": 786, "media_type": "movie", "title": "Almost Famous", "release_date": "2000-09-15", "character": "Anita Miller", "vote_count": 3000, "order": 5},
                        {"id": 19913, "media_type": "movie", "title": "(500) Days of Summer", "release_date": "2009-07-17", "character": "Summer Finn", "vote_count": 9000, "order": 1},
                        {"id": 1, "media_type": "tv", "name": "New Girl", "first_air_date": "2011-09-20", "character": "Jess Day", "vote_count": 2500, "episode_count": 146},
                        {"id": 2, "media_type": "tv", "name": "Late Show", "first_air_date": "2015-01-01", "character": "Self", "vote_count": 9999, "genre_ids": [10767]},
                        {"id": 3, "media_type": "movie", "title": "Trolls", "release_date": "2016-01-01", "character": "Bridget (voice)", "vote_count": 3500, "order": 4},
                    ]}}
        rev = {10719: 220_000_000, 786: 47_000_000, 19913: 60_000_000, 3: 346_000_000}
        return {"revenue": rev.get(int(path.split("/")[2]), 0)}
    s.tmdb = tmdb
    async def gj(url, params=None, headers=None):
        if "summary" in url:
            return {"extract": "Zooey Claire Deschanel is an American actress and singer. She made her film debut in Mumford. Third. Fourth."}
        if params.get("props") == "labels":
            names = {"Q10": "Primetime Emmy Award for Outstanding Lead Actress in a Comedy Series", "Q11": "Golden Globe Award for Best Actress – Television Series Musical or Comedy",
                     "Q20": "Jacob Pechenik", "Q21": "Ben Gibbard", "Q22": "Jonathan Scott", "Q30": "actor", "Q31": "singer", "Q40": "New Girl"}
            return {"entities": {q: {"labels": {"en": {"value": names[q]}}} for q in params["ids"].split("|") if q in names}}
        return {"entities": {"Q1": {"sitelinks": {"enwiki": {"title": "Zooey Deschanel"}}, "claims": {
            "P1411": [item("Q10", P585=2012, P1686="Q40"), item("Q11", P585=2012, P1686="Q40")],
            "P26": [item("Q21", P580=2009, P582=2012), item("Q20", P580=2015, P582=2020)],
            "P451": [item("Q22", P580=2019)], "P106": [snak({"id": "Q30"}), snak({"id": "Q31"})],
            "P40": [snak({"id": "Q50"}), snak({"id": "Q51"})]}}}}
    s._get_json = gj
    i = await s.person_info(sources.CastMember("Zooey Deschanel", tmdb_id=5))
    import json; print(json.dumps({k: v for k, v in i.items() if k != "known_for"}, indent=0)[:1500])
    assert i["breakout"]["title"] == "Elf", i["breakout"]
    assert i["top_grossing"]["title"] == "Trolls"
    assert i["shows"] == 1 and i["noms"] == 2 and i["children"] == 2
    e = bot.person_info_embed(i)
    for f in e.fields: print(f"## {f.name}\n{f.value}")
    print(e.description)
    assert "personinfo:5" in s._disk
asyncio.run(main())
