"""00s Xmas bust bot.

* Watches the ErsatzTV XMLTV guide. When a movie starts, posts its top-billed cast with the most
  recent photo it can find of each person, plus the year the photo was taken when that is known.
* @mention it with an actor's name and it replies with that person's most recent photo.
  "@bot movie Elf" runs the movie post on demand (handy for testing).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import io
import json
import logging
import os
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import aiohttp
import discord

from sources import CastMember, Movie, Photo, Sources, side_by_side, stamp_jpeg, title_key

log = logging.getLogger("bustbot")


def env(name: str, default: str | None = None, required: bool = False) -> str | None:
    v = os.environ.get(name, default)
    if required and not v:
        raise SystemExit(f"Missing required setting {name}. See bustbot/README.md.")
    return v


DISCORD_TOKEN = env("DISCORD_TOKEN", required=True)
TMDB_KEY = env("TMDB_API_KEY", required=True)
BRAVE_KEY = env("BRAVE_API_KEY")
# Accepts a bare ID or a pasted channel link (https://discord.com/channels/<server>/<channel>).
_chan = re.findall(r"\d{15,}", env("DISCORD_CHANNEL_ID", "") or "")
CHANNEL_ID = int(_chan[-1]) if _chan else 0
# Movie-start posts can go to their own channel; defaults to DISCORD_CHANNEL_ID.
_mchan = re.findall(r"\d{15,}", env("MARATHON_CHANNEL_ID", "") or "")
MARATHON_CHANNEL_ID = int(_mchan[-1]) if _mchan else CHANNEL_ID
XMLTV_URL = env("XMLTV_URL", "http://localhost:8409/iptv/xmltv.xml")
GUIDE_CHANNEL = env("GUIDE_CHANNEL", "")          # XMLTV channel id; blank = any channel
POLL_SECONDS = int(env("POLL_SECONDS", "20"))
LATE_LIMIT_MIN = int(env("LATE_LIMIT_MINUTES", "15"))  # don't post for movies already this far in
TOP_N = int(env("TOP_N", "6"))
MIN_PHOTO_YEAR = int(env("MIN_PHOTO_YEAR", "2020"))
STATE_FILE = Path(env("STATE_FILE", "/data/posted.json"))
OVERRIDES_FILE = Path(env("OVERRIDES_FILE", "/app/overrides.json"))
# Movie-start posts only happen inside this window, so rehearsals and test playouts stay quiet.
# Tags work any time. Defaults cover the 2026 marathon (Vancouver time, UTC-7).
ACTIVE_FROM = dt.datetime.fromisoformat(env("ACTIVE_FROM", "2026-12-12T22:55:00-07:00"))
ACTIVE_UNTIL = dt.datetime.fromisoformat(env("ACTIVE_UNTIL", "2026-12-21T02:00:00-07:00"))
SAME_SHOWING_HOURS = float(env("SAME_SHOWING_HOURS", "4"))   # same title again this soon = same showing
TV_MIN_MINUTES = int(env("TV_MIN_MINUTES", "5"))     # shorter TV items (bumpers, ads) get no info box
SKIP_TITLES = {t.strip().casefold() for t in (env("SKIP_TITLES", "") or "").split("|") if t.strip()}


# ---------------------------------------------------------------------------- formatting
def photo_year(p: Photo | None) -> int | None:
    return p and (p.year or p.likely_year)


def age_at(c: CastMember, p: Photo | None, recent: bool) -> str:
    """'age 29' from the photo's year; for an undated recent photo, their age now (or at death)."""
    if not c.born or not p:
        return ""
    y = photo_year(p)
    if y:
        return f"age {y - c.born}"
    if p.era:
        return "in their 20s"
    if recent:
        if c.died:
            return f"died at {c.died - c.born}"
        return f"now {dt.date.today().year - c.born}"
    return ""


AGE_GAP_NOTE = int(env("AGE_GAP_NOTE", "20"))   # say so when the recent photo looks this many years off


def age_gap(c: CastMember, p: Photo | None) -> tuple[int, int] | None:
    """(age the face looks, real age when the photo is supposed to be from) when the age model puts the
    recent photo far from the person's real age: probably an old photo, whatever its label says."""
    if not p or p.looks is None or not c.born:
        return None
    real = (photo_year(p) or min(dt.date.today().year, c.died or 9999)) - c.born
    looks = round(p.looks)
    return (looks, real) if abs(real - looks) >= AGE_GAP_NOTE else None


def year_label(c: CastMember) -> str:
    p = c.photo
    if not p:
        label = "No photo found"
    elif p.source == "tmdb_still":
        label = f"Still from {p.from_title} ({p.year})"
    elif p.year:
        label = f"Photo from {p.year}"
    elif p.source == "brave" and p.likely_year:
        label = f"Photo likely from {p.likely_year}"
    elif p.era:
        return f"Photo from the {p.era}" + (f" · died {c.died}" if c.died else "")
    elif p.source == "brave" and not c.died and not undated(p, True):
        label = "Recent photo (year unknown)"
    else:
        # A TMDB headshot (or an undated file) used because nothing recent was found. It says nothing about
        # when it was taken, so the caption must not read as "now" (Dec 14: old headshots captioned "now 72").
        end = min(dt.date.today().year, c.died or 9999)
        prime = p.looks is not None and p.looks <= 38 and bool(c.born) and (end - c.born) - p.looks >= 15
        label = (("Undated photo from their prime" if prime else "Undated photo")
                 + (f", looks about {round(p.looks)}" if p.looks is not None else ""))
        if c.born and not c.died:
            label += f" · {dt.date.today().year - c.born} today"
        return label + (f" · died {c.died}" if c.died else "")
    age = age_at(c, p, recent=True)
    label += f", {age}" if age else ""
    gap = age_gap(c, p)
    label += f" (but looks about {gap[0]})" if gap else ""
    return label + (f" · died {c.died}" if c.died and "died at" not in label else "")


def undated(p: Photo, recent: bool) -> bool:
    """Nothing says when the photo was taken. A web photo in the recent slot came from a recent page, which
    counts as a claim; one found by the peak search, or sitting in the peak slot, makes no such claim."""
    return not photo_year(p) and not p.era and (p.source != "brave" or p.peak or not recent)


def short_year(p: Photo) -> str:
    if p.year:
        return str(p.year)
    if p.likely_year:
        return f"~{p.likely_year}"
    if p.era:
        return p.era
    return "Now" if p.source == "brave" else "Headshot"


def panel_label(c: CastMember, p: Photo, recent: bool) -> str:
    if undated(p, recent):
        # No evidence of when this was taken: never "now". (An undated peak photo on the left was
        # labelled "Now" from Dec 13 to 14.)
        return "Undated" + (f" · looks {round(p.looks)}" if p.looks is not None else "")
    age, yr = age_at(c, p, recent), short_year(p)
    gap = age_gap(c, p) if recent and not p.era else None
    if gap:                                    # "Est. 45 · now 88" / "2024 · est. 45, age 86"
        return f"Est. {gap[0]} · {age}" if not photo_year(p) else f"{yr} · est. {gap[0]}, {age}"
    if yr == "Now" and age.startswith("now "):
        age = "age " + age[4:]
    return f"{yr} · {age}" if age else yr


def person_embed(c: CastMember, fname: str | None) -> discord.Embed:
    desc = f"as {c.character}\n" if c.character else ""
    desc += f"**{year_label(c)}**"
    if c.then:
        t = c.then
        then_txt = (f"still from {t.from_title} ({t.year})" if t.source == "tmdb_still" else
                    f"photo from {t.year}" if t.year else f"photo likely from {t.likely_year}" if t.likely_year
                    else f"photo from the {t.era}" if t.era
                    else "undated photo" + (f", looks about {round(t.looks)}" if t.looks is not None else ""))
        age = age_at(c, t, recent=False)
        desc += f"\nPrime (left): {then_txt}" + (f", {age}" if age else "")
    e = discord.Embed(title=c.name, description=desc, color=0xC8102E,
                      url=(c.photo.page or None) if c.photo else None)
    if fname:
        e.set_image(url=f"attachment://{fname}")
    credits = [p.credit for p in (c.then, c.photo) if p and p.credit]
    if credits:
        e.set_footer(text=" | ".join(dict.fromkeys(credits))[:300])
    return e


def photo_file(c: CastMember, i: int) -> tuple[discord.File | None, str | None]:
    if not c.photo:
        return None, None
    data = stamp_jpeg(c.photo.image, c.stamp) if c.stamp else c.photo.image
    if c.then:
        try:
            data = side_by_side(c.then, c.photo, panel_label(c, c.then, False), panel_label(c, c.photo, True),
                                stamp_kind=c.stamp)
        except Exception:  # noqa: BLE001
            log.exception("couldn't build side-by-side for %s", c.name)
    fname = f"p{i}.jpg"
    return discord.File(io.BytesIO(data), filename=fname), fname


def render(people: list[CastMember]) -> tuple[list[discord.File], list[discord.Embed]]:
    files, embeds = [], []
    for i, c in enumerate(people):
        f, fname = photo_file(c, i)
        if f:
            files.append(f)
        embeds.append(person_embed(c, fname))
    return files[:10], embeds[:10]


def _money(n: int | None) -> str | None:
    if not n:
        return None
    return f"${n / 1e9:.2f}B" if n >= 1e9 else f"${n / 1e6:.0f}M" if n >= 1e6 else f"${n:,}"


def _links(people: list[dict], limit: int = 1024) -> str:
    """'[Name](url), …' trimmed to fit an embed field."""
    out = ""
    for p in people:
        piece = f"[{p['name']}]({p['url']})"
        if len(out) + len(piece) + 2 > limit - 6:
            return out + ", …"
        out += (", " if out else "") + piece
    return out


def movie_embed(movie: Movie) -> discord.Embed:
    """The movie's fact sheet: linked sources and people first, then plain facts."""
    i = movie.info
    links = []
    if i.get("wiki_url"):
        links.append(f"[Wikipedia]({i['wiki_url']})")
    lb = f"[Letterboxd]({i['letterboxd_url']})"
    links.append(lb + (f" ★ {i['letterboxd_score']}/5" if i.get("letterboxd_score") else ""))
    if i.get("imdb_url"):
        links.append(f"[IMDb]({i['imdb_url']})" + (f" ★ {i['imdb_score']}/10" if i.get("imdb_score") else ""))
    e = discord.Embed(title=f"{movie.title}" + (f" ({movie.year})" if movie.year else ""),
                      url=i.get("wiki_url") or i.get("tmdb_url"), description=" · ".join(links), color=0x1E7B34)
    if i.get("directors"):
        e.add_field(name="Director" + ("s" if len(i["directors"]) > 1 else ""), value=_links(i["directors"]),
                    inline=True)
    if i.get("writers"):
        e.add_field(name="Writer" + ("s" if len(i["writers"]) > 1 else ""), value=_links(i["writers"]), inline=True)
    cast = i.get("cast") or []
    if cast:
        half = (len(cast) + 1) // 2 if len(_links(cast, 10_000)) > 1000 else len(cast)
        e.add_field(name="Cast", value=_links(cast[:half]), inline=False)
        if cast[half:]:
            e.add_field(name="\u200b", value=_links(cast[half:]), inline=False)
    facts = []
    if i.get("companies"):
        facts.append(("Production", ", ".join(i["companies"])))
    if _money(i.get("budget")):
        facts.append(("Budget", _money(i["budget"])))
    if _money(i.get("revenue")):
        facts.append(("Box office", _money(i["revenue"])))
    if i.get("release_date"):
        try:
            facts.append(("Released", dt.date.fromisoformat(i["release_date"]).strftime("%B %-d, %Y")))
        except ValueError:
            facts.append(("Released", i["release_date"]))
    if i.get("countries"):
        facts.append(("Country", ", ".join(i["countries"])))
    for name, value in facts:
        e.add_field(name=name, value=value[:1024], inline=True)
    e.set_footer(text="Facts: TMDB · Scores: IMDb, Letterboxd")
    return e


def _when(date: str | None) -> str:
    try:
        return dt.date.fromisoformat(date).strftime("%B %-d, %Y")
    except (TypeError, ValueError):
        return date or ""


def _role_txt(r: dict, link: bool = True) -> str:
    t = f"[{r['title']}]({r['url']})" if link else r["title"]
    t += f" ({r['year']})" if r.get("year") else ""
    return t + (f" as {r['character']}" if r.get("character") else "")


def _span(p: dict) -> str:
    if p.get("start") and p.get("end"):
        return f" ({p['start']}–{p['end']})"
    if p.get("start"):
        return f" (since {p['start']})"
    return f" (until {p['end']})" if p.get("end") else ""


def person_info_embed(i: dict) -> discord.Embed:
    """A person's fact sheet, for "@bot info <name>"."""
    links = [f"[{n}]({u})" for n, u in (("Wikipedia", i.get("wiki_url")), ("IMDb", i.get("imdb_url")),
                                         ("TMDB", i.get("tmdb_url"))) if u]
    desc = (i.get("summary") or "") + ("\n\n" if i.get("summary") else "") + " · ".join(links)
    e = discord.Embed(title=i["name"], url=i.get("wiki_url") or i.get("tmdb_url"), description=desc[:4000],
                      color=0x1E7B34)
    if i.get("birthday"):
        born = dt.date.fromisoformat(i["birthday"]) if re.match(r"\d{4}-\d\d-\d\d$", i["birthday"]) else None
        end = (dt.date.fromisoformat(i["deathday"]) if i.get("deathday") else dt.date.today())
        age = (end.year - born.year - ((end.month, end.day) < (born.month, born.day))) if born else None
        txt = _when(i["birthday"]) + (f" in {i['birthplace']}" if i.get("birthplace") else "")
        if not i.get("deathday") and age:
            txt += f" (age {age})"
        e.add_field(name="Born", value=txt[:1024], inline=False)
        if i.get("deathday"):
            e.add_field(name="Died", value=_when(i["deathday"]) + (f" (aged {age})" if age else ""), inline=False)
    if i.get("jobs"):
        e.add_field(name="Known as", value=", ".join(j.capitalize() if k == 0 else j
                                                    for k, j in enumerate(i["jobs"])), inline=False)
    if i.get("breakout"):
        e.add_field(name="Breakout role", value=_role_txt(i["breakout"])[:1024], inline=False)
    if i.get("known_for"):
        e.add_field(name="Best known for", value="\n".join(_role_txt(r) for r in i["known_for"])[:1024],
                    inline=False)
    if i.get("top_grossing"):
        g = i["top_grossing"]
        e.add_field(name="Highest-grossing film", value=f"{_role_txt(g)}: {_money(g['revenue'])}"[:1024],
                    inline=False)
    wins = i.get("wins") or []
    if wins or i.get("noms"):
        major = [w for w in wins if re.search(r"Academy Award|Golden Globe|Emmy|BAFTA|British Academy|"
                                              r"Screen Actors Guild|Tony Award|Grammy", w["award"])]
        lines = [w["award"] + (f" ({w['year']})" if w.get("year") else "") + (f", for {w['for']}" if w.get("for")
                 else "") for w in (major or wins)[:6]]
        more = len(wins) - len(lines)
        if len(lines) < 3:
            lines += ["Nominated: " + n["award"] + (f" ({n['year']})" if n.get("year") else "")
                      + (f", for {n['for']}" if n.get("for") else "") for n in (i.get("top_noms") or [])[:3 - len(lines)]]
        tail = []
        if more > 0:
            tail.append(f"{more} more win{'s' if more != 1 else ''}")
        if i.get("noms"):
            tail.append(f"{i['noms']} nomination{'s' if i['noms'] != 1 else ''}"
                        + (f" ({i['major_noms']} major)" if i.get("major_noms") else ""))
        e.add_field(name="Awards", value=("\n".join(lines) + ("\n" if lines and tail else "")
                                          + " · ".join(tail))[:1024] or "None listed", inline=False)
    rel = [p["name"] + (" (partner)" if p["kind"] == "partner" else "") + _span(p) for p in i.get("partners") or []]
    if i.get("children"):
        rel.append(f"{i['children']} child{'ren' if i['children'] != 1 else ''}")
    if rel:
        e.add_field(name="Relationships", value="\n".join(rel)[:1024], inline=False)
    if i.get("films") or i.get("shows"):
        e.add_field(name="Credits", value=f"{i['films']} film{'s' if i['films'] != 1 else ''}, "
                                                   f"{i['shows']} TV show{'s' if i['shows'] != 1 else ''}", inline=False)
    e.set_footer(text="Facts: TMDB, Wikidata, Wikipedia")
    return e


def tv_embed(i: dict) -> discord.Embed:
    """A show's fact sheet, with the episode's own details when the guide says which episode it is."""
    links = [f"[Wikipedia]({i['wiki_url']})"] if i.get("wiki_url") else []
    if i.get("imdb_url"):
        links.append(f"[IMDb]({i['imdb_url']})" + (f" ★ {i['imdb_score']}/10" if i.get("imdb_score") else ""))
    links.append(f"[TMDB]({i['tmdb_url']})")
    years = str(i["year"] or "")
    if i.get("year") and i.get("end_year") and i["end_year"] != i["year"] and i.get("status") in ("Ended", "Canceled"):
        years = f"{i['year']}–{i['end_year']}"
    elif i.get("year") and i.get("status") == "Returning Series":
        years = f"{i['year']}–"
    e = discord.Embed(title=i["title"] + (f" ({years})" if years else ""), url=i.get("wiki_url") or i.get("tmdb_url"),
                      description=" · ".join(links), color=0x1E7B34)
    ep = i.get("episode") or {}
    if ep:
        line = f"S{ep['season']}E{ep['number']}" + (f" · {ep['name']}" if ep.get("name") else "")
        line += f"\nFirst aired {_when(ep['air_date'])}" if ep.get("air_date") else ""
        e.add_field(name="Episode", value=line[:1024], inline=False)
        if ep.get("directors"):
            e.add_field(name="Directed by", value=_links(ep["directors"]), inline=True)
        if ep.get("writers"):
            e.add_field(name="Written by", value=_links(ep["writers"]), inline=True)
    if i.get("creators"):
        e.add_field(name="Created by", value=_links(i["creators"]), inline=True)
    cast = i.get("cast") or []
    if cast:
        half = (len(cast) + 1) // 2 if len(_links(cast, 10_000)) > 1000 else len(cast)
        e.add_field(name="Cast", value=_links(cast[:half]), inline=False)
        if cast[half:]:
            e.add_field(name="\u200b", value=_links(cast[half:]), inline=False)
    if ep.get("guests"):
        e.add_field(name="Guest stars", value=_links(ep["guests"]), inline=False)
    facts = []
    if i.get("networks"):
        facts.append(("Network", ", ".join(i["networks"])))
    if i.get("companies"):
        facts.append(("Production", ", ".join(i["companies"])))
    if i.get("seasons"):
        facts.append(("Run", f"{i['seasons']} season{'s' if i['seasons'] != 1 else ''}"
                             + (f", {i['episodes']} episodes" if i.get("episodes") else "")))
    if i.get("first_air_date"):
        facts.append(("Premiered", _when(i["first_air_date"])))
    if i.get("countries"):
        facts.append(("Country", ", ".join(i["countries"])))
    for name, value in facts:
        e.add_field(name=name, value=value[:1024], inline=True)
    e.set_footer(text="Facts: TMDB · Score: IMDb")
    return e


async def send_movie(dest: discord.abc.Messageable, movie: Movie,
                     intro: str) -> list[tuple[discord.Message, list[CastMember]]]:
    """A header line, then one post per cast member, so reactions (swaps, stamps) apply to one person."""
    head = f"{intro} **{movie.title}**" + (f" ({movie.year})" if movie.year else "")
    head += ("\nThe top-billed cast, in their prime and now:" if movie.cast
             else "" if movie.animated else "\nTMDB doesn't list a cast for this one, so no photos.")
    await dest.send(content=head, embed=movie_embed(movie) if movie.info else None)
    sent = []
    for c in movie.cast:
        files, embeds = render([c])
        sent.append((await dest.send(embeds=embeds, files=files), [c]))
    return sent


# ---------------------------------------------------------------------------- guide
def parse_guide(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text)
    out = []
    for p in root.iter("programme"):
        if GUIDE_CHANNEL and p.get("channel") != GUIDE_CHANNEL:
            continue
        cats = {(c.text or "").strip().casefold() for c in p.findall("category")}
        title = (p.findtext("title") or "").strip()
        date = (p.findtext("date") or "").strip()
        # Episode numbers: "S02E05" (onscreen) or "1.4.0/1" (xmltv_ns, counted from zero).
        season = episode = None
        nums = {n.get("system"): (n.text or "").strip() for n in p.findall("episode-num")}
        m = re.search(r"S(\d+)\s*E(\d+)", nums.get("onscreen", ""), re.I)
        if m:
            season, episode = int(m.group(1)), int(m.group(2))
        else:
            m = re.match(r"\s*(\d+)\s*\.\s*(\d+)", nums.get("xmltv_ns", ""))
            if m:
                season, episode = int(m.group(1)) + 1, int(m.group(2)) + 1
        out.append({
            "is_tv": "movie" not in cats and bool(nums or "series" in cats),
            "sub_title": (p.findtext("sub-title") or "").strip(), "season": season, "episode": episode,
            "start": dt.datetime.strptime(p.get("start"), "%Y%m%d%H%M%S %z"),
            "stop": dt.datetime.strptime(p.get("stop"), "%Y%m%d%H%M%S %z"),
            "title": title,
            "year": int(date[:4]) if date[:4].isdigit() else None,
            "is_movie": "movie" in cats,
            "guids": [(u.text or "").strip() for u in p.findall("url") if (u.text or "").startswith(("tmdb://", "imdb://"))],
        })
    return sorted(out, key=lambda x: x["start"])


class BustBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()   # mentions carry their text without the privileged intent
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.http_session: aiohttp.ClientSession | None = None
        self.src: Sources | None = None
        self.posted: set[str] = set()
        self.warm: set[str] = set()
        self.prefetched: dict[str, float] = {}    # title -> when tried; inf once both scores are in
        self.tasks: set[asyncio.Task] = set()     # background warm-ups, held so they aren't garbage-collected
        self.prefetch_task: asyncio.Task | None = None
        self.overrides: dict = {}
        self.blank_warned = False
        self.shown: dict[int, list[CastMember]] = {}   # bot message id -> people in it, for reaction votes
        self.owner: dict[int, int] = {}                # bot message id -> user who asked for it (tags)
        self.msg_locks: dict[int, asyncio.Lock] = {}

    async def setup_hook(self):
        self.http_session = aiohttp.ClientSession()
        self.src = Sources(self.http_session, TMDB_KEY, BRAVE_KEY, MIN_PHOTO_YEAR)
        if STATE_FILE.exists():
            self.posted = set(json.loads(STATE_FILE.read_text()))
        if OVERRIDES_FILE.exists():
            self.overrides = {k.casefold(): v for k, v in json.loads(OVERRIDES_FILE.read_text()).items()
                              if not k.startswith("_")}
        if MARATHON_CHANNEL_ID:
            self.loop.create_task(self.guide_loop())
        else:
            log.warning("DISCORD_CHANNEL_ID not set: movie-start posts are off, @mentions still work")

    def _spawn(self, coro, what: str):
        """Run in the background, keep a reference, and log a failure instead of losing it."""
        async def run():
            try:
                await coro
            except Exception:  # noqa: BLE001
                log.exception("%s failed", what)
        t = self.loop.create_task(run())
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    async def close(self):
        if self.src:
            self.src.flush_disk(force=True)
        if self.http_session:
            await self.http_session.close()
        await super().close()

    def _save_state(self):
        try:
            STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            STATE_FILE.write_text(json.dumps(sorted(self.posted)))
        except OSError as e:
            log.warning("could not save state: %s", e)

    def _guids_for(self, prog: dict) -> list[str]:
        o = self.overrides.get(prog["title"].casefold())
        return [f"tmdb://{o}"] if o else prog["guids"]

    async def _build(self, prog: dict, with_info: bool = False, auto: bool = False) -> Movie | None:
        """with_info: the fact sheet, for marathon posts and "info" tags only. auto: a marathon post, which
        skips cast photos for animated films."""
        return await self.src.movie_with_photos(prog["title"], prog["year"], self._guids_for(prog), TOP_N,
                                                with_info=with_info, skip_animated=auto)

    def _was_posted(self, key: str) -> bool:
        """True when this programme was posted already. The guide can list the same showing again with a
        slightly different start (ErsatzTV rebuilding its playout, or a pre-roll shifting the film), which
        made a new key and a second post (Dec 13). So the same title starting within SAME_SHOWING_HOURS
        of one already posted counts as the same showing."""
        if key in self.posted:
            return True
        name, _, start = key.rpartition("|")
        try:
            at = dt.datetime.fromisoformat(start)
        except ValueError:
            return False
        for old in self.posted:
            oname, _, ostart = old.rpartition("|")
            if oname != name:
                continue
            try:
                if abs((dt.datetime.fromisoformat(ostart) - at).total_seconds()) < SAME_SHOWING_HOURS * 3600:
                    return True
            except ValueError:
                continue
        return False

    @staticmethod
    def _prefetch_key(prog: dict) -> str:
        return prog["title"].casefold() + (f"|{prog['season']}|{prog['episode']}" if prog["is_tv"] else "")

    @staticmethod
    def _tv_ok(prog: dict) -> bool:
        """A TV episode worth an info box: not a bumper or filler (short, or a season-0 extra)."""
        return (prog["is_tv"] and bool(prog["title"]) and prog["season"] != 0
                and (prog["stop"] - prog["start"]).total_seconds() >= TV_MIN_MINUTES * 60)

    async def _post_tv(self, channel, prog: dict, key: str) -> None:
        """Info box for a TV episode at its start. No cast photos: the show's sheet with the episode's details."""
        try:
            info = await self.src.tv_info(prog["title"], prog["season"], prog["episode"])
        except Exception:  # noqa: BLE001
            log.exception("couldn't build the info box for %s, will retry", prog["title"])
            return
        self.posted.add(key)
        self._save_state()
        if not info:
            log.info("no TMDB show called %r: no info box", prog["title"])
            return
        ep = info.get("episode") or {}
        head = f"📺 Now playing: **{info['title']}**"
        if ep or prog["sub_title"]:
            head += " · " + " ".join(x for x in (f"S{ep['season']}E{ep['number']}" if ep else "",
                                                 f"“{ep.get('name') or prog['sub_title']}”"
                                                 if (ep.get("name") or prog["sub_title"]) else "") if x)
        await channel.send(content=head, embed=tv_embed(info))

    async def _prefetch(self, progs: list[dict]):
        """Collect fact sheets (scores, credits, links) for every marathon movie in the guide, one at a time,
        well before each one starts. Cached on disk for 3 days."""
        for prog in progs:
            key = self._prefetch_key(prog)
            self.prefetched[key] = time.monotonic()   # a miss is retried in an hour
            try:
                if prog["is_tv"]:
                    info = await self.src.tv_info(prog["title"], prog["season"], prog["episode"])
                    done = not info or info.get("imdb_score")     # no such show: nothing to retry
                else:
                    info = await self.src.prefetch_info(prog["title"], prog["year"], self._guids_for(prog))
                    done = info.get("imdb_score") and info.get("letterboxd_score")
                if done:
                    self.prefetched[key] = float("inf")
            except Exception as e:  # noqa: BLE001
                log.info("fact sheet prefetch failed for %s: %s", prog["title"], e)
            await asyncio.sleep(15)   # gentle on Wikimedia: photo lookups need it more

    async def guide_loop(self):
        await self.wait_until_ready()
        while True:
            try:
                channel = (self.get_channel(MARATHON_CHANNEL_ID)
                           or await self.fetch_channel(MARATHON_CHANNEL_ID))
                break
            except (discord.Forbidden, discord.NotFound) as e:
                log.error("can't see channel %s (%s). Invite the bot to the server and give it View Channel, "
                          "Send Messages, Embed Links and Attach Files there. Retrying in 60 s.", MARATHON_CHANNEL_ID, e.text)
                await asyncio.sleep(60)
        log.info("watching %s, posting to #%s between %s and %s", XMLTV_URL, getattr(channel, "name", MARATHON_CHANNEL_ID),
                 ACTIVE_FROM.isoformat(), ACTIVE_UNTIL.isoformat())
        while not self.is_closed():
            try:
                async with self.http_session.get(XMLTV_URL, timeout=aiohttp.ClientTimeout(total=20)) as r:
                    progs = parse_guide(await r.text())
                now = dt.datetime.now(dt.timezone.utc)
                # Fact sheets for movies that air during the marathon, gathered ahead of time.
                ahead = [p for p in progs if ((p["is_movie"] and p["title"]) or self._tv_ok(p))
                         and p["title"].casefold() not in SKIP_TITLES
                         and time.monotonic() - self.prefetched.get(self._prefetch_key(p), -1e9) > 3600
                         and ACTIVE_FROM <= p["start"] <= ACTIVE_UNTIL and p["stop"] > now]
                if ahead and (self.prefetch_task is None or self.prefetch_task.done()):
                    self.prefetch_task = self.loop.create_task(self._prefetch(ahead))
                for prog in progs:
                    if prog["title"].casefold() in SKIP_TITLES:
                        continue
                    if self._tv_ok(prog):
                        # The episode is part of the name: two episodes of a show often air back to back.
                        key = (f"{prog['title']} S{prog['season']}E{prog['episode']} {prog['sub_title']}"
                               f"|{prog['start'].isoformat()}")
                        if (ACTIVE_FROM <= now <= ACTIVE_UNTIL and prog["start"] <= now < prog["stop"]
                                and not self._was_posted(key)
                                and f"{prog['title']}|{prog['start'].isoformat()}" not in self.posted):  # pre-Dec 13 key
                            if (now - prog["start"]).total_seconds() > LATE_LIMIT_MIN * 60:
                                self.posted.add(key)
                                self._save_state()
                            else:
                                await self._post_tv(channel, prog, key)
                        continue
                    if not prog["is_movie"]:
                        continue
                    if not prog["title"]:
                        if not self.blank_warned:
                            log.warning("guide has movies with blank titles: install ersatztv/movie.sbntxt "
                                        "(see bustbot/README.md)")
                            self.blank_warned = True
                        continue
                    key = f"{prog['title']}|{prog['start'].isoformat()}"
                    until = (prog["start"] - now).total_seconds()
                    # Warm the cache for the next movie so its post goes out right on time. Only for movies
                    # that will be posted: outside the window it would spend web searches on nothing.
                    if (0 < until <= 600 and key not in self.warm
                            and ACTIVE_FROM <= prog["start"] <= ACTIVE_UNTIL):
                        self.warm.add(key)
                        self._spawn(self._build(prog, with_info=True, auto=True), f"warm-up for {prog['title']}")
                    if not (ACTIVE_FROM <= now <= ACTIVE_UNTIL):
                        continue
                    if prog["start"] <= now < prog["stop"] and not self._was_posted(key):
                        if (now - prog["start"]).total_seconds() > LATE_LIMIT_MIN * 60:
                            self.posted.add(key)
                            self._save_state()
                            log.info("skipping %s, started too long ago", prog["title"])
                            continue
                        try:
                            movie = await self._build(prog, with_info=True, auto=True)
                        except Exception:  # noqa: BLE001
                            # Not marked as posted: the next poll tries again (until it's too late in).
                            log.exception("couldn't build the post for %s, will retry", prog["title"])
                            continue
                        self.posted.add(key)
                        self._save_state()
                        if movie:
                            self._remember_all(await send_movie(channel, movie, "🎬 Now playing:"))
                        else:
                            log.warning("no TMDB match for %r (%s)", prog["title"], prog["year"])
            except Exception:  # noqa: BLE001
                log.exception("guide poll failed")
            self.src.flush_disk()
            await asyncio.sleep(POLL_SECONDS)

    def _remember_all(self, sent: list[tuple[discord.Message, list[CastMember]]], asker: int | None = None):
        for m, people in sent:
            self._remember(m, people, asker)

    def _remember(self, msg: discord.Message | None, people: list[CastMember], asker: int | None = None):
        if msg and people:
            self.shown[msg.id] = people
            if asker:
                self.owner[msg.id] = asker
            while len(self.shown) > 400:
                old = next(iter(self.shown))
                self.shown.pop(old)
                self.owner.pop(old, None)

    async def on_raw_reaction_add(self, ev: discord.RawReactionActionEvent):
        """Votes on the bot's own photo posts. 👎 swaps the photos for the next best,
        ◀️/▶️ swap only the prime (left) or recent (right) photo, 1️⃣-6️⃣ pick a person in a movie post."""
        if not self.user or ev.user_id == self.user.id or ev.message_id not in self.shown:
            return
        people, emoji = self.shown[ev.message_id], str(ev.emoji)
        if any(c.stamp for c in people):
            return                     # stamped FRESH or BUSTED: locked, no swaps, deletes or more stamps
        if (ev.emoji.name or "").casefold() in {n.casefold() for n in STAMP_EMOJIS.values()}:
            await self._stamp_vote(ev, people)
            return
        if emoji not in DELETE | UP | DOWN | LEFT | RIGHT | set(NUMBERS):
            return
        if await self._has_stamp_votes(ev):
            log.info("ignoring %s on %s: FRESH/BUSTED votes pending, post is locked", emoji, ev.message_id)
            return
        if emoji in DELETE:
            await self._delete(ev)
            return
        user = getattr(ev.member, "display_name", None) or str(ev.user_id)
        single = len(people) == 1
        if emoji in UP:          # no action, but logged: useful when reviewing which sources work
            for c in people:
                for slot, p in (("recent", c.photo), ("prime", c.then)):
                    log_vote(user, "up", c, slot, p)
            return
        if emoji in NUMBERS and NUMBERS.index(emoji) < len(people):
            targets, slots = [people[NUMBERS.index(emoji)]], ("recent", "prime")
        elif single and emoji in DOWN:
            targets, slots = people, ("recent", "prime")
        elif single and emoji in LEFT:
            targets, slots = people, ("prime",)
        elif single and emoji in RIGHT:
            targets, slots = people, ("recent",)
        elif emoji in DOWN:
            log_vote(user, "down", people[0], "movie-post", None)
            channel = self.get_channel(ev.channel_id) or await self.fetch_channel(ev.channel_id)
            await channel.get_partial_message(ev.message_id).reply(
                "Which one? React with 1️⃣-6️⃣ (in the order they're listed) to swap that person's photos.",
                mention_author=False, delete_after=60)
            return
        else:
            return
        channel = self.get_channel(ev.channel_id) or await self.fetch_channel(ev.channel_id)
        lock = self.msg_locks.setdefault(ev.message_id, asyncio.Lock())
        async with lock:                       # one edit at a time per post
            for c in targets:
                if c not in self.shown.get(ev.message_id, []):
                    continue                   # already swapped by an earlier reaction
                try:
                    await self._redo(channel, ev.message_id, c, slots, user)
                except Exception:  # noqa: BLE001
                    log.exception("redo failed for %s", c.name)
        try:                                   # clear the reaction so it can be used again
            await channel.get_partial_message(ev.message_id).remove_reaction(ev.emoji, discord.Object(ev.user_id))
        except discord.HTTPException:
            pass                               # needs Manage Messages; harmless without it

    async def _delete(self, ev: discord.RawReactionActionEvent):
        """❌ deletes the post (anyone can: it's a friends' server)."""
        channel = self.get_channel(ev.channel_id) or await self.fetch_channel(ev.channel_id)
        try:
            await channel.get_partial_message(ev.message_id).delete()
        except discord.HTTPException as e:
            log.warning("couldn't delete %s: %s", ev.message_id, e)
            return
        people = self.shown.pop(ev.message_id, [])
        self.owner.pop(ev.message_id, None)
        log.info("deleted post for %s at %s's request", ", ".join(c.name for c in people), ev.user_id)

    async def _has_stamp_votes(self, ev: discord.RawReactionActionEvent) -> bool:
        """True while anyone has a FRESH or BUSTED reaction on the post: it's locked until they're removed."""
        channel = self.get_channel(ev.channel_id) or await self.fetch_channel(ev.channel_id)
        msg = await channel.fetch_message(ev.message_id)
        names = {n.casefold() for n in STAMP_EMOJIS.values()}
        return any(r.count - (1 if r.me else 0) > 0 for r in msg.reactions
                   if (getattr(r.emoji, "name", None) or str(r.emoji)).casefold() in names)

    async def _stamp_vote(self, ev: discord.RawReactionActionEvent, people: list[CastMember]):
        """FRESH vs BUSTED: whichever custom emoji first reaches STAMP_VOTES on a person's post stamps the
        recent photo, and the post is locked from then on."""
        if len(people) != 1 or not people[0].photo:
            return
        channel = self.get_channel(ev.channel_id) or await self.fetch_channel(ev.channel_id)
        lock = self.msg_locks.setdefault(ev.message_id, asyncio.Lock())
        async with lock:
            c = people[0]
            if c.stamp:
                return
            msg = await channel.fetch_message(ev.message_id)
            counts = {}
            for kind, name in STAMP_EMOJIS.items():
                counts[kind] = sum(r.count - (1 if r.me else 0) for r in msg.reactions
                                   if (getattr(r.emoji, "name", None) or str(r.emoji)).casefold() == name.casefold())
            log.info("stamp votes for %s: %s (need %s)", c.name, counts, STAMP_VOTES)
            voted = next((k for k, n in STAMP_EMOJIS.items() if n.casefold() == (ev.emoji.name or "").casefold()), None)
            winner = voted if counts.get(voted, 0) >= STAMP_VOTES else None
            if not winner:
                return
            c.stamp = winner
            files, embeds = render(people)
            await msg.edit(embeds=embeds, attachments=files)
        log_vote(str(ev.user_id), winner, c, "recent", c.photo)
        log.info("%s stamped %s: post locked", c.name, winner.upper())

    async def _reset_cmd(self, msg: discord.Message, who: str):
        if who.casefold() in {"", "all", "everyone", "everything"}:
            perms = getattr(msg.author, "guild_permissions", None)
            if not (perms and perms.manage_guild):
                await msg.reply("Only server admins can reset everyone. To reset one person: "
                                f"`@{self.user.display_name} reset Vince Vaughn`.", mention_author=False)
                return
            _, bans = self.src.reset()
            await msg.reply(f"Cleared all votes: {bans} banned photos.", mention_author=False)
            return
        person = await self.src.find_person(who)
        if not person:
            await msg.reply(f"I couldn't find anyone called “{who}”.", mention_author=False)
            return
        _, bans = self.src.reset(person)
        await msg.reply(f"Cleared votes for {person.name}: {bans} banned photos. "
                        "They'll get fresh photos next time.", mention_author=False)

    async def _redo(self, channel, message_id: int, c: CastMember, slots: tuple[str, ...], user: str):
        old = {"recent": c.photo, "prime": c.then}
        for slot in slots:
            log_vote(user, "down", c, slot, old[slot])
            if old[slot]:
                self.src.ban(c, old[slot], slot)
        self.src.forget(c)
        new = CastMember(c.name, c.character, c.tmdb_id, c.profile_path, died=c.died, born=c.born)
        async with channel.typing():
            new.photo = await self.src.best_photo(new) if "recent" in slots else c.photo
            await self.src.estimate_age(new.photo)
            await self.src._tmdb_life(new)
            new.then = (await self.src.prime_photo(new) if "prime" in slots else c.then) if new.photo else None
        changed = [s for s in slots if (new.photo if s == "recent" else new.then) is not None]
        target = channel.get_partial_message(message_id)
        if not changed:
            await target.reply(f"I'm out of other {' and '.join(slots)} photos for {c.name}.",
                               mention_author=False, delete_after=30)
            return
        # Swap the person in place and re-render the original post rather than posting a new one.
        people = self.shown.get(message_id, [])
        if c in people:
            people[people.index(c)] = new
        files, embeds = render(people)
        await target.edit(embeds=embeds, attachments=files)
        log.info("swapped %s photo(s) for %s in message %s", "/".join(changed), c.name, message_id)

    async def on_ready(self):
        log.info("logged in as %s (Wikimedia contact %s)", self.user,
                 "set" if os.environ.get("WIKIMEDIA_CONTACT", "").strip() else "NOT set")

    async def on_message(self, msg: discord.Message):
        if msg.author.bot or not self.user:
            return
        direct = self.user in msg.mentions
        # Discord's autocomplete often offers the bot's auto-created role ("@BustBot") as well as the bot.
        my_role = msg.guild and msg.guild.me and msg.guild.me.top_role
        via_role = bool(my_role and getattr(my_role, "managed", False) and my_role in msg.role_mentions)
        if not (direct or via_role):
            return
        log.info("tagged by %s in #%s (%s)", msg.author, getattr(msg.channel, "name", "?"),
                 "direct" if direct else "via role")
        if via_role and not direct and not re.sub(r"<@&\d+>", "", msg.content).strip():
            # Without the Message Content intent, role-tag messages arrive with empty text.
            await msg.reply("You tagged my role, so I can't read the name. Tag me again and pick the "
                            "BustBot entry marked **APP**/**BOT** from the list.", mention_author=False)
            return
        text = re.sub(rf"<@!?{self.user.id}>", " ", msg.content)
        text = re.sub(r"<@[!&]?\d+>", " ", text)  # any other user/role tags
        text = re.sub(r"\s+", " ", text).strip(" ?!.,")
        if not text or text.casefold() in {"help", "hi", "hello"}:
            try:                         # DM it so the channel stays clear
                await msg.author.send(help_text(self.user.display_name))
                try:
                    await msg.add_reaction("📬")
                except discord.HTTPException:
                    pass                 # no Add Reactions permission: the DM is enough
            except discord.HTTPException:  # DMs closed: fall back to the channel
                await msg.reply(help_text(self.user.display_name), mention_author=False)
            return
        async with msg.channel.typing():
            try:
                r = re.match(r"(?i)(?:reset|forget|clear)(?: votes?| photos?)?(?:[: ]+(.+))?$", text)
                if r:
                    await self._reset_cmd(msg, (r.group(1) or "").strip())
                    return
                im = re.match(r"(?i)info(?:rmation)?[: ]+(.+)$", text)
                want_info = bool(im)
                if im:
                    text = im.group(1).strip()
                m = re.match(r"(?i)movie[: ]+(.+?)(?:\s*\(?((?:19|20)\d\d)\)?)?$", text)
                if m:
                    prog = {"title": m.group(1).strip(), "year": int(m.group(2)) if m.group(2) else None,
                            "guids": []}
                    movie = await self._build(prog, want_info)
                    if not movie:
                        await msg.reply(f"I couldn't find a movie called “{prog['title']}”.", mention_author=False)
                    else:
                        self._remember_all(await send_movie(msg.channel, movie, "🎬"), msg.author.id)
                    return
                # No "movie" prefix: try a person, and fall back to a movie when no one by that name exists
                # (or the text is exactly a movie title, or ends in a year like "Elf 2003").
                ym = re.match(r"(.+?)\s*\(?((?:19|20)\d\d)\)?$", text)
                title, year = (ym.group(1), int(ym.group(2))) if ym else (text, None)
                person = await self.src.find_person(text)
                if not (person and title_key(person.name) == title_key(text)):
                    found = await self.src.find_movie(title, year)
                    if found and (not person or year or title_key(found[1]) == title_key(title)):
                        log.info("“%s” looks like a movie: %s (%s)", text, found[1], found[2])
                        movie = await self._build({"title": found[1], "year": found[2],
                                                   "guids": [f"tmdb://{found[0]}"]}, want_info)
                        if movie and (movie.cast or want_info):
                            self._remember_all(await send_movie(msg.channel, movie, "🎬"), msg.author.id)
                            return
                if not person:
                    await msg.reply(f"I couldn't find anyone or any movie called “{text}”.",
                                    mention_author=False)
                    return
                if want_info:
                    info, _ = await asyncio.gather(self.src.person_info(person), self.src.fill(person))
                    if info:
                        await msg.reply(embed=person_info_embed(info), mention_author=False)
                else:
                    await self.src.fill(person)
                f, fname = photo_file(person, 0)
                self._remember(await msg.reply(embed=person_embed(person, fname), files=[f] if f else [],
                                               mention_author=False), [person], msg.author.id)
            except Exception:  # noqa: BLE001
                log.exception("mention lookup failed")
                await msg.reply("Something went wrong looking that up. Try again in a minute.",
                                mention_author=False)



def help_text(me: str) -> str:
    return (
        f"**🎬 Meet {me}**\n"
        "When each movie starts in the marathon, I post the top-billed cast: each actor in their prime on "
        "the left, and how they look now on the right.\n\n"
        "**Look anyone up:** tag me with a name\n"
        f"> @{me} Vince Vaughn\n"
        "**Or a movie:** tag me with a title (add the year if there's more than one)\n"
        f"> @{me} Elf\n"
        f"> @{me} Home Alone 2\n"
        "If it finds a person instead, put `movie` first:\n"
        f"> @{me} movie Ray 2004\n"
        "**Want the facts too?** Put `info` first for a fact sheet: a movie's scores, crew and box office, "
        "or a person's breakout role, best-known parts, biggest hit, awards and relationships:\n"
        f"> @{me} info Elf\n"
        f"> @{me} info Zooey Deschanel\n\n"
        "**Bad photo? React to fix it:**\n"
        "👎 swap both photos\n"
        "◀️ swap just the prime (left) photo\n"
        "▶️ swap just the recent (right) photo\n"
        "❌ delete the post\n"
        f"**Verdict:** :{STAMP_EMOJIS['fresh']}: if the recent photo really is recent, "
        f":{STAMP_EMOJIS['busted']}: if it's an old photo posing as new. The first to {STAMP_VOTES} votes "
        "stamps the photo and locks the post for good. While any verdict vote is on a post, it can't "
        "be swapped or deleted.\n\n"
        "The post updates with new photos, and the bad photo never comes back. If I run out of options, "
        f"`@{me} reset <name>` gives that person a fresh start.\n"
        f"-# Tip: when tagging, pick the {me} entry marked APP/BOT, not the role with the same name."
    )


DELETE = {"❌", "✖️", "❎", "🗑️", "🗑"}
NUMBERS = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣"]
LEFT, RIGHT = {"◀️", "⬅️", "👈"}, {"▶️", "➡️", "👉"}
UP, DOWN = {"👍", "👍🏻", "👍🏼", "👍🏽", "👍🏾", "👍🏿"}, {"👎", "👎🏻", "👎🏼", "👎🏽", "👎🏾", "👎🏿"}
# Custom server emoji names. The first of the two to reach STAMP_VOTES on a person's post wins.
STAMP_EMOJIS = {"busted": os.environ.get("BUSTED_EMOJI", "BUSTED"), "fresh": os.environ.get("FRESH_EMOJI", "FRESH")}
STAMP_VOTES = int(os.environ.get("STAMP_VOTES") or os.environ.get("BUSTED_VOTES") or "3")
FEEDBACK_LOG = Path(os.environ.get("FEEDBACK_LOG", "/data/feedback-log.jsonl"))


def log_vote(user: str, emoji: str, c: CastMember, slot: str, p: Photo | None):
    """Every vote goes to a JSON-lines file, so which sources and filters get voted down can be reviewed."""
    rec = {"time": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "user": user,
           "vote": emoji, "person": c.name, "tmdb_id": c.tmdb_id, "slot": slot}
    if p:
        rec.update(source=p.source, year=p.year, likely_year=p.likely_year, era=p.era, credit=p.credit,
                   page=p.page)
    try:
        FEEDBACK_LOG.parent.mkdir(parents=True, exist_ok=True)
        with FEEDBACK_LOG.open("a") as f:
            f.write(json.dumps(rec) + "\n")
    except OSError as e:
        log.warning("could not log vote: %s", e)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    BustBot().run(DISCORD_TOKEN, log_handler=None)


if __name__ == "__main__":
    main()
