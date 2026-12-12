package com.hindimovies.app.review

/**
 * Persisted review bookkeeping. Epoch fields use `0` for "never".
 *
 * This is device-local. The app does not upload it and does not learn whether
 * the user actually submitted a rating — Play does not tell us.
 */
data class ReviewSnapshot(
    val launchCount: Int = 0,
    val accumulatedPlaybackMs: Long = 0L,
    val lastPromptAtEpochMs: Long = 0L,
    val promptCount: Int = 0,
)

/**
 * One visit to the player, from the moment the destination opens until the
 * user leaves it. Playback time is active play only (the clock runs while the
 * native player reports PLAYING).
 */
data class WatchSession(
    val playbackMs: Long,
    val movieFinished: Boolean,
    val hadPlaybackError: Boolean,
)

/**
 * When a return from the player may ask Play to show its review sheet.
 *
 * Gates, all of them:
 * - Not the first process launch. A full movie on first open still waits.
 * - This visit had no playback error. A previous visit's error does not
 *   poison a later clean one; this visit's error always suppresses.
 * - The user has either finished a movie, or watched at least
 *   [MIN_PLAYBACK_MS] in this visit or across visits. An immediate back-out
 *   (no play, movie not finished) does not qualify, even if older watch time
 *   is already banked.
 * - At least [COOLDOWN_MS] since the last time we *asked* Play. We record the
 *   ask, not a rating — the API does not report whether a dialog appeared.
 * - Fewer than [MAX_LIFETIME_PROMPTS] asks, ever, so a long-lived install
 *   cannot be prompted on every cooldown boundary.
 */
object ReviewPolicy {
    const val MIN_PLAYBACK_MS: Long = 15L * 60L * 1000L
    const val COOLDOWN_MS: Long = 30L * 24L * 60L * 60L * 1000L
    const val MAX_LIFETIME_PROMPTS: Int = 3
    const val MIN_LAUNCH_COUNT: Int = 2

    fun shouldRequest(
        stored: ReviewSnapshot,
        session: WatchSession,
        nowEpochMs: Long,
    ): Boolean {
        if (stored.launchCount < MIN_LAUNCH_COUNT) return false
        if (session.hadPlaybackError) return false
        if (stored.promptCount >= MAX_LIFETIME_PROMPTS) return false
        if (stored.lastPromptAtEpochMs != 0L) {
            val sinceLastAsk = nowEpochMs - stored.lastPromptAtEpochMs
            if (sinceLastAsk < COOLDOWN_MS) return false
        }
        val qualified = session.movieFinished ||
            session.playbackMs >= MIN_PLAYBACK_MS ||
            stored.accumulatedPlaybackMs >= MIN_PLAYBACK_MS
        if (!qualified) return false
        // Banked time from earlier visits still needs a real watch *this* visit,
        // unless the movie actually reached the end.
        if (!session.movieFinished && session.playbackMs <= 0L) return false
        return true
    }
}
