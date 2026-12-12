package com.hindimovies.app.review

/**
 * Active-playback clock for a single player visit.
 *
 * [elapsedNow] should be a monotonic clock (elapsed realtime in the app,
 * a fake clock in tests). Wall-clock jumps must not inflate watch time.
 * The open segment counts only while [onPlaying] is the latest signal, so
 * pause, buffer, background, and errors stop the clock.
 */
class PlaybackSessionTracker(
    private val elapsedNow: () -> Long,
) {
    private var bankedMs = 0L
    private var committedMs = 0L
    private var playingStartedAt: Long? = null
    private var ended = false

    var hadPlaybackError: Boolean = false
        private set

    var movieFinished: Boolean = false
        private set

    fun onPlaying() {
        if (ended) return
        if (playingStartedAt == null) {
            playingStartedAt = elapsedNow()
        }
    }

    fun onNotPlaying() {
        if (ended) return
        bankOpenSegment()
    }

    fun onMovieFinished() {
        if (ended) return
        bankOpenSegment()
        movieFinished = true
    }

    /** Sticky for the visit. A later successful play does not clear it. */
    fun onPlaybackError() {
        if (ended) return
        bankOpenSegment()
        hadPlaybackError = true
    }

    fun snapshot(): WatchSession {
        return WatchSession(
            playbackMs = currentPlaybackMs(),
            movieFinished = movieFinished,
            hadPlaybackError = hadPlaybackError,
        )
    }

    /**
     * Milliseconds not yet written to the store. Banks the open segment first
     * so a checkpoint while backgrounded does not keep counting.
     */
    fun consumeUncommittedMs(): Long {
        bankOpenSegment()
        val delta = (bankedMs - committedMs).coerceAtLeast(0L)
        committedMs = bankedMs
        return delta
    }

    /**
     * Marks the visit closed. Returns false if it was already closed so a
     * second teardown cannot record the same watch twice.
     */
    fun markEnded(): Boolean {
        if (ended) return false
        ended = true
        bankOpenSegment()
        return true
    }

    private fun currentPlaybackMs(): Long {
        val open = playingStartedAt?.let { started ->
            (elapsedNow() - started).coerceAtLeast(0L)
        } ?: 0L
        return bankedMs + open
    }

    private fun bankOpenSegment() {
        val started = playingStartedAt ?: return
        playingStartedAt = null
        bankedMs += (elapsedNow() - started).coerceAtLeast(0L)
    }
}
