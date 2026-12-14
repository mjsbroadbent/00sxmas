import sys, os; sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
os.environ.update(DISCORD_TOKEN="x", TMDB_API_KEY="x", DISCORD_CHANNEL_ID="1")
import bot, datetime as dt
from sources import CastMember, Photo
Y = dt.date.today().year
def c(born, died=None, **k): return CastMember("X", born=born, died=died, photo=Photo(b"", **k))
cases = [c(Y-88, year=None, source="tmdb", looks=45.2), c(Y-88, year=None, source="brave", looks=75.0),
         c(Y-86, year=2024, source="commons", looks=45.0), c(1920, 2005, year=None, source="tmdb", looks=40.0),
         c(Y-60, year=None, source="brave", looks=None), c(Y-64, year=None, source="brave", looks=48.0)]
for m in cases: print(repr(bot.panel_label(m, m.photo, True)), "|", bot.year_label(m))
# an undated headshot is never captioned "now": nothing says when it was taken
assert bot.panel_label(cases[0], cases[0].photo, True) == "Undated · looks 45"
assert bot.year_label(cases[0]) == "Undated photo, looks about 45 · 88 today", bot.year_label(cases[0])
web = c(Y-88, year=None, source="brave", looks=62.0)
assert bot.panel_label(web, web.photo, True) == "Est. 62 · now 88"          # a web photo from a recent page
assert bot.panel_label(cases[1], cases[1].photo, True) == "Now · age 88"
assert bot.panel_label(cases[2], cases[2].photo, True) == "2024 · est. 45, age 84"
assert bot.panel_label(cases[3], cases[3].photo, True) == "Undated · looks 40"
assert bot.year_label(cases[3]) == "Undated photo, looks about 40 · died 2005", bot.year_label(cases[3])
assert "Est" not in bot.panel_label(cases[5], cases[5].photo, True)
assert "Est" not in bot.panel_label(cases[0], cases[0].photo, False)
print("ok")
