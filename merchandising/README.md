# Homepage Merchandising System

Installed copies of **Hindi Cinema Movie Zone** fetch `movies.json` live from `main` (OTA — no Play Store release required). This folder holds the configuration and cycle history for the repeatable **2–3 day homepage optimization loop**.

## Files

- `policy.json` — Scoring weights (rating, channel reliability, category era fit, star power, poster quality, rotation freshness), hard eligibility floors, Hero/New-This-Week diversity rules, and cooldown windows.
- `overrides.json` — Editorial control plane. Pin festival/drop titles to Hero #1 (`pinnedHero`), boost/demote specific IDs (`boostIds`, `demoteIds`), exclude titles from Hero/NTW, or activate a `seasonalTheme`.
- `history.json` — Rolling log of the last 30 merchandising cycles so the Hero Carousel (cooldown: 3 cycles / ~9 days) and Category Front Windows rotate cleanly without fatigue.

## Common Commands

```bash
# 1. Audit current live homepage (score 0-100 + live YouTube embed & Android poster checks)
python3 scripts/merchandise.py audit

# 2. Preview next 2-3 day homepage refresh (dry run — touches no files)
python3 scripts/merchandise.py optimize --dry-run --prune-broken --fix-posters

# 3. Apply refresh to movies.json + app/src/main/assets/movies.json + merchandising/history.json
python3 scripts/merchandise.py optimize --apply --prune-broken --fix-posters

# 4. Force a fresh 12-slot New This Week rotation (automatically happens every 7 days)
python3 scripts/merchandise.py optimize --apply --rotate-new-this-week

# 5. Verify byte-identity and unit tests
cmp movies.json app/src/main/assets/movies.json
python3 -m unittest scripts/test_merchandise.py -v
```

## Cadence Design (Why Hero = 2–3 days, New This Week = 7 days)

- **Hero Carousel (5 slots) + Category Top-10 Front Windows**: Rotate every **2–3 days** so returning users immediately see a fresh blockbuster above the fold and discover high-rated catalog gems.
- **New This Week (12 slots)**: Rotates automatically every **7 days** (or on `--rotate-new-this-week`), aligned with `NewMoviesCadence.CHECK_INTERVAL_DAYS = 7L` and `NewMoviesNotifierLogic`. Slot #1 always enforces a strict `>= 7.4` rating, Tier 1/2 channel, and verified HD poster because WorkManager turns Slot #1 into the push notification headline.
- **GitHub Actions**: `.github/workflows/merchandising-refresh.yml` runs automatically every 3 days at `04:00 UTC` (09:30 IST) and opens a Pull Request with a before/after scorecard and live embed verification evidence. Merging the PR updates installed apps OTA.
