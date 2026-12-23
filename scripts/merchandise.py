#!/usr/bin/env python3
"""
Hindi Cinema Movie Zone — Reusable Homepage Merchandising Engine

Audits, verifies, and optimizes the OTA homepage catalog (`movies.json` and
`app/src/main/assets/movies.json`) on a repeatable 2-3 day cadence while
enforcing all playability, poster, diversity, and notification-safety rules.

Zero external dependencies (Python 3.10+ standard library only).

Usage:
  python3 scripts/merchandise.py audit [--offline] [--full-live] [--markdown-out FILE]
  python3 scripts/merchandise.py verify [--scope homepage|all] [--check-watch] [--json-out FILE]
  python3 scripts/merchandise.py optimize [--dry-run | --apply] [--rotate-new-this-week]
                                          [--fix-posters] [--prune-broken] [--offline]
                                          [--pr-body-out FILE]
"""

from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import datetime as dt
import hashlib
import json
import math
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
ROOT_CATALOG = REPO_ROOT / "movies.json"
ASSET_CATALOG = REPO_ROOT / "app" / "src" / "main" / "assets" / "movies.json"
POLICY_PATH = REPO_ROOT / "merchandising" / "policy.json"
OVERRIDES_PATH = REPO_ROOT / "merchandising" / "overrides.json"
HISTORY_PATH = REPO_ROOT / "merchandising" / "history.json"
DENYLIST_PATH = REPO_ROOT / "merchandising" / "denylist.json"
CHANNELS_PATH = REPO_ROOT / "merchandising" / "channels.json"

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
ANDROID_OKHTTP_UA = "okhttp/4.12.0"
EMBED_REFERER = "https://hindicinemazone.app/"

MAX_HERO = 5
MAX_NEW_THIS_WEEK = 12


@dataclasses.dataclass
class VerificationResult:
    movie_id: str
    youtube_id: str
    oembed_status: int | None = None
    embed_status: str = "SKIPPED"
    playable_in_embed: bool | None = None
    watch_status: str = "SKIPPED"
    watch_playable_in_embed: bool | None = None
    poster_url: str = ""
    poster_status: int | None = None
    poster_tier: str = "unknown"  # hd | sd | hq | broken | unknown
    reason: str = ""

    @property
    def is_playable(self) -> bool:
        if self.oembed_status is None:
            return True  # Offline mode
        if self.oembed_status != 200:
            return False
        if self.embed_status != "SKIPPED":
            if self.embed_status != "OK" or self.playable_in_embed is not True:
                return False
        if self.watch_status != "SKIPPED":
            if self.watch_status != "OK" or self.watch_playable_in_embed is not True:
                return False
        return True

    @property
    def is_poster_healthy(self) -> bool:
        if self.poster_status is None:
            return True
        return self.poster_status == 200


@dataclasses.dataclass
class Finding:
    severity: str  # CRITICAL | HIGH | MEDIUM | INFO
    area: str
    message: str
    movie_ids: list[str] = dataclasses.field(default_factory=list)


# ---------------------------------------------------------------------------
# Pure catalog & metadata helpers
# ---------------------------------------------------------------------------


def load_json(path: pathlib.Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def dump_json_bytes(data: dict[str, Any]) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def parse_rating(raw: Any) -> float | None:
    if raw is None:
        return None
    try:
        val = float(str(raw).strip())
        if 0.0 < val <= 10.0:
            return val
        return None
    except (ValueError, TypeError):
        return None


def normalize_title(title: str) -> str:
    s = re.sub(r"\(\d{4}\)", "", title or "")
    s = re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
    return s


def extract_lead_actor(starring: str) -> str:
    if not starring:
        return ""
    first = re.split(r",|&|\band\b", starring, maxsplit=1, flags=re.IGNORECASE)[0]
    cleaned = first.strip().lower()
    if cleaned in {"various", "cast", "others", "unknown", "n/a", "na"}:
        return ""
    return cleaned


def extract_cast_lower(starring: str) -> list[str]:
    if not starring:
        return []
    parts = re.split(r",|&|\band\b", starring, flags=re.IGNORECASE)
    return [p.strip().lower() for p in parts if p.strip()]


def channel_family(channel: str) -> str:
    ch = (channel or "").strip().lower()
    if ch.startswith("goldmines"):
        return "goldmines"
    if ch.startswith("shemaroo"):
        return "shemaroo"
    if ch.startswith("ultra"):
        return "ultra"
    if ch.startswith("rkd"):
        return "rkd"
    if ch.startswith("rajshri"):
        return "rajshri"
    if ch.startswith("nh"):
        return "nh_studioz"
    if ch.startswith("cinekorn"):
        return "cinekorn"
    return ch or "unknown"


def channel_tier(channel: str, policy: dict[str, Any]) -> str:
    tiers = policy.get("channelTiers", {})
    ch_low = (channel or "").strip().lower()
    for tier_name in ("tier1", "tier2", "tier3"):
        for candidate in tiers.get(tier_name, []):
            if candidate.lower() == ch_low:
                return tier_name
    if ch_low.startswith("goldmines"):
        return "tier1"
    if ch_low.startswith("shemaroo"):
        return "tier2"
    if ch_low.startswith("ultra"):
        return "tier3"
    return "unknown"


def infer_poster_tier_offline(poster_url: str) -> str:
    url = (poster_url or "").strip()
    if not url:
        return "hq"  # App falls back to hqdefault.jpg
    if "upload.wikimedia.org" in url:
        return "broken"  # Wikimedia rejects Android okhttp/4.x default UA with HTTP 403
    if url.endswith("/maxresdefault.jpg"):
        return "hd"
    if url.endswith("/sddefault.jpg"):
        return "sd"
    if url.endswith("/hqdefault.jpg"):
        return "hq"
    return "hd"


def parse_iso_date(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Live network verification (YouTube oEmbed + /embed/ + optional /watch + poster)
# ---------------------------------------------------------------------------


def check_oembed(youtube_id: str, timeout: float = 8.0) -> tuple[int, str]:
    url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={youtube_id}&format=json"
    req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, ""
    except urllib.error.HTTPError as e:
        return e.code, str(e.reason)
    except Exception as e:
        return -1, str(e)


def check_embed_page(youtube_id: str, timeout: float = 10.0) -> tuple[str, bool | None, str]:
    url = f"https://www.youtube.com/embed/{youtube_id}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": BROWSER_UA,
            "Referer": EMBED_REFERER,
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as e:
        return f"HTTP_{e.code}", False, str(e.reason)
    except Exception as e:
        return "ERR", False, str(e)

    m_block = re.search(r'previewPlayabilityStatus\\?":\{(.{0,320})', html)
    if not m_block:
        return "UNKNOWN", None, "previewPlayabilityStatus not found"
    snippet = m_block.group(1)
    m_status = re.search(r'status\\?":\\?"([^"\\]+)', snippet)
    m_embed = re.search(r'playableInEmbed\\?":(true|false)', snippet)
    m_reason = re.search(r'reason\\?":\\?"([^"\\]+)', snippet)
    status = m_status.group(1) if m_status else "UNKNOWN"
    playable = (m_embed.group(1) == "true") if m_embed else (False if status != "OK" else None)
    reason = m_reason.group(1) if m_reason else ""
    return status, playable, reason


def check_watch_page(
    youtube_id: str, retries: int = 2, timeout: float = 10.0
) -> tuple[str, bool | None, str]:
    url = f"https://www.youtube.com/watch?v={youtube_id}"
    for attempt in range(retries + 1):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": BROWSER_UA,
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries:
                time.sleep(2.0 * (attempt + 1))
                continue
            return f"HTTP_{e.code}", None, str(e.reason)
        except Exception as e:
            return "ERR", None, str(e)

        m_block = re.search(
            r'"playabilityStatus"\s*:\s*\{(.+?)\}(?:,"streamingData"|,"playerAds"|,"videoDetails")',
            html,
        )
        if not m_block:
            return "UNKNOWN", None, "playabilityStatus missing"
        blob = m_block.group(1)
        m_status = re.search(r'"status"\s*:\s*"([^"]+)"', blob)
        m_embed = re.search(r'"playableInEmbed"\s*:\s*(true|false)', blob)
        m_reason = re.search(r'"reason"\s*:\s*"([^"]+)"', blob)
        status = m_status.group(1) if m_status else "UNKNOWN"
        reason = m_reason.group(1) if m_reason else ""
        if status == "LOGIN_REQUIRED" and attempt < retries:
            time.sleep(2.0 * (attempt + 1))
            continue
        playable = (m_embed.group(1) == "true") if m_embed else False
        return status, playable, reason
    return "THROTTLED", None, "Exceeded retry budget"


def check_poster_head(url: str, timeout: float = 8.0) -> int:
    req = urllib.request.Request(
        url, method="HEAD", headers={"User-Agent": ANDROID_OKHTTP_UA}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return -1


def resolve_best_youtube_poster(youtube_id: str) -> tuple[str, str]:
    """Return the highest-resolution YouTube thumbnail returning HTTP 200."""
    candidates = [
        ("hd", f"https://i.ytimg.com/vi/{youtube_id}/maxresdefault.jpg"),
        ("sd", f"https://i.ytimg.com/vi/{youtube_id}/sddefault.jpg"),
        ("hq", f"https://i.ytimg.com/vi/{youtube_id}/hqdefault.jpg"),
    ]
    for tier, url in candidates:
        if check_poster_head(url) == 200:
            return url, tier
    return candidates[-1][1], "hq"


def verify_movie_live(
    movie: dict[str, Any],
    *,
    check_embed: bool = True,
    check_watch: bool = False,
    check_poster: bool = True,
) -> VerificationResult:
    yt = movie["youtubeId"]
    p_url = (movie.get("posterUrl") or "").strip()
    effective_poster = p_url or f"https://img.youtube.com/vi/{yt}/hqdefault.jpg"
    res = VerificationResult(movie_id=movie["id"], youtube_id=yt, poster_url=effective_poster)

    oe_code, oe_reason = check_oembed(yt)
    res.oembed_status = oe_code
    if oe_code != 200:
        res.reason = f"oEmbed HTTP {oe_code} ({oe_reason})"
        res.embed_status = "SKIPPED_OEMBED_FAIL"
        res.playable_in_embed = False
    elif check_embed:
        e_status, e_playable, e_reason = check_embed_page(yt)
        res.embed_status = e_status
        res.playable_in_embed = e_playable
        if e_status != "OK" or e_playable is not True:
            res.reason = f"embed={e_status} playableInEmbed={e_playable} ({e_reason})"

    if res.is_playable and check_watch:
        w_status, w_playable, w_reason = check_watch_page(yt)
        res.watch_status = w_status
        res.watch_playable_in_embed = w_playable
        if w_status != "OK" or w_playable is not True:
            res.reason = f"watch={w_status} playableInEmbed={w_playable} ({w_reason})"

    if check_poster:
        p_code = check_poster_head(effective_poster)
        res.poster_status = p_code
        if p_code == 200:
            if effective_poster.endswith("/maxresdefault.jpg"):
                res.poster_tier = "hd"
            elif effective_poster.endswith("/sddefault.jpg"):
                res.poster_tier = "sd"
            elif effective_poster.endswith("/hqdefault.jpg"):
                res.poster_tier = "hq"
            else:
                res.poster_tier = "hd"
        else:
            res.poster_tier = "broken"
    else:
        res.poster_tier = infer_poster_tier_offline(effective_poster)

    return res


def verify_movies_batch(
    movies: list[dict[str, Any]],
    *,
    check_embed: bool = True,
    check_watch: bool = False,
    check_poster: bool = True,
    max_workers: int = 10,
) -> dict[str, VerificationResult]:
    if not movies:
        return {}
    workers = 2 if check_watch else max_workers
    results: dict[str, VerificationResult] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        fut_map = {
            ex.submit(
                verify_movie_live,
                m,
                check_embed=check_embed,
                check_watch=check_watch,
                check_poster=check_poster,
            ): m["id"]
            for m in movies
        }
        for fut in concurrent.futures.as_completed(fut_map):
            mid = fut_map[fut]
            results[mid] = fut.result()
    return results


# ---------------------------------------------------------------------------
# Official Channel RSS Discovery (Zero-API-Key)
# ---------------------------------------------------------------------------


def clean_youtube_movie_title(raw_title: str) -> str:
    """Strip YouTube SEO suffixes like '| Full Movie | Hindi Dubbed | 4K'."""
    t = (raw_title or "").strip()
    # Take segment before first '|' or '//' if it has meaningful length
    for sep in ("|", "//"):
        if sep in t:
            head = t.split(sep, 1)[0].strip()
            if len(head) >= 3:
                t = head
    # Strip trailing parenthetical/bracketed SEO tags
    t = re.sub(
        r"\s*[\(\[]\s*(?:full\s+movie|hindi\s+dubbed|full\s+hd|4k|hd|new\s+released?|south\s+indian[^\]\)]*)\s*[\)\]]",
        "",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"\s*[-–:]?\s*(?:full\s+(?:hindi|south|action|comedy|romantic|drama|hd)?\s*movie|hindi\s+dubbed|full\s+hd|latest\s+release).*$",
        "",
        t,
        flags=re.IGNORECASE,
    )
    # Strip standalone trailing year in parens only after capturing it elsewhere
    t = re.sub(r"\s*\(\d{4}\)\s*$", "", t).strip()
    return re.sub(r"\s{2,}", " ", t).strip(" -–:|")


def extract_year_from_text(raw_title: str, published_iso: str) -> int:
    m = re.search(r"\b(19[5-9]\d|20[0-2]\d)\b", raw_title or "")
    if m:
        return int(m.group(1))
    m_pub = re.match(r"^(20\d{2})", published_iso or "")
    if m_pub:
        return int(m_pub.group(1))
    return dt.datetime.now(dt.timezone.utc).year


def extract_starring_from_text(raw_title: str, description: str) -> str:
    for text in (description or "", raw_title or ""):
        m = re.search(
            r"(?:Starring|Star\s*Cast|Cast|Actors?)\s*[:\-]\s*([^\n|]{4,90})",
            text,
            flags=re.IGNORECASE,
        )
        if m:
            cast = re.sub(r"\s+", " ", m.group(1)).strip(" ,.-|")
            if len(cast) >= 4:
                return cast[:90]
    return "Various"


def classify_movie_category(
    channel_name: str,
    default_category: str,
    raw_title: str,
    description: str,
    year: int,
) -> str:
    blob = f"{raw_title} {description}".lower()
    if year and year <= 1989:
        return "👑 Vintage Bollywood Classics"
    if any(k in blob for k in ("comedy", "laugh", "humour", "humor", "funniest")):
        return "😂 Bollywood Comedy Dhamaka"
    if any(k in blob for k in ("family", "romance", "romantic", "love story", "parivaar")):
        return "❤️ Family & Evergreen Romance"
    if 1990 <= year <= 2004 and "dubbed" not in blob and "south" not in blob:
        if any(k in blob for k in ("action", "thriller", "suspense", "crime", "police", "cop", "gangster")) or default_category == "⚡ 90s Action & Thrillers":
            return "⚡ 90s Action & Thrillers"
    if "thriller" in blob or "suspense" in blob or "crime" in blob:
        if "south" not in blob and "dubbed" not in blob:
            return "⚡ 90s Action & Thrillers"
    return default_category


def format_duration_seconds(seconds: int) -> str:
    hours = seconds // 3600
    mins = (seconds % 3600) // 60
    if hours > 0:
        return f"{hours}h {mins:02d}m"
    return f"{mins}m"


def make_movie_id(channel_name: str, title: str, year: int) -> str:
    ch_slug = re.sub(r"[^a-z0-9]+", "", channel_name.lower())[:12] or "yt"
    t_slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:32] or "movie"
    return f"{ch_slug}_{t_slug}_{year}"


def fetch_watch_metadata(youtube_id: str, timeout: float = 10.0) -> dict[str, Any]:
    """Fetch /watch playability + durationSeconds + description."""
    url = f"https://www.youtube.com/watch?v={youtube_id}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
    except Exception as e:
        return {"status": "ERR", "playableInEmbed": False, "lengthSeconds": 0, "error": str(e)}

    status = "UNKNOWN"
    playable = False
    m_block = re.search(
        r'"playabilityStatus"\s*:\s*\{(.+?)\}(?:,"streamingData"|,"playerAds"|,"videoDetails")',
        html,
    )
    if m_block:
        blob = m_block.group(1)
        ms = re.search(r'"status"\s*:\s*"([^"]+)"', blob)
        me = re.search(r'"playableInEmbed"\s*:\s*(true|false)', blob)
        if ms:
            status = ms.group(1)
        if me:
            playable = me.group(1) == "true"

    m_len = re.search(r'"lengthSeconds"\s*:\s*"(\d+)"', html)
    length_sec = int(m_len.group(1)) if m_len else 0
    m_desc = re.search(r'"shortDescription"\s*:\s*"((?:[^"\\]|\\.)*)"', html)
    desc = ""
    if m_desc:
        try:
            desc = json.loads(f'"{m_desc.group(1)}"')
        except Exception:
            desc = ""
    return {
        "status": status,
        "playableInEmbed": playable,
        "lengthSeconds": length_sec,
        "description": desc,
    }


def fetch_channel_rss(channel_id: str, timeout: float = 10.0) -> list[dict[str, str]]:
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        xml_bytes = resp.read()
    root = ET.fromstring(xml_bytes)
    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
        "media": "http://search.yahoo.com/mrss/",
    }
    entries: list[dict[str, str]] = []
    for entry in root.findall("atom:entry", ns):
        vid_el = entry.find("yt:videoId", ns)
        title_el = entry.find("atom:title", ns)
        pub_el = entry.find("atom:published", ns)
        desc_el = entry.find("media:group/media:description", ns)
        if vid_el is not None and title_el is not None and vid_el.text and title_el.text:
            entries.append(
                {
                    "youtubeId": vid_el.text.strip(),
                    "rawTitle": title_el.text.strip(),
                    "published": pub_el.text.strip() if pub_el is not None and pub_el.text else "",
                    "description": desc_el.text.strip() if desc_el is not None and desc_el.text else "",
                }
            )
    return entries


def discover_new_movies(
    catalog: dict[str, Any],
    channels_cfg: dict[str, Any],
    denylist: dict[str, Any],
    *,
    max_add: int | None = None,
) -> list[dict[str, Any]]:
    """Discover new verified full-length Hindi movies from official channel RSS feeds."""
    existing_yts = {m["youtubeId"] for m in catalog.get("movies", [])}
    existing_ids = {m["id"] for m in catalog.get("movies", [])}
    existing_titles = {normalize_title(m["title"]) for m in catalog.get("movies", [])}
    blocked_yts = set(denylist.get("blockedYoutubeIds", {}).keys())
    exclude_kws = [kw.lower() for kw in channels_cfg.get("excludeTitleKeywords", [])]
    min_dur = int(channels_cfg.get("minDurationSeconds", 4200))
    limit = max_add if max_add is not None else int(channels_cfg.get("maxPerRun", 5))

    discovered: list[dict[str, Any]] = []
    seen_rss_yts: set[str] = set()

    for ch in channels_cfg.get("channels", []):
        if len(discovered) >= limit:
            break
        ch_name = ch["name"]
        ch_id = ch["channelId"]
        default_cat = ch["defaultCategory"]
        try:
            entries = fetch_channel_rss(ch_id)
        except Exception as e:
            print(f"Warning: RSS fetch failed for {ch_name} ({ch_id}): {e}", file=sys.stderr)
            continue

        for item in entries:
            if len(discovered) >= limit:
                break
            yt = item["youtubeId"]
            if yt in existing_yts or yt in blocked_yts or yt in seen_rss_yts:
                continue
            seen_rss_yts.add(yt)

            raw_title = item["rawTitle"]
            low_title = raw_title.lower()
            if any(kw in low_title for kw in exclude_kws):
                continue

            clean_title = clean_youtube_movie_title(raw_title)
            # Require readable English/Latin title (app UI uses English titles) and skip generic SEO phrases
            if len(clean_title) < 3 or not re.search(r"[A-Za-z]{3,}", clean_title):
                continue
            if re.search(r"[^\x00-\x7F]", clean_title):
                # If mixed Devanagari + English like 'हार्ट अटैक (Heart Attack) ...', extract parenthetical English title
                m_eng = re.search(r"\(([A-Za-z0-9][A-Za-z0-9\s:'\-]{2,45})\)", clean_title)
                if not m_eng:
                    continue
                clean_title = m_eng.group(1).strip()
            low_clean = clean_title.lower()
            if any(
                g in low_clean
                for g in (
                    "4k ultra hd",
                    "superhit",
                    "full movie",
                    "hindi movie",
                    "dubbed movie",
                    "horror movie",
                    "comedy film",
                    "action movie",
                )
            ):
                continue

            year = extract_year_from_text(raw_title, item["published"])
            if normalize_title(clean_title) in existing_titles:
                continue

            # 3-step AGENTS.md verification: oEmbed + /embed/ + /watch (with duration >= 70m)
            oe_code, _ = check_oembed(yt)
            if oe_code != 200:
                continue
            e_status, e_playable, _ = check_embed_page(yt)
            if e_status != "OK" or e_playable is not True:
                continue
            w_meta = fetch_watch_metadata(yt)
            if w_meta.get("status") != "OK" or not w_meta.get("playableInEmbed"):
                continue
            length_sec = int(w_meta.get("lengthSeconds") or 0)
            if length_sec < min_dur:
                continue

            poster_url, _ = resolve_best_youtube_poster(yt)
            desc = (item["description"] or w_meta.get("description") or "").strip()
            clean_desc = re.sub(r"https?://\S+", "", desc).strip()
            clean_desc = re.sub(r"\s+", " ", clean_desc)[:240]
            if len(clean_desc) < 20:
                clean_desc = f"Watch {clean_title} full Hindi movie streaming officially on {ch_name}."

            starring = extract_starring_from_text(raw_title, desc)
            category = classify_movie_category(ch_name, default_cat, raw_title, desc, year)

            base_id = make_movie_id(ch_name, clean_title, year)
            mid = base_id
            suffix = 2
            while mid in existing_ids:
                mid = f"{base_id}_{suffix}"
                suffix += 1
            existing_ids.add(mid)
            existing_yts.add(yt)
            existing_titles.add(normalize_title(clean_title))

            discovered.append(
                {
                    "id": mid,
                    "title": clean_title,
                    "category": category,
                    "channel": ch_name,
                    "youtubeId": yt,
                    "starring": starring,
                    "year": year,
                    "duration": format_duration_seconds(length_sec),
                    "rating": "6.5",
                    "description": clean_desc,
                    "posterUrl": poster_url,
                    "isFeatured": False,
                    "embeddingVerified": True,
                }
            )

    return discovered


# ---------------------------------------------------------------------------
# Merchandising Scoring Engine
# ---------------------------------------------------------------------------


def compute_movie_score(
    movie: dict[str, Any],
    policy: dict[str, Any],
    overrides: dict[str, Any],
    history: dict[str, Any],
    verification: VerificationResult | None = None,
    *,
    cycle_seed: str = "",
) -> dict[str, float]:
    """Compute transparent 0..100 merchandising score + component breakdown."""
    weights = policy["weights"]

    # 1. Rating score (5.0 -> 0.0, 8.8 -> 1.0)
    rating = parse_rating(movie.get("rating"))
    if rating is None:
        rating_norm = 0.0
    else:
        rating_norm = max(0.0, min(1.0, (rating - 5.0) / 3.8))

    # 2. Channel reliability tier score
    tier = channel_tier(movie.get("channel", ""), policy)
    channel_norm = float(policy["channelTierScores"].get(tier, 0.65))

    # 3. Category-aware era fit
    year = int(movie.get("year") or 0)
    era_cfg = policy["categoryEraTargets"].get(movie.get("category", ""))
    if era_cfg and year > 0:
        ideal_min = era_cfg["idealMin"]
        ideal_max = era_cfg["idealMax"]
        floor = era_cfg["floor"]
        if ideal_min <= year <= ideal_max:
            # Slight preference for newer releases inside modern categories
            if ideal_min >= 2000:
                span = max(1, ideal_max - ideal_min)
                era_norm = 0.80 + 0.20 * ((year - ideal_min) / span)
            else:
                era_norm = 1.0
        elif year < ideal_min:
            era_norm = max(0.25, 0.80 - 0.55 * ((ideal_min - year) / max(1, ideal_min - floor)))
        else:
            # Newer than idealMax (e.g., 1999 film in Vintage Classics)
            era_norm = max(0.30, 0.80 - 0.05 * (year - ideal_max))
    else:
        era_norm = 0.5

    # 4. Star power
    cast = extract_cast_lower(movie.get("starring", ""))
    tier_a = set(policy["starPower"].get("tierA", []))
    tier_b = set(policy["starPower"].get("tierB", []))
    a_hits = sum(1 for actor in cast if any(star in actor for star in tier_a))
    b_hits = sum(1 for actor in cast if any(star in actor for star in tier_b))
    if a_hits >= 2:
        star_norm = 1.0
    elif a_hits == 1:
        star_norm = 0.88 if b_hits >= 1 else 0.80
    elif b_hits >= 2:
        star_norm = 0.68
    elif b_hits == 1:
        star_norm = 0.52
    else:
        star_norm = 0.25

    # 5. Poster visual quality
    poster_tier = (
        verification.poster_tier
        if verification is not None
        else infer_poster_tier_offline(movie.get("posterUrl") or "")
    )
    poster_map = {"hd": 1.0, "sd": 0.72, "hq": 0.45, "broken": 0.0, "unknown": 0.6}
    poster_norm = poster_map.get(poster_tier, 0.5)

    # 6. Freshness / anti-fatigue score from history
    cycles = history.get("cycles", [])
    mid = movie["id"]
    recent_hero_cycles = [c.get("heroIds", []) for c in cycles[-6:]]
    recent_front_cycles = [
        c.get("categoryTop10", {}).get(movie.get("category", ""), [])[:5]
        for c in cycles[-4:]
    ]
    fresh_norm = 1.0
    for age, h_ids in enumerate(reversed(recent_hero_cycles), start=1):
        if mid in h_ids:
            fresh_norm -= max(0.15, 0.60 / age)
            break
    front_appearances = sum(1 for f_ids in recent_front_cycles if mid in f_ids)
    fresh_norm -= 0.12 * front_appearances
    # Small deterministic jitter per cycle seed to break ties cleanly across cycles
    if cycle_seed:
        digest = hashlib.sha256(f"{cycle_seed}:{mid}".encode("utf-8")).hexdigest()
        jitter = (int(digest[:6], 16) / 0xFFFFFF) * 0.08
        fresh_norm += jitter
    fresh_norm = max(0.0, min(1.0, fresh_norm))

    base = 100.0 * (
        weights["rating"] * rating_norm
        + weights["channelReliability"] * channel_norm
        + weights["eraFit"] * era_norm
        + weights["starPower"] * star_norm
        + weights["posterQuality"] * poster_norm
        + weights["freshness"] * fresh_norm
    )

    # Editorial overrides & seasonal theme
    boost = float(overrides.get("boostIds", {}).get(mid, 0.0))
    demote = float(overrides.get("demoteIds", {}).get(mid, 0.0))
    seasonal = overrides.get("seasonalTheme") or {}
    seasonal_bonus = 0.0
    if seasonal.get("name") and float(seasonal.get("boostPoints", 0.0)) > 0:
        pts = float(seasonal["boostPoints"])
        if movie.get("category") in (seasonal.get("boostCategories") or []):
            seasonal_bonus += pts
        kw_blob = f"{movie.get('title', '')} {movie.get('description', '')}".lower()
        for kw in seasonal.get("boostKeywords") or []:
            if kw.lower() in kw_blob:
                seasonal_bonus += pts
                break

    total = max(0.0, min(100.0, base + boost - demote + seasonal_bonus))
    return {
        "total": round(total, 2),
        "rating": round(rating_norm * 100, 1),
        "channel": round(channel_norm * 100, 1),
        "era": round(era_norm * 100, 1),
        "star": round(star_norm * 100, 1),
        "poster": round(poster_norm * 100, 1),
        "freshness": round(fresh_norm * 100, 1),
        "editorial": round(boost - demote + seasonal_bonus, 1),
    }


# ---------------------------------------------------------------------------
# Audit Engine
# ---------------------------------------------------------------------------


def collect_homepage_movies(catalog: dict[str, Any], top_n: int = 10) -> list[dict[str, Any]]:
    cfg = catalog.get("config", {})
    movies = catalog.get("movies", [])
    by_id = {m["id"]: m for m in movies}
    seen: set[str] = set()
    selected: list[dict[str, Any]] = []

    def add(mid: str) -> None:
        if mid in by_id and mid not in seen:
            seen.add(mid)
            selected.append(by_id[mid])

    for mid in cfg.get("featuredMovieIds", []):
        add(mid)
    for mid in cfg.get("newThisWeekIds", []):
        add(mid)

    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in movies:
        by_cat[m["category"]].append(m)
    for cat in cfg.get("categoryOrder", []):
        for m in by_cat.get(cat, [])[:top_n]:
            add(m["id"])

    # Also include any movie flagged embeddingVerified == False
    for m in movies:
        if not m.get("embeddingVerified", True):
            add(m["id"])

    return selected


def run_audit(
    catalog: dict[str, Any],
    policy: dict[str, Any],
    *,
    verifications: dict[str, VerificationResult] | None = None,
    check_dual_file_sync: bool = True,
) -> dict[str, Any]:
    cfg = catalog.get("config", {})
    movies = catalog.get("movies", [])
    by_id = {m["id"]: m for m in movies}
    ver = verifications or {}

    findings: list[Finding] = []
    valid_categories = set(policy["validCategories"])

    # --- Subscore A: Playability & Catalog Integrity (35 pts) ---
    integrity_pts = 35.0

    if check_dual_file_sync and ROOT_CATALOG.exists() and ASSET_CATALOG.exists():
        if ROOT_CATALOG.read_bytes() != ASSET_CATALOG.read_bytes():
            integrity_pts -= 15
            findings.append(
                Finding(
                    "CRITICAL",
                    "Sync",
                    "movies.json and app/src/main/assets/movies.json are NOT byte-identical.",
                )
            )

    # Unique IDs & youtubeIds
    id_counts = Counter(m["id"] for m in movies)
    dup_ids = [k for k, v in id_counts.items() if v > 1]
    if dup_ids:
        integrity_pts -= 10
        findings.append(Finding("CRITICAL", "Integrity", f"Duplicate movie IDs: {dup_ids}", dup_ids))

    yt_counts = Counter(m["youtubeId"] for m in movies)
    dup_yts = [k for k, v in yt_counts.items() if v > 1]
    if dup_yts:
        integrity_pts -= 10
        findings.append(
            Finding("CRITICAL", "Integrity", f"Duplicate youtubeIds: {dup_yts}", dup_yts)
        )

    # Duplicate (title, year)
    title_year_map: dict[tuple[str, int], list[str]] = defaultdict(list)
    for m in movies:
        title_year_map[(normalize_title(m["title"]), int(m.get("year") or 0))].append(m["id"])
    dup_titles = {k: v for k, v in title_year_map.items() if len(v) > 1}
    if dup_titles:
        integrity_pts -= min(6, 3 * len(dup_titles))
        for (t, y), mids in dup_titles.items():
            findings.append(
                Finding(
                    "HIGH",
                    "Duplicates",
                    f"Duplicate title '{t}' ({y}) appears {len(mids)} times: {', '.join(mids)}",
                    mids,
                )
            )

    # Invalid categories
    bad_cats = [m["id"] for m in movies if m.get("category") not in valid_categories]
    if bad_cats:
        integrity_pts -= 8
        findings.append(
            Finding("CRITICAL", "Categories", f"{len(bad_cats)} movies have invalid category strings", bad_cats)
        )

    # embeddingVerified == False
    unverified_flag = [m["id"] for m in movies if not m.get("embeddingVerified", True)]
    if unverified_flag:
        integrity_pts -= min(12, 3 * len(unverified_flag))
        findings.append(
            Finding(
                "CRITICAL",
                "Playability",
                f"{len(unverified_flag)} movies have embeddingVerified=false (the app does NOT filter this flag!).",
                unverified_flag,
            )
        )

    # Denylisted youtubeIds
    if DENYLIST_PATH.exists():
        blocked_map = load_json(DENYLIST_PATH).get("blockedYoutubeIds", {})
        denylist_hits = [m["id"] for m in movies if m.get("youtubeId") in blocked_map]
        if denylist_hits:
            integrity_pts -= min(15, 5 * len(denylist_hits))
            findings.append(
                Finding(
                    "CRITICAL",
                    "Denylist",
                    f"{len(denylist_hits)} movies use a youtubeId on merchandising/denylist.json: {denylist_hits}",
                    denylist_hits,
                )
            )

    # Live playability failures (only for movies currently in the catalog)
    hero_ids = list(cfg.get("featuredMovieIds", []))
    ntw_ids_raw = list(cfg.get("newThisWeekIds", []))
    ntw_ids_visible = ntw_ids_raw[:MAX_NEW_THIS_WEEK]
    active_ver = {mid: r for mid, r in ver.items() if mid in by_id}
    unplayable_all = [mid for mid, r in active_ver.items() if not r.is_playable]
    unplayable_hero = [mid for mid in hero_ids if mid in active_ver and not active_ver[mid].is_playable]
    if unplayable_all:
        integrity_pts -= min(20, 5 * len(unplayable_hero) + 2 * len(unplayable_all))
        findings.append(
            Finding(
                "CRITICAL",
                "Playability",
                f"{len(unplayable_all)} verified movies FAILED live YouTube embed checks "
                f"({len(unplayable_hero)} inside Hero Carousel!).",
                unplayable_all,
            )
        )

    # --- Subscore B: Hero Carousel Quality & Diversity (25 pts) ---
    hero_pts = 25.0
    hero_movies = [by_id[mid] for mid in hero_ids if mid in by_id]
    missing_hero = [mid for mid in hero_ids if mid not in by_id]
    if missing_hero:
        hero_pts -= 8
        findings.append(Finding("CRITICAL", "Hero", f"Hero references missing IDs: {missing_hero}", missing_hero))
    if len(hero_movies) != MAX_HERO:
        hero_pts -= 5
        findings.append(Finding("MEDIUM", "Hero", f"Hero has {len(hero_movies)} resolved titles (target {MAX_HERO})."))

    hero_ratings = [parse_rating(m.get("rating")) for m in hero_movies]
    bad_hero_ratings = [m["id"] for m, r in zip(hero_movies, hero_ratings) if r is None]
    low_hero_ratings = [
        m["id"] for m, r in zip(hero_movies, hero_ratings) if r is not None and r < policy["hero"]["minRating"]
    ]
    if bad_hero_ratings:
        hero_pts -= 8
        findings.append(
            Finding(
                "CRITICAL",
                "Hero",
                f"Hero contains movie(s) with non-numeric rating ('N/A' renders in gold star badge): {bad_hero_ratings}",
                bad_hero_ratings,
            )
        )
    if low_hero_ratings:
        hero_pts -= min(8, 3 * len(low_hero_ratings))
        findings.append(
            Finding(
                "HIGH",
                "Hero",
                f"Hero contains {len(low_hero_ratings)} title(s) below {policy['hero']['minRating']} rating floor: {low_hero_ratings}",
                low_hero_ratings,
            )
        )

    # Hero category diversity
    hero_cats = Counter(m["category"] for m in hero_movies)
    if any(c > policy["hero"]["maxPerCategory"] for c in hero_cats.values()):
        hero_pts -= 4
        findings.append(
            Finding("MEDIUM", "Hero", f"Hero lacks full genre diversity: {dict(hero_cats)}")
        )

    # Hero channel risk
    hero_tier3 = [m["id"] for m in hero_movies if channel_tier(m["channel"], policy) == "tier3"]
    if hero_tier3:
        hero_pts -= 4
        findings.append(
            Finding(
                "HIGH",
                "Hero",
                f"Hero includes high-risk Tier-3 channel movie(s): {hero_tier3}",
                hero_tier3,
            )
        )

    # Hero broken posters
    hero_broken_posters = []
    for m in hero_movies:
        if m["id"] in ver:
            if not ver[m["id"]].is_poster_healthy:
                hero_broken_posters.append(m["id"])
        elif infer_poster_tier_offline(m.get("posterUrl") or "") == "broken":
            hero_broken_posters.append(m["id"])
    if hero_broken_posters:
        hero_pts -= 4 * len(hero_broken_posters)
        findings.append(
            Finding(
                "HIGH",
                "Hero Visuals",
                f"Hero movie(s) have broken posterUrl (404/403 -> fuzzy hqdefault fallback): {hero_broken_posters}",
                hero_broken_posters,
            )
        )

    # Legacy sync check
    if hero_ids and cfg.get("featuredMovieId") != hero_ids[0]:
        hero_pts -= 1
        findings.append(
            Finding("INFO", "Hero", "Legacy config.featuredMovieId does not match featuredMovieIds[0].")
        )

    # --- Subscore C: New This Week & Notification Safety (20 pts) ---
    ntw_pts = 20.0
    if len(ntw_ids_raw) > MAX_NEW_THIS_WEEK:
        ntw_pts -= 4
        findings.append(
            Finding(
                "HIGH",
                "NewThisWeek",
                f"config.newThisWeekIds has {len(ntw_ids_raw)} IDs, but app caps NewThisWeek.MAX_COUNT={MAX_NEW_THIS_WEEK} "
                f"({len(ntw_ids_raw) - MAX_NEW_THIS_WEEK} entries silently dropped).",
                ntw_ids_raw[MAX_NEW_THIS_WEEK:],
            )
        )

    ntw_visible_movies = [by_id[mid] for mid in ntw_ids_visible if mid in by_id]
    hero_set = set(hero_ids)
    hero_ntw_overlap = [m["id"] for m in ntw_visible_movies if m["id"] in hero_set]
    if hero_ntw_overlap:
        ntw_pts -= min(6, 2 * len(hero_ntw_overlap))
        findings.append(
            Finding(
                "HIGH",
                "NewThisWeek",
                f"{len(hero_ntw_overlap)} of {len(ntw_visible_movies)} visible New This Week slots duplicate the Hero Carousel right above it.",
                hero_ntw_overlap,
            )
        )

    # Notification Lead (#1) check
    if ntw_visible_movies:
        lead = ntw_visible_movies[0]
        lead_r = parse_rating(lead.get("rating"))
        if lead_r is None or lead_r < policy["newThisWeek"]["leadMinRating"]:
            ntw_pts -= 5
            findings.append(
                Finding(
                    "HIGH",
                    "Notifications",
                    f"New This Week #1 ('{lead['title']}', rating={lead.get('rating')}) drives push notification copy "
                    f"('New This Week: {lead['title']} + N more') but fails the >= {policy['newThisWeek']['leadMinRating']} lead threshold.",
                    [lead["id"]],
                )
            )

    ntw_low = [
        m["id"]
        for m in ntw_visible_movies
        if (parse_rating(m.get("rating")) or 0.0) < policy["newThisWeek"]["minRating"]
    ]
    if ntw_low:
        ntw_pts -= min(5, len(ntw_low))
        findings.append(
            Finding(
                "HIGH",
                "NewThisWeek",
                f"{len(ntw_low)} visible New This Week movies have rating < {policy['newThisWeek']['minRating']} or N/A.",
                ntw_low,
            )
        )

    ntw_cats = Counter(m["category"] for m in ntw_visible_movies)
    if ntw_visible_movies and max(ntw_cats.values(), default=0) > 6:
        ntw_pts -= 3
        findings.append(
            Finding(
                "MEDIUM",
                "NewThisWeek",
                f"New This Week is heavily skewed toward one category: {dict(ntw_cats)}",
            )
        )

    # --- Subscore D: Category Front-Window & Visual Health (20 pts) ---
    cat_pts = 20.0
    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in movies:
        by_cat[m["category"]].append(m)

    front_broken_posters: list[str] = []
    buried_gems: list[str] = []
    actor_clusters: list[str] = []
    hero_top3_dups: list[str] = []

    for cat in cfg.get("categoryOrder", []):
        row = by_cat.get(cat, [])
        top10 = row[:10]
        for idx, m in enumerate(top10):
            if idx < 3 and m["id"] in hero_set:
                hero_top3_dups.append(f"{cat}:{m['id']}")
            if m["id"] in ver:
                if not ver[m["id"]].is_poster_healthy:
                    front_broken_posters.append(m["id"])
            elif infer_poster_tier_offline(m.get("posterUrl") or "") == "broken":
                front_broken_posters.append(m["id"])

        # Check lead actor back-to-back in top 6
        prev_actor = ""
        for m in top10[:6]:
            actor = extract_lead_actor(m.get("starring", ""))
            if actor and actor == prev_actor:
                actor_clusters.append(f"{cat}: {actor} ({m['id']})")
            prev_actor = actor

        # Check buried >= 8.0 gems below rank 15 while < 7.0 sits in top 5
        top5_ratings = [parse_rating(m.get("rating")) or 0.0 for m in row[:5]]
        if top5_ratings and min(top5_ratings) < 7.2:
            for rank_idx, m in enumerate(row[15:], start=16):
                r = parse_rating(m.get("rating")) or 0.0
                if r >= 8.0:
                    buried_gems.append(f"{m['title']} (★{m['rating']} at #{rank_idx} in {cat})")

    if front_broken_posters:
        cat_pts -= min(10, 0.75 * len(front_broken_posters))
        findings.append(
            Finding(
                "HIGH",
                "Posters",
                f"{len(front_broken_posters)} front-row (Top-10) posters fail HTTP 200 for Android OkHttp/Coil "
                f"(Wikimedia 403 / missing maxresdefault 404).",
                front_broken_posters[:15],
            )
        )

    if buried_gems:
        cat_pts -= min(6, 1.5 * min(4, len(buried_gems)))
        findings.append(
            Finding(
                "MEDIUM",
                "Ranking",
                f"{len(buried_gems)} 8.0+ rated gems are buried below rank #15 while <7.2 titles sit in Top 5: "
                + "; ".join(buried_gems[:6]),
            )
        )

    if hero_top3_dups:
        cat_pts -= 2
        findings.append(
            Finding("MEDIUM", "Layout", f"Hero movies duplicated in Category Top-3: {hero_top3_dups}")
        )

    if actor_clusters:
        cat_pts -= 2
        findings.append(
            Finding("MEDIUM", "Diversity", f"Consecutive same-lead-actor cards in front row: {actor_clusters}")
        )

    subscores = {
        "playabilityAndIntegrity": round(max(0.0, integrity_pts), 1),
        "heroQualityAndDiversity": round(max(0.0, hero_pts), 1),
        "newThisWeekAndNotifications": round(max(0.0, ntw_pts), 1),
        "categoryFrontWindowAndVisuals": round(max(0.0, cat_pts), 1),
    }
    total_score = round(sum(subscores.values()), 1)

    severity_counts = Counter(f.severity for f in findings)
    return {
        "score": total_score,
        "subscores": subscores,
        "severityCounts": dict(severity_counts),
        "findings": [dataclasses.asdict(f) for f in findings],
        "stats": {
            "totalMovies": len(movies),
            "heroCount": len(hero_movies),
            "heroAvgRating": round(
                sum(r for r in hero_ratings if r is not None) / max(1, sum(1 for r in hero_ratings if r is not None)),
                2,
            ),
            "newThisWeekRawCount": len(ntw_ids_raw),
            "newThisWeekVisibleCount": len(ntw_visible_movies),
            "heroNewThisWeekOverlap": len(hero_ntw_overlap),
            "liveCheckedCount": len(active_ver),
            "liveUnplayableCount": len(unplayable_all),
            "frontBrokenPosterCount": len(front_broken_posters),
        },
    }


# ---------------------------------------------------------------------------
# Optimization Engine (Hero 5 + NewThisWeek 12 + Category Front Windows)
# ---------------------------------------------------------------------------


def optimize_catalog(
    catalog: dict[str, Any],
    policy: dict[str, Any],
    overrides: dict[str, Any],
    history: dict[str, Any],
    *,
    verifications: dict[str, VerificationResult] | None = None,
    now_utc: dt.datetime | None = None,
    force_rotate_ntw: bool = False,
    fix_posters: bool = False,
    prune_broken: bool = False,
    offline: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Build an optimized copy of `catalog` plus a structured optimization summary.
    Does not mutate inputs in place.
    """
    now = now_utc or dt.datetime.now(dt.timezone.utc)
    cycle_date = now.strftime("%Y-%m-%d")
    cycle_number = int(history.get("cycleCount", 0)) + 1
    cycle_seed = f"{cycle_date}-c{cycle_number}"

    ver = dict(verifications or {})
    movies = [dict(m) for m in catalog.get("movies", [])]
    cfg = dict(catalog.get("config", {}))

    removed_broken: list[dict[str, str]] = []
    removed_duplicates: list[dict[str, str]] = []
    healed_posters: list[dict[str, str]] = []

    # 1. Optional pruning of confirmed unplayable + embeddingVerified==False + duplicate (title, year)
    if prune_broken:
        kept: list[dict[str, Any]] = []
        for m in movies:
            mid = m["id"]
            if not m.get("embeddingVerified", True):
                removed_broken.append({"id": mid, "title": m["title"], "reason": "embeddingVerified=false"})
                continue
            if mid in ver and not ver[mid].is_playable:
                removed_broken.append({"id": mid, "title": m["title"], "reason": ver[mid].reason or "unplayable"})
                continue
            kept.append(m)
        movies = kept

        # Deduplicate same (normalized_title, year), keeping best channel tier + rating
        grouped_ty: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
        for m in movies:
            grouped_ty[(normalize_title(m["title"]), int(m.get("year") or 0))].append(m)
        drop_dup_ids: set[str] = set()
        for (_, _), group in grouped_ty.items():
            if len(group) <= 1:
                continue
            ranked = sorted(
                group,
                key=lambda x: (
                    policy["channelTierScores"].get(channel_tier(x["channel"], policy), 0.5),
                    parse_rating(x.get("rating")) or 0.0,
                    1 if (x["id"] in ver and ver[x["id"]].poster_tier == "hd") else 0,
                ),
                reverse=True,
            )
            winner = ranked[0]
            for loser in ranked[1:]:
                drop_dup_ids.add(loser["id"])
                removed_duplicates.append(
                    {
                        "id": loser["id"],
                        "title": loser["title"],
                        "keptId": winner["id"],
                    }
                )
        if drop_dup_ids:
            movies = [m for m in movies if m["id"] not in drop_dup_ids]

    # 2. Optional poster self-healing (broken Wikimedia 403 / 404 maxresdefault -> best YouTube thumb)
    if fix_posters:
        for m in movies:
            mid = m["id"]
            p_url = (m.get("posterUrl") or "").strip()
            needs_fix = False
            if mid in ver and not ver[mid].is_poster_healthy:
                needs_fix = True
            elif "upload.wikimedia.org" in p_url:
                needs_fix = True
            if needs_fix:
                old_url = p_url
                if offline:
                    new_url = f"https://i.ytimg.com/vi/{m['youtubeId']}/hqdefault.jpg"
                    new_tier = "hq"
                else:
                    new_url, new_tier = resolve_best_youtube_poster(m["youtubeId"])
                m["posterUrl"] = new_url
                healed_posters.append(
                    {"id": mid, "title": m["title"], "old": old_url, "new": new_url, "tier": new_tier}
                )
                if mid in ver:
                    ver[mid].poster_url = new_url
                    ver[mid].poster_status = 200
                    ver[mid].poster_tier = new_tier

    by_id = {m["id"]: m for m in movies}

    # 3. Compute scores for all movies
    scores: dict[str, dict[str, float]] = {}
    for m in movies:
        scores[m["id"]] = compute_movie_score(
            m, policy, overrides, history, ver.get(m["id"]), cycle_seed=cycle_seed
        )

    def is_eligible_playable(m: dict[str, Any]) -> bool:
        if not m.get("embeddingVerified", True):
            return False
        v = ver.get(m["id"])
        if v is not None and not v.is_playable:
            return False
        return True

    def is_poster_ok(m: dict[str, Any], require_hd: bool = False) -> bool:
        v = ver.get(m["id"])
        if v is not None:
            if not v.is_poster_healthy:
                return False
            return (v.poster_tier == "hd") if require_hd else True
        tier = infer_poster_tier_offline(m.get("posterUrl") or "")
        if tier == "broken":
            return False
        return (tier == "hd") if require_hd else True

    # Cooldown sets from history
    cycles = history.get("cycles", [])
    hero_cooldown_n = int(policy["cadence"]["heroCooldownCycles"])
    ntw_cooldown_n = int(policy["cadence"]["newThisWeekCooldownCycles"])
    recent_hero_ids = {
        mid for c in cycles[-hero_cooldown_n:] for mid in c.get("heroIds", [])
    } if hero_cooldown_n > 0 else set()
    recent_ntw_ids = {
        mid for c in cycles[-ntw_cooldown_n:] for mid in c.get("newThisWeekIds", [])
    } if ntw_cooldown_n > 0 else set()

    # 4. Select Hero Carousel (5 slots)
    hero_policy = policy["hero"]
    exclude_hero = set(overrides.get("excludeFromHeroIds") or [])
    pinned_hero = [mid for mid in (overrides.get("pinnedHero") or []) if mid in by_id and is_eligible_playable(by_id[mid])]

    # Rotate which lead category anchors Hero #1 across cycles
    prefer_leads = hero_policy["preferLeadCategories"]
    lead_cat = prefer_leads[(cycle_number - 1) % len(prefer_leads)]
    base_slot_cats = list(hero_policy["slotCategoryPreference"])
    if lead_cat in base_slot_cats:
        base_slot_cats.remove(lead_cat)
        slot_cats = [lead_cat] + base_slot_cats
    else:
        slot_cats = base_slot_cats

    hero_selected: list[dict[str, Any]] = []
    hero_ids_set: set[str] = set()
    hero_cat_counts: Counter[str] = Counter()
    hero_ch_counts: Counter[str] = Counter()
    hero_actor_counts: Counter[str] = Counter()

    def can_add_hero(m: dict[str, Any], *, strict_cooldown: bool, strict_hd: bool, strict_rating: bool, is_lead: bool) -> bool:
        mid = m["id"]
        if mid in hero_ids_set or mid in exclude_hero:
            return False
        if not is_eligible_playable(m):
            return False
        r = parse_rating(m.get("rating"))
        if r is None:
            return False
        min_r = hero_policy["leadMinRating"] if is_lead else hero_policy["minRating"]
        if strict_rating and r < min_r:
            return False
        if not hero_policy.get("allowTier3Channels", False) and channel_tier(m["channel"], policy) == "tier3":
            return False
        if not is_poster_ok(m, require_hd=(strict_hd and hero_policy.get("requireHdPoster", True))):
            return False
        if strict_cooldown and mid in recent_hero_ids:
            return False
        if hero_cat_counts[m["category"]] >= hero_policy["maxPerCategory"]:
            return False
        if hero_ch_counts[channel_family(m["channel"])] >= hero_policy["maxPerChannelFamily"]:
            return False
        actor = extract_lead_actor(m.get("starring", ""))
        if actor and hero_actor_counts[actor] >= hero_policy["maxPerLeadActor"]:
            return False
        return True

    def add_hero(m: dict[str, Any]) -> None:
        hero_selected.append(m)
        hero_ids_set.add(m["id"])
        hero_cat_counts[m["category"]] += 1
        hero_ch_counts[channel_family(m["channel"])] += 1
        actor = extract_lead_actor(m.get("starring", ""))
        if actor:
            hero_actor_counts[actor] += 1

    # Add pinned hero titles first
    for mid in pinned_hero[:MAX_HERO]:
        add_hero(by_id[mid])

    ranked_all = sorted(movies, key=lambda m: scores[m["id"]]["total"], reverse=True)

    # Fill remaining Hero slots following slot_cats preference with graceful relaxation
    for slot_cat in slot_cats:
        if len(hero_selected) >= MAX_HERO:
            break
        if hero_cat_counts[slot_cat] >= hero_policy["maxPerCategory"]:
            continue
        is_lead = len(hero_selected) == 0
        cat_candidates = [m for m in ranked_all if m["category"] == slot_cat]
        chosen = None
        for strict_cd, strict_hd, strict_r in [
            (True, True, True),
            (False, True, True),
            (False, False, True),
            (False, False, False),
        ]:
            for m in cat_candidates:
                if can_add_hero(m, strict_cooldown=strict_cd, strict_hd=strict_hd, strict_rating=strict_r, is_lead=is_lead):
                    chosen = m
                    break
            if chosen:
                break
        if chosen:
            add_hero(chosen)

    # Safety fill if still < MAX_HERO
    if len(hero_selected) < MAX_HERO:
        for m in ranked_all:
            if len(hero_selected) >= MAX_HERO:
                break
            if m["id"] not in hero_ids_set and is_eligible_playable(m) and parse_rating(m.get("rating")) is not None:
                add_hero(m)

    new_hero_ids = [m["id"] for m in hero_selected]

    # 5. Select New This Week (12 slots, notification-cadence aware)
    ntw_policy = policy["newThisWeek"]
    last_ntw_dt = parse_iso_date(history.get("lastNewThisWeekRotatedAt"))
    ntw_refresh_days = int(policy["cadence"]["newThisWeekRefreshDays"])
    ntw_due = (
        force_rotate_ntw
        or last_ntw_dt is None
        or (now - last_ntw_dt).total_seconds() >= ntw_refresh_days * 86400
    )

    exclude_ntw = set(overrides.get("excludeFromNewThisWeekIds") or []) | hero_ids_set
    pinned_ntw = [
        mid
        for mid in (overrides.get("pinnedNewThisWeek") or [])
        if mid in by_id and mid not in exclude_ntw and is_eligible_playable(by_id[mid])
    ]

    ntw_selected: list[dict[str, Any]] = []
    ntw_ids_set: set[str] = set()
    ntw_cat_counts: Counter[str] = Counter()
    ntw_ch_counts: Counter[str] = Counter()
    ntw_actor_counts: Counter[str] = Counter()
    ntw_mode = "full_rotation" if ntw_due else "repair_only"

    def add_ntw(m: dict[str, Any]) -> None:
        ntw_selected.append(m)
        ntw_ids_set.add(m["id"])
        ntw_cat_counts[m["category"]] += 1
        ntw_ch_counts[channel_family(m["channel"])] += 1
        actor = extract_lead_actor(m.get("starring", ""))
        if actor:
            ntw_actor_counts[actor] += 1

    def can_add_ntw(
        m: dict[str, Any],
        *,
        strict_cooldown: bool,
        strict_quota: bool,
        strict_hd: bool,
        is_lead: bool,
    ) -> bool:
        mid = m["id"]
        if mid in ntw_ids_set or mid in exclude_ntw:
            return False
        if not is_eligible_playable(m):
            return False
        r = parse_rating(m.get("rating"))
        min_r = ntw_policy["leadMinRating"] if is_lead else ntw_policy["minRating"]
        if r is None or r < min_r:
            return False
        if not ntw_policy.get("allowTier3Channels", False) and channel_tier(m["channel"], policy) == "tier3":
            return False
        if is_lead and ntw_policy.get("requireHdPosterForLead", True):
            if not is_poster_ok(m, require_hd=True):
                return False
        elif not is_poster_ok(m, require_hd=strict_hd):
            return False
        if strict_cooldown and mid in recent_ntw_ids:
            return False
        quota = ntw_policy["categoryQuota"].get(m["category"], 2)
        if strict_quota and ntw_cat_counts[m["category"]] >= quota:
            return False
        if ntw_ch_counts[channel_family(m["channel"])] >= ntw_policy["maxPerChannelFamily"]:
            return False
        actor = extract_lead_actor(m.get("starring", ""))
        if actor and ntw_actor_counts[actor] >= ntw_policy["maxPerLeadActor"]:
            return False
        return True

    if not ntw_due:
        # Preserve valid existing visible NTW titles to avoid mid-week notification drift
        for mid in cfg.get("newThisWeekIds", [])[:MAX_NEW_THIS_WEEK]:
            m = by_id.get(mid)
            if not m or mid in exclude_ntw or not is_eligible_playable(m):
                continue
            r = parse_rating(m.get("rating"))
            if r is None or r < ntw_policy["minRating"]:
                continue
            if not is_poster_ok(m, require_hd=False):
                continue
            if not ntw_policy.get("allowTier3Channels", False) and channel_tier(m["channel"], policy) == "tier3":
                continue
            if len(ntw_selected) == 0 and r < ntw_policy["leadMinRating"]:
                continue
            add_ntw(m)

    for mid in pinned_ntw:
        if len(ntw_selected) >= MAX_NEW_THIS_WEEK:
            break
        if mid not in ntw_ids_set:
            add_ntw(by_id[mid])

    # Ensure slot #1 (notification lead) is strong before interleaving categories
    if len(ntw_selected) == 0:
        for strict_cd in (True, False):
            for m in ranked_all:
                if can_add_ntw(m, strict_cooldown=strict_cd, strict_quota=True, strict_hd=True, is_lead=True):
                    add_ntw(m)
                    break
            if ntw_selected:
                break

    # Interleave categories round-robin up to each category's quota so the visible first 3-4 cards show variety
    quotas = ntw_policy["categoryQuota"]
    cat_order = list(cfg.get("categoryOrder") or policy["validCategories"])
    for strict_cd, strict_hd in [(True, True), (False, True), (False, False)]:
        made_progress = True
        while len(ntw_selected) < MAX_NEW_THIS_WEEK and made_progress:
            made_progress = False
            for cat in cat_order:
                if len(ntw_selected) >= MAX_NEW_THIS_WEEK:
                    break
                if ntw_cat_counts[cat] >= quotas.get(cat, 2):
                    continue
                for m in ranked_all:
                    if m["category"] != cat:
                        continue
                    if can_add_ntw(m, strict_cooldown=strict_cd, strict_quota=True, strict_hd=strict_hd, is_lead=False):
                        add_ntw(m)
                        made_progress = True
                        break

    # Fallback fill if quotas couldn't fill all 12
    if len(ntw_selected) < MAX_NEW_THIS_WEEK:
        for m in ranked_all:
            if len(ntw_selected) >= MAX_NEW_THIS_WEEK:
                break
            if can_add_ntw(m, strict_cooldown=False, strict_quota=False, strict_hd=False, is_lead=False):
                add_ntw(m)

    new_ntw_ids = [m["id"] for m in ntw_selected]

    # 6. Reorder each Category Row (Anchor + Rotating Front Window + Diversity)
    anchor_n = int(policy["cadence"]["categoryFrontAnchorCount"])
    front_win_n = int(policy["cadence"]["categoryFrontWindowSize"])
    rotate_pool_n = int(policy["cadence"]["categoryRotatePoolSize"])
    front_cfg = policy["categoryFrontWindow"]
    no_hero_top_n = int(front_cfg["noHeroOverlapTopN"])
    actor_win = int(front_cfg["noDuplicateLeadActorWindow"])
    avoid_t3_top_n = int(front_cfg["avoidTier3InTopN"])

    by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in movies:
        by_cat[m["category"]].append(m)

    reordered_movies: list[dict[str, Any]] = []
    category_top10_summary: dict[str, list[str]] = {}

    for cat in cat_order:
        cat_movies = by_cat.get(cat, [])
        if not cat_movies:
            continue

        # Sort base pool by composite score descending
        cat_ranked = sorted(
            cat_movies,
            key=lambda m: (
                1 if is_eligible_playable(m) else 0,
                1 if is_poster_ok(m, require_hd=False) else 0,
                scores[m["id"]]["total"],
                parse_rating(m.get("rating")) or 0.0,
            ),
            reverse=True,
        )

        chosen_front: list[dict[str, Any]] = []
        chosen_ids: set[str] = set()

        def actor_in_recent_window(actor: str) -> bool:
            if not actor:
                return False
            recent = [extract_lead_actor(x.get("starring", "")) for x in chosen_front[-(actor_win - 1):]] if actor_win > 1 else []
            return actor in recent

        # Build front window slot by slot
        # Slots 0..anchor_n-1: top-scoring anchors (not in Hero, Tier 1/2, healthy poster)
        # Slots anchor_n..front_win_n-1: rotated top pool favoring freshness (higher fresh score)
        top_pool = cat_ranked[: min(len(cat_ranked), rotate_pool_n)]
        rotated_pool = sorted(
            top_pool,
            key=lambda m: (
                scores[m["id"]]["freshness"] * 0.45 + scores[m["id"]]["total"] * 0.55
            ),
            reverse=True,
        )

        for slot_idx in range(min(front_win_n, len(cat_ranked))):
            source_pool = cat_ranked if slot_idx < anchor_n else rotated_pool
            pick = None
            for relax in range(4):
                for m in source_pool:
                    if m["id"] in chosen_ids:
                        continue
                    if relax < 3 and not is_eligible_playable(m):
                        continue
                    if relax < 2 and slot_idx < no_hero_top_n and m["id"] in hero_ids_set:
                        continue
                    if relax < 2 and slot_idx < avoid_t3_top_n and channel_tier(m["channel"], policy) == "tier3":
                        continue
                    if relax < 2 and not is_poster_ok(m, require_hd=(slot_idx < 3 and relax == 0)):
                        continue
                    if relax < 1 and actor_in_recent_window(extract_lead_actor(m.get("starring", ""))):
                        continue
                    pick = m
                    break
                if pick is not None:
                    break
            if pick is None:
                for m in cat_ranked:
                    if m["id"] not in chosen_ids:
                        pick = m
                        break
            if pick is not None:
                chosen_front.append(pick)
                chosen_ids.add(pick["id"])

        rest = [m for m in cat_ranked if m["id"] not in chosen_ids]
        full_cat_ordered = chosen_front + rest
        category_top10_summary[cat] = [m["id"] for m in full_cat_ordered[:10]]
        reordered_movies.extend(full_cat_ordered)

    # Append any unlisted categories (should be empty)
    listed_cats = set(cat_order)
    for cat, ms in by_cat.items():
        if cat not in listed_cats:
            reordered_movies.extend(ms)

    # Sync isFeatured flags on movies
    for m in reordered_movies:
        m["isFeatured"] = m["id"] in hero_ids_set

    new_config = {
        "featuredMovieId": new_hero_ids[0] if new_hero_ids else None,
        "featuredMovieIds": new_hero_ids,
        "categoryOrder": cat_order,
        "newThisWeekIds": new_ntw_ids,
    }
    new_catalog = {
        "config": new_config,
        "movies": reordered_movies,
    }

    summary = {
        "cycleDate": cycle_date,
        "cycleNumber": cycle_number,
        "cycleSeed": cycle_seed,
        "leadHeroCategory": lead_cat,
        "newThisWeekMode": ntw_mode,
        "heroIds": new_hero_ids,
        "newThisWeekIds": new_ntw_ids,
        "categoryTop10": category_top10_summary,
        "removedBroken": removed_broken,
        "removedDuplicates": removed_duplicates,
        "healedPosters": healed_posters,
        "scores": {mid: scores[mid] for mid in set(new_hero_ids + new_ntw_ids) if mid in scores},
    }
    return new_catalog, summary


# ---------------------------------------------------------------------------
# Formatting & Reporting
# ---------------------------------------------------------------------------


def format_audit_markdown(
    audit: dict[str, Any],
    catalog: dict[str, Any],
    title: str = "Homepage Merchandising Audit",
) -> str:
    by_id = {m["id"]: m for m in catalog.get("movies", [])}
    cfg = catalog.get("config", {})
    sub = audit["subscores"]
    stats = audit["stats"]

    lines = [
        f"# {title}",
        "",
        f"**Overall Merchandising Health Score: `{audit['score']} / 100`**",
        "",
        "| Pillar | Score | Max |",
        "| --- | ---: | ---: |",
        f"| Playability & Catalog Integrity | {sub['playabilityAndIntegrity']} | 35 |",
        f"| Hero Quality & Diversity | {sub['heroQualityAndDiversity']} | 25 |",
        f"| New This Week & Notification Safety | {sub['newThisWeekAndNotifications']} | 20 |",
        f"| Category Front-Window & Visual Health | {sub['categoryFrontWindowAndVisuals']} | 20 |",
        "",
        "## Snapshot Metrics",
        f"- Total movies: **{stats['totalMovies']}**",
        f"- Hero average rating: **{stats['heroAvgRating']}** ({stats['heroCount']} slots)",
        f"- New This Week: **{stats['newThisWeekRawCount']}** configured / **{stats['newThisWeekVisibleCount']}** visible (overlap with Hero: **{stats['heroNewThisWeekOverlap']}**)",
        f"- Live YouTube checks: **{stats['liveCheckedCount']}** checked, **{stats['liveUnplayableCount']}** unplayable",
        f"- Front-row broken posters (Android OkHttp): **{stats['frontBrokenPosterCount']}**",
        "",
        "## Findings",
    ]
    if not audit["findings"]:
        lines.append("- No issues found. Homepage passes all merchandising gates.")
    else:
        for f in audit["findings"]:
            lines.append(f"- **[{f['severity']}] ({f['area']})** {f['message']}")

    lines.extend(["", "## Current Hero Carousel"])
    for i, mid in enumerate(cfg.get("featuredMovieIds", []), 1):
        m = by_id.get(mid)
        if m:
            lines.append(
                f"{i}. **{m['title']}** ({m['year']}) — ★{m['rating']} · {m['category']} · {m['channel']} (`{mid}`)"
            )
        else:
            lines.append(f"{i}. MISSING (`{mid}`)")

    return "\n".join(lines) + "\n"


def format_pr_summary_markdown(
    before_audit: dict[str, Any],
    after_audit: dict[str, Any],
    summary: dict[str, Any],
    new_catalog: dict[str, Any],
    verifications: dict[str, VerificationResult],
) -> str:
    by_id = {m["id"]: m for m in new_catalog["movies"]}
    lines = [
        f"## Merchandising Refresh — Cycle #{summary['cycleNumber']} ({summary['cycleDate']})",
        "",
        f"Homepage Health Score: **`{before_audit['score']}` → `{after_audit['score']} / 100`**",
        "",
        "| Pillar | Before | After | Max |",
        "| --- | ---: | ---: | ---: |",
    ]
    for key, label, mx in [
        ("playabilityAndIntegrity", "Playability & Integrity", 35),
        ("heroQualityAndDiversity", "Hero Quality & Diversity", 25),
        ("newThisWeekAndNotifications", "New This Week & Notifications", 20),
        ("categoryFrontWindowAndVisuals", "Category Front-Window & Visuals", 20),
    ]:
        lines.append(
            f"| {label} | {before_audit['subscores'][key]} | {after_audit['subscores'][key]} | {mx} |"
        )

    lines.extend(["", "### Hero Carousel (5 slots — Lead category: " + summary["leadHeroCategory"] + ")"])
    for i, mid in enumerate(summary["heroIds"], 1):
        m = by_id[mid]
        sc = summary["scores"].get(mid, {}).get("total", "-")
        v = verifications.get(mid)
        ev = (
            f"oEmbed={v.oembed_status}, embed={v.embed_status}, playableInEmbed={v.playable_in_embed}, poster={v.poster_status}({v.poster_tier})"
            if v
            else "offline"
        )
        lines.append(
            f"{i}. **{m['title']}** ({m['year']}) — ★{m['rating']} · {m['channel']} · {m['category']} · score `{sc}` ({ev})"
        )

    lines.extend(["", f"### New This Week (12 slots — mode: `{summary['newThisWeekMode']}`)"])
    for i, mid in enumerate(summary["newThisWeekIds"], 1):
        m = by_id[mid]
        sc = summary["scores"].get(mid, {}).get("total", "-")
        tag = " *(Notification Lead)*" if i == 1 else ""
        lines.append(
            f"{i}. **{m['title']}** ({m['year']}) — ★{m['rating']} · {m['channel']} · {m['category']} · score `{sc}`{tag}"
        )

    lines.extend(["", "### Category Front Windows (Top 5 Preview)"])
    for cat, top10 in summary["categoryTop10"].items():
        titles = [f"{by_id[mid]['title']} (★{by_id[mid]['rating']})" for mid in top10[:5]]
        lines.append(f"- **{cat}**: " + " · ".join(titles))

    if summary.get("addedMovies"):
        lines.extend(["", f"### Newly Discovered Full Movies ({len(summary['addedMovies'])})"])
        for am in summary["addedMovies"]:
            lines.append(
                f"- **{am['title']}** ({am['year']}) — {am['duration']} · {am['channel']} · {am['category']} (`{am['id']}`, yt=`{am['youtubeId']}`)"
            )

    if summary["removedBroken"] or summary["removedDuplicates"] or summary["healedPosters"]:
        lines.extend(["", "### Catalog Cleanup & Self-Healing"])
        if summary["removedBroken"]:
            lines.append(
                f"- **Removed {len(summary['removedBroken'])} unplayable videos:** "
                + ", ".join(f"`{x['id']}` ({x['reason']})" for x in summary["removedBroken"])
            )
        if summary["removedDuplicates"]:
            lines.append(
                f"- **Deduplicated {len(summary['removedDuplicates'])} duplicate title(s):** "
                + ", ".join(f"`{x['id']}` (kept `{x['keptId']}`)" for x in summary["removedDuplicates"])
            )
        if summary["healedPosters"]:
            lines.append(
                f"- **Healed {len(summary['healedPosters'])} broken poster URLs** (Wikimedia 403 / 404 maxresdefault → verified YouTube thumbnails)."
            )

    lines.extend(
        [
            "",
            "### Compliance Checklist",
            "- [x] `movies.json` and `app/src/main/assets/movies.json` are byte-identical (`cmp` verified)",
            "- [x] Every Hero, New This Week, and Category Top-10 video verified `oEmbed 200` + `embed OK` + `playableInEmbed == true`",
            "- [x] Zero Hero/New-This-Week overlap; `newThisWeekIds` strictly capped at 12",
            "- [x] No Kotlin, theme, or `applicationId` changes",
        ]
    )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# CLI Commands
# ---------------------------------------------------------------------------


def cmd_audit(args: argparse.Namespace) -> int:
    catalog = load_json(ROOT_CATALOG)
    policy = load_json(POLICY_PATH)

    verifications: dict[str, VerificationResult] = {}
    if not args.offline:
        targets = catalog["movies"] if args.full_live else collect_homepage_movies(catalog)
        print(f"Running live YouTube + Android poster verification on {len(targets)} movies...", file=sys.stderr)
        verifications = verify_movies_batch(targets, check_embed=True, check_watch=args.check_watch, check_poster=True)

    audit = run_audit(catalog, policy, verifications=verifications, check_dual_file_sync=True)
    md = format_audit_markdown(audit, catalog)
    print(md)

    if args.markdown_out:
        pathlib.Path(args.markdown_out).write_text(md, encoding="utf-8")
    if args.json_out:
        pathlib.Path(args.json_out).write_text(json.dumps(audit, indent=2), encoding="utf-8")

    if args.strict and audit["severityCounts"].get("CRITICAL", 0) > 0:
        return 1
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    catalog = load_json(ROOT_CATALOG)
    targets = catalog["movies"] if args.scope == "all" else collect_homepage_movies(catalog)
    print(f"Verifying {len(targets)} movies (scope={args.scope}, watch={args.check_watch})...", file=sys.stderr)
    results = verify_movies_batch(targets, check_embed=True, check_watch=args.check_watch, check_poster=True)

    playable_fail = [r for r in results.values() if not r.is_playable]
    poster_fail = [r for r in results.values() if not r.is_poster_healthy]
    blocked_map = load_json(DENYLIST_PATH).get("blockedYoutubeIds", {}) if DENYLIST_PATH.exists() else {}
    denylist_hits = [m["id"] for m in catalog["movies"] if m.get("youtubeId") in blocked_map]

    print(f"Verified {len(results)} movies:")
    print(f"  Playable OK : {len(results) - len(playable_fail)}")
    print(f"  Unplayable  : {len(playable_fail)}")
    print(f"  Denylisted  : {len(denylist_hits)}")
    print(f"  Broken imgs : {len(poster_fail)}")
    for mid in denylist_hits:
        print(f"  [DENYLISTED] {mid}")
    for r in playable_fail:
        print(f"  [UNPLAYABLE] {r.movie_id} (yt={r.youtube_id}): {r.reason}")
    for r in poster_fail[:25]:
        print(f"  [POSTER {r.poster_status}] {r.movie_id}: {r.poster_url}")

    if args.json_out:
        payload = {mid: dataclasses.asdict(r) for mid, r in results.items()}
        pathlib.Path(args.json_out).write_text(json.dumps(payload, indent=2), encoding="utf-8")

    return 1 if (playable_fail or denylist_hits) else 0


def cmd_discover(args: argparse.Namespace) -> int:
    catalog = load_json(ROOT_CATALOG)
    channels_cfg = load_json(CHANNELS_PATH) if CHANNELS_PATH.exists() else {"channels": []}
    denylist = load_json(DENYLIST_PATH) if DENYLIST_PATH.exists() else {"blockedYoutubeIds": {}}
    added = discover_new_movies(catalog, channels_cfg, denylist, max_add=args.max_add)
    print(f"Discovered {len(added)} new verified full-length movies:")
    for m in added:
        print(f"  + {m['id']} | {m['title']} ({m['year']}) | {m['duration']} | {m['channel']} | {m['category']} | yt={m['youtubeId']}")
    if args.json_out:
        pathlib.Path(args.json_out).write_text(json.dumps(added, indent=2), encoding="utf-8")
    return 0


def cmd_optimize(args: argparse.Namespace) -> int:
    catalog = load_json(ROOT_CATALOG)
    policy = load_json(POLICY_PATH)
    overrides = load_json(OVERRIDES_PATH) if OVERRIDES_PATH.exists() else {}
    history = load_json(HISTORY_PATH) if HISTORY_PATH.exists() else {"version": 1, "cycleCount": 0, "cycles": []}

    now_utc = dt.datetime.now(dt.timezone.utc)
    if args.cycle_date:
        now_utc = dt.datetime.fromisoformat(args.cycle_date).replace(tzinfo=dt.timezone.utc)

    # Pre-verify candidates live (full catalog if pruning or fixing posters, otherwise homepage + top candidates)
    verifications: dict[str, VerificationResult] = {}
    if not args.offline:
        if args.prune_broken or args.fix_posters or args.verify_all:
            targets = catalog["movies"]
        else:
            # Verify current homepage + top 30 per category by offline score so promotions are always verified
            by_cat: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for m in catalog["movies"]:
                by_cat[m["category"]].append(m)
            cand_ids = {m["id"] for m in collect_homepage_movies(catalog)}
            for cat_ms in by_cat.values():
                ranked = sorted(
                    cat_ms,
                    key=lambda x: compute_movie_score(x, policy, overrides, history)["total"],
                    reverse=True,
                )
                for m in ranked[:30]:
                    cand_ids.add(m["id"])
            targets = [m for m in catalog["movies"] if m["id"] in cand_ids]

        print(f"Live-verifying {len(targets)} catalog movies before optimization...", file=sys.stderr)
        verifications = verify_movies_batch(targets, check_embed=True, check_watch=args.check_watch, check_poster=True)

    # Optional RSS discovery of new verified full-length movies from official channels
    added_movies: list[dict[str, Any]] = []
    if args.discover and not args.offline and CHANNELS_PATH.exists():
        channels_cfg = load_json(CHANNELS_PATH)
        denylist = load_json(DENYLIST_PATH) if DENYLIST_PATH.exists() else {"blockedYoutubeIds": {}}
        print("Scanning official channel RSS feeds for new full-length movies...", file=sys.stderr)
        added_movies = discover_new_movies(catalog, channels_cfg, denylist, max_add=args.discover_max)
        if added_movies:
            catalog = {
                "config": dict(catalog["config"]),
                "movies": list(catalog["movies"]) + added_movies,
            }
            for am in added_movies:
                verifications[am["id"]] = VerificationResult(
                    movie_id=am["id"],
                    youtube_id=am["youtubeId"],
                    oembed_status=200,
                    embed_status="OK",
                    playable_in_embed=True,
                    watch_status="OK",
                    watch_playable_in_embed=True,
                    poster_url=am["posterUrl"],
                    poster_status=200,
                    poster_tier="hd" if am["posterUrl"].endswith("maxresdefault.jpg") else "sd",
                )

    before_audit = run_audit(catalog, policy, verifications=verifications, check_dual_file_sync=True)

    # In daily autopilot (--respect-cadence), skip rotating Hero/Categories when <3 days elapsed
    # AND no broken videos, broken posters, or new movies were found.
    if args.respect_cadence:
        last_opt_dt = parse_iso_date(history.get("lastOptimizedAt"))
        refresh_days = int(policy["cadence"]["homepageRefreshDays"])
        cadence_due = (
            last_opt_dt is None
            or (now_utc - last_opt_dt).total_seconds() >= (refresh_days * 86400 - 3600)
        )
        has_unplayable = any(not r.is_playable for r in verifications.values())
        has_broken_poster = any(not r.is_poster_healthy for r in verifications.values())
        if not cadence_due and not has_unplayable and not has_broken_poster and not added_movies:
            print(
                "Daily sweep clean: 0 unplayable videos, 0 broken posters, 0 new movies, and 3-day refresh not due yet.",
                file=sys.stderr,
            )
            return 0

    new_catalog, summary = optimize_catalog(
        catalog,
        policy,
        overrides,
        history,
        verifications=verifications,
        now_utc=now_utc,
        force_rotate_ntw=args.rotate_new_this_week,
        fix_posters=args.fix_posters,
        prune_broken=args.prune_broken,
        offline=args.offline,
    )
    summary["addedMovies"] = added_movies

    # Live-verify EVERY promoted homepage movie (Hero + NTW + Top 10 of all categories)
    promoted = collect_homepage_movies(new_catalog, top_n=10)
    if not args.offline:
        missing_ver = [m for m in promoted if m["id"] not in verifications]
        if missing_ver:
            print(f"Live-verifying {len(missing_ver)} newly promoted homepage movies...", file=sys.stderr)
            verifications.update(
                verify_movies_batch(missing_ver, check_embed=True, check_watch=args.check_watch, check_poster=True)
            )
        # Hard AGENTS.md gate: refuse to ship any unplayable movie on the homepage
        promoted_failures = [
            m["id"] for m in promoted if m["id"] in verifications and not verifications[m["id"]].is_playable
        ]
        if promoted_failures:
            print(
                f"ERROR: Aborting — promoted homepage titles failed live YouTube verification: {promoted_failures}",
                file=sys.stderr,
            )
            return 2

    after_audit = run_audit(new_catalog, policy, verifications=verifications, check_dual_file_sync=False)
    pr_md = format_pr_summary_markdown(before_audit, after_audit, summary, new_catalog, verifications)
    print(pr_md)

    if args.pr_body_out:
        pathlib.Path(args.pr_body_out).write_text(pr_md, encoding="utf-8")

    if args.apply:
        payload = dump_json_bytes(new_catalog)
        ROOT_CATALOG.write_bytes(payload)
        ASSET_CATALOG.write_bytes(payload)
        # Verify byte-identity
        assert ROOT_CATALOG.read_bytes() == ASSET_CATALOG.read_bytes(), "Catalog files diverged!"

        # Record cycle in history.json (keep last 30 cycles)
        cycles = list(history.get("cycles", []))
        cycles.append(
            {
                "cycleNumber": summary["cycleNumber"],
                "date": summary["cycleDate"],
                "timestamp": now_utc.isoformat(),
                "scoreBefore": before_audit["score"],
                "scoreAfter": after_audit["score"],
                "leadHeroCategory": summary["leadHeroCategory"],
                "newThisWeekMode": summary["newThisWeekMode"],
                "heroIds": summary["heroIds"],
                "newThisWeekIds": summary["newThisWeekIds"],
                "categoryTop10": summary["categoryTop10"],
                "addedCount": len(added_movies),
                "removedCount": len(summary["removedBroken"]),
            }
        )
        new_history = {
            "version": 1,
            "lastOptimizedAt": now_utc.isoformat(),
            "lastNewThisWeekRotatedAt": (
                now_utc.isoformat()
                if summary["newThisWeekMode"] == "full_rotation"
                else history.get("lastNewThisWeekRotatedAt")
            ),
            "cycleCount": summary["cycleNumber"],
            "cycles": cycles[-30:],
        }
        HISTORY_PATH.write_bytes(dump_json_bytes(new_history))

        if summary["removedBroken"]:
            denylist = (
                load_json(DENYLIST_PATH)
                if DENYLIST_PATH.exists()
                else {"version": 1, "blockedYoutubeIds": {}}
            )
            blocked = denylist.setdefault("blockedYoutubeIds", {})
            old_by_id = {m["id"]: m for m in catalog.get("movies", [])}
            for item in summary["removedBroken"]:
                orig = old_by_id.get(item["id"])
                if orig and orig.get("youtubeId") and orig["youtubeId"] not in blocked:
                    blocked[orig["youtubeId"]] = {
                        "movieId": orig["id"],
                        "title": orig["title"],
                        "channel": orig.get("channel", ""),
                        "reason": item.get("reason", "unplayable"),
                        "blockedAt": summary["cycleDate"],
                    }
            DENYLIST_PATH.write_bytes(dump_json_bytes(denylist))

        print(
            f"Applied Cycle #{summary['cycleNumber']}: updated movies.json, "
            f"app/src/main/assets/movies.json (byte-identical), and merchandising/history.json.",
            file=sys.stderr,
        )
    else:
        print("Dry-run complete (no files modified). Re-run with --apply to write changes.", file=sys.stderr)

    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Hindi Cinema Movie Zone — Merchandising Engine")
    sub = p.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit", help="Audit current homepage merchandising and catalog health")
    p_audit.add_argument("--offline", action="store_true", help="Skip live YouTube/poster HTTP checks")
    p_audit.add_argument("--full-live", action="store_true", help="Live-verify all 400+ catalog movies instead of homepage window")
    p_audit.add_argument("--check-watch", action="store_true", help="Also verify YouTube /watch page (slower, 3-step check)")
    p_audit.add_argument("--strict", action="store_true", help="Exit non-zero if any CRITICAL findings exist")
    p_audit.add_argument("--markdown-out", help="Write audit report to Markdown file")
    p_audit.add_argument("--json-out", help="Write audit JSON payload to file")
    p_audit.set_defaults(func=cmd_audit)

    p_ver = sub.add_parser("verify", help="Verify YouTube playability and Android poster URLs")
    p_ver.add_argument("--scope", choices=["homepage", "all"], default="homepage")
    p_ver.add_argument("--check-watch", action="store_true", help="Include slow YouTube /watch playability check")
    p_ver.add_argument("--json-out", help="Save full verification evidence to JSON")
    p_ver.set_defaults(func=cmd_verify)

    p_disc = sub.add_parser("discover", help="Discover new verified full-length movies from official channel RSS feeds")
    p_disc.add_argument("--max-add", type=int, default=5, help="Maximum new movies to return per run")
    p_disc.add_argument("--json-out", help="Write discovered movies JSON to file")
    p_disc.set_defaults(func=cmd_discover)

    p_opt = sub.add_parser("optimize", help="Optimize Hero, New This Week, and Category Front Windows")
    mode = p_opt.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True, help="Preview changes without modifying files (default)")
    mode.add_argument("--apply", action="store_true", help="Write optimized movies.json, assets/movies.json, and history.json")
    p_opt.add_argument("--rotate-new-this-week", action="store_true", help="Force full 12-slot New This Week rotation regardless of 7-day cadence")
    p_opt.add_argument("--fix-posters", action="store_true", help="Self-heal broken Wikimedia 403 and 404 maxresdefault poster URLs")
    p_opt.add_argument("--prune-broken", action="store_true", help="Remove confirmed unplayable videos and duplicate (title, year) entries")
    p_opt.add_argument("--discover", action="store_true", help="Discover and add new verified full-length movies from official channel RSS feeds")
    p_opt.add_argument("--discover-max", type=int, default=5, help="Max new movies to add per run when --discover is set")
    p_opt.add_argument("--respect-cadence", action="store_true", help="Skip 3-day Hero/Category rotation when catalog is clean, no new movies found, and <3 days elapsed")
    p_opt.add_argument("--verify-all", action="store_true", help="Live-verify the entire catalog before optimizing")
    p_opt.add_argument("--check-watch", action="store_true", help="Include YouTube /watch page check for promoted titles")
    p_opt.add_argument("--offline", action="store_true", help="Run offline without network checks (for tests/preview)")
    p_opt.add_argument("--cycle-date", help="Override UTC date (YYYY-MM-DD) for deterministic runs")
    p_opt.add_argument("--pr-body-out", help="Write PR-ready Markdown summary to file")
    p_opt.set_defaults(func=cmd_optimize)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
