package com.hindimovies.app.growth

/**
 * Weekly cadence for New This Week alerts. The home-screen copy promises
 * weekly notifications, so catalog refreshes inside the same 7-day window
 * must not post another alert.
 */
object NewMoviesCadence {
    const val CHECK_INTERVAL_DAYS = 7L
    const val MIN_NOTIFY_INTERVAL_MS = CHECK_INTERVAL_DAYS * 24L * 60L * 60L * 1000L

    fun shouldNotify(nowEpochMs: Long, lastNotifiedAtEpochMs: Long): Boolean {
        if (lastNotifiedAtEpochMs <= 0L) return true
        return nowEpochMs - lastNotifiedAtEpochMs >= MIN_NOTIFY_INTERVAL_MS
    }
}
