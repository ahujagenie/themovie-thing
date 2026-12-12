package com.hindimovies.app.review

import android.os.SystemClock
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider

/**
 * Survives rotation (the player activity handles orientation itself) and is
 * cleared only when the player destination leaves the back stack. That clear
 * is the natural pause: the user has left the video. It is not the Up next
 * tap itself — [suppressPromptForHandoff] covers that path so the Play sheet
 * does not cover the title they just chose.
 */
class WatchSessionViewModel(
    private val reviewController: InAppReviewController,
) : ViewModel() {

    private val tracker = PlaybackSessionTracker { SystemClock.elapsedRealtime() }
    private var suppressPrompt = false

    fun onPlaying() = tracker.onPlaying()

    /** Stops the clock only. Buffering fires this often; it must not hit disk. */
    fun onNotPlaying() = tracker.onNotPlaying()

    fun onMovieFinished() {
        tracker.onMovieFinished()
        checkpoint()
    }

    fun onPlaybackError() {
        tracker.onPlaybackError()
        checkpoint()
    }

    fun checkpoint() {
        try {
            reviewController.checkpoint(tracker)
        } catch (_: Throwable) {
        }
    }

    /** User is opening another title. Save the watch; do not show the sheet. */
    fun suppressPromptForHandoff() {
        suppressPrompt = true
    }

    override fun onCleared() {
        try {
            reviewController.onWatchSessionEnded(
                tracker = tracker,
                promptAllowed = !suppressPrompt,
            )
        } catch (_: Throwable) {
        }
    }

    class Factory(
        private val reviewController: InAppReviewController,
    ) : ViewModelProvider.Factory {
        @Suppress("UNCHECKED_CAST")
        override fun <T : ViewModel> create(modelClass: Class<T>): T {
            return WatchSessionViewModel(reviewController) as T
        }
    }
}
