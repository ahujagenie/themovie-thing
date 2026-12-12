package com.hindimovies.app.review

/**
 * Starts Google Play's native in-app review flow. There is no pre-prompt
 * ("Are you enjoying the app?") and no interpretation of whether the user
 * rated. [ReviewFlowLauncher] implementations must swallow Play Services,
 * emulator, sideload, and quota failures.
 */
fun interface ReviewFlowLauncher {
    /**
     * @return true if a Play review request was started or failed while
     * starting. False if there is nothing to ask (no live activity), in which
     * case the caller must not start the cooldown.
     */
    fun launch(): Boolean
}

class InAppReviewController(
    private val store: ReviewPromptStore,
    private val launcher: ReviewFlowLauncher,
    private val clock: () -> Long = { System.currentTimeMillis() },
) {
    private val lock = Any()

    fun recordLaunch() {
        synchronized(lock) {
            store.recordLaunch()
        }
    }

    /** Persist new watch time without asking for a review. */
    fun checkpoint(tracker: PlaybackSessionTracker) {
        synchronized(lock) {
            store.addPlaybackMs(tracker.consumeUncommittedMs())
        }
    }

    /**
     * @param promptAllowed false when the user left the player to open another
     * title (Up next / More like this). Watch time is still saved. The Play
     * sheet is not shown, so that navigation is not covered by a dialog.
     */
    fun onWatchSessionEnded(
        tracker: PlaybackSessionTracker,
        promptAllowed: Boolean,
    ) {
        synchronized(lock) {
            if (!tracker.markEnded()) return
            store.addPlaybackMs(tracker.consumeUncommittedMs())
            if (!promptAllowed) return
            val session = tracker.snapshot()
            if (!ReviewPolicy.shouldRequest(store.read(), session, clock())) return
            val attempted = try {
                launcher.launch()
            } catch (_: Throwable) {
                // A throw is still an attempt: record the cooldown so we do not
                // hammer Play on every later visit.
                true
            }
            if (attempted) store.recordPromptAttempt(clock())
        }
    }
}
