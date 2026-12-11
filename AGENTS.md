# Agent instructions — themovie-thing

Standing rules for anyone editing **Hindi Cinema Movie Zone** (`com.southaction.hindimovies`). The app is a Kotlin / Jetpack Compose client. It does not host video. It embeds public YouTube videos from official channels.

Read this before adding movies, editing the player, or opening a catalog pull request.

## Catalog files stay identical

Installed apps fetch the live catalog from GitHub `main`:

`https://raw.githubusercontent.com/ahujagenie/themovie-thing/main/movies.json`

`MovieRepository` is stale-while-revalidate: paint from memory, else the on-device cache, else the bundled asset, then refresh from that URL in the background. The bundled fallback is `app/src/main/assets/movies.json`.

- Change **both** files in the same commit. They must be byte-identical. Check with `cmp movies.json app/src/main/assets/movies.json`.
- A merge to `main` updates installed apps without a Play release. The first paint of a launch can still be the previous cache. A new install with no network shows the asset copy, so leaving the asset stale ships the old list.
- If the default branch is renamed, update `REMOTE_CATALOG_URL` in `app/src/main/java/com/hindimovies/app/data/repository/MovieRepository.kt` in that same change.
- Catalog-only work does not need Kotlin changes. Do not drive-by edit the player, theme, or `applicationId`.

## Verify every video before it enters `movies.json`

YouTube oEmbed HTTP 200 is incomplete. In the December 11, 2026 audit, Zanjeer and Jwalamukhi returned oEmbed 200 and were still unavailable or SME-blocked. Those were the only two HTTP 200s that did not play. The 68 embed-disabled videos returned oEmbed 401. A 200 can hide a dead video, and an embed block shows up as 401 or as `playableInEmbed: false`.

Accept a video only when all three pass:

1. **oEmbed** — `https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v=VIDEO_ID&format=json` returns HTTP 200. 401 / 403 / 404 means embed-disabled, private, or gone.
2. **Watch page** — `ytInitialPlayerResponse.playabilityStatus.status == OK` and `playableInEmbed == true`.
3. **Embed page** — `https://www.youtube.com/embed/VIDEO_ID` has a playable `embedded_player_response.previewPlayabilityStatus` (`OK`). The in-app fallback iframe is `https://www.youtube-nocookie.com/embed/VIDEO_ID`.

`LOGIN_REQUIRED` / "Sign in to confirm you're not a bot" is throttling. Retry slowly before calling it a failure. On December 11 that retry cleared all 35 throttled watch pages.

Both playback engines are embeds:

- Default: `android-youtube-player` 12.1.1 (IFrame). `VIDEO_NOT_PLAYABLE_IN_EMBEDDED_PLAYER` shows "Embedding Restricted by Channel" and does **not** fall through to the WebView.
- Fallback: WebView of `youtube-nocookie.com/embed/<id>`, used for other player errors and when the native engine is still loading after 15 seconds.

An embed-disabled, private, or region/copyright-blocked video fails inside the app and drives uninstalls. The **Watch Full Movie in YouTube** button is a compliant escape hatch. Do not add a title that only works through that button.

Do not add embed-disabled, private, deleted, age-restricted, copyright/SME-blocked, or India-blocked videos. The December 11 pass found no age-restricted titles and no India blocks. A video available only in India is acceptable.

Set `embeddingVerified: true` only after the three checks pass. The app stores the flag and never reads it: home, search, and the player do not filter on it, and the Kotlin default is `true`. A dirty `movies.json` ships broken rows. On December 11, 37 entries marked `true` were broken. Keep the file clean instead of relying on the flag.

`id` and `youtubeId` must be unique.

## Channel risk (December 11, 2026 audit of 447 titles)

Rates are from before [PR #1](https://github.com/ahujagenie/themovie-thing/pull/1) removed the 102 broken entries. Re-check the specific video anyway.

- **Reliable in that audit (0% broken):** Goldmines and its sub-channels (69), RKD Studios (48). Also clean, on small samples: Shemaroo Comedy (5), Luv Films (4), Ishtar Movies (2), Eagle Home Entertainments (1). Prefer Goldmines or RKD when several official uploads exist.
- **High failure risk:** Ultra Bollywood, 38 of 49 broken (77.6%), almost all embed-disabled. Cinekorn, 30 of 39 broken (76.9%), all private. Ultra Movie Parlour, 29 of 75 broken (38.7%), all embed-disabled. Do not add from these channels unless that exact id passes the watch-page and embed-page checks.
- **Mostly healthy, still produced failures:** Shemaroo Movies 1/63, Rajshri 1/28, Shemaroo 1/24, NH Studioz 2/40. One Shemaroo Movies failure (Jwalamukhi) returned oEmbed 200.

Channels turn embedding off or privatize videos after they are added. Cinekorn's private block had been stored as `embeddingVerified: true`. Re-audit the full catalog periodically and delete anything that is no longer `OK` with `playableInEmbed == true`. Update both JSON files together.

## Hero carousel and categories

`config.featuredMovieIds` is the hero source (the repository takes up to five, in that order). Every id must exist in `movies`. The current five all passed the December 11 audit:

1. `goldmines_my_dear_bhootham_2022` — My Dear Bhootham
2. `shemaroomovies_govinda_naam_mera_2022` — Govinda Naam Mera
3. `nh_bhoothnath_2008` — Bhoothnath
4. `shemaroomovies_bhuj_2021` — Bhuj: The Pride of India
5. `nh_khud_daar_1982` — Khud-Daar

Re-verify a title before placing it in the carousel. Missing ids are skipped. If none resolve, the app falls back to `isFeatured`, then to the first catalog entries, and the home hero changes silently.

`config.newThisWeekIds` is the Home row directly under the hero (up to 12, in that order). It is optional. Older catalogs omit it: the row stays hidden. Older installs decode with `ignoreUnknownKeys` (set since the first release), so the key does not break their fetch of this file. Skip ids that are not in `movies`. Rotate the row by editing the list in both JSON files; no Play release is required once the row's UI is installed. Re-verify a title before adding it here, the same way as the hero. The current list is twelve December 7 additions that remained after the December 11 removal (RKD, Goldmines, and Hum Kisise Kum Nahin).

`category` must match `config.categoryOrder` exactly, emoji included:

- `🔥 South Action (Hindi Dubbed)`
- `😂 Bollywood Comedy Dhamaka`
- `❤️ Family & Evergreen Romance`
- `⚡ 90s Action & Thrillers`
- `👑 Vintage Bollywood Classics`

Search chips in `MovieSearch` match these full category strings. The visible chip labels are shorter (South Action, Comedy, 90s Thrillers), so a movie whose `category` is only the short label misses both the chip and the home row. Do not invent a sixth category without also updating `categoryOrder` and the search filters. After the cleanup the rows hold 141, 45, 62, 65, and 32 titles. Order inside a row follows `movies.json`. The front of each row is the home screen: the December 11 audit found eight broken titles inside the first ten of a row. Check that window when you add or reorder.

## Play compliance

- Ship only public videos on official or licensed YouTube channels. The in-app disclaimer states that the app does not host, store, or upload video. Keep that true.
- Keep background-audio compliance. The native player is a lifecycle observer and pauses on `ON_PAUSE` / `ON_STOP`. The WebView fallback runs `pauseVideo` on those same events. Do not remove either path.
- Keep the YouTube deep link on the player screen.
- `applicationId` is `com.southaction.hindimovies`. The source namespace is `com.hindimovies.app`. Do not change the application id in a catalog change.
- Ads are off (`AdConfig.ADS_ENABLED = false` in `AdBannerSlot.kt`). Leave them off unless the task is specifically AdMob.
- No accounts and no PII. The watchlist is on-device Room data. Do not add tracking, login, or a backend for catalog edits.
- Do not commit `keystore.properties`, `*.jks`, or `*.keystore`.

## Pull requests

A catalog PR should show both JSON files changing together, a note of which ids were added or removed, and the embed evidence (`playabilityStatus == OK`, `playableInEmbed == true`, embed page playable). Call out any hero or category-order edit. Do not merge a catalog that still contains a video the checks rejected.
