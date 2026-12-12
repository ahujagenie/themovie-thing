package com.hindimovies.app.review

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ReviewPolicyTest {

    private val now = 1_700_000_000_000L

    @Test
    fun playbackThresholdIsAtLeastFifteenMinutes() {
        assertTrue(ReviewPolicy.MIN_PLAYBACK_MS >= 15L * 60L * 1000L)
    }

    @Test
    fun cooldownIsAtLeastThirtyDays() {
        assertTrue(ReviewPolicy.COOLDOWN_MS >= 30L * 24L * 60L * 60L * 1000L)
    }

    @Test
    fun firstLaunchNeverQualifies() {
        val stored = stored(launchCount = 1)
        assertFalse(ReviewPolicy.shouldRequest(stored, watched(ReviewPolicy.MIN_PLAYBACK_MS), now))
        assertFalse(ReviewPolicy.shouldRequest(stored, finished(), now))
    }

    @Test
    fun launchCountBelowMinimumNeverQualifies() {
        assertFalse(
            ReviewPolicy.shouldRequest(
                stored(launchCount = 0),
                watched(ReviewPolicy.MIN_PLAYBACK_MS),
                now,
            )
        )
    }

    @Test
    fun fifteenMinutesInThisVisitQualifiesOnALaterLaunch() {
        assertTrue(
            ReviewPolicy.shouldRequest(
                stored(launchCount = ReviewPolicy.MIN_LAUNCH_COUNT),
                watched(ReviewPolicy.MIN_PLAYBACK_MS),
                now,
            )
        )
    }

    @Test
    fun justUnderFifteenMinutesDoesNotQualify() {
        assertFalse(
            ReviewPolicy.shouldRequest(
                stored(),
                watched(ReviewPolicy.MIN_PLAYBACK_MS - 1L),
                now,
            )
        )
    }

    @Test
    fun finishedMovieQualifiesWithoutTheTimeThreshold() {
        assertTrue(ReviewPolicy.shouldRequest(stored(), finished(playbackMs = 30_000L), now))
        assertTrue(ReviewPolicy.shouldRequest(stored(), finished(playbackMs = 0L), now))
    }

    @Test
    fun accumulatedTimeAcrossVisitsQualifiesAShortCleanVisit() {
        val stored = stored(accumulatedPlaybackMs = ReviewPolicy.MIN_PLAYBACK_MS)
        assertTrue(ReviewPolicy.shouldRequest(stored, watched(1_000L), now))
    }

    @Test
    fun bankedTimeDoesNotQualifyAnImmediateBackOut() {
        val stored = stored(accumulatedPlaybackMs = ReviewPolicy.MIN_PLAYBACK_MS * 2)
        assertFalse(ReviewPolicy.shouldRequest(stored, watched(0L), now))
    }

    @Test
    fun playbackErrorSuppressesEvenAfterALongOrFinishedWatch() {
        val stored = stored(accumulatedPlaybackMs = ReviewPolicy.MIN_PLAYBACK_MS)
        assertFalse(
            ReviewPolicy.shouldRequest(
                stored,
                watched(ReviewPolicy.MIN_PLAYBACK_MS, hadPlaybackError = true),
                now,
            )
        )
        assertFalse(
            ReviewPolicy.shouldRequest(
                stored,
                finished(hadPlaybackError = true),
                now,
            )
        )
    }

    @Test
    fun cooldownBlocksUntilThirtyDaysHavePassed() {
        val lastAsk = now - ReviewPolicy.COOLDOWN_MS + 1L
        val stored = stored(lastPromptAtEpochMs = lastAsk, promptCount = 1)
        assertFalse(ReviewPolicy.shouldRequest(stored, watched(ReviewPolicy.MIN_PLAYBACK_MS), now))

        val cooled = stored.copy(lastPromptAtEpochMs = now - ReviewPolicy.COOLDOWN_MS)
        assertTrue(ReviewPolicy.shouldRequest(cooled, watched(ReviewPolicy.MIN_PLAYBACK_MS), now))
    }

    @Test
    fun clockSkewBackwardDoesNotPromptAgain() {
        val stored = stored(lastPromptAtEpochMs = now + 60_000L, promptCount = 1)
        assertFalse(ReviewPolicy.shouldRequest(stored, watched(ReviewPolicy.MIN_PLAYBACK_MS), now))
    }

    @Test
    fun lifetimeCapBlocksFurtherAsks() {
        val stored = stored(
            promptCount = ReviewPolicy.MAX_LIFETIME_PROMPTS,
            lastPromptAtEpochMs = now - ReviewPolicy.COOLDOWN_MS,
        )
        assertFalse(ReviewPolicy.shouldRequest(stored, finished(), now))
    }

    @Test
    fun oneBelowTheCapStillQualifiesAfterCooldown() {
        val stored = stored(
            promptCount = ReviewPolicy.MAX_LIFETIME_PROMPTS - 1,
            lastPromptAtEpochMs = now - ReviewPolicy.COOLDOWN_MS,
        )
        assertTrue(ReviewPolicy.shouldRequest(stored, finished(), now))
    }

    private fun stored(
        launchCount: Int = ReviewPolicy.MIN_LAUNCH_COUNT,
        accumulatedPlaybackMs: Long = 0L,
        lastPromptAtEpochMs: Long = 0L,
        promptCount: Int = 0,
    ) = ReviewSnapshot(
        launchCount = launchCount,
        accumulatedPlaybackMs = accumulatedPlaybackMs,
        lastPromptAtEpochMs = lastPromptAtEpochMs,
        promptCount = promptCount,
    )

    private fun watched(playbackMs: Long, hadPlaybackError: Boolean = false) = WatchSession(
        playbackMs = playbackMs,
        movieFinished = false,
        hadPlaybackError = hadPlaybackError,
    )

    private fun finished(playbackMs: Long = 1_000L, hadPlaybackError: Boolean = false) = WatchSession(
        playbackMs = playbackMs,
        movieFinished = true,
        hadPlaybackError = hadPlaybackError,
    )
}
