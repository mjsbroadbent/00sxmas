# 00s Xmas Marathon — Project Handoff

_Written Sun Dec 6, 2026, ~1 AM Vancouver time. Covers everything from the original chat session up to this point._

---

## 1. The event

- **What:** The annual Christmas movie marathon, one decade per year. The 80s and 90s are done; **2026 is the 2000s (2000–2009 releases only).**
- **When:** Starts **Friday Dec 18, 2026 at 9:00 PM Vancouver time** (moved from 10 PM on Dec 7) and runs straight through to **Elf, which ends Sunday Dec 20 at 10:25 PM**. That's about 49.5 hours with no breaks. Before that there's a pre-show of ads and clips (from about 8:12 PM) that doesn't count toward the runtime.
- **Audience:** Men around 40 who like horror and so-bad-it's-good movies (RedLetterMedia *Best of the Worst* fans). Boring films get cut unless they're absolute classics. Night 1 leans toward the worst of the worst, night 2 toward horror. **Prime time (about 9 PM–2 AM) should be funny trash.** Viewers keep different sleep schedules, so don't plan around sleep. The host usually stays up until morning and then sleeps until the afternoon.
- **Who watches where:** Some people are in the room and some are remote. **Discord is the chat.** The Discord computer in the room has to be the host's laptop.

## 2. Standing rules (follow these exactly)

1. **The Jellyfin playlist "00s Xmas" is the canonical running order.** When the user says "reorder", it means **reorder the website (and the sheet/schedule) to match the playlist.** Never touch the playlist.
2. **Runtimes and start times always come from actual file lengths,** never from IMDb or Wikipedia.
3. When offering choices, number them and label each option A or B, **with Claude's pick always as A**, so the user can reply with something like "1a 2b".
4. If a limit stops you, say so plainly. Don't moralize.
5. **Merge your own PRs without asking.**
6. **AI video generation costs money.** Do one clip at a time, take one take only, and get the user's OK before the next clip or any retake.
7. No real public figures in generated bumpers (an Osama bin Laden bumper was declined; the War on Christmas one uses a fictional villain).

## 3. Lineup (playlist order, times from file lengths + bumpers)

| Start | Title | Min |
|---|---|---|
| Fri 9:00 PM | The Alpha-Bots Christmas | 29 |
| Fri 9:29 PM | Christmas Vacation 2: Cousin Eddie's Island Adventure | 82 |
| Fri 10:51 PM | Johnson Family Christmas Dinner | 70 |
| Sat 12:01 AM | Holiday Heart | 97 |
| Sat 1:37 AM | Christmas on Mars | 84 |
| Sat 3:01 AM | Home Alone 4 | 84 |
| Sat 4:25 AM | Holiday in Handcuffs | 90 |
| Sat 5:55 AM | Eight Crazy Nights | 76 |
| Sat 7:12 AM | Christmas with the Kranks | 99 |
| Sat 8:51 AM | The Santa Clause 3: The Escape Clause | 92 |
| Sat 10:23 AM | Elf Bowling the Movie: The Great North Pole Elf Strike | 83 |
| Sat 11:46 AM | The Office – Christmas Party | 30 |
| Sat 12:16 PM | It's Always Sunny in Philadelphia – A Very Sunny Christmas | 20 |
| Sat 12:36 PM | Bad Santa | 100 |
| Sat 2:16 PM | Kiss Kiss Bang Bang | 103 |
| Sat 3:59 PM | The Hebrew Hammer | 81 |
| Sat 5:20 PM | Reindeer Games | 105 |
| Sat 7:05 PM | Family Guy – A Very Special Family Guy Freakin' Christmas | 23 |
| Sat 7:27 PM | Futurama – A Tale of Two Santas | 23 |
| Sat 7:50 PM | South Park – Woodland Critter Christmas | 22 |
| Sat 8:12 PM | Interlude (ephemera X15, 16, 17, 3, 18) | 12 |
| Sat 8:24 PM | Treevenge (short) | 16 |
| Sat 8:40 PM | The Gingerdead Man | 71 |
| Sat 9:51 PM | Santa's Slay | 85 |
| Sat 11:16 PM | Two Front Teeth | 75 |
| Sun 12:30 AM | Jack Frost 2: Revenge of the Mutant Killer Snowman | 93 |
| Sun 2:04 AM | A Christmas Tale | 75 |
| Sun 3:19 AM | Black Christmas | 93 |
| Sun 4:51 AM | Inside | 80 |
| Sun 6:11 AM | Dead End | 83 |
| Sun 7:34 AM | The Children | 85 |
| Sun 8:59 AM | Tokyo Godfathers | 93 |
| Sun 10:33 AM | The Polar Express | 100 |
| Sun 12:13 PM | How the Grinch Stole Christmas | 105 |
| Sun 1:58 PM | A Christmas Carol | 96 |
| Sun 3:34 PM | Interlude (ephemera X8, 11, 1, 13) | 17 |
| Sun 3:51 PM | The O.C. – The Best Chrismukkah Ever | 43 |
| Sun 4:34 PM | Friends – The One with the Holiday Armadillo | 22 |
| Sun 4:56 PM | Bridget Jones's Diary | 97 |
| Sun 6:33 PM | Love Actually | 135 |
| Sun 8:48 PM | Elf → ends **10:25 PM** | 97 |

**Swaps already made:**
- Elf Bowling replaced The Ice Harvest.
- Holiday in Handcuffs replaced Surviving Christmas.
- The Hebrew Hammer replaced In Bruges.
- Reindeer Games stays.

**Other decisions:**
- P2 was removed.
- Dec 7: the playlist added Holiday Heart and Tokyo Godfathers (after The Children) and dropped Silent Night, Zombie Night.
- The user accepted Mariah Carey as a 00s exception (canon vs. charts).

**Pre-show (about 8:12–9:00 PM):**
- The WPIX Yule Log fills until 9:12.
- Then ephemera clips X4, 2, 5, 7, 9, 10, 12, 6, 14 play.
- The Yule Log fills again up to exactly 9:00 PM.
- In the user's arrangement, the news clips go first and Dick in a Box, Christmas sweater party, Mean Girls and Destiny's Child go together at the end.

## 4. Website — repo `mjsbroadbent/00sxmas`

- A single `index.html` (GitHub Pages) with a countdown to `2026-12-18T21:00:00-07:00`, a kicker that reads "49 hours", an end line ("Elf ends Sunday, December 20 at 10:25 PM") and lineup cards.
- **Time zone:** B.C. has been **permanently UTC-7 since 2026**, so always use `-07:00`.
- Cards are `<a class="film">` for titles, plus TV-episode cards. Interludes are `<div class="film interlude" data-dur="11.86">` (and `17.46`).
- **Tools (in `tools/`):**
  - `python3 tools/runtimes.py`: run it from the repo root. It recalculates every start time, runtime, the end line and the end countdown from `tools/durations.json`. Titles match by longest prefix, so "Elf Bowling" doesn't pick up Elf's length. It adds the pre-movie bumper length before every `<a class="film">`, cycling through `BUMP=[26.037, 10.027×5]`. **When new bumpers are added to the rotation, append their lengths to BUMP** (bumper #6 = 10.027).
  - `python3 tools/move_cards.py '[["Title","After this title"], ...]'` moves cards without recalculating. Run `runtimes.py` after it.
  - `tools/durations.json` holds the actual file lengths in minutes. **Update it when a file changes.**
- **Spreadsheet:** there's also a Sheets artifact copy of the lineup: workbook node `631ddc48-4ee9…`, sheet "Marathon", id `10efe3d7-a586-4c9c-a841-876fa3fa6c08`, last at revision 37. Keep it in sync with the site.

## 5. Streaming setup — live channel

**Server**
- Ubuntu Server at `192.168.4.47`, login `mjsbroadbent@homeserver`.
- Hardware: i5-4570, HD 4600, 12 GB RAM.
- Docker compose lives at `/home/mjsbroadbent/media/docker-compose.yml` and uses host networking.
  - **Jellyfin** on `:8096`, with `/mnt/media` mounted at `/media`.
  - **ErsatzTV** on `:8409`, image `ghcr.io/ersatztv/ersatztv:latest` (v26.3.0).
    - Config at `/home/mjsbroadbent/media/config/ersatztv` mounted at `/root/.local/share/ersatztv`.
    - `/mnt/media:/media:ro`, `/dev/dri`, `TZ=Etc/GMT+7` (the container's tzdata is stale, so it uses a fixed offset).

**ErsatzTV**
- FFmpeg profile "1080p VAAPI h264 aac": VAAPI with the i965 driver, `/dev/dri/renderD128`, 6000 kbps, buffer 12000. An x265 10-bit source uses about 1.2 of the 4 cores.
- Libraries:
  - Movies = `/media/Movies` (id 1)
  - Shows = `/media/TV` + `/media/Ephemera` (id 2)
- Channel 1 "00s Xmas", group Marathon, MPEG-TS.
- **Sequential playout** from `/root/.local/share/ersatztv/marathon.yaml`. The repo copy is `ersatztv/marathon.yaml`; the repo version is the source of truth.
  - Content uses the `- search:` / `key` / `query` / `order` form. Movies are matched by `title` + `release_date:YYYY*`, episodes by show/season/episode.
  - `sequence: feature_bumper` plays one bumper with the custom title "Feature Presentation". It's switched on with `pre_roll: true` before movie runs and off for episodes and clips.
  - The bumper query is Season 0, episodes 2–12. They rotate in episode order.
  - The Yule Log (S00E01) fills gaps with `pad_until` + `trim`, so there's never offline time.
  - The schema is `ErsatzTV/Resources/sequential-schedule.schema.json` in the ErsatzTV repo. Validate with Python `jsonschema` before shipping.
- **Run API calls from the server shell** (Claude's browser pane can open the ErsatzTV page but its fetch calls fail). Rescan + reset + guide check in one go:
  ```
  curl -s -X POST localhost:8409/api/libraries/2/scan; sleep 30; curl -s -X POST localhost:8409/api/channels/1/playout/reset; sleep 15; curl -s localhost:8409/iptv/xmltv.xml | grep -oE '<(title|sub-title)[^>]*>[^<]*' | sed 's/<[^>]*>//' | head -40
  ```
  (Movie titles come out blank in that grep. That's expected; the order still checks.)
- **API endpoints:**
  - `POST /api/libraries/{id}/scan`
  - `POST /api/channels/1/playout/reset`
  - `GET /api/sessions`
  - `DELETE /api/session/1` (kicks a stuck stream)

**Jellyfin Live TV**
- M3U tuner: `http://192.168.4.47:8409/iptv/channels.m3u`
- XMLTV: `http://192.168.4.47:8409/iptv/xmltv.xml?x=2`. Change the query string and re-add the provider if the guide is stuck on stale data.

**Getting files to the server**
- Commit them to the repo under `ersatztv/`. The user then pulls them with `sudo curl -fsSL https://raw.githubusercontent.com/mjsbroadbent/00sxmas/main/ersatztv/<file> -o <dest>`.

**"Xmas Ephemera" fake show** (Jellyfin/ErsatzTV)
- Season 1 holds the YouTube ad and clip pieces, numbered X1–X18.
- Folder on the server: `/mnt/media/Ephemera/Xmas Ephemera/Season 00/`. Files are named `Xmas Ephemera - S00Exx - Name.ext`.
- Season 00 holds:
  - E01: WPIX Yule Log
  - E02: Feature Presentation (the original sleigh bumper, front trimmed 4 s, 26.04 s)
  - E03: Smartphone Ad
  - E04: War on Christmas
  - E05: Airport Security
  - E06: Y2K
  - E07: Cribs
  - E08: Social Profile (Santa bumper #6)
  - E03–E08 are all 10.03 s.

## 5b. Discord cast bot (`castbot/`)

- Posts the top 6 billed cast with their most recent photo when each movie starts, and answers `@bot <actor name>`. Setup steps are in `castbot/README.md`.
- Detects movie starts by polling the XMLTV guide. That needs `ersatztv/movie.sbntxt` installed at `config/ersatztv/templates/channel-guide/movie.sbntxt`, which fixes the blank movie titles in the guide.
- Photo order: Commons photo taken 2020 or later (with year) → Brave image search ("recent", no year) → TMDB headshot. Never invent a year.

## 6. Open tasks

1. ~~Re-download the fixed `marathon.yaml`~~ **Done Dec 6, 1 AM.** The server has the season-1 fix. After a rescan and reset, the guide shows 9 Pre-show clips with the Yule Log on either side and no bumpers. Pre-roll bumpers don't appear in the XMLTV guide (they're folded into the next movie's guide entry), so to see them, go to ErsatzTV → Playouts → 00s Xmas.
2. **Santa bumpers #6–10:**
   - **#6 (Santa's 2006 social-network profile) is done and installed** as `Xmas Ephemera - S00E08 - Social Profile.mp4`. It's 10.03 s, 720p/24 fps, with audio; repo copy `ersatztv/bumper08.mp4`, prompt in the appendix. It's already counted in the site times.
   - **#7–10 still need generating.** Their prompts are in the earlier chat. Paste them into the project.
   - **Route:** the user's Gemini API key (the route another thread used). Do NOT use ComfyUI's Comfy.org partner nodes. #6 went through ComfyUI's `GeminiVideoOmniV2` (Omni Flash 1.1), which billed **Comfy.org credits**, not Gemini. The user uses ComfyUI for local image generation and RunPod, not for this.
   - Don't put a duration in the prompts; clips default to 10 s. One take each, and get the OK between clips.
   - **After each one is approved:** commit it as `ersatztv/bumperNN.mp4` and have the user download it into `/mnt/media/Ephemera/Xmas Ephemera/Season 00/` as `Xmas Ephemera - S00E09 - <Name>.mp4` (then E10–E12). Then rescan, reset (command below), add its length to `BUMP` in `tools/runtimes.py` (#6 already counted), run the script, and update the sheet.
3. **Friday Dec 18 afternoon:** reset playout 1. The schedule uses time of day only (`pad_until`), so a reset that day lands the pre-show and the 9 PM start correctly.
4. **After fiber goes in (Tue Dec 8):** remote access for remote friends (domain + HTTPS + port forward on the eero), a speed test, and a test watch with a remote friend. Remote viewers can use Jellyfin apps; Plex was asked about.
5. Rehearsal status: the channel works end to end, and a test ran on the TV. Once, the Jellyfin TV app crashed and signed the user out while the stream was stalled on an offline gap. The Yule Log padding fixed that.

## 7. Side project — New Year's "Holiday Horror" marathon

- **Format:** 12 horror/thriller films, one per month, each tied to a holiday or theme for that month.
- **Previous year's sheet:** https://docs.google.com/spreadsheets/d/1IhVvdvdwOoQxjZvjVzORq0QWRdDQttIwP2fG1p-D3I4
- **Film rules:** obscure if it's well made (no Jaws or Midsommar); otherwise trash.
- **Locked:** January = New Year's.
- **Holiday rules:** themes must be holidays a Canadian crowd knows. Fourth of July is OK by osmosis. Memorial Day is too obscure. Graduation is June, not May. Generic seasonal themes are allowed. "First snow" was removed.
- **Ruled out:** Family Day, Ides of March, tax season, Star Wars Day, Oktoberfest, National Indigenous Peoples Day, prom season, Canadian Thanksgiving, and long weekends with no cultural meaning (e.g. BC Day). Christmas is the hard slot, since 80s and 90s Christmas marathons already happened.
- **Next step:** finish choosing one holiday or theme per month, then pick films.

---

## Appendix — Bumper #6 prompt (no duration)

> A cheesy mid-2000s cable TV channel bumper. Close-up of a chunky beige CRT monitor showing a garish 2006-style social network profile page belonging to SANTA: glittery animated snowflake background, a pixelated profile photo of Santa doing a mirror selfie with a silver flip phone, a status line reading 'Mood: jolly', a 'Top 8 Friends' grid of reindeer headshots, and a blinking hit counter. The page's auto-play music blasts a tinny pop-punk version of Jingle Bells. A mouse cursor clicks a glittering button labeled 'FEATURE PRESENTATION' and the page bursts into sparkly chrome WordArt text: 'Feature Presentation' with 'The 00s Xmas Marathon' underneath. An over-excited announcer voice says: 'Santa just added you as a friend. And now... our feature presentation!'

Every bumper ends on "Feature Presentation" + "The 00s Xmas Marathon" so they all work as pre-rolls.
