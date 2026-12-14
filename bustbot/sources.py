"""Cast and photo lookups: TMDB for cast, Wikimedia Commons for dated photos,
Brave image search as the undated fallback, TMDB headshot as the last resort."""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import html
import json
import io
import logging
import os
import random
import threading
import re
import unicodedata
import time
from contextlib import nullcontext as _nullcontext
from dataclasses import dataclass, field
from pathlib import Path

import aiohttp
from PIL import Image, ImageDraw, ImageFont

log = logging.getLogger("bustbot.sources")

# Wikimedia throttles anonymous-looking clients hard. WIKIMEDIA_CONTACT (an email or URL) is added to the
# User-Agent, as their policy asks, which earns more generous limits.
_contact = os.environ.get("WIKIMEDIA_CONTACT", "").strip()
UA = "00sXmasBustBot/1.1 (private Discord bot" + (f"; {_contact}" if _contact else "") + ") aiohttp"
TMDB = "https://api.themoviedb.org/3"
TMDB_IMG = "https://image.tmdb.org/t/p/w780"
TMDB_IMG_FULL = "https://image.tmdb.org/t/p/original"   # stills: w780 is too small once cropped to a face
COMMONS = "https://commons.wikimedia.org/w/api.php"
WIKIDATA = "https://www.wikidata.org/w/api.php"
BRAVE_IMG = "https://api.search.brave.com/res/v1/images/search"

YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
# Brave results that are never a usable photo of the person: posters, covers, merch, watermarked stock,
# collages, drawings.
BRAVE_JUNK_RE = re.compile(
    r"poster|one.?sheet|key ?art|\bcover\b|dvd|blu.?ray|vhs|wallpaper|"
    r"amazon\.|ebay\.|etsy\.|redbubble|teepublic|fandango|rottentomatoes|"
    r"getty ?images|stock photo|shutterstock|alamy|dreamstime|istockphoto|depositphotos|123rf|"
    r"then and now|then vs\.? now|through the years|transformation|evolution|before and after|"
    r"funko|\bmeme|quote|\bgif\b|cartoon|drawing|illustration|\bart\b|fanart|ai.?generated", re.I)
# Film stills and promo shots: fine for the prime photo (its year is checked), but not for "recent",
# where an undated still could be from any decade.
BRAVE_STILL_RE = re.compile(
    r"\bstill\b|screenshot|screen ?cap|\bscene\b|trailer|\bcast\b|season \d|episode|"
    r"imdb\.com/title|themoviedb\.org/movie|promo", re.I)
SKIP_FILE_RE = re.compile(r"signature|autogra|hand ?prints?|foot ?prints?|handabdr|record label|\bvinyl\b|"
                          r"\b(?:45|single|album|lp)\b.*\b(?:label|cover|sleeve)\b|sleeve|discogs|\bstill\b|screenshot|screen ?cap|trailer|protagonists|\bgrave\b|\bstar on\b|walk of fame|poster|logo|\.svg$|\.pdf$|\.tif", re.I)


FACE_MODEL = os.environ.get("FACE_MODEL", str(Path(__file__).with_name("face_yunet.onnx")))
# SFace recognition model (Apache-2.0, ~37 MB), downloaded at Docker build time. Without it the bot falls
# back to "largest face".
FACE_REC_MODEL = os.environ.get("FACE_REC_MODEL", str(Path(__file__).with_name("face_sface.onnx")))
SAME_PERSON = 0.30      # cosine similarity; OpenCV suggests 0.363, a bit lower allows for 20+ years of ageing
# A lone face only has to not be clearly someone else. 0.18 let strangers through (Dec 13). Tested: same person 0.72+, a different person up to 0.22.
SAME_PERSON_SOLO = float(os.environ.get("SAME_PERSON_SOLO", "0.30"))
# Age estimation (DEX VGG-16 trained on IMDB-WIKI celebrity photos, ONNX Model Zoo, Apache-2.0, ~540 MB,
# downloaded in the Dockerfile). Used only to rank a few recent candidates of one person by apparent age.
REF_PHOTOS = int(os.environ.get("REF_PHOTOS", "5"))    # TMDB headshots used as face references per person
AGE_MODEL = os.environ.get("AGE_MODEL", str(Path(__file__).with_name("age_dex.onnx")))
AGE_CANDIDATES = int(os.environ.get("AGE_CANDIDATES", "3"))
BRAVE_DRY_STOP = int(os.environ.get("BRAVE_DRY_STOP", "2"))   # give up after this many searches in a row
                                                              # with nothing about the person (0 = never)
AGE_TOLERANCE = 14        # celebrities often look younger than they are; the model's own error is ~5 years
_cv = {"lock": threading.Lock()}

Face = tuple[float, float, float]     # (centre x, centre y, height) as fractions of the image


def _faces(jpg: bytes, want_features: bool):
    """[(face_tuple, feature_or_None)] for every clear face (at least 5% of the image height)."""
    import cv2
    import numpy as np
    with _cv["lock"]:
        if "det" not in _cv:
            _cv["det"] = cv2.FaceDetectorYN.create(FACE_MODEL, "", (320, 320), 0.75)
            _cv["rec"] = (cv2.FaceRecognizerSF.create(FACE_REC_MODEL, "")
                          if os.path.exists(FACE_REC_MODEL) else None)
            if not _cv["rec"]:
                log.warning("no face recognition model at %s: using the largest face", FACE_REC_MODEL)
        img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return []
        h, w = img.shape[:2]
        scale = 800 / max(h, w)
        if scale < 1:
            img = cv2.resize(img, (round(w * scale), round(h * scale)))
            h, w = img.shape[:2]
        _cv["det"].setInputSize((w, h))
        _, rows = _cv["det"].detect(img)
        out = []
        for r in rows if rows is not None else []:
            x, y, fw, fh = r[:4]
            if fh / h < 0.05:
                continue
            feat = None
            if want_features and _cv["rec"] is not None:
                feat = _cv["rec"].feature(_cv["rec"].alignCrop(img, r))
            out.append(((float((x + fw / 2) / w), float((y + fh / 2) / h), float(fh / h)), feat))
        return out


def _similarity(a, b) -> float:
    import cv2
    with _cv["lock"]:
        return float(_cv["rec"].match(a, b, cv2.FaceRecognizerSF_FR_COSINE))


def pick_face(jpg: bytes, ref, strict: bool = False) -> tuple[Face | None, str, float | None]:
    """Choose the person's face in a photo. With reference features (from their headshots), take the
    face that matches best and reject photos where nobody matches; without any, take the largest
    face. Returns (face or None, reason, match score or None)."""
    # ref is one feature or several (headshots from different years): a face scores its best match.
    refs = ref if isinstance(ref, list) else [] if ref is None else [ref]
    try:
        faces = _faces(jpg, bool(refs))
    except Exception as e:  # noqa: BLE001
        log.warning("face detection unavailable: %s", e)
        return None, "no detector", None
    if not faces:
        return None, "no face", None
    if not refs or faces[0][1] is None:
        big = max(faces, key=lambda f: f[0][2])
        return (big[0], "largest", None) if big[0][2] >= 0.07 else (None, "face too small", None)
    scored = sorted(((max(_similarity(r, f[1]) for r in refs), f[0]) for f in faces), reverse=True)
    best, face = scored[0]
    need = SAME_PERSON_SOLO if len(faces) == 1 and not strict else SAME_PERSON
    if best >= need:
        return face, f"match {best:.2f}", best
    return None, f"no match (best {best:.2f} of {len(faces)} faces)", best


def ref_feature(jpg: bytes):
    """Feature of the largest face in a headshot, used as the reference for pick_face."""
    try:
        faces = _faces(jpg, True)
    except Exception as e:  # noqa: BLE001
        log.warning("face recognition unavailable: %s", e)
        return None
    faces = [f for f in faces if f[1] is not None]
    return max(faces, key=lambda f: f[0][2])[1] if faces else None


MIN_CROP_PX = 360         # the side-by-side panel is 640px tall; allow at most ~1.8x upscaling
WANT_CROP_PX = 480        # zoom out (show more of the photo) until the crop is at least this tall
MIN_FACE_PX = 56          # below this the face itself is a smudge, however the crop is framed


def crop_height(w: int, h: int, face: Face) -> float:
    """Height in source pixels of the crop side_by_side takes around a face: head-and-shoulders, zoomed
    out when the face is small so the panel isn't a blown-up blur, never bigger than the photo allows."""
    return min(h, w / 0.8, max(face[2] * h * 3.2, h * 0.35, WANT_CROP_PX))


def apparent_age(jpg: bytes, face: Face | None) -> float | None:
    """Estimated age of the face in years, or None without a model or face."""
    if not face or not os.path.exists(AGE_MODEL):
        return None
    import cv2
    import numpy as np
    with _cv["lock"]:
        if "age" not in _cv:
            _cv["age"] = cv2.dnn.readNetFromONNX(AGE_MODEL)
        img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return None
        h, w = img.shape[:2]
        cx, cy, side = face[0] * w, face[1] * h, face[2] * h * 1.4    # DEX was trained with ~40% margin
        crop = img[int(max(cy - side / 2, 0)):int(min(cy + side / 2, h)),
                   int(max(cx - side / 2, 0)):int(min(cx + side / 2, w))]
        if crop.size == 0:
            return None
        _cv["age"].setInput(cv2.dnn.blobFromImage(crop, 1.0, (224, 224), (0, 0, 0), swapRB=False))
        p = _cv["age"].forward()[0]
        return float((p * np.arange(len(p))).sum() / p.sum())


def find_face(jpg: bytes) -> Face | None:
    return pick_face(jpg, None)[0]


@dataclass
class Photo:
    image: bytes                 # JPEG bytes, already resized
    year: int | None             # capture year, only when a source states it
    source: str                  # "commons" | "brave" | "tmdb"
    credit: str = ""             # attribution line
    page: str = ""               # link to the source page
    likely_year: int | None = None  # Brave only: the searched year, when the result itself mentions it
    era: str = ""                # Brave only: a decade the result mentions, e.g. "1990s"
    from_title: str = ""         # TMDB still: the movie/show it's from
    face: tuple[float, float, float] | None = None   # (cx, cy, height) as fractions, if a face was found
    looks: float | None = None   # the age the face looks, by the age model
    match: float | None = None   # how well the face matched their headshots (0.3 passes, 0.7+ is certain)
    px: float = 0                # height in source pixels of the crop around the face
    peak: bool = False           # found by the peak search: an undated one makes no claim to be recent


@dataclass
class CastMember:
    name: str
    character: str = ""
    tmdb_id: int | None = None
    profile_path: str | None = None
    photo: Photo | None = None
    died: int | None = None      # death year from Wikidata, if any
    born: int | None = None      # birth year from Wikidata, if any
    then: Photo | None = None    # photo from their prime (roughly ages 22-35), for then-and-now
    stamp: str = ""              # "busted" / "fresh" once voted: stamped on the recent photo, post locked


@dataclass
class Movie:
    title: str
    year: int | None
    tmdb_id: int
    cast: list[CastMember] = field(default_factory=list)
    info: dict = field(default_factory=dict)     # see Sources.movie_info
    animated: bool = False                       # marathon posts skip cast photos for animation


BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0 Safari/537.36")
OMDB_KEY = os.environ.get("OMDB_API_KEY", "").strip()


class Sources:
    brave_paid = 0          # searches actually sent to Brave (cache hits are free)

    def __init__(self, session: aiohttp.ClientSession, tmdb_key: str, brave_key: str | None,
                 min_year: int = 2020):
        self.s = session
        self.tmdb_key = tmdb_key.strip()
        self.brave_key = (brave_key or "").strip() or None
        self.min_year = min_year
        self._brave_lock = asyncio.Lock()
        self._wm_sem = asyncio.Semaphore(2)          # at most 2 Wikimedia requests at a time
        self._brave_last = 0.0
        self._brave_dead_until = 0.0
        self._photo_cache: dict[str, tuple] = {}
        self._wm_block_until = 0.0
        # Commons/Wikidata results are kept on disk for a week, so restarts and repeat actors skip
        # Wikimedia entirely.
        self._disk_path = Path(os.environ.get("CACHE_FILE", "/data/wikimedia-cache.json"))
        try:
            self._disk = json.loads(self._disk_path.read_text())
        except (OSError, ValueError):
            self._disk = {}
        # Nothing in it is used after 7 days, and the file is rewritten whole on every save.
        old = [k for k, v in self._disk.items()
               if not (isinstance(v, list) and v and isinstance(v[0], (int, float)) and time.time() - v[0] < 8 * 86400)]
        for k in old:
            del self._disk[k]
        self._disk_dirty, self._disk_saved = bool(old), float("-inf")   # monotonic() can be under 30 on a fresh boot
        # Reaction feedback: photos voted down never come back for that person.
        self._fb_path = Path(os.environ.get("FEEDBACK_FILE", "/data/feedback.json"))
        try:
            self._fb = json.loads(self._fb_path.read_text())
        except (OSError, ValueError):
            self._fb = {}
        self._fb.setdefault("banned", {})
        self._fb.setdefault("pinned", {})

    # ------------------------------------------------------------- feedback
    @staticmethod
    def person_key(member: CastMember) -> str:
        return str(member.tmdb_id or member.name.casefold())

    @staticmethod
    def photo_id(jpg: bytes) -> str:
        return hashlib.sha1(jpg).hexdigest()[:16]

    def is_banned(self, member: CastMember, jpg: bytes) -> bool:
        return self.photo_id(jpg) in self._fb["banned"].get(self.person_key(member), [])

    def _save_fb(self):
        try:
            self._fb_path.parent.mkdir(parents=True, exist_ok=True)
            self._fb_path.write_text(json.dumps(self._fb))
        except OSError as e:
            log.warning("could not save feedback: %s", e)

    def forget(self, member: CastMember) -> None:
        """Drop cached picks so the next lookup searches again (after a vote)."""
        k = self.person_key(member)
        self._photo_cache.pop(k, None)
        self._photo_cache.pop(f"prime:{k}", None)

    def ban(self, member: CastMember, photo: Photo, slot: str) -> None:
        k = self.person_key(member)
        ids = self._fb["banned"].setdefault(k, [])
        pid = self.photo_id(photo.image)
        if pid not in ids:
            ids.append(pid)
        self._save_fb()
        self.forget(member)

    def reset(self, member: CastMember | None = None) -> tuple[int, int]:
        """Clear banned photos (and any kept ones from the old 👍 feature) for one person, or everyone.
        Returns (kept, bans) cleared."""
        keys = [self.person_key(member)] if member else list(set(self._fb["pinned"]) | set(self._fb["banned"]))
        pins = bans = 0
        for k in keys:
            pins += len(self._fb["pinned"].pop(k, {}))
            bans += len(self._fb["banned"].pop(k, []))
            self._photo_cache.pop(k, None)
            self._photo_cache.pop(f"prime:{k}", None)
        self._save_fb()
        return pins, bans

    def _wm_blocked(self) -> bool:
        return time.monotonic() < self._wm_block_until

    def _wm_throttled(self, retry_after: str | None) -> None:
        try:
            wait = float(retry_after or "")
        except ValueError:
            wait = 0
        wait = max(wait, 90)
        if not self._wm_blocked():
            log.warning("Wikimedia is throttling us: skipping it for %.0f s%s", wait,
                        "" if _contact else " (set WIKIMEDIA_CONTACT to help)")
        self._wm_block_until = time.monotonic() + wait

    async def _get_json(self, url: str, params: dict | None = None, headers: dict | None = None):
        h = {"User-Agent": UA, "Accept": "application/json"}
        h.update(headers or {})
        wikimedia = "wikimedia.org" in url or "wikidata.org" in url or "wikipedia.org" in url
        if wikimedia:
            # When Wikimedia throttles, waiting it out stacked up into minutes across 6 people. Instead,
            # skip it for a while and let TMDB stills / Brave fill in.
            if self._wm_blocked():
                raise RuntimeError("Wikimedia skipped (throttled recently)")
        async with self._wm_sem if wikimedia else _nullcontext():
            if wikimedia and self._wm_blocked():
                raise RuntimeError("Wikimedia skipped (throttled recently)")
            async with self.s.get(url, params=params, headers=h, timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status == 200:
                    data = await r.json(content_type=None)
                    if isinstance(data, dict) and (data.get("error") or {}).get("code") == "maxlag":
                        self._wm_throttled("30")
                        raise RuntimeError("Wikimedia lagged")
                    return data
                if wikimedia and r.status in (429, 503):
                    self._wm_throttled(r.headers.get("Retry-After"))
                body = (await r.text())[:200]
                raise RuntimeError(f"GET {url} -> {r.status}: {body}")

    async def _get_bytes(self, url: str, limit: int = 15_000_000) -> bytes | None:
        if "wikimedia.org" in url and self._wm_blocked():
            return None
        try:
            async with self._wm_sem if "wikimedia.org" in url else _nullcontext():
                return await self._download(url, limit)
        except Exception as e:  # noqa: BLE001
            log.info("image download failed %s: %s", url, e)
            return None

    async def _download(self, url: str, limit: int) -> bytes | None:
        async with self.s.get(url, headers={"User-Agent": UA}, timeout=aiohttp.ClientTimeout(total=10)) as r:
            if r.status != 200 or not r.headers.get("Content-Type", "").startswith("image/"):
                log.warning("image download %s -> HTTP %s %s", url[:120], r.status, r.headers.get("Content-Type", ""))
                return None
            # content.read(n) returns only what has arrived so far, so read until the end.
            buf = bytearray()
            async for chunk in r.content.iter_chunked(65536):
                buf += chunk
                if len(buf) > limit:
                    return None
            return bytes(buf)

    @staticmethod
    def _to_jpeg(data: bytes, max_side: int = 1800) -> bytes | None:
        try:
            im = Image.open(io.BytesIO(data))
            im = im.convert("RGB")
            im.thumbnail((max_side, max_side))
            if min(im.size) < 120:
                return None
            out = io.BytesIO()
            im.save(out, "JPEG", quality=87)
            return out.getvalue()
        except Exception as e:  # noqa: BLE001
            log.warning("couldn't decode image (%d bytes): %s", len(data), e)
            return None

    # ------------------------------------------------------------------ faces
    async def _ref(self, member: CastMember):
        """Reference face features from the person's TMDB headshots (cached): the main one plus up to
        REF_PHOTOS - 1 more. TMDB usually has headshots from different years, and a face that has aged
        30 years scores about as low against a single headshot as a stranger does."""
        key = f"ref:{member.tmdb_id or member.name.casefold()}"
        if key not in self._photo_cache:
            self._photo_cache[key] = (time.time(), asyncio.ensure_future(self._fetch_refs(member)), None)
        feats, complete = await asyncio.shield(self._photo_cache[key][1])
        if not complete:                 # a download failed: try again next time rather than keep a gap
            self._photo_cache.pop(key, None)
        return feats or None

    async def _fetch_refs(self, member: CastMember) -> tuple[list, bool]:
        paths, complete = ([member.profile_path] if member.profile_path else []), True
        if member.tmdb_id and REF_PHOTOS > 1:
            try:
                d = await self.tmdb(f"/person/{member.tmdb_id}/images")
                more = sorted(d.get("profiles") or [], key=lambda p: -(p.get("vote_count") or 0))
                paths += [p["file_path"] for p in more if p.get("file_path") and p["file_path"] not in paths]
            except Exception as e:  # noqa: BLE001
                log.info("tmdb person images failed for %s: %s", member.name, e)
                complete = False
        paths = paths[:REF_PHOTOS]
        raws = await asyncio.gather(*(self._get_bytes("https://image.tmdb.org/t/p/w500" + p) for p in paths))
        feats = []
        for raw in raws:
            jpg = raw and self._to_jpeg(raw)
            feat = await asyncio.to_thread(ref_feature, jpg) if jpg else None
            if feat is not None:
                feats.append(feat)
            complete = complete and bool(raw)
        log.info("face references for %s: %d of %d headshots", member.name, len(feats), len(paths))
        return feats, complete

    async def _face(self, member: CastMember, jpg: bytes, what: str, strict: bool = False) -> Face | None:
        if self.is_banned(member, jpg):
            log.info("skip for %s (%s): voted down earlier", member.name, what)
            return None
        ref = await self._ref(member)
        if strict and ref is None:
            return None
        face, why, score = await asyncio.to_thread(pick_face, jpg, ref, strict)
        if face:
            w, h = Image.open(io.BytesIO(jpg)).size
            px = crop_height(w, h, face)
            if px < MIN_CROP_PX or face[2] * h < MIN_FACE_PX:     # would be upscaled into a blur
                face, why = None, (f"too low-res ({px:.0f}px crop, {face[2] * h:.0f}px face; "
                                   f"need {MIN_CROP_PX}/{MIN_FACE_PX})")
            else:
                self._face_meta[self.photo_id(jpg)] = (score, px)
                while len(self._face_meta) > 200:
                    self._face_meta.pop(next(iter(self._face_meta)))
        if not face:
            log.info("face check failed for %s (%s): %s", member.name, what, why)
        else:
            log.info("face ok for %s (%s): %s", member.name, what, why)
        return face

    # ------------------------------------------------------------------ TMDB
    async def tmdb(self, path: str, **params):
        headers = {}
        if self.tmdb_key.startswith("eyJ"):          # v4 "API Read Access Token"
            headers["Authorization"] = f"Bearer {self.tmdb_key}"
        else:                                         # v3 "API Key"
            params["api_key"] = self.tmdb_key
        return await self._get_json(TMDB + path, params, headers)

    async def find_movie(self, title: str, year: int | None = None,
                         guids: list[str] | None = None) -> tuple[int, str, int | None] | None:
        """Return (tmdb_id, title, year) for a movie."""
        for g in guids or []:
            m = re.match(r"tmdb://(\d+)", g)
            if m:
                d = await self.tmdb(f"/movie/{m.group(1)}")
                return d["id"], d["title"], _year(d.get("release_date"))
            m = re.match(r"imdb://(tt\d+)", g)
            if m:
                d = await self.tmdb(f"/find/{m.group(1)}", external_source="imdb_id")
                if d.get("movie_results"):
                    r = d["movie_results"][0]
                    return r["id"], r["title"], _year(r.get("release_date"))
        attempts = []
        if year:
            attempts += [{"primary_release_year": year}, {"year": year}]
        attempts.append({})
        for extra in attempts:
            d = await self.tmdb("/search/movie", query=title, include_adult="false", **extra)
            res = d.get("results") or []
            if not res:
                continue
            # Same title (counting "2" = "II" = "Two") first, then the best-known film, so "Rocky 2" finds
            # Rocky II rather than an obscure short with a similar name.
            key = title_key(title)
            def rank(r):
                near = abs((_year(r.get("release_date")) or 0) - year) if year and not extra else 0
                return (title_key(r.get("title", "")) != key and title_key(r.get("original_title", "")) != key,
                        near > 1, -(r.get("vote_count") or 0))
            r = min(res, key=rank)
            return r["id"], r["title"], _year(r.get("release_date"))
        return None

    async def movie_cast(self, tmdb_id: int, top: int = 6) -> list[CastMember]:
        d = await self.tmdb(f"/movie/{tmdb_id}/credits")
        cast = sorted(d.get("cast") or [], key=lambda c: c.get("order", 999))[:top]
        return [CastMember(c["name"], c.get("character") or "", c["id"], c.get("profile_path"))
                for c in cast]

    async def find_person(self, name: str) -> CastMember | None:
        d = await self.tmdb("/search/person", query=name, include_adult="false")
        res = d.get("results") or []
        if not res:
            return None
        # Prefer an exact name match, then whoever TMDB ranks first (popularity).
        exact = [r for r in res if r["name"].casefold() == name.casefold()]
        r = (exact or res)[0]
        return CastMember(r["name"], "", r["id"], r.get("profile_path"))

    async def _wikidata_id(self, member: CastMember) -> str | None:
        if member.tmdb_id:
            try:
                d = await self.tmdb(f"/person/{member.tmdb_id}/external_ids")
                if d.get("wikidata_id"):
                    return d["wikidata_id"]
            except Exception as e:  # noqa: BLE001
                log.info("tmdb external_ids failed for %s: %s", member.name, e)
        # Fallback: Wikidata name search, first human with that label.
        d = await self._get_json(WIKIDATA, {"action": "wbsearchentities", "search": member.name,
                                            "language": "en", "type": "item", "limit": 5,
                                            "format": "json"})
        ids = [x["id"] for x in d.get("search", [])]
        if not ids:
            return None
        ents = await self._get_json(WIKIDATA, {"action": "wbgetentities", "ids": "|".join(ids),
                                               "props": "claims", "format": "json"})
        for q in ids:
            claims = ents["entities"].get(q, {}).get("claims", {})
            p31 = [c["mainsnak"].get("datavalue", {}).get("value", {}).get("id") for c in claims.get("P31", [])]
            if "Q5" in p31:
                return q
        return None

    # --------------------------------------------------------------- Commons
    async def _wikidata_facts(self, qid: str) -> tuple[str | None, int | None, int | None]:
        """(Commons category, death year, birth year) for a Wikidata person."""
        d = await self._get_json(WIKIDATA, {"action": "wbgetentities", "ids": qid,
                                            "props": "claims|sitelinks", "format": "json"})
        ent = d["entities"].get(qid, {})
        claims = ent.get("claims", {})
        def year_of(prop: str) -> int | None:
            for c in claims.get(prop, []):
                t = (c["mainsnak"].get("datavalue", {}).get("value") or {}).get("time", "")
                m = re.match(r"\+(\d{4})", t)
                if m:
                    return int(m.group(1))
            return None
        died, born = year_of("P570"), year_of("P569")
        cat = None
        for c in claims.get("P373", []):
            v = c["mainsnak"].get("datavalue", {}).get("value")
            if v:
                cat = v
                break
        if not cat:
            sl = ent.get("sitelinks", {}).get("commonswiki", {}).get("title", "")
            cat = sl.removeprefix("Category:") or None
        return cat, died, born

    async def _commons_files(self, params: dict, year_hint: int | None = None) -> list[dict]:
        base = {"action": "query", "format": "json", "formatversion": "2", "prop": "imageinfo",
                "iiprop": "url|extmetadata|mime|size", "iiurlwidth": "1920",
                "iiextmetadatafilter": "DateTimeOriginal|Artist|LicenseShortName"}
        base.update(params)
        try:
            d = await self._get_json(COMMONS, base)
        except Exception as e:  # noqa: BLE001
            log.info("commons query failed: %s", e)
            return []
        out = []
        for p in (d.get("query") or {}).get("pages", []):
            ii = (p.get("imageinfo") or [None])[0]
            if not ii:
                continue
            p["_ii"] = ii
            p["_year_hint"] = year_hint
            out.append(p)
        return out

    async def _commons_candidates(self, member: CastMember) -> list[dict]:
        """Every dated JPEG of the person on Commons (any year). Cached per person."""
        key = f"cands:{member.tmdb_id or member.name.casefold()}"
        hit = self._photo_cache.get(key) or self._disk.get(key)
        if hit and time.time() - hit[0] < 7 * 86400:
            member.died, member.born = hit[2]
            return hit[1]
        cands: list[dict] = []
        qid = await self._wikidata_id(member)
        if qid:
            cat, member.died, member.born = await self._wikidata_facts(qid)
            tasks = [self._commons_files({"generator": "search", "gsrnamespace": "6",
                                          "gsrsearch": f"haswbstatement:P180={qid} filetype:bitmap",
                                          "gsrlimit": "50"})]
            if cat:
                tasks.append(self._commons_files({"generator": "categorymembers",
                                                  "gcmtitle": f"Category:{cat}", "gcmtype": "file",
                                                  "gcmsort": "timestamp", "gcmdir": "desc",
                                                  "gcmlimit": "100"}))
                # Year subcategories like "Brad Pitt in 2023"
                try:
                    sub = await self._get_json(COMMONS, {"action": "query", "format": "json",
                                                         "formatversion": "2", "list": "categorymembers",
                                                         "cmtitle": f"Category:{cat}", "cmtype": "subcat",
                                                         "cmlimit": "200"})
                    years = []
                    for c in (sub.get("query") or {}).get("categorymembers", []):
                        m = YEAR_RE.search(c["title"])
                        if m:
                            years.append((int(m.group(1)), c["title"]))
                    # Only the year folders the bot can use: recent ones and the prime decade.
                    pd = prime_window(member.born, member.died) if member.born else None
                    years = [(y, t) for y, t in years
                             if y >= self.min_year or (pd and pd[1] <= y <= pd[2])]
                    for y, title in sorted(years, reverse=True)[:8]:
                        tasks.append(self._commons_files({"generator": "categorymembers", "gcmtitle": title,
                                                          "gcmtype": "file", "gcmlimit": "50"}, y))
                except Exception as e:  # noqa: BLE001
                    log.info("commons subcats failed for %s: %s", cat, e)
            pages: dict[str, dict] = {}
            for batch in await asyncio.gather(*tasks):
                for p in batch:
                    prev = pages.get(p["title"])
                    if not prev or (p["_year_hint"] and not prev["_year_hint"]):
                        pages[p["title"]] = p
            surname = member.name.split()[-1].casefold()
            for p in pages.values():
                ii = p["_ii"]
                if ii.get("mime") != "image/jpeg":       # PNGs on Commons are mostly scans/graphics
                    continue
                if SKIP_FILE_RE.search(p["title"]):
                    continue
                year = _commons_year(ii.get("extmetadata") or {}) or p["_year_hint"]
                if not year:
                    continue
                cands.append({"year": year, "named": surname in p["title"].casefold(),
                              "size": min(ii.get("width", 0), ii.get("height", 0)), "page": p})
        if self._wm_blocked():                   # throttled part-way: don't remember a partial result
            return cands
        entry = (time.time(), cands, (member.died, member.born))
        self._photo_cache[key] = entry
        if qid:
            self._disk[key] = entry
            self._save_disk()
        return cands

    def _save_disk(self, force: bool = False):
        """Rewrite the cache file, at most every 30 s: it holds every person's Commons listing, and a save
        per web search stalled the bot more and more as it grew. flush_disk() catches the last changes."""
        self._disk_dirty = True
        if not force and time.monotonic() - self._disk_saved < 30:
            return
        self._disk_saved, self._disk_dirty = time.monotonic(), False
        try:
            self._disk_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._disk_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._disk))
            tmp.replace(self._disk_path)
        except OSError as e:
            log.info("couldn't save cache: %s", e)

    def flush_disk(self, force: bool = False):
        if self._disk_dirty:
            self._save_disk(force)

    async def _commons_list(self, member: CastMember, lo: int | None = None, hi: int | None = None,
                            target: int | None = None, limit: int = 1) -> list[Photo]:
        """Up to `limit` dated Commons photos with lo <= year <= hi that show the person's face: the newest
        first, or the closest to `target`. At most 6 files are downloaded."""
        cands = await self._commons_candidates(member)
        this_year = dt.date.today().year
        if lo is None:
            # Someone who died before the cutoff can't have a photo after it: take their latest ones.
            lo = self.min_year if not member.died or member.died >= self.min_year else 1900
        hi = min(hi or this_year, this_year, member.died or this_year)
        pool = [c for c in cands if lo <= c["year"] <= hi]
        # Files named after the person are much less likely to be a group shot or a film still.
        if any(c["named"] for c in pool):
            pool = [c for c in pool if c["named"]]
        if target:
            pool.sort(key=lambda c: (abs(c["year"] - target), -c["size"]))
        else:
            pool.sort(key=lambda c: (c["year"], c["size"]), reverse=True)
        out: list[Photo] = []
        for c in pool[:6]:
            ii = c["page"]["_ii"]
            raw = None
            for u in dict.fromkeys(x for x in (ii.get("thumburl"), ii.get("url")) if x):
                raw = await self._get_bytes(u)
                if raw:
                    break
            jpg = raw and self._to_jpeg(raw)
            if not jpg:
                continue
            # No matching face: never used. A faceless "last resort" once posted handprints and a record
            # label (Dec 13: Mel Gibson, Darlene Love).
            face = await self._face(member, jpg, "commons")
            if not face:
                continue
            em = ii.get("extmetadata") or {}
            artist = _strip(em.get("Artist", {}).get("value", ""))[:80]
            lic = _strip(em.get("LicenseShortName", {}).get("value", ""))
            credit = " · ".join(x for x in (artist, lic) if x) + " · Wikimedia Commons"
            out.append(self._noted(Photo(jpg, c["year"], "commons", credit, ii.get("descriptionurl", ""), face=face)))
            if len(out) >= limit:
                break
        return out

    async def commons_photo(self, member: CastMember, lo: int | None = None, hi: int | None = None,
                            target: int | None = None) -> Photo | None:
        """Best dated Commons photo with lo <= year <= hi: the newest, or the closest to target."""
        return next(iter(await self._commons_list(member, lo, hi, target, 1)), None)

    # ----------------------------------------------------------------- Brave
    async def _brave_query(self, q: str) -> dict | None:
        """One Brave image search, cached on disk for a week: searches cost money and the same actors come
        up again and again. None when Brave can't be used (no credit, errors)."""
        key = f"brave:{q.casefold()}"
        hit = self._disk.get(key)
        if hit and time.time() - hit[0] < 7 * 86400:
            return hit[1]
        if time.monotonic() < self._brave_dead_until:
            return None
        async with self._brave_lock:              # 1 request/second
            wait = 1.1 - (time.monotonic() - self._brave_last)
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                d = await self._get_json(BRAVE_IMG, {"q": q, "count": "20", "safesearch": "strict"},
                                         {"X-Subscription-Token": self.brave_key})
            except Exception as e:  # noqa: BLE001
                if "402" in str(e) or "429" in str(e):
                    # Out of credit or over the rate limit: stop asking for a while instead of failing
                    # every lookup's 6+ searches one by one.
                    self._brave_dead_until = time.monotonic() + (3600 if "402" in str(e) else 60)
                    log.warning("brave unavailable (%s): web search off for a while", str(e)[:120])
                else:
                    log.warning("brave search failed: %s", e)
                return None
            finally:
                self._brave_last = time.monotonic()
        self.brave_paid += 1
        keep = [{"title": r.get("title"), "url": r.get("url"), "source": r.get("source"),
                 "properties": {"url": (r.get("properties") or {}).get("url")},
                 "thumbnail": {"src": (r.get("thumbnail") or {}).get("src")}} for r in d.get("results") or []]
        d = {"results": keep}
        self._disk[key] = (time.time(), d)
        self._save_disk()
        return d

    async def _brave_cands(self, member: CastMember, queries: list[tuple[str, int | None]], check=None, *,
                           allow_stills: bool = False, taken_range: tuple[int, int] | None = None,
                           per_query: int = 3, enough=None) -> list[Photo]:
        """Photos from the queries, in order, that pass the text filters and show the person's face, each
        with its apparent age noted. `check(title, urls)` returns None to skip a result or (likely_year,
        era). With `taken_range`, a file whose embedded capture date is outside it is skipped, and one
        inside it keeps that date as its year. After each query `enough(photos)` can stop the search."""
        if not self.brave_key:
            return []
        if await self._ref(member) is None:
            # No TMDB headshot to compare faces with: any face a search turned up would be accepted
            # unchecked, and someone with no headshot rarely has photos on the web anyway. Commons, TMDB
            # stills and frames from the movie are tied to the person by their source, so those still run.
            log.info("brave: no headshot to check faces against for %s, not searching", member.name)
            return []
        surname = member.name.split()[-1].casefold()
        cands: list[Photo] = []
        dry = 0
        for q, qyear in queries:
            d = await self._brave_query(q)
            if d is None:
                break
            tried, found, about = 0, 0, 0
            for r in d.get("results") or []:
                img = (r.get("properties") or {}).get("url") or ""
                text = " ".join([r.get("title") or "", r.get("url") or "", img]).casefold()
                if (BRAVE_JUNK_RE.search(text) or surname not in text
                        or (not allow_stills and BRAVE_STILL_RE.search(text))):
                    log.info("brave skip: %s", (r.get("title") or "")[:80])
                    continue
                about += 1
                likely, era = None, ""
                if check:
                    verdict = check((r.get("title") or "").casefold(),
                                    " ".join([r.get("url") or "", img]).casefold())
                    if verdict is None:
                        log.info("brave skip (year): %s", (r.get("title") or "")[:80])
                        continue
                    likely, era = verdict
                elif qyear:
                    likely = next((y for y in (qyear, qyear - 1, qyear + 1) if str(y) in text), None)
                tried += 1
                if tried > 6:
                    break
                taken = None
                for url in (img, (r.get("thumbnail") or {}).get("src")):
                    if not url:
                        continue
                    raw = await self._get_bytes(url)
                    taken = taken or (raw and embedded_year(raw))
                    if taken and taken_range and not taken_range[0] <= taken <= taken_range[1]:
                        # The file itself says when it was shot: e.g. an old photo in a new article.
                        log.info("brave skip (photo taken %s): %s", taken, (r.get("title") or "")[:80])
                        break
                    jpg = raw and self._to_jpeg(raw)
                    if jpg and any(self.photo_id(jpg) == self.photo_id(p.image) for p in cands):
                        break                                   # the same file again from another query
                    face = jpg and await self._face(member, jpg, "brave")
                    if jpg and not face:
                        log.info("brave skip (no face): %s", (r.get("title") or "")[:80])
                        break
                    if jpg:
                        src = r.get("source") or r.get("url") or ""
                        cands.append(self._noted(Photo(jpg, taken if taken_range else None, "brave",
                                                       f"via {src}" if src else "via Brave image search",
                                                       r.get("url", ""), likely, era, face=face)))
                        found += 1
                        break
                if found >= per_query:
                    break
            await self._set_looks(cands)
            if found:
                log.info("brave apparent ages for %s: %s", member.name,
                         ", ".join(f"{p.looks:.0f}" if p.looks is not None else "?" for p in cands))
            if (enough and enough(cands)) or len(cands) >= 3 * per_query:
                break
            # Searching harder only pays when the web has pictures of this person at all. When searches
            # come back with nothing usable about them (obscure cast), more of the same finds nothing
            # either: stop paying. Results that are about them but fail a date check still count as
            # "something", so a famous person who has aged out of the news keeps being searched.
            dry = 0 if about else dry + 1
            if BRAVE_DRY_STOP and dry >= BRAVE_DRY_STOP:
                log.info("brave: nothing about %s in %d searches, stopping", member.name, dry)
                break
        return cands

    async def _brave_recent(self, member: CastMember) -> list[Photo]:
        """Web photos with evidence of being recent. Walks back a year at a time from this year (or the
        year they died): "red carpet" gets event photos and "spotted" candid ones. A year in the query only
        biases results, so it's shown as "likely", and only when the result itself mentions it."""
        this_year = dt.date.today().year
        top = min(this_year, member.died or this_year)       # no point searching past a death year
        bottom = min(self.min_year, top)
        # Capped at 6 searches: Brave allows 1 per second, and a long walk-back made tags slow.
        queries = []
        for y in range(top, max(bottom, top - 2) - 1, -1):
            terms = ["red carpet", "spotted"]
            random.Random(f"{member.name}{y}").shuffle(terms)   # varied, but repeatable so the cache hits
            queries += [(f"{member.name} {t} {y}", y) for t in terms]
        queries = queries[:5] + [(f"{member.name} red carpet", None)]

        def check(title: str, urls: str):
            # A "recent" result needs evidence that it is recent: a year from the cutoff on in its title
            # or links (a /2024/05/ upload folder counts here; an old photo in a new article is rarer than
            # an undated old photo). Any older year in the title means it's probably a throwback.
            years = lambda t: [int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", t)]
            ty, uy = years(title), years(urls)
            if any(1950 <= y < bottom for y in ty):
                return None
            recent = [y for y in ty + uy if bottom <= y <= top]
            if not recent:
                return None
            in_title = [y for y in ty if bottom <= y <= top]
            return (max(in_title) if in_title else None), ""

        real_age = (top - member.born) if member.born else None

        def enough(cands: list[Photo]) -> bool:
            # Stop once one has a capture date or looks about their real age; until then every photo so
            # far may be a throwback, so the next query is worth its cost.
            if any(p.year for p in cands):
                return True
            if real_age is None:
                return len(cands) >= AGE_CANDIDATES
            return any(p.looks is not None and p.looks >= real_age - AGE_TOLERANCE for p in cands)

        return await self._brave_cands(member, queries, check, taken_range=(bottom, top),
                                       per_query=AGE_CANDIDATES, enough=enough)

    async def _tmdb_tagged(self, member: CastMember) -> list[dict]:
        """Stills and backdrops TMDB users have tagged with this person, dated by the release year of
        the movie or show they come from. Cached per person."""
        if not member.tmdb_id:
            return []
        key = f"tagged:{member.tmdb_id}"
        hit = self._photo_cache.get(key)
        if hit and time.time() - hit[0] < 12 * 3600:
            return hit[1]
        out: list[dict] = []
        try:
            for page in (1, 2, 3):
                d = await self.tmdb(f"/person/{member.tmdb_id}/tagged_images", page=page)
                for r in d.get("results") or []:
                    if r.get("image_type") not in ("still", "backdrop") or not r.get("file_path"):
                        continue
                    media = r.get("media") or {}
                    year = _year(media.get("release_date") or media.get("air_date") or media.get("first_air_date"))
                    if not year:
                        continue
                    out.append({"year": year, "type": r["image_type"], "path": r["file_path"],
                                "title": media.get("title") or media.get("name") or media.get("show_name") or "",
                                "votes": r.get("vote_count") or 0})
                if page >= (d.get("total_pages") or 1):
                    break
        except Exception as e:  # noqa: BLE001
            log.info("tmdb tagged images failed for %s: %s", member.name, e)
        self._photo_cache[key] = (time.time(), out, None)
        return out

    async def _stills_list(self, member: CastMember, lo: int | None = None, hi: int | None = None,
                           target: int | None = None, limit: int = 1) -> list[Photo]:
        """Up to `limit` TMDB stills or promo backdrops tagged with the person, from releases in lo..hi,
        that show their face. At most 6 are downloaded."""
        this_year = dt.date.today().year
        lo = lo or self.min_year
        hi = min(hi or this_year, member.died or this_year)
        pool = [c for c in await self._tmdb_tagged(member) if lo <= c["year"] <= hi]
        if target:
            pool.sort(key=lambda c: (abs(c["year"] - target), c["type"] != "still", -c["votes"]))
        else:
            pool.sort(key=lambda c: (-c["year"], c["type"] != "still", -c["votes"]))
        out: list[Photo] = []
        for c in pool[:6]:
            raw = await self._get_bytes(TMDB_IMG_FULL + c["path"])
            jpg = raw and self._to_jpeg(raw)
            face = jpg and await self._face(member, jpg, "still")   # skips title cards and other people
            if face:
                out.append(self._noted(Photo(jpg, c["year"], "tmdb_still", f"{c['title']} ({c['year']}) · TMDB",
                                             f"https://www.themoviedb.org/person/{member.tmdb_id}",
                                             from_title=c["title"], face=face)))
                if len(out) >= limit:
                    break
        return out

    async def tmdb_still_photo(self, member: CastMember, lo: int | None = None, hi: int | None = None,
                               target: int | None = None) -> Photo | None:
        return next(iter(await self._stills_list(member, lo, hi, target, 1)), None)

    async def tmdb_photo(self, member: CastMember) -> Photo | None:
        if not member.profile_path:
            return None
        raw = await self._get_bytes(TMDB_IMG + member.profile_path)
        jpg = raw and self._to_jpeg(raw)
        if not jpg or self.is_banned(member, jpg):
            return None
        return Photo(jpg, None, "tmdb", "TMDB headshot",
                     f"https://www.themoviedb.org/person/{member.tmdb_id}" if member.tmdb_id else "",
                     face=await asyncio.to_thread(find_face, jpg))

    # ------------------------------------------------------------- combined
    _face_meta: dict[str, tuple[float | None, float]] = {}    # photo id -> (match score, crop px), from _face

    def _noted(self, photo: Photo) -> Photo:
        """Copy what the face check learned about this image (how well it matched, how big the crop is)
        onto the photo, for scoring."""
        meta = self._face_meta.pop(self.photo_id(photo.image), None)
        if meta:
            photo.match, photo.px = meta
        return photo

    async def _set_looks(self, photos: list[Photo]) -> None:
        todo = [p for p in photos if p.looks is None and p.face]
        ages = await asyncio.gather(*(asyncio.to_thread(apparent_age, p.image, p.face) for p in todo),
                                    return_exceptions=True)
        for p, a in zip(todo, ages):
            p.looks = a if isinstance(a, float) else None

    @staticmethod
    def _quality(p: Photo) -> float:
        """Up to ~35 points for a confident face match and a sharp crop."""
        return ((p.match if p.match is not None else 0.3) - 0.3) * 40 + min(p.px or 480, 800) / 80

    def recent_score(self, member: CastMember, p: Photo) -> float | None:
        """How good a "today" photo this is (or "as late as possible" for someone who has died). Evidence
        of a late date counts most, then looking their age, then match and sharpness. None = unusable."""
        end = min(dt.date.today().year, member.died or 9999)
        if p.year:
            s = max(0.0, 100 - 10 * (end - p.year))            # a stated capture date
        elif p.likely_year:
            s = max(0.0, 75 - 10 * (end - p.likely_year))      # the page names the year
        else:
            s = 20.0 if p.source == "brave" else 0.0           # a recent page / an undated headshot
        if member.born and p.looks is not None:
            gap = (end - member.born) - p.looks                # how much younger than their age they look
            # The age model reads people over 60 as 10-15 years younger than they are, so they get more room.
            too_young = 2 * AGE_TOLERANCE if end - member.born >= 60 else 20
            if gap >= too_young and p.source == "brave" and not p.year:
                return None            # far too young: an old photo or someone else, not "now"
            # Every year younger costs: of two photos with the same evidence, the older-looking one is
            # the later one. (A free 8 years plus a bonus for matching the headshots let sharp OLD photos
            # win the "now" slot, Dec 14: the headshots are mostly old, so old photos match them best.)
            if gap >= 20 and not p.year and p.likely_year:
                s = min(s, 20.0)       # the page names a recent year but the face says otherwise: a throwback
            s -= max(0.0, gap) * 2
        if p.source == "tmdb_still":
            s -= 10                    # in costume and make-up: a real-life photo is better
        return s + min(p.px or 480, 800) / 80          # sharpness only: the face match is a gate here

    def prime_score(self, member: CastMember, p: Photo, lo: int, hi: int) -> float | None:
        """How good a "peak" photo this is. lo..hi is the decade holding most of their 20s. Dated evidence
        inside it counts most, then inside their 20s and early 30s, then an undated photo that simply
        looks the right age. None = unusable (a minor, or no sign it's from the right time)."""
        y = p.year or p.likely_year
        age = (y - member.born) if y and member.born else None
        if (age is not None and age < 18) or (p.looks is not None and p.looks < 17):
            return None
        s = 30.0 if p.year else 18.0 if p.likely_year else 27.0 if p.era else 0.0
        if y:
            wide = member.born is None or member.born + 19 <= y <= member.born + 35
            s += 25 if lo <= y <= hi else 10 if wide else -40
            s -= abs(y - (lo + hi) / 2)
            if age is not None and p.looks is not None:
                s -= max(0.0, abs(age - p.looks) - 10) * 2      # labelled 1985 but looks 55: mislabelled
        elif not p.era:
            # No date at all: the age model decides. They must look 20-38, and clearly younger than
            # they are now, or this is just another recent photo.
            end = min(dt.date.today().year, member.died or 9999)
            # "Clearly younger" is 15 years, but less for someone who died young, when there are no later
            # photos to confuse it with: Gerry Sundquist died at 38, and photos looking 33-35 were all out.
            need = 0 if not member.born else 15 if not member.died else min(15, max(0, end - member.born - 38))
            if p.looks is None or not 20 <= p.looks <= 38 or (member.born and (end - member.born) - p.looks < need):
                return None
            s -= abs(p.looks - 27)
        if p.source == "tmdb_still":
            s -= 5
        return s + self._quality(p)

    @staticmethod
    def _pick(scored: list[tuple[float | None, Photo]]) -> Photo | None:
        ok = [(s, i, p) for i, (s, p) in enumerate(scored) if s is not None]
        return max(ok)[2] if ok else None

    async def best_photo(self, member: CastMember) -> Photo | None:
        """The latest photo of the person: candidates from Commons, TMDB stills and the web are scored
        together (see recent_score) rather than taking the first source that has anything."""
        key = str(member.tmdb_id or member.name.casefold())
        hit = self._photo_cache.get(key)
        if hit and time.time() - hit[0] < 12 * 3600:
            member.died, member.born = hit[2]
            return hit[1]
        pool: list[Photo] = []
        failed = False

        async def add(what: str, coro) -> None:
            nonlocal failed
            try:
                pool.extend(await coro)
            except Exception as e:  # noqa: BLE001
                log.warning("%s failed for %s: %s", what, member.name, e)
                failed = failed or what == "commons"

        await add("commons", self._commons_list(member, limit=3))        # also learns birth/death years
        await self._tmdb_life(member)
        await add("tmdb stills", self._stills_list(member, limit=2))
        await self._set_looks(pool)
        end = min(dt.date.today().year, member.died or 9999)

        def settled(p: Photo) -> bool:
            # A dated photo from the last two years that looks their age: no need to pay for a search.
            return bool(p.source == "commons" and p.year and p.year >= end - 2
                        and (p.looks is None or not member.born or (end - member.born) - p.looks <= AGE_TOLERANCE))

        if not any(settled(p) for p in pool):
            await add("web search", self._brave_recent(member))
        photo = self._pick([(self.recent_score(member, p), p) for p in pool])
        if not photo:
            # Nothing with evidence of being recent. Fall back to the latest dated Commons photo of any
            # year and the TMDB headshot, whichever looks later.
            last: list[Photo] = []
            if not failed:
                try:
                    last += await self._commons_list(member, 1900, None, None, 2)
                except Exception as e:  # noqa: BLE001
                    log.warning("commons failed for %s: %s", member.name, e)
                    failed = True
            try:
                head = await self.tmdb_photo(member)
                last += [head] if head else []
            except Exception as e:  # noqa: BLE001
                log.warning("tmdb headshot failed for %s: %s", member.name, e)
            await self._set_looks(last)
            photo = self._pick([(self.recent_score(member, p), p) for p in last])
            pool += last
        self._keep_pool(key, pool)
        log.info("photo for %s: %s %s (best of %d: %s)", member.name, photo and photo.source,
                 photo and photo.year, len(pool),
                 ", ".join(f"{p.source} {p.year or p.likely_year or '?'} looks {p.looks:.0f}" if p.looks is not None
                           else f"{p.source} {p.year or p.likely_year or '?'}" for p in pool) or "nothing")
        if not failed or (photo and photo.source == "commons"):
            # Not cached when Wikimedia was throttled: its dated photos are the best source, so the
            # next lookup should try it again rather than reuse a stand-in for 12 hours.
            self._photo_cache[key] = (time.time(), photo, (member.died, member.born))
        return photo

    async def prime_photo(self, member: CastMember,
                          movie: tuple[int, str, int | None] | None = None) -> Photo | None:
        """A photo from their peak: ideally the decade that holds most of their 20s (ties go to the later
        decade), otherwise their 20s and early 30s. Candidates from Commons, TMDB stills and the web are
        scored together (see prime_score). With `movie` (tmdb id, title, year), a frame from that movie
        showing their face is a candidate too: obscure casts rarely have anything else."""
        if not member.born:
            return await self.movie_frame_photo(member, *movie) if movie else None
        this_year = dt.date.today().year
        decade, lo, hi = prime_window(member.born, member.died)
        if lo > hi or decade + 9 > this_year - 5:    # prime is basically now: the recent photo covers it
            return None
        key = f"prime:{member.tmdb_id or member.name.casefold()}"
        hit = self._photo_cache.get(key)
        if hit and time.time() - hit[0] < 12 * 3600:
            # A cached "nothing" can still be filled by a frame from the movie now being posted.
            return hit[1] or (await self.movie_frame_photo(member, *movie) if movie else None)
        lo2, hi2 = member.born + 19, min(member.born + 35, member.died or this_year, this_year - 5)
        target = (lo + hi) // 2
        pool: list[Photo] = []
        wm_failed = False
        score = lambda p: self.prime_score(member, p, lo, hi)
        try:
            try:
                pool += await self._commons_list(member, lo2, hi2, target, 3)
            except Exception as e:  # noqa: BLE001  # Commons down/throttled: carry on with TMDB and the web
                log.warning("commons failed for %s prime photo: %s", member.name, e)
                wm_failed = True
            pool += await self._stills_list(member, lo2, hi2, target, 3)
            await self._set_looks(pool)

            def settled(p: Photo) -> bool:
                # Dated inside the decade and looking that age: no need to pay for a search.
                return bool(p.year and lo <= p.year <= hi
                            and (p.looks is None or abs((p.year - member.born) - p.looks) <= 12))

            if not any(settled(p) for p in pool):
                pool += await self._brave_prime(member, decade, lo, hi, lo2, hi2)
                if not any(score(p) is not None for p in pool):
                    # Nothing from the decade with most of their 20s: try the other decade(s) of their
                    # 20s and early 30s (e.g. born 1964 -> 1980s first, then the 1990s).
                    for d in sorted({y // 10 * 10 for y in range(lo2, hi2 + 1)} - {decade}):
                        dlo, dhi = max(d, lo2), min(d + 9, hi2)
                        if dlo <= dhi:
                            log.info("prime photo for %s: widening to %s-%s", member.name, dlo, dhi)
                            pool += await self._brave_prime(member, d, dlo, dhi, lo2, hi2)
                            if any(score(p) is not None for p in pool):
                                break
            if movie:
                frame = await self.movie_frame_photo(member, *movie)
                if frame:
                    await self._set_looks([frame])
                    pool.append(frame)
        except Exception as e:  # noqa: BLE001
            log.warning("prime photo failed for %s: %s", member.name, e)
        photo = self._pick([(score(p), p) for p in pool])
        self._keep_pool(key[6:], pool)
        log.info("prime photo for %s (%ss, %s-%s): %s (best of %d: %s)", member.name, decade, lo, hi,
                 photo and (photo.year or photo.likely_year or photo.era or f"looks {photo.looks:.0f}"), len(pool),
                 ", ".join(f"{p.source} {p.year or p.likely_year or p.era or '?'}"
                           + (f" looks {p.looks:.0f}" if p.looks is not None else "")
                           + ("" if score(p) is not None else " (out)") for p in pool) or "nothing")
        if not wm_failed:
            self._photo_cache[key] = (time.time(), photo, None)
        return photo

    async def _brave_prime(self, member: CastMember, decade: int, lo: int, hi: int,
                           lo2: int, hi2: int) -> list[Photo]:
        """Web photos for one decade (lo..hi) of their peak years (lo2..hi2 overall). A result is kept when
        its page names a year in those years or the decade itself, or names no date at all: the age model
        then has to agree it looks the part (see prime_score)."""
        decade_ok = decade >= member.born + 18

        def check(title: str, urls: str):
            # Upload/date folders in URLs (/2019/05/, /uploads/2023/) say when the page was made,
            # not when the photo was taken, so they don't count.
            urls = re.sub(r"/(?:19|20)\d\d/(?:\d\d/)?|uploads/(?:19|20)\d\d", "/", urls)
            text = f"{title} {urls}"
            title_years = [int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", title)]
            if any(y > hi2 + 2 for y in title_years):   # e.g. "Charlie Sheen 1994 vs 2024"
                return None
            years = title_years + [int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", urls)]
            yr = next((y for y in years if lo <= y <= hi), None) or next((y for y in years if lo2 <= y <= hi2), None)
            short = str(decade)[2:]
            era = (f"{decade}s" if decade_ok and
                   re.search(rf"\b{decade}s\b|'{short}s\b|\b{short}s\b", text) else "")
            if yr or era:
                return yr, era
            # Years are named but none is in their peak: it says it's from another time. No date at
            # all is allowed through for the age model to judge.
            return None if years else (None, "")

        def enough(cands: list[Photo]) -> bool:
            ok = [p for p in cands if self.prime_score(member, p, lo, hi) is not None]
            # One with evidence of the decade, or two that look the part, is enough to stop paying.
            return any((p.likely_year and lo <= p.likely_year <= hi) or p.era for p in ok) or len(ok) >= 2

        queries = [(f"{member.name} {decade}s", None), (f"{member.name} {decade}s movie still", None)]
        queries += [(f"{member.name} red carpet {y}", y) for y in range(lo + 2, hi + 1, 4)]
        return await self._brave_cands(member, queries[:5], check, allow_stills=True, per_query=2, enough=enough)

    async def _tmdb_life(self, member: CastMember) -> None:
        """Birth/death years from TMDB when Wikidata didn't supply them."""
        if member.born or not member.tmdb_id:
            return
        try:
            d = await self.tmdb(f"/person/{member.tmdb_id}")
            member.born = _year(d.get("birthday"))
            member.died = member.died or _year(d.get("deathday"))
        except Exception as e:  # noqa: BLE001
            log.info("tmdb person failed for %s: %s", member.name, e)

    async def fill(self, member: CastMember, movie: tuple[int, str, int | None] | None = None) -> None:
        """movie: (tmdb id, title, year) of the movie being posted. When nothing turns up for their prime,
        a frame from that movie with their face in it stands in (obscure casts rarely have anything else)."""
        member.photo = await self.best_photo(member)     # also learns birth/death years
        await self._tmdb_life(member)
        await self.estimate_age(member.photo)
        if member.photo:
            member.then = await self.prime_photo(member, movie)
            if member.then and self.photo_id(member.then.image) == self.photo_id(member.photo.image):
                member.then = None                      # the same picture can't be both then and now
            pid = str(member.tmdb_id or member.name.casefold())
            before = (member.photo, member.then)
            self._arrange(member, self._pools.pop(pid, []))
            if (member.photo, member.then) != before:
                # Later lookups of this person get the same pair, not the two searches' separate picks.
                if pid in self._photo_cache:
                    self._photo_cache[pid] = (time.time(), member.photo, (member.died, member.born))
                if f"prime:{pid}" in self._photo_cache:
                    self._photo_cache[f"prime:{pid}"] = (time.time(), member.then, None)

    _pools: dict[str, list[Photo]] = {}     # person -> every face-checked photo the two searches found

    def _keep_pool(self, pid: str, pool: list[Photo]) -> None:
        self._pools.setdefault(pid, []).extend(pool)
        while len(self._pools) > 40:                    # tag redos search without arranging: don't pile up
            self._pools.pop(next(iter(self._pools)))

    @staticmethod
    def _shown_age(member: CastMember, p: Photo) -> float | None:
        """Their age in the photo: from its date when it has one, else how old the face looks."""
        y = p.year or p.likely_year
        return float(y - member.born) if y and member.born else p.looks

    def _arrange(self, member: CastMember, pool: list[Photo]) -> None:
        """The goal is two photos: ideally one from their 20s and one from today. When the searches couldn't
        deliver that, make the pair as far apart as the photos allow (user's rule, Dec 14): the oldest they
        appear in anything found on the right, the youngest (as an adult) on the left.
        A right-hand photo with evidence of being recent, and a left-hand one the peak search chose, stay."""
        p = member.photo
        age = lambda x: self._shown_age(member, x)
        seen, cands = set(), []
        for x in (p, member.then, *pool):
            a = age(x) if x else None
            if a is None or a < 18 or (x.looks is not None and x.looks < 17):
                continue
            i = self.photo_id(x.image)
            if i not in seen:
                seen.add(i)
                cands.append(x)
        weak = not p.year and not p.likely_year and (p.source != "brave" or p.peak)   # no claim to be recent
        if weak and age(p) is not None:
            oldest = max(cands, key=age, default=None)
            if oldest is not None and oldest is not p and age(oldest) > age(p) + 3:
                log.info("slots for %s: nothing recent; %s looking %.0f replaces the undated one looking %.0f",
                         member.name, oldest.source, age(oldest), age(p))
                oldest.peak = True                      # it was not found as a recent photo: never label it so
                member.photo = p = oldest
        t = member.then
        if t is not None and self.photo_id(t.image) == self.photo_id(p.image):
            t = member.then = None
        if t is None and age(p) is not None:
            younger = [x for x in cands if x is not p and age(x) <= age(p) - 5]
            if younger:
                member.then = min(younger, key=age)
                log.info("slots for %s: no peak photo; using the youngest found, looking %.0f", member.name,
                         age(member.then))

    async def estimate_age(self, photo: Photo | None) -> None:
        """Note how old the face in a recent photo looks, so the post can say when that's far from their
        real age (an old photo passing as new)."""
        if photo and photo.looks is None and photo.face:
            try:
                photo.looks = await asyncio.to_thread(apparent_age, photo.image, photo.face)
            except Exception as e:  # noqa: BLE001
                log.info("age estimate failed: %s", e)

    async def _movie_frames(self, mid: int) -> list[bytes]:
        """Up to 10 backdrops/stills of a movie, downloaded once and shared by the whole cast."""
        key = f"frames:{mid}"
        if key not in self._photo_cache:
            self._photo_cache[key] = (time.time(), asyncio.ensure_future(self._fetch_frames(mid)), None)
        return await asyncio.shield(self._photo_cache[key][1])

    async def _fetch_frames(self, mid: int) -> list[bytes]:
        try:
            d = await self.tmdb(f"/movie/{mid}/images", include_image_language="null,en")
        except Exception as e:  # noqa: BLE001
            log.info("tmdb movie images failed for %s: %s", mid, e)
            return []
        paths = [b["file_path"] for b in sorted(d.get("backdrops") or [], key=lambda b: -(b.get("vote_count") or 0))
                 if b.get("file_path") and not b.get("iso_639_1")][:10]   # language-tagged ones carry titles
        raws = await asyncio.gather(*(self._get_bytes("https://image.tmdb.org/t/p/w1280" + p) for p in paths))
        return [j for j in (raw and self._to_jpeg(raw) for raw in raws) if j]

    async def movie_frame_photo(self, member: CastMember, mid: int, title: str, year: int | None) -> Photo | None:
        if not year or (member.born and year - member.born < 18):
            return None
        key = f"frame:{mid}:{self.person_key(member)}"     # the warm-up and the post both ask
        hit = self._photo_cache.get(key)
        if hit and time.time() - hit[0] < 3600 and not (hit[1] and self.is_banned(member, hit[1].image)):
            return hit[1]
        photo = None
        for jpg in await self._movie_frames(mid):
            face = await self._face(member, jpg, "movie frame", strict=True)   # a clear match, not just a face
            if face:
                log.info("prime photo for %s: frame from %s (%s)", member.name, title, year)
                photo = self._noted(Photo(jpg, year, "tmdb_still", f"{title} ({year}) · TMDB",
                                          f"https://www.themoviedb.org/movie/{mid}", from_title=title, face=face))
                break
        self._photo_cache[key] = (time.time(), photo, None)
        return photo

    async def movie_with_photos(self, title: str, year: int | None = None,
                                guids: list[str] | None = None, top: int = 6,
                                with_info: bool = False, skip_animated: bool = False) -> Movie | None:
        """with_info adds the fact sheet (marathon posts only; tag lookups skip it). skip_animated: no cast
        photos for animated films (voice actors' faces aren't the point)."""
        found = await self.find_movie(title, year, guids)
        if not found:
            return None
        mid, mtitle, myear = found
        if skip_animated and await self.is_animated(mid):
            info = await self.movie_info(mid) if with_info else {}
            return Movie(mtitle, myear, mid, [], info, animated=True)
        cast = await self.movie_cast(mid, top)
        paid = self.brave_paid
        info, _ = await asyncio.gather(self.movie_info(mid) if with_info else asyncio.sleep(0, {}),
                                       asyncio.gather(*(self.fill(c, found) for c in cast)))
        log.info("web searches for %s: %d paid (%d since start)", mtitle, self.brave_paid - paid, self.brave_paid)
        self._photo_cache.pop(f"frames:{mid}", None)      # ~2 MB of images: don't keep them all marathon
        # Cached picks are only reused for 12 hours, but nothing removed them: over a 50-hour marathon that
        # is hundreds of photos held in memory.
        now = time.time()
        for k in [k for k, v in self._photo_cache.items() if now - v[0] > 13 * 3600]:
            del self._photo_cache[k]
        return Movie(mtitle, myear, mid, cast, info)

    async def is_animated(self, tmdb_id: int) -> bool:
        try:
            d = await self.tmdb(f"/movie/{tmdb_id}")
        except Exception as e:  # noqa: BLE001
            log.info("tmdb genres failed for %s: %s", tmdb_id, e)
            return False
        return any(g.get("id") == 16 for g in d.get("genres") or [])

    async def prefetch_info(self, title: str, year: int | None = None, guids: list[str] | None = None) -> dict:
        """Collect a marathon movie's fact sheet ahead of time so its post doesn't wait on (or miss) the
        IMDb/Letterboxd scrapes."""
        found = await self.find_movie(title, year, guids)
        return await self.movie_info(found[0]) if found else {}

    # ---------------------------------------------------------------- TV facts
    async def find_tv(self, title: str) -> tuple[int, str, int | None] | None:
        """(tmdb id, name, first-air year) for a show whose name matches the guide title exactly (loosely
        compared), the best known one when several do. None otherwise: a wrong show's sheet is worse than
        none, and bumpers and filler in the guide must not match anything."""
        d = await self.tmdb("/search/tv", query=title, include_adult="false")
        key = title_key(title)
        same = [r for r in d.get("results") or []
                if key in (title_key(r.get("name") or ""), title_key(r.get("original_name") or ""))]
        if not same:
            return None
        r = max(same, key=lambda r: r.get("vote_count") or 0)
        return r["id"], r["name"], _year(r.get("first_air_date"))

    async def tv_info(self, title: str, season: int | None = None, episode: int | None = None) -> dict:
        """Fact sheet for a show (and the episode, when the guide gives its numbers). Cached on disk for 3
        days once the IMDb score is in; {} when no show matches."""
        found = await self.find_tv(title)
        if not found:
            return {}
        tid = found[0]
        key = f"tvinfo:{tid}:{season}:{episode}"
        hit = self._disk.get(key)
        if hit and time.time() - hit[0] < 3 * 86400 and hit[1].get("imdb_score"):
            return hit[1]
        try:
            d = await self.tmdb(f"/tv/{tid}", append_to_response="aggregate_credits,external_ids")
        except Exception as e:  # noqa: BLE001
            log.warning("tmdb tv details failed for %s: %s", title, e)
            return hit[1] if hit else {}
        person = lambda c: {"name": c["name"], "url": f"https://www.themoviedb.org/person/{c['id']}"}
        ext = d.get("external_ids") or {}
        cast = sorted((d.get("aggregate_credits") or {}).get("cast") or [], key=lambda c: c.get("order", 999))[:20]
        name, year = d.get("name") or found[1], _year(d.get("first_air_date"))
        info = {
            "tmdb_id": tid, "title": name, "year": year, "end_year": _year(d.get("last_air_date")),
            "status": d.get("status") or "",
            "creators": [person(c) for c in d.get("created_by") or []],
            "cast": [person(c) for c in cast],
            "networks": [n["name"] for n in d.get("networks") or []][:3],
            "companies": [c["name"] for c in d.get("production_companies") or []][:4],
            "seasons": d.get("number_of_seasons"), "episodes": d.get("number_of_episodes"),
            "first_air_date": d.get("first_air_date") or None,
            "countries": [c["name"] for c in d.get("production_countries") or []],
            "animated": any(g.get("id") == 16 for g in d.get("genres") or []),
            "imdb_url": f"https://www.imdb.com/title/{ext['imdb_id']}/" if ext.get("imdb_id") else None,
            "tmdb_url": f"https://www.themoviedb.org/tv/{tid}",
            "episode": None,
        }
        async def ep():
            if season is None or episode is None:
                return None
            try:
                e = await self.tmdb(f"/tv/{tid}/season/{season}/episode/{episode}")
            except Exception as err:  # noqa: BLE001
                log.info("tmdb episode failed for %s S%sE%s: %s", name, season, episode, err)
                return None
            crew = e.get("crew") or []
            return {"season": season, "number": episode, "name": e.get("name") or "",
                    "air_date": e.get("air_date") or None,
                    "directors": [person(c) for c in crew if c.get("job") == "Director"],
                    "writers": [person(c) for c in crew if c.get("department") == "Writing"][:6],
                    "guests": [person(c) for c in sorted(e.get("guest_stars") or [],
                                                         key=lambda c: c.get("order", 999))[:10]]}
        # The score and Wikipedia link belong to the show: looked up once, shared by all its episodes.
        show = self._disk.get(f"tvshow:{tid}")
        show = show[1] if show and time.time() - show[0] < 3 * 86400 else {}
        async def ready(v):
            return v
        wiki, score, info["episode"] = await asyncio.gather(
            ready(show["wiki_url"]) if "/wiki/" in (show.get("wiki_url") or "")
            else self._wikipedia_url(ext.get("wikidata_id"), name, year, "TV series"),
            ready(show["imdb_score"]) if show.get("imdb_score") else self._imdb_score(ext.get("imdb_id")),
            ep())
        info.update(wiki_url=wiki, imdb_score=score)
        if score or "/wiki/" in wiki:
            self._disk[f"tvshow:{tid}"] = (time.time(), {"wiki_url": wiki, "imdb_score": score})
        log.info("tv info for %s%s: imdb %s, wiki %s", name,
                 f" S{season}E{episode}" if info["episode"] else "", info["imdb_score"], "/wiki/" in info["wiki_url"])
        self._disk[key] = (time.time(), info)
        self._save_disk()
        return info

    # ------------------------------------------------------------- movie facts
    async def movie_info(self, tmdb_id: int) -> dict:
        """The fact sheet, from the disk cache when it was collected in the last 3 days. A fresh fetch that
        misses a score keeps the score from the last good fetch."""
        key = f"movieinfo:{tmdb_id}"
        hit = self._disk.get(key)
        if hit and time.time() - hit[0] < 3 * 86400 and hit[1].get("imdb_score") and hit[1].get("letterboxd_score"):
            return hit[1]
        info = await self._movie_info(tmdb_id, known_wiki=(hit[1].get("wiki_url") if hit else None))
        if not info:
            return hit[1] if hit else {}
        if hit:
            for k in ("imdb_score", "letterboxd_score"):
                info[k] = info.get(k) or hit[1].get(k)
            if "/wiki/" in (hit[1].get("wiki_url") or "") and "/wiki/" not in (info.get("wiki_url") or ""):
                info["wiki_url"] = hit[1]["wiki_url"]
        self._disk[key] = (time.time(), info)
        self._save_disk()
        return info

    async def _movie_info(self, tmdb_id: int, known_wiki: str | None = None) -> dict:
        """Facts for the movie header: TMDB for credits, money, dates and companies; IMDb and Letterboxd
        for their scores (best effort: either site may refuse a bot); Wikipedia via Wikidata."""
        try:
            d = await self.tmdb(f"/movie/{tmdb_id}", append_to_response="credits,external_ids")
        except Exception as e:  # noqa: BLE001
            log.warning("tmdb movie details failed for %s: %s", tmdb_id, e)
            return {}
        crew = (d.get("credits") or {}).get("crew") or []
        person = lambda c: {"name": c["name"], "url": f"https://www.themoviedb.org/person/{c['id']}"}
        directors = [person(c) for c in crew if c.get("job") == "Director"]
        writers, seen = [], set()
        for c in crew:
            if c.get("department") == "Writing" and c["id"] not in seen:
                seen.add(c["id"])
                writers.append(person(c))
        cast = sorted((d.get("credits") or {}).get("cast") or [], key=lambda c: c.get("order", 999))[:20]
        ext = d.get("external_ids") or {}
        imdb_id = d.get("imdb_id") or ext.get("imdb_id")
        title, year = d.get("title") or "", _year(d.get("release_date"))
        info = {
            "title": title, "year": year,
            "directors": directors, "writers": writers[:6],
            "cast": [person(c) for c in cast],
            "companies": [c["name"] for c in d.get("production_companies") or []][:4],
            "budget": d.get("budget") or None, "revenue": d.get("revenue") or None,
            "release_date": d.get("release_date") or None,
            "countries": [c["name"] for c in d.get("production_countries") or []],
            "imdb_url": f"https://www.imdb.com/title/{imdb_id}/" if imdb_id else None,
            "letterboxd_url": f"https://letterboxd.com/tmdb/{tmdb_id}/",
            "tmdb_url": f"https://www.themoviedb.org/movie/{tmdb_id}",
        }
        wiki, imdb_score, lb_score = await asyncio.gather(
            self._wikipedia_url(None if "/wiki/" in (known_wiki or "") else ext.get("wikidata_id"), title, year),
            self._imdb_score(imdb_id), self._letterboxd_score(tmdb_id))
        info.update(wiki_url=wiki, imdb_score=imdb_score, letterboxd_score=lb_score)
        log.info("movie info for %s: imdb %s, letterboxd %s, wiki %s", title, imdb_score, lb_score, bool(wiki))
        return info

    async def _wikipedia_url(self, qid: str | None, title: str, year: int | None, kind: str = "film") -> str:
        if qid:
            try:
                d = await self._get_json(WIKIDATA, {"action": "wbgetentities", "ids": qid, "props": "sitelinks",
                                                    "sitefilter": "enwiki", "format": "json"})
                t = ((d.get("entities") or {}).get(qid, {}).get("sitelinks") or {}).get("enwiki", {}).get("title")
                if t:
                    # Parentheses (e.g. "Elf_(film)") would end a Discord markdown link early.
                    return ("https://en.wikipedia.org/wiki/" + t.replace(" ", "_")
                            .replace("(", "%28").replace(")", "%29"))
            except Exception as e:  # noqa: BLE001
                log.info("wikipedia link lookup failed for %s: %s", title, e)
        from urllib.parse import quote_plus
        return f"https://en.wikipedia.org/w/index.php?search={quote_plus(f'{title} {year or ''} {kind}')}"

    async def _page(self, url: str) -> str | None:
        try:
            async with self.s.get(url, headers={"User-Agent": BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"},
                                  timeout=aiohttp.ClientTimeout(total=10)) as r:
                if r.status != 200:
                    log.info("%s -> HTTP %s", url, r.status)
                    return None
                return await r.text()
        except Exception as e:  # noqa: BLE001
            log.info("%s failed: %s", url, e)
            return None

    async def _imdb_score(self, imdb_id: str | None) -> str | None:
        """IMDb rating out of 10: OMDb when OMDB_API_KEY is set, else IMDb's own page data."""
        if not imdb_id:
            return None
        if OMDB_KEY:
            try:
                d = await self._get_json("https://www.omdbapi.com/", {"i": imdb_id, "apikey": OMDB_KEY})
                if d.get("imdbRating") not in (None, "N/A"):
                    return d["imdbRating"]
            except Exception as e:  # noqa: BLE001
                log.info("omdb failed for %s: %s", imdb_id, e)
        html_text = await self._page(f"https://www.imdb.com/title/{imdb_id}/")
        m = html_text and re.search(r'"aggregateRating"\s*:\s*\{[^}]*?"ratingValue"\s*:\s*"?([\d.]+)', html_text)
        return m.group(1) if m else None

    async def _letterboxd_score(self, tmdb_id: int) -> str | None:
        """Letterboxd average out of 5, from the film page's meta tags (letterboxd.com/tmdb/<id> redirects)."""
        html_text = await self._page(f"https://letterboxd.com/tmdb/{tmdb_id}/")
        m = html_text and re.search(r'name="twitter:data2" content="([\d.]+) out of 5"', html_text)
        return f"{float(m.group(1)):.1f}" if m else None


    # ------------------------------------------------------------ person facts
    async def person_info(self, member: CastMember) -> dict:
        """Fact sheet for "@bot info <person>": TMDB for life, credits and box office; Wikidata for awards,
        partners and jobs; Wikipedia for the one-paragraph intro. Cached on disk for a week."""
        key = f"personinfo:{member.tmdb_id}"
        hit = self._disk.get(key)
        if hit and time.time() - hit[0] < 7 * 86400:
            return hit[1]
        info = await self._person_info(member)
        if info and info.get("wiki_ok"):          # don't keep a sheet Wikimedia was too busy to finish
            self._disk[key] = (time.time(), info)
            self._save_disk()
        return info

    async def _person_info(self, member: CastMember) -> dict:
        try:
            d = await self.tmdb(f"/person/{member.tmdb_id}", append_to_response="combined_credits,external_ids")
        except Exception as e:  # noqa: BLE001
            log.warning("tmdb person details failed for %s: %s", member.name, e)
            return {}
        ext = d.get("external_ids") or {}
        info = {"name": d.get("name") or member.name, "birthday": d.get("birthday"), "deathday": d.get("deathday"),
                "birthplace": d.get("place_of_birth"),
                "tmdb_url": f"https://www.themoviedb.org/person/{member.tmdb_id}",
                "imdb_url": f"https://www.imdb.com/name/{ext['imdb_id']}/" if ext.get("imdb_id") else None}
        roles = _acting_roles((d.get("combined_credits") or {}).get("cast") or [])
        info["films"] = len({r["id"] for r in roles if r["media"] == "movie"})
        info["shows"] = len({r["id"] for r in roles if r["media"] == "tv"})
        info["known_for"] = [_role(r) for r in sorted(roles, key=lambda r: -r["votes"])[:4]]
        info["breakout"] = _role(b) if (b := _breakout(roles)) else None
        info["top_grossing"], info["wiki_ok"] = None, False
        qid = ext.get("wikidata_id")
        grossing, wiki = await asyncio.gather(self._top_grossing(roles), self._person_wiki(qid, d),
                                              return_exceptions=True)
        if isinstance(grossing, dict):
            info["top_grossing"] = grossing
        if isinstance(wiki, dict):
            info.update(wiki)
        elif isinstance(wiki, Exception):
            log.info("wikidata facts failed for %s: %s", member.name, wiki)
        if not info.get("summary") and d.get("biography"):
            info["summary"] = _sentences(d["biography"], 2)
        log.info("person info for %s: %d films, awards %s, wiki %s", info["name"], info["films"],
                 len(info.get("wins") or []), info["wiki_ok"])
        return info

    async def _top_grossing(self, roles: list[dict]) -> dict | None:
        """Their biggest box office among real (billed top 15) film roles. TMDB only has revenue on the movie
        itself, so check their 15 best-known films."""
        films = [r for r in roles if r["media"] == "movie" and (r["order"] is None or r["order"] <= 15)]
        films = sorted(films, key=lambda r: -r["votes"])[:15]
        async def revenue(r):
            try:
                return (await self.tmdb(f"/movie/{r['id']}")).get("revenue") or 0
            except Exception:  # noqa: BLE001
                return 0
        money = await asyncio.gather(*(revenue(r) for r in films))
        best = max(zip(money, range(len(films))), default=(0, 0))
        return {**_role(films[best[1]]), "revenue": best[0]} if best[0] else None

    async def _person_wiki(self, qid: str | None, tmdb: dict) -> dict:
        if not qid:
            return {}
        d = await self._get_json(WIKIDATA, {"action": "wbgetentities", "ids": qid, "props": "claims|sitelinks",
                                            "sitefilter": "enwiki", "format": "json"})
        ent = d["entities"].get(qid, {})
        claims = ent.get("claims", {})
        def items(prop):
            out = []
            for c in claims.get(prop, []):
                v = (c["mainsnak"].get("datavalue") or {}).get("value")
                if isinstance(v, dict) and v.get("id"):
                    q = c.get("qualifiers") or {}
                    out.append({"id": v["id"], "start": _qual_year(q, "P580"), "end": _qual_year(q, "P582"),
                                "year": _qual_year(q, "P585"), "for": _qual_item(q, "P1686")})
            return out
        wins, noms = items("P166"), items("P1411")
        partners = [dict(p, kind="spouse") for p in items("P26")] + [dict(p, kind="partner") for p in items("P451")]
        jobs = items("P106")
        kids = len(claims.get("P40", []))
        for c in claims.get("P1971", []):
            amt = ((c["mainsnak"].get("datavalue") or {}).get("value") or {}).get("amount")
            if amt:
                kids = max(kids, int(float(amt)))
        ids = {x["id"] for x in wins + noms + partners + jobs} | {x["for"] for x in wins + noms if x["for"]}
        labels = await self._labels(sorted(ids))
        lab = lambda q: labels.get(q, "")
        def award(x):
            return {"award": lab(x["id"]), "year": x["year"], "for": lab(x["for"]) if x["for"] else ""}
        wins = [award(x) for x in wins if lab(x["id"])]
        noms = [award(x) for x in noms if lab(x["id"])]
        out = {"wiki_ok": True,
               "jobs": [lab(j["id"]) for j in jobs if lab(j["id"])][:5],
               "wins": sorted(wins, key=lambda a: (not _major(a["award"]), a["year"] or 9999)),
               "major_noms": sum(1 for a in noms if _major(a["award"])),
               "top_noms": sorted((a for a in noms if _major(a["award"])), key=lambda a: a["year"] or 9999)[:4],
               "noms": len(noms),
               "partners": [{"name": lab(p["id"]), "kind": p["kind"], "start": p["start"], "end": p["end"]}
                            for p in sorted(partners, key=lambda p: p["start"] or 9999) if lab(p["id"])],
               "children": kids}
        title = (ent.get("sitelinks") or {}).get("enwiki", {}).get("title")
        if title:
            out["wiki_url"] = ("https://en.wikipedia.org/wiki/" + title.replace(" ", "_")
                               .replace("(", "%28").replace(")", "%29"))
            try:
                from urllib.parse import quote
                summ = await self._get_json("https://en.wikipedia.org/api/rest_v1/page/summary/"
                                            + quote(title.replace(" ", "_"), safe=""))
                if summ.get("extract"):
                    out["summary"] = _sentences(summ["extract"], 3)
            except Exception as e:  # noqa: BLE001
                log.info("wikipedia summary failed for %s: %s", title, e)
        return out

    async def _labels(self, qids: list[str]) -> dict[str, str]:
        out = {}
        for i in range(0, len(qids), 50):
            d = await self._get_json(WIKIDATA, {"action": "wbgetentities", "ids": "|".join(qids[i:i + 50]),
                                                "props": "labels", "languages": "en", "format": "json"})
            for q, e in (d.get("entities") or {}).items():
                v = ((e.get("labels") or {}).get("en") or {}).get("value")
                if v:
                    out[q] = v
        return out


MAJOR_AWARDS = re.compile(r"Academy Award|Golden Globe|Primetime Emmy|Emmy Award|BAFTA|British Academy|"
                          r"Screen Actors Guild|Tony Award|Grammy|Critics' Choice|Cannes|Golden Lion|Silver Bear|"
                          r"Independent Spirit|Saturn Award", re.I)
NOT_ACTING = re.compile(r"\b(self|himself|herself|themselves|narrator \(voice\)|host|presenter|guest)\b|"
                        r"^\s*$", re.I)
NOT_ACTING_GENRES = {10763, 10764, 10767}   # TMDB TV: news, reality, talk


def _major(award: str) -> bool:
    return bool(MAJOR_AWARDS.search(award))


def _acting_roles(cast: list[dict]) -> list[dict]:
    """TMDB combined credits trimmed to real acting parts (no talk shows, award shows or playing themselves)."""
    out, seen = [], set()
    for c in cast:
        if NOT_ACTING.search(c.get("character") or "") or NOT_ACTING_GENRES & set(c.get("genre_ids") or []):
            continue
        media = c.get("media_type")
        if (media, c["id"]) in seen:
            continue
        seen.add((media, c["id"]))
        out.append({"id": c["id"], "media": media, "title": c.get("title") or c.get("name") or "",
                    "year": _year(c.get("release_date") or c.get("first_air_date")),
                    "character": (c.get("character") or "").strip(), "votes": c.get("vote_count") or 0,
                    "order": c.get("order"), "episodes": c.get("episode_count")})
    return out


def _breakout(roles: list[dict]) -> dict | None:
    """First big part: the earliest well-known title (a quarter of their best-known one's votes, at least 300)
    where they were billed in the top 4 of a film or a regular on a show."""
    top = max((r["votes"] for r in roles), default=0)
    big = [r for r in roles if r["year"] and r["votes"] >= max(300, top / 4)
           and ((r["media"] == "movie" and r["order"] is not None and r["order"] <= 3)
                or (r["media"] == "tv" and (r["episodes"] or 0) >= 10))]
    return min(big, key=lambda r: r["year"]) if big else None


def _role(r: dict) -> dict:
    return {"title": r["title"], "year": r["year"], "character": r["character"], "media": r["media"],
            "url": f"https://www.themoviedb.org/{r['media']}/{r['id']}"}


def _qual_year(q: dict, prop: str) -> int | None:
    for c in q.get(prop, []):
        m = re.match(r"\+(\d{4})", ((c.get("datavalue") or {}).get("value") or {}).get("time", ""))
        if m:
            return int(m.group(1))
    return None


def _qual_item(q: dict, prop: str) -> str | None:
    for c in q.get(prop, []):
        v = (c.get("datavalue") or {}).get("value")
        if isinstance(v, dict) and v.get("id"):
            return v["id"]
    return None


def _sentences(text: str, n: int) -> str:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text.strip().split("\n")[0])
    return " ".join(parts[:n])[:700]


STAMPS = {"busted": os.environ.get("BUSTED_STAMP", str(Path(__file__).with_name("busted.png"))),
          "fresh": os.environ.get("FRESH_STAMP", str(Path(__file__).with_name("fresh.png")))}


def stamp(im: Image.Image, kind: str = "busted") -> Image.Image:
    """A stamp image (transparent background) across the middle of an image."""
    try:
        st = Image.open(STAMPS[kind]).convert("RGBA")
    except (OSError, KeyError) as e:
        log.warning("no %s stamp: %s", kind, e)
        return im
    scale = min(im.width * 0.92 / st.width, im.height * 0.8 / st.height)
    st = st.resize((round(st.width * scale), round(st.height * scale)))
    out = im.convert("RGB").copy()
    out.paste(st, ((out.width - st.width) // 2, (out.height - st.height) // 2), st)
    return out


def stamp_jpeg(jpg: bytes, kind: str = "busted") -> bytes:
    out = io.BytesIO()
    stamp(Image.open(io.BytesIO(jpg)), kind).save(out, "JPEG", quality=87)
    return out.getvalue()


def side_by_side(left: Photo, right: Photo, left_label: str, right_label: str, height: int = 640,
                 stamp_kind: str = "") -> bytes:
    """Two photos next to each other at the same height, each with a caption bar underneath. With
    `stamp_kind` ("busted"/"fresh"), the right (recent) panel gets that stamp."""
    ims = []
    for p in (left, right):
        im = Image.open(io.BytesIO(p.image)).convert("RGB")
        # Crop to matching 4:5 portrait panels. With a detected face, frame it head-and-shoulders with
        # the face a bit above centre. Without one, wide shots keep the middle and tall shots the top.
        want = 0.8
        if p.face:
            cx, cy = p.face[0] * im.width, p.face[1] * im.height
            ch = crop_height(im.width, im.height, p.face)
            cw = ch * want
            x = min(max(cx - cw / 2, 0), im.width - cw)
            y = min(max(cy - ch * 0.42, 0), im.height - ch)
            im = im.crop((round(x), round(y), round(x + cw), round(y + ch)))
        elif im.width / im.height > want:
            w = round(im.height * want)
            x = (im.width - w) // 2
            im = im.crop((x, 0, x + w, im.height))
        else:
            h = round(im.width / want)
            y = min(round(im.height * 0.1), im.height - h)
            im = im.crop((0, y, im.width, y + h))
        ims.append(im.resize((round(height * want), height)))
    if stamp_kind:
        ims[1] = stamp(ims[1], stamp_kind)
    gap, bar = 12, 56
    W = ims[0].width + ims[1].width + gap
    canvas = Image.new("RGB", (W, height + bar), (24, 24, 24))
    canvas.paste(ims[0], (0, 0))
    canvas.paste(ims[1], (ims[0].width + gap, 0))
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.load_default(size=34)
    except TypeError:                                   # Pillow < 10.1
        font = ImageFont.load_default()
    for (x0, w), label in zip(((0, ims[0].width), (ims[0].width + gap, ims[1].width)), (left_label, right_label)):
        tw = draw.textlength(label, font=font)
        draw.text((x0 + (w - tw) / 2, height + 10), label, fill=(240, 240, 240), font=font)
    out = io.BytesIO()
    canvas.save(out, "JPEG", quality=87)
    return out.getvalue()


def prime_window(born: int, died: int | None) -> tuple[int, int, int]:
    """(decade, lo, hi) for the prime photo: the decade holding most of their 20s (ties go to the later
    decade), limited to age 19+ and to their lifetime."""
    this_year = dt.date.today().year
    twenties = range(born + 20, born + 30)
    decade = max(sorted({y // 10 * 10 for y in twenties}),
                 key=lambda d: (sum(d <= y <= d + 9 for y in twenties), d))
    return decade, max(decade, born + 19), min(decade + 9, died or this_year, this_year)


def _year(date: str | None) -> int | None:
    return int(date[:4]) if date and date[:4].isdigit() else None


_NUMS = {"one": "1", "i": "1", "two": "2", "ii": "2", "three": "3", "iii": "3", "four": "4", "iv": "4",
         "five": "5", "v": "5", "six": "6", "vi": "6", "seven": "7", "vii": "7", "eight": "8", "viii": "8"}


def title_key(s: str) -> str:
    """Loose comparison key for names and titles: no accents, punctuation, case, leading "The", "Part",
    and sequel numbers as digits."""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().casefold().replace("&", " and ")
    words = [_NUMS.get(w, w) for w in re.findall(r"[a-z0-9]+", s) if w != "part"]
    if words and words[0] in {"the", "a", "an"}:
        words = words[1:]
    return " ".join(words)


_DATE_RES = [re.compile(rb'(?:exif:DateTimeOriginal|photoshop:DateCreated|xmp:CreateDate)\s*=\s*"((?:19|20)\d\d)'),
             re.compile(rb'<(?:exif:DateTimeOriginal|photoshop:DateCreated|xmp:CreateDate)>((?:19|20)\d\d)')]


def embedded_year(data: bytes) -> int | None:
    """Year the photo was taken, from the file's own metadata (EXIF DateTimeOriginal, IPTC Date Created
    or XMP), which news and agency photos often keep. None when the file doesn't say."""
    years = []
    try:
        im = Image.open(io.BytesIO(data))
        exif = im.getexif()
        for v in (exif.get_ifd(0x8769).get(0x9003), exif.get_ifd(0x8769).get(0x9004)):
            if v:
                years.append(str(v)[:4])
        try:
            from PIL import IptcImagePlugin
            iptc = IptcImagePlugin.getiptcinfo(im) or {}
            v = iptc.get((2, 55))
            if v:
                years.append((v[0] if isinstance(v, list) else v)[:4].decode("ascii", "ignore"))
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001
        pass
    head = data[:262144]
    for rx in _DATE_RES:
        years += [m.decode() for m in rx.findall(head)]
    ok = [int(y) for y in years if y.isdigit() and 1950 <= int(y) <= dt.date.today().year]
    return min(ok) if ok else None


def _strip(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def _commons_year(em: dict) -> int | None:
    """Capture year from DateTimeOriginal only. 'DateTime' is the upload/edit time, not when the
    photo was taken, so it is never used."""
    v = _strip((em.get("DateTimeOriginal") or {}).get("value", ""))
    m = YEAR_RE.search(v)
    return int(m.group(1)) if m else None
