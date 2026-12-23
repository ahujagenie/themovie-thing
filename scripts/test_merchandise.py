#!/usr/bin/env python3
"""Unit tests for scripts/merchandise.py merchandising rules and invariants."""

from __future__ import annotations

import datetime as dt
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import merchandise as m  # noqa: E402

POLICY = m.load_json(m.POLICY_PATH)
CATEGORIES = POLICY["validCategories"]


def make_movie(
    idx: int,
    *,
    cat: str,
    rating: str = "8.0",
    year: int = 2019,
    channel: str = "Goldmines",
    actor: str | None = None,
    poster: str | None = None,
    verified: bool = True,
    title: str | None = None,
) -> dict:
    yt = f"vid{idx:08d}"
    return {
        "id": f"m_{idx}",
        "title": title or f"Movie {idx}",
        "category": cat,
        "channel": channel,
        "youtubeId": yt,
        "starring": actor or f"Actor {idx}, CoStar {idx}",
        "year": year,
        "duration": "2h 20m",
        "rating": rating,
        "posterUrl": poster if poster is not None else f"https://i.ytimg.com/vi/{yt}/maxresdefault.jpg",
        "description": f"Full blockbuster synopsis for movie {idx}.",
        "isFeatured": False,
        "embeddingVerified": verified,
    }


def make_synthetic_catalog() -> dict:
    movies = []
    idx = 1
    channels = ["Goldmines", "RKD Studios", "Shemaroo", "Rajshri", "NH Studioz", "Luv Films"]
    stars = [
        "Allu Arjun", "Yash", "Karthi", "Prabhas", "Akshay Kumar",
        "Shah Rukh Khan", "Ajay Devgn", "Amitabh Bachchan", "Govinda",
        "Salman Khan", "Shahid Kapoor", "Aamir Khan",
    ]
    for cat in CATEGORIES:
        for j in range(12):
            year = 1975 + j if "Vintage" in cat else (1992 + j if "90s" in cat else 2012 + (j % 12))
            movies.append(
                make_movie(
                    idx,
                    cat=cat,
                    rating=f"{8.6 - (j * 0.2):.1f}",
                    year=year,
                    channel=channels[(idx + j) % len(channels)],
                    actor=f"{stars[(idx + j) % len(stars)]}, Supporting {idx}",
                )
            )
            idx += 1
    return {
        "config": {
            "featuredMovieId": movies[0]["id"],
            "featuredMovieIds": [m_item["id"] for m_item in movies[:5]],
            "categoryOrder": list(CATEGORIES),
            "newThisWeekIds": [m_item["id"] for m_item in movies[:15]],
        },
        "movies": movies,
    }


class TestMerchandisingEngine(unittest.TestCase):
    def test_hero_diversity_and_zero_ntw_overlap(self) -> None:
        cat = make_synthetic_catalog()
        history = {"version": 1, "cycleCount": 0, "cycles": []}
        overrides = {"pinnedHero": [], "pinnedNewThisWeek": [], "boostIds": {}, "demoteIds": {}}

        opt, summary = m.optimize_catalog(
            cat, POLICY, overrides, history, now_utc=dt.datetime(2026, 12, 23, tzinfo=dt.timezone.utc), offline=True
        )
        hero = opt["config"]["featuredMovieIds"]
        ntw = opt["config"]["newThisWeekIds"]
        by_id = {x["id"]: x for x in opt["movies"]}

        self.assertEqual(len(hero), 5)
        self.assertEqual(len(ntw), 12)
        self.assertEqual(opt["config"]["featuredMovieId"], hero[0])
        # Zero overlap between Hero and New This Week
        self.assertEqual(set(hero) & set(ntw), set())
        # All 5 categories represented in Hero
        self.assertEqual(len({by_id[mid]["category"] for mid in hero}), 5)
        # isFeatured synced with Hero
        flagged = {x["id"] for x in opt["movies"] if x["isFeatured"]}
        self.assertEqual(flagged, set(hero))
        # No Hero movie in top 3 of its own category row
        for cat_name, top10 in summary["categoryTop10"].items():
            self.assertEqual(set(top10[:3]) & set(hero), set(), f"Hero overlap in top 3 of {cat_name}")

    def test_cooldown_rotates_hero_across_cycles(self) -> None:
        cat = make_synthetic_catalog()
        overrides = {}
        history = {"version": 1, "cycleCount": 0, "cycles": []}

        opt1, sum1 = m.optimize_catalog(
            cat, POLICY, overrides, history, now_utc=dt.datetime(2026, 12, 23, tzinfo=dt.timezone.utc), offline=True
        )
        history["cycleCount"] = 1
        history["lastNewThisWeekRotatedAt"] = "2026-12-23T00:00:00+00:00"
        history["cycles"].append(
            {
                "cycleNumber": 1,
                "date": "2026-12-23",
                "heroIds": sum1["heroIds"],
                "newThisWeekIds": sum1["newThisWeekIds"],
                "categoryTop10": sum1["categoryTop10"],
            }
        )

        # Cycle 2 (3 days later): Hero MUST completely rotate (zero overlap with Cycle 1),
        # while New This Week stays in repair_only mode (< 7 days)
        opt2, sum2 = m.optimize_catalog(
            opt1, POLICY, overrides, history, now_utc=dt.datetime(2026, 12, 26, tzinfo=dt.timezone.utc), offline=True
        )
        self.assertEqual(set(sum1["heroIds"]) & set(sum2["heroIds"]), set())
        self.assertNotEqual(sum1["leadHeroCategory"], sum2["leadHeroCategory"])
        self.assertEqual(sum2["newThisWeekMode"], "repair_only")
        self.assertEqual(set(sum2["heroIds"]) & set(sum2["newThisWeekIds"]), set())

        # Cycle 3 (8 days after Cycle 1): New This Week now rotates automatically
        history["cycleCount"] = 2
        history["cycles"].append(
            {
                "cycleNumber": 2,
                "date": "2026-12-26",
                "heroIds": sum2["heroIds"],
                "newThisWeekIds": sum2["newThisWeekIds"],
                "categoryTop10": sum2["categoryTop10"],
            }
        )
        _, sum3 = m.optimize_catalog(
            opt2, POLICY, overrides, history, now_utc=dt.datetime(2026, 12, 31, tzinfo=dt.timezone.utc), offline=True
        )
        self.assertEqual(sum3["newThisWeekMode"], "full_rotation")
        self.assertEqual(set(sum2["heroIds"]) & set(sum3["heroIds"]), set())

    def test_prunes_broken_and_duplicates_and_heals_posters(self) -> None:
        cat = make_synthetic_catalog()
        # Inject an unverified movie, a duplicate movie, a broken Wikimedia poster, and an N/A rating
        bad = make_movie(901, cat=CATEGORIES[0], rating="8.9", verified=False, title="Broken Movie")
        dup = make_movie(902, cat=CATEGORIES[0], rating="6.0", year=cat["movies"][0]["year"], channel="Ultra Movie Parlour", title=cat["movies"][0]["title"])
        na_movie = make_movie(903, cat=CATEGORIES[0], rating="N/A", title="Unrated Movie")
        cat["movies"][1]["posterUrl"] = "https://upload.wikimedia.org/wikipedia/en/test.jpg"
        cat["movies"].extend([bad, dup, na_movie])

        opt, summary = m.optimize_catalog(
            cat,
            POLICY,
            {},
            {"version": 1, "cycleCount": 0, "cycles": []},
            prune_broken=True,
            fix_posters=True,
            offline=True,
        )
        remaining_ids = {x["id"] for x in opt["movies"]}
        self.assertNotIn("m_901", remaining_ids)
        self.assertNotIn("m_902", remaining_ids)
        self.assertNotIn("m_903", opt["config"]["featuredMovieIds"])
        self.assertNotIn("m_903", opt["config"]["newThisWeekIds"])
        self.assertEqual(len(summary["removedBroken"]), 1)
        self.assertEqual(len(summary["removedDuplicates"]), 1)
        self.assertGreaterEqual(len(summary["healedPosters"]), 1)
        for movie in opt["movies"]:
            self.assertNotIn("upload.wikimedia.org", movie.get("posterUrl") or "")

    def test_editorial_pin_override_respected(self) -> None:
        cat = make_synthetic_catalog()
        pin_id = cat["movies"][-1]["id"]
        overrides = {"pinnedHero": [pin_id]}
        opt, _ = m.optimize_catalog(
            cat, POLICY, overrides, {"version": 1, "cycleCount": 0, "cycles": []}, offline=True
        )
        self.assertEqual(opt["config"]["featuredMovieIds"][0], pin_id)
        self.assertEqual(opt["config"]["featuredMovieId"], pin_id)

    def test_audit_catches_critical_issues(self) -> None:
        cat = make_synthetic_catalog()
        cat["movies"][0]["rating"] = "N/A"
        cat["movies"][1]["embeddingVerified"] = False
        audit = m.run_audit(cat, POLICY, check_dual_file_sync=False)
        self.assertLess(audit["score"], 85.0)
        self.assertGreaterEqual(audit["severityCounts"].get("CRITICAL", 0), 2)

    def test_discovery_title_cleaning_and_classification(self) -> None:
        self.assertEqual(
            m.clean_youtube_movie_title("Pushpa Raj (2024) | Full Movie | Hindi Dubbed | 4K"),
            "Pushpa Raj",
        )
        self.assertEqual(m.format_duration_seconds(8100), "2h 15m")
        self.assertEqual(
            m.classify_movie_category("Rajshri", "❤️ Family & Evergreen Romance", "Hum Aapke", "", 1994),
            "❤️ Family & Evergreen Romance",
        )
        self.assertEqual(
            m.classify_movie_category("Shemaroo Movies", "😂 Bollywood Comedy Dhamaka", "Deewaar", "", 1975),
            "👑 Vintage Bollywood Classics",
        )


if __name__ == "__main__":
    unittest.main()
