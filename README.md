# Hindi Movies & South Dubbed (Android App)

**Hindi Cinema Movie Zone** (`com.southaction.hindimovies`) is a native Android movie discovery app built with **Kotlin** and **Jetpack Compose (Material 3)**. It curates full-length Indian cinema and Hindi-dubbed South Indian films from public videos on official YouTube channels. The app does not host video files. Playback is an embed of those YouTube videos.

The catalog currently holds **345 verified embeddable titles**. A December 11, 2026 playback audit of the 447 entries then on `main` found that **102 (22.8%) failed inside the app**: 68 embed-disabled, 30 private, and 4 unavailable. Those 102 were removed in [PR #1](https://github.com/ahujagenie/themovie-thing/pull/1). Every title that remains was `OK` on both the YouTube watch page and the embed page, with `playableInEmbed == true`.

Installed apps load the catalog live from GitHub. `MovieRepository` fetches root [`movies.json`](movies.json) from:

`https://raw.githubusercontent.com/ahujagenie/themovie-thing/main/movies.json`

Loading is stale-while-revalidate: the open session paints from memory, otherwise from the on-device cache, otherwise from the bundled asset, and a background fetch refreshes the cache for the next launch. [`app/src/main/assets/movies.json`](app/src/main/assets/movies.json) is that bundled fallback (first install, or GitHub unreachable). **The two files must always be kept identical.** A catalog edit merged to `main` reaches installed apps without a Play release. Player and UI changes still need a release.

The default player is `android-youtube-player` 12.1.1, which wraps the YouTube IFrame player. If that engine errors for any reason other than `VIDEO_NOT_PLAYABLE_IN_EMBEDDED_PLAYER`, or takes longer than 15 seconds to start, the screen switches to a WebView iframe of `https://www.youtube-nocookie.com/embed/<id>`. Both engines are embeds. A video whose channel has disabled embedding fails in the app either way, and those failures drive uninstalls. The native engine shows an "Embedding Restricted by Channel" banner with **Watch Now on YouTube**. The screen also keeps a permanent **Watch Full Movie in YouTube** deep link. That deep link is the compliant way out. It is not a reason to list a video that does not play in the embed.

---

## Key Features

- **Zero friction:** No account, signup, or login.
- **Cinematic dark theme:** Obsidian black and crimson red, Jetpack Compose Material 3.
- **Hero carousel:** Up to five featured titles from `config.featuredMovieIds`, with rating, source channel, "Watch Movie", and "+ Watchlist".
- **New This Week:** A row directly under the hero. Ids come from `config.newThisWeekIds` (about 8–12). See [Rotate New This Week](#rotate-new-this-week).
- **More Like This:** On the movie detail screen, and on the player in portrait, a row of related titles ranked on device from category, cast, year, and rating. No extra catalog field.
- **Category rows:** Horizontal carousels for South Action, Comedy Dhamaka, Family & Romance, 90s Thrillers, and Vintage Classics. Row order is `config.categoryOrder`. Order inside a row is the order of those titles in `movies.json`.
- **Posters:** Custom `posterUrl` when the entry has one, otherwise the YouTube `hqdefault.jpg` thumbnail (`https://img.youtube.com/vi/<id>/hqdefault.jpg`). If that image fails, the card shows a local placeholder.
- **Local watchlist (Room):** Saved on the device only. Nothing is uploaded.
- **Play-compliant YouTube player:**
  - `com.pierfrancescosoffritti.androidyoutubeplayer:core:12.1.1`.
  - Pauses on `ON_PAUSE` / `ON_STOP` so audio does not continue in the background. The WebView fallback runs the same pause.
  - One-tap deep link into the YouTube app when embedding is restricted.
- **Catalog updates without a release:** Edit root `movies.json` and the bundled copy together. See [How to Update or Add Movies](#how-to-update-or-add-movies).

---

## Project Structure

```
themovie-thing/
 ├── movies.json                              # Live catalog. Installed apps fetch this from GitHub main.
 ├── app/
 │    ├── src/main/
 │    │    ├── assets/
 │    │    │    └── movies.json               # Bundled fallback. Must stay identical to the root file.
 │    │    ├── java/com/hindimovies/app/      # Source package. applicationId is com.southaction.hindimovies.
 │    │    │    ├── data/
 │    │    │    │    ├── model/Movie.kt       # Movie, MovieCatalog, search ranking
 │    │    │    │    ├── local/               # Room database for the on-device watchlist
 │    │    │    │    └── repository/          # MovieRepository (remote catalog + Room)
 │    │    │    ├── ui/
 │    │    │    │    ├── components/          # MovieCard, HeroBanner, GenreRow, AdBannerSlot
 │    │    │    │    ├── navigation/          # Bottom nav: Home, Search, My List
 │    │    │    │    ├── screens/             # Home, Detail, Player, Search, Watchlist, Splash
 │    │    │    │    └── theme/               # Cinematic dark theme
 │    │    │    ├── MainActivity.kt
 │    │    │    └── MoviesApplication.kt
 │    │    ├── res/
 │    │    └── AndroidManifest.xml
 │    └── build.gradle.kts
 ├── gradle/
 │    └── libs.versions.toml
 ├── build.gradle.kts
 ├── settings.gradle.kts
 ├── AGENTS.md                                # Standing rules for catalog edits and agents
 └── PRIVACY_POLICY.md
```

After the December 11 cleanup the five categories hold 141 South Action, 45 Comedy, 62 Family & Romance, 65 90s Action, and 32 Vintage Classics (345 total).

---

## How to Open and Run

1. Open **Android Studio**.
2. Select **File > Open** and choose this repository folder.
3. Wait for Gradle sync.
4. Connect an Android device or start an emulator.
5. Click **Run** or press `Shift + F10`.

`local.properties` and the release keystore stay on the machine that signs builds. They are gitignored.

---

## How to Update or Add Movies

Edit **both** catalog files in the same change and keep them byte-identical:

- `movies.json` (what installed apps download from `main`)
- `app/src/main/assets/movies.json` (what a fresh install shows before GitHub responds)

Confirm with `cmp movies.json app/src/main/assets/movies.json` (no output means they match). Editing only the asset does not update people who already have the app. Editing only the root file leaves a new install on the old list until the background fetch succeeds.

Each movie looks like this:

```json
{
  "id": "goldmines_movie_id",
  "title": "Movie Name",
  "category": "🔥 South Action (Hindi Dubbed)",
  "channel": "Goldmines",
  "youtubeId": "YOUTUBE_VIDEO_ID",
  "starring": "Actor Names",
  "year": 2022,
  "duration": "2h 30m",
  "rating": "8.2",
  "description": "Short plot synopsis...",
  "posterUrl": null,
  "isFeatured": false,
  "embeddingVerified": true
}
```

`posterUrl` is optional. Leave it out (or null) to use the YouTube thumbnail.

### Category and hero integrity

`category` must be **exactly** one of these strings, including the emoji. Home rows group on that full string. The search chips do too: the chip labeled "90s Thrillers" matches only `⚡ 90s Action & Thrillers`. A movie filed under a shortened label misses both the chip and the configured row.

| `category` | Home row after the Dec 11 cleanup |
| --- | ---: |
| `🔥 South Action (Hindi Dubbed)` | 141 |
| `😂 Bollywood Comedy Dhamaka` | 45 |
| `❤️ Family & Evergreen Romance` | 62 |
| `⚡ 90s Action & Thrillers` | 65 |
| `👑 Vintage Bollywood Classics` | 32 |

Keep `config.categoryOrder` in that same order. Within a category, earlier entries in `movies` are what users see first. `id` and `youtubeId` must each be unique.

The hero carousel reads `config.featuredMovieIds` (five titles). Every id has to exist in `movies`. These five passed the December 11 audit and are the current carousel:

1. `goldmines_my_dear_bhootham_2022` — My Dear Bhootham
2. `shemaroomovies_govinda_naam_mera_2022` — Govinda Naam Mera
3. `nh_bhoothnath_2008` — Bhoothnath
4. `shemaroomovies_bhuj_2021` — Bhuj: The Pride of India
5. `nh_khud_daar_1982` — Khud-Daar

Re-run the embed check below before swapping any of them. If none of the configured ids resolve, the app falls through to entries flagged `isFeatured`, then to the first movies in the file, so a typo silently changes the home screen. Also re-check the first titles of each category row. On December 11, eight broken videos sat inside the first ten of a row (Vintage Classics, Comedy, Family & Romance, and 90s Action). They have been removed. New additions at the front of a row need the same check.

### Rotate New This Week

`config.newThisWeekIds` is an ordered list of movie `id` values that already exist in `movies`. The Home screen shows that list, in that order, in a row directly under the hero and above the genre rows. To rotate the week, edit the list in both catalog files and keep them byte-identical. Do not add a movie here that has not passed the embed checks below.

- The row shows at most 12 ids. Unknown ids are skipped. Duplicate ids are skipped.
- If the key is missing, empty, or none of the ids resolve, the row is hidden. The rest of Home is unchanged.
- Installed builds from before this row ignore the key. `MovieRepository` decodes with `ignoreUnknownKeys`, and that has been true since the first release, so a live `movies.json` that contains `newThisWeekIds` still loads on those builds.
- Changing the list does not need a Play release once a build that draws the row is installed. The row UI itself ships with the app update.
- "More Like This" is not a catalog field. Detail and the portrait player rank it on device from category, overlapping `starring` names, year, and rating, then fill from the rest of the catalog so the row is not empty.

### Verify embeddability before adding a movie

Do this for every new `youtubeId`, and again whenever you re-audit the catalog. YouTube oEmbed HTTP 200 is incomplete. On December 11, **Zanjeer** and **Jwalamukhi** still returned oEmbed 200 while the videos were unavailable or blocked for claimed content. Those were the only two HTTP 200s that failed playback. The 68 embed-disabled videos returned oEmbed 401, which is a different miss: a 200 can hide a dead video, and an embed block shows up as 401 or as `playableInEmbed: false`. Either result means the title will fail inside the app.

Require all of the following:

1. **oEmbed** — `https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v=VIDEO_ID&format=json` returns HTTP 200. 401, 403, and 404 mean the video is embed-disabled, private, or gone. A 200 only means "keep checking".
2. **Watch page** — open `https://www.youtube.com/watch?v=VIDEO_ID` and read `ytInitialPlayerResponse.playabilityStatus`. Require `status == OK` **and** `playableInEmbed == true`.
3. **Embed page** — open `https://www.youtube.com/embed/VIDEO_ID` and read `embedded_player_response.previewPlayabilityStatus`. Require a playable status (`OK`). This is the same embed the app's fallback loads at `https://www.youtube-nocookie.com/embed/VIDEO_ID`.

`LOGIN_REQUIRED` with "Sign in to confirm you're not a bot" is intermittent throttling. On December 11 a slower retry resolved all 35 of those watch pages (33 playable, 2 embed-disabled). Retry before treating that response as a block.

Skip the video when any check fails. Do not add:

- embed-disabled videos (`playableInEmbed` false, or oEmbed 401)
- private videos (oEmbed 403)
- removed, deleted, region-blocked, or copyright/SME-blocked videos (oEmbed 404, or a watch/embed status other than `OK`)
- age-restricted videos (none were in the December 11 catalog; do not introduce one)
- videos that do not play in India (none blocked India in that audit; a title available only in India, such as *1947 Earth*, is fine for this app)

**Why this is mandatory.** `android-youtube-player` and the `youtube-nocookie.com/embed` WebView are both embeds. When the channel disables embedding, the native player reports `VIDEO_NOT_PLAYABLE_IN_EMBEDDED_PLAYER` and stays on the "Embedding Restricted by Channel" banner. It does not switch to the WebView, because that iframe fails too. Any other hard failure (private, deleted, claimed-content block) also leaves the in-app player unplayable. Users hit that on the home row and uninstall. The YouTube deep link does not fix the broken row.

Set `"embeddingVerified": true` only after the three checks pass. The field is stored on `Movie` and **the app never reads it**. Nothing filters the home row, search, or player on this flag, and the Kotlin default is `true`, so a missing or stale flag still shows the movie. On December 11, 37 entries marked `true` were actually broken (30 private, 4 embed-disabled, 3 unavailable), and 6 marked `false` played fine. `movies.json` itself has to stay clean.

If the repo's default branch is renamed, update `REMOTE_CATALOG_URL` in `MovieRepository.kt` in the same change. Until then, only `main` is live.

---

## Channel reliability (December 11, 2026)

Failure rates below are from the audit of all 447 entries, before the 102 broken titles were removed. "Broken" means the video did not play in an embed: embed-disabled, private, or unavailable. Sample size matters. A 0% result on two videos is a clean audit, not a permanent guarantee.

| Channel | Titles checked | Broken | Broken % | What failed |
| --- | ---: | ---: | ---: | --- |
| Goldmines and sub-channels | 69 | 0 | 0% | — |
| RKD Studios | 48 | 0 | 0% | — |
| Shemaroo Comedy | 5 | 0 | 0% | — |
| Luv Films | 4 | 0 | 0% | — |
| Ishtar Movies | 2 | 0 | 0% | — |
| Eagle Home Entertainments | 1 | 0 | 0% | — |
| Shemaroo Movies | 63 | 1 | 1.6% | Jwalamukhi, claimed-content block (oEmbed still 200) |
| Rajshri | 28 | 1 | 3.6% | Nadiya Ke Paar, embed disabled |
| Shemaroo | 24 | 1 | 4.2% | Dhamaal, embed disabled |
| NH Studioz | 40 | 2 | 5.0% | Zanjeer, Hira Aur Patthar, unavailable |
| Ultra Movie Parlour | 75 | 29 | 38.7% | All embed disabled |
| Cinekorn | 39 | 30 | 76.9% | All private |
| Ultra Bollywood | 49 | 38 | 77.6% | 37 embed disabled, 1 unavailable |

**Prefer Goldmines (including its sub-channels) and RKD Studios** when several official uploads exist. They were the large channels with zero in-app failures.

**Treat Ultra Bollywood, Cinekorn, and Ultra Movie Parlour as high risk.** Most of their catalog entries failed, Ultra and Ultra Movie Parlour because the channel disables embedding, Cinekorn because the videos were made private (29 of those private videos sat together at catalog positions 209–237). Add a new title from these channels only when that specific video passes the watch-page and embed-page checks above. A sibling video on the same channel being fine is not evidence.

Shemaroo, Shemaroo Movies, Rajshri, and NH Studioz were mostly healthy and still produced a few broken titles, including two that oEmbed reported as 200. Check every id.

### Re-audit on a schedule

Channels turn embedding off, or privatize a video, after it has been added. Cinekorn is the example: 30 of its titles were private on December 11 and still stored with `embeddingVerified: true`. A one-time check at insert time goes stale. Periodically re-run oEmbed plus the watch page and the embed page across every `youtubeId`, and delete anything that is no longer `OK` with `playableInEmbed == true`. Update both `movies.json` files together, and re-check `config.featuredMovieIds` and the front of each category row before merging.

By category, before the cleanup, Vintage Classics was 31.9% broken (15 of 47) and 90s Action was 29.3% broken (27 of 92), mostly embed-disabled uploads. South Action was 19.9%, Comedy 19.6%, Family & Romance 18.4%. The remaining rows are the titles that passed.
