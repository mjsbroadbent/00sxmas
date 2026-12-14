# 00s Xmas bust bot

A Discord bot for the marathon.

- **When a movie starts** on the ErsatzTV channel, it posts the top 6 billed cast (from TMDB), each with the most recent photo it can find and the year that photo was taken.
- **Tag it with any actor's name**, like `@Bust Bot Vince Vaughn`, and it replies with that person's most recent photo.
- `@Bust Bot movie Elf 2003` posts a movie's cast on demand, which is handy for testing before the 18th.

## Where the photos come from

**How a photo is chosen (since Dec 13).** The sources below are no longer tried in order with the first hit winning. The bot gathers candidates from all of them and scores them together. For the recent photo, evidence of a late date counts most (a stated capture date, then a page that names the year), then whether the face looks the person's real age by the age model, then how well the face matches and how sharp it is. A film still loses to a real-life photo from the same year. For someone who has died, the same scoring finds the latest photo of them. The web search is skipped when Commons already has a dated photo from the last couple of years that looks their age. With nothing recent at all, it takes the latest dated Commons photo of any year or the TMDB headshot, whichever looks later. For the prime photo, a dated photo in the decade of their 20s scores highest, then one from their 20s to mid-30s, then an undated photo in which they look 20 to 38 and clearly younger than they are now, and last a frame from the movie being posted. A photo that shows them under 18, or looking it, is never used. When the searches cannot deliver a photo from their 20s and one from today, the pair is made as far apart as the photos found allow: the oldest they appear on the right, the youngest (as an adult) on the left.

1. **Wikimedia Commons, 2020 or later.** It looks at photos tagged with the person (via their Wikidata id from TMDB), their Commons category, and "Name in 2023"-style year categories. It only trusts the date the photo was *taken* (`DateTimeOriginal`), never the upload date. The caption reads "Photo from 2024". It prefers files named after the person, which skips most group shots and film stills.
2. **A TMDB still or promo shot from a 2020+ release** that TMDB users have tagged with the person. The year is the movie's release year, and the caption reads "Still from Barbie (2023)".
3. **Brave image search** if neither has anything from 2020 on. It searches "Name red carpet 2026" and "Name spotted 2026" (candid and paparazzi shots, in random order), then 2025, and so on back to 2020. It takes the first result that passes the poster/still filter. If that result's own title or link mentions the year, the caption reads "Photo likely from 2025". Otherwise it reads "Recent photo (year unknown)". The bot never makes up a year.
4. **The TMDB headshot** as the last resort, with "Photo (year unknown)".

**Prime and now.** Every post (movie or tag) shows two photos side by side: the person in their prime on the left, and the most recent photo on the right, each labeled. "Prime" is the decade that holds most of their 20s (a tie goes to the later decade), worked out from their birth year on Wikidata. Will Ferrell, born 1967, gets the 1990s. The bot uses a Commons photo dated in that decade at age 19 or older, then a tagged TMDB still or promo shot from a release in that decade. Failing that, it uses a Brave result for "Name 1990s", "Name 1990s movie still" or "Name red carpet 1994" (movie stills are allowed here) whose own page names a year in the decade, or names the decade itself, as long as the whole decade falls after they turned 18. Results labeled "then and now" or "through the years" are skipped.

**Faces.** Every movie still and web photo has to contain a clear face. The bot compares the faces in it with the person's TMDB headshot (OpenCV face recognition) and frames the panel on the one that matches. A group shot where nobody matches is skipped. The recognition model (~37 MB) is downloaded when the Docker image is built. If nothing qualifies, or their prime decade ended less than 5 years ago, only the recent photo is shown.

For someone who died before 2020, it uses their latest dated Commons photo from any year, and every caption for a person who has died adds "· died 2022".

A spot check of 39 actors from the lineup found a usable dated Commons photo for 21 of them (about half). The rest fall back to Brave.

## One-time setup

### 1. Fix the movie titles in the guide (required)

Right now every movie in the ErsatzTV guide has a blank title. That's an ErsatzTV quirk: the "Feature Presentation" bumper's custom title marks the whole guide entry as custom-titled, but the movie itself has no custom title, so the guide prints nothing. `ersatztv/movie.sbntxt` is ErsatzTV's own movie template with that one check fixed (plus the movie's TMDB/IMDb ids). It also gives the TV guide real movie titles.

```
sudo mkdir -p /home/mjsbroadbent/media/config/ersatztv/templates/channel-guide
sudo curl -fsSL https://raw.githubusercontent.com/mjsbroadbent/00sxmas/main/ersatztv/movie.sbntxt -o /home/mjsbroadbent/media/config/ersatztv/templates/channel-guide/movie.sbntxt
curl -s -X POST localhost:8409/api/channels/1/playout/reset; sleep 15
curl -s localhost:8409/iptv/xmltv.xml | grep -oE '<title[^>]*>[^<]*' | sed 's/<[^>]*>//' | head -30
```

Movie names should now show up in that list. In Jellyfin, refresh the guide data if it still shows blanks.

### 2. Get the three keys

**Discord bot token**
1. Go to <https://discord.com/developers/applications>, click **New Application**, and name it (e.g. "Bust Bot").
2. Open **Bot**, click **Reset Token**, and copy the token.
3. Open **OAuth2 → URL Generator**. Tick the `bot` scope, then the permissions **View Channels, Send Messages, Embed Links, Attach Files, Read Message History**. Open the generated URL and add the bot to your server.
4. In Discord, turn on **User Settings → Advanced → Developer Mode**, right-click the channel the bot should post in, and choose **Copy Channel ID**.

The bot doesn't need the "Message Content" intent, because Discord always gives bots the text of messages that tag them.

**TMDB key (free)**
1. Sign up at <https://www.themoviedb.org/signup>.
2. Go to **Settings → API**, request a **Developer** key for personal use, and fill in the short form.
3. Copy either the **API Key** or the **API Read Access Token**. Both work.

**Brave Search key**
1. Sign up at <https://api-dashboard.search.brave.com>.
2. Choose the **Search** plan's free tier. It includes $5 of credit a month, about 1,000 searches, and may ask for a card. The marathon will use about 150.
3. Under **API Keys**, create a key and copy it.

Brave is optional. Without it, anyone missing from Commons gets their TMDB headshot.

### 3. Run it on the server

```
git clone https://github.com/mjsbroadbent/00sxmas.git ~/00sxmas   # or: cd ~/00sxmas && git pull
cd ~/00sxmas/bustbot
cp .env.example .env
nano .env            # paste the token, channel id and keys
docker compose up -d --build
docker logs -f bustbot
```

You should see `logged in as …` and `watching http://localhost:8409/iptv/xmltv.xml`. Tag the bot with a name in Discord to test it.

To update later: `cd ~/00sxmas && git pull && cd bustbot && docker compose up -d --build`.

## Voting on photos

React to any of the bot's photo posts:

| Reaction | What happens |
|---|---|
| 👎 | Bans both photos for that person and edits the post to show the next best ones. |
| ◀️ / ▶️ | Swaps only the prime (left) or only the recent (right) photo. |
| ❌ | Deletes the post (anyone can). |
| :FRESH: / :BUSTED: | The server's custom emoji. Whichever reaches `STAMP_VOTES` (default 3) first on a person's post stamps the recent photo FRESH or BUSTED, and the post is then locked: no swaps, deletes or further stamps. While any FRESH/BUSTED vote is on an unstamped post it's also locked; removing the votes unlocks it. |

The bot removes your reaction afterwards so you can use it again (that needs the Manage Messages
permission in the channel; without it the reaction just stays).

To undo: tag the bot with `reset Vince Vaughn` to clear the banned photos for that person. `reset all` clears every vote (server admins only, i.e. Manage Server permission).

Bans live in `data/feedback.json`. Every vote (including 👍, which otherwise does nothing) is also logged to
`data/feedback-log.jsonl` with the photo's source, year and link, to see which sources get voted down.
The bot only remembers its last 400 posts, and forgets them on restart, so vote on recent posts.

## Settings (`.env`)

| Setting | Default | What it does |
|---|---|---|
| `DISCORD_TOKEN` | required | Bot token |
| `DISCORD_CHANNEL_ID` | blank | Channel for movie-start posts: the ID or a pasted channel link. Leave it blank to only answer tags. |
| `TMDB_API_KEY` | required | TMDB API key or read access token |
| `BRAVE_API_KEY` | blank | Brave Search key, for the fallback |
| `MIN_PHOTO_YEAR` | 2020 | Oldest Commons photo year that counts as "recent" |
| `TOP_N` | 6 | How many cast members to post |
| `LATE_LIMIT_MINUTES` | 15 | If the bot restarts mid-movie, it only posts if the movie started less than this long ago |
| `XMLTV_URL` | `http://localhost:8409/iptv/xmltv.xml` | ErsatzTV guide |
| `ACTIVE_FROM` / `ACTIVE_UNTIL` | `2026-12-12T22:55:00-07:00` / `2026-12-21T02:00:00-07:00` | Movie-start posts only happen in this window: from the final rerun pass (Sat Dec 12, 10:55 PM, Gremlins 11:05 PM) through the 00s marathon. Tags work any time. Set `ACTIVE_FROM` to an earlier time to test. |
| `WIKIMEDIA_CONTACT` | blank | An email or web page added to the bot's User-Agent for Wikimedia. Their policy asks for one, and they throttle anonymous clients harder. Optional. |
| `STAMP_VOTES` | 3 | Votes needed for a FRESH or BUSTED stamp (`BUSTED_VOTES` also works). |
| `FRESH_EMOJI` / `BUSTED_EMOJI` | FRESH / BUSTED | Names of the custom emoji that count as votes. |
| `MARATHON_CHANNEL_ID` | same as `DISCORD_CHANNEL_ID` | Channel (ID or link) for the automatic movie-start posts, if they should go somewhere other than tag replies. |
| `OMDB_API_KEY` | blank | Free key from omdbapi.com for reliable IMDb scores in the movie fact sheet. Without it the bot reads IMDb's page, which sometimes refuses bots. |
| `BRAVE_DRY_STOP` | 2 | Stop a web search after this many searches in a row that return nothing about the person. 0 never gives up (costs more). |
| `SAME_PERSON_SOLO` | 0.30 | How closely a photo with only one face must match the TMDB headshot (0 to 1). Raise it if wrong people get through; lower it if real photos get rejected. |
| `REF_PHOTOS` | 5 | How many TMDB headshots of a person are used as face references. More headshots from different years means fewer missed matches on old or recent photos. |
| `AGE_GAP_NOTE` | 20 | When the recent photo looks at least this many years off the person's real age, the caption says so ("Est. 45 · now 88"). The age model tends to guess older people 10 to 15 years young, so lower values flag genuine photos. |
| `TV_MIN_MINUTES` | 5 | TV episodes get an info box when they start (show facts plus the episode's director, writer and guest stars). Items shorter than this, and season-0 extras such as bumpers, are skipped. |
| | | Movie-start posts get a fact sheet (Wikipedia, IMDb and Letterboxd scores, credits, money, dates). Tag lookups only do when they start with `info` (`@BustBot info Elf`), which also works for people (breakout role, best-known parts, highest-grossing film, awards, relationships, from TMDB, Wikidata and Wikipedia; cached a week). The bot gathers each sheet as soon as the movie shows up in the guide for the marathon window, retries a missing score hourly, and keeps sheets 3 days in `/data/wikimedia-cache.json`. |
| `AGE_CANDIDATES` | 3 | How many undated recent web photos to compare. The one where the person looks oldest (by an age-estimation model) is used, so a throwback photo in a new article loses. 0 or 1 turns this off. |
| `SKIP_TITLES` | blank | Movie titles to never post for, separated by `|` |

If a title search picks the wrong film (e.g. *Inside* or *Dead End*), add `"Guide Title": <tmdb id>` to `overrides.json` and run `docker compose restart`. Test a film first with `@Bust Bot movie Inside 2007`.

## How it detects a movie start

Every 20 seconds it reads the ErsatzTV XMLTV guide. When a guide entry tagged "Movie" is on now and hasn't been posted yet, it posts. The guide entry starts with the pre-roll bumper, so the post lands a few seconds before the film. It also fetches the next movie's photos 10 minutes ahead, so the post is instant. TV episodes, clips and the Yule Log are skipped. Posted movies are saved in `data/posted.json`, so a restart won't post twice.

The Jellyfin webhook isn't used: for a Live TV channel, Jellyfin only reports the channel, not the movie.
