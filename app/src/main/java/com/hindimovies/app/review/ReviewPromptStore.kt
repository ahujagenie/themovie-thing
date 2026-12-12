package com.hindimovies.app.review

import android.content.Context

/**
 * Local cooldown and watch-time store. Implementations must be safe to call
 * from the main thread for a single read-modify-write at a time.
 */
interface ReviewPromptStore {
    fun read(): ReviewSnapshot

    /** Ignores non-positive deltas so a checkpoint cannot rewind the total. */
    fun addPlaybackMs(ms: Long)

    /** Records that we handed the flow to Play. Not proof the user rated. */
    fun recordPromptAttempt(nowEpochMs: Long)

    fun recordLaunch()
}

/**
 * SharedPreferences backing for [ReviewPromptStore]. Writes use `commit()`
 * so a process death immediately after an ask cannot drop the cooldown and
 * prompt again on the next cold start.
 */
class SharedPrefsReviewPromptStore(
    context: Context,
) : ReviewPromptStore {

    private val prefs = context.applicationContext.getSharedPreferences(
        PREFS_NAME,
        Context.MODE_PRIVATE,
    )

    override fun read(): ReviewSnapshot {
        return ReviewSnapshot(
            launchCount = prefs.getInt(KEY_LAUNCH_COUNT, 0),
            accumulatedPlaybackMs = prefs.getLong(KEY_PLAYBACK_MS, 0L),
            lastPromptAtEpochMs = prefs.getLong(KEY_LAST_PROMPT_AT, 0L),
            promptCount = prefs.getInt(KEY_PROMPT_COUNT, 0),
        )
    }

    override fun addPlaybackMs(ms: Long) {
        if (ms <= 0L) return
        synchronized(prefs) {
            val updated = prefs.getLong(KEY_PLAYBACK_MS, 0L) + ms
            prefs.edit().putLong(KEY_PLAYBACK_MS, updated).commit()
        }
    }

    override fun recordPromptAttempt(nowEpochMs: Long) {
        synchronized(prefs) {
            val count = prefs.getInt(KEY_PROMPT_COUNT, 0) + 1
            prefs.edit()
                .putLong(KEY_LAST_PROMPT_AT, nowEpochMs)
                .putInt(KEY_PROMPT_COUNT, count)
                .commit()
        }
    }

    override fun recordLaunch() {
        synchronized(prefs) {
            val count = prefs.getInt(KEY_LAUNCH_COUNT, 0) + 1
            prefs.edit().putInt(KEY_LAUNCH_COUNT, count).commit()
        }
    }

    private companion object {
        const val PREFS_NAME = "in_app_review"
        const val KEY_LAUNCH_COUNT = "launch_count"
        const val KEY_PLAYBACK_MS = "accumulated_playback_ms"
        const val KEY_LAST_PROMPT_AT = "last_prompt_at_epoch_ms"
        const val KEY_PROMPT_COUNT = "prompt_count"
    }
}
