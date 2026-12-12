package com.hindimovies.app.review

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class InAppReviewControllerTest {

    @Test
    fun qualifyingVisitAsksOnceAndRemembersTheAsk() {
        val harness = Harness()
        harness.launchTwice()
        val tracker = harness.tracker(playbackMs = ReviewPolicy.MIN_PLAYBACK_MS)

        harness.controller.onWatchSessionEnded(tracker, promptAllowed = true)

        assertEquals(1, harness.launcher.launches)
        assertEquals(1, harness.store.read().promptCount)
        assertEquals(harness.now, harness.store.read().lastPromptAtEpochMs)
        assertEquals(ReviewPolicy.MIN_PLAYBACK_MS, harness.store.read().accumulatedPlaybackMs)
    }

    @Test
    fun firstLaunchSavesWatchTimeAndDoesNotAsk() {
        val harness = Harness()
        harness.controller.recordLaunch()
        val tracker = harness.tracker(playbackMs = ReviewPolicy.MIN_PLAYBACK_MS, finished = true)

        harness.controller.onWatchSessionEnded(tracker, promptAllowed = true)

        assertEquals(0, harness.launcher.launches)
        assertEquals(0, harness.store.read().promptCount)
        assertEquals(ReviewPolicy.MIN_PLAYBACK_MS, harness.store.read().accumulatedPlaybackMs)
    }

    @Test
    fun playbackErrorSuppressesTheAskAndStillSavesTime() {
        val harness = Harness()
        harness.launchTwice()
        val tracker = harness.tracker(
            playbackMs = ReviewPolicy.MIN_PLAYBACK_MS,
            finished = true,
            error = true,
        )

        harness.controller.onWatchSessionEnded(tracker, promptAllowed = true)

        assertEquals(0, harness.launcher.launches)
        assertEquals(0, harness.store.read().promptCount)
        assertEquals(ReviewPolicy.MIN_PLAYBACK_MS, harness.store.read().accumulatedPlaybackMs)
    }

    @Test
    fun errorVisitDoesNotBlockALaterCleanVisitThatCrossesTheBank() {
        val harness = Harness()
        harness.launchTwice()
        val failed = harness.tracker(playbackMs = ReviewPolicy.MIN_PLAYBACK_MS, error = true)
        harness.controller.onWatchSessionEnded(failed, promptAllowed = true)

        val clean = harness.tracker(playbackMs = 60_000L)
        harness.controller.onWatchSessionEnded(clean, promptAllowed = true)

        assertEquals(1, harness.launcher.launches)
        assertEquals(ReviewPolicy.MIN_PLAYBACK_MS + 60_000L, harness.store.read().accumulatedPlaybackMs)
    }

    @Test
    fun handoffToAnotherTitleDoesNotAsk() {
        val harness = Harness()
        harness.launchTwice()
        val tracker = harness.tracker(playbackMs = ReviewPolicy.MIN_PLAYBACK_MS, finished = true)

        harness.controller.onWatchSessionEnded(tracker, promptAllowed = false)

        assertEquals(0, harness.launcher.launches)
        assertEquals(0, harness.store.read().promptCount)
        assertEquals(ReviewPolicy.MIN_PLAYBACK_MS, harness.store.read().accumulatedPlaybackMs)
    }

    @Test
    fun cooldownSkipsTheSecondAsk() {
        val harness = Harness()
        harness.launchTwice()
        harness.controller.onWatchSessionEnded(
            harness.tracker(playbackMs = ReviewPolicy.MIN_PLAYBACK_MS),
            promptAllowed = true,
        )

        harness.now += ReviewPolicy.COOLDOWN_MS - 1L
        harness.controller.onWatchSessionEnded(
            harness.tracker(playbackMs = ReviewPolicy.MIN_PLAYBACK_MS),
            promptAllowed = true,
        )

        assertEquals(1, harness.launcher.launches)
        assertEquals(1, harness.store.read().promptCount)
    }

    @Test
    fun askAgainAfterCooldownUntilTheLifetimeCap() {
        val harness = Harness()
        harness.launchTwice()

        repeat(ReviewPolicy.MAX_LIFETIME_PROMPTS) {
            harness.controller.onWatchSessionEnded(
                harness.tracker(finished = true, playbackMs = 1_000L),
                promptAllowed = true,
            )
            harness.now += ReviewPolicy.COOLDOWN_MS
        }
        harness.controller.onWatchSessionEnded(
            harness.tracker(finished = true, playbackMs = 1_000L),
            promptAllowed = true,
        )

        assertEquals(ReviewPolicy.MAX_LIFETIME_PROMPTS, harness.launcher.launches)
        assertEquals(ReviewPolicy.MAX_LIFETIME_PROMPTS, harness.store.read().promptCount)
    }

    @Test
    fun checkpointPlusCloseDoesNotDoubleCount() {
        val harness = Harness()
        harness.launchTwice()
        val clock = ManualClock()
        val tracker = PlaybackSessionTracker { clock.now }

        tracker.onPlaying()
        clock.advance(10 * MINUTE)
        harness.controller.checkpoint(tracker)
        tracker.onPlaying()
        clock.advance(6 * MINUTE)
        harness.controller.onWatchSessionEnded(tracker, promptAllowed = true)

        assertEquals(16 * MINUTE, harness.store.read().accumulatedPlaybackMs)
        assertEquals(1, harness.launcher.launches)
    }

    @Test
    fun closingTwiceDoesNotAskTwice() {
        val harness = Harness()
        harness.launchTwice()
        val tracker = harness.tracker(playbackMs = ReviewPolicy.MIN_PLAYBACK_MS)

        harness.controller.onWatchSessionEnded(tracker, promptAllowed = true)
        harness.controller.onWatchSessionEnded(tracker, promptAllowed = true)

        assertEquals(1, harness.launcher.launches)
        assertEquals(ReviewPolicy.MIN_PLAYBACK_MS, harness.store.read().accumulatedPlaybackMs)
    }

    @Test
    fun launcherFailureIsSwallowedAndStillStartsTheCooldown() {
        val harness = Harness()
        harness.launchTwice()
        harness.launcher.fail = true

        harness.controller.onWatchSessionEnded(
            harness.tracker(playbackMs = ReviewPolicy.MIN_PLAYBACK_MS),
            promptAllowed = true,
        )

        assertEquals(0, harness.launcher.launches)
        assertEquals(1, harness.store.read().promptCount)
        assertTrue(harness.store.read().lastPromptAtEpochMs > 0L)
    }

    @Test
    fun skippedLaunchDoesNotStartTheCooldown() {
        val harness = Harness()
        harness.launchTwice()
        harness.launcher.accept = false

        harness.controller.onWatchSessionEnded(
            harness.tracker(playbackMs = ReviewPolicy.MIN_PLAYBACK_MS),
            promptAllowed = true,
        )

        assertEquals(0, harness.launcher.launches)
        assertEquals(0, harness.store.read().promptCount)

        harness.launcher.accept = true
        harness.controller.onWatchSessionEnded(
            harness.tracker(playbackMs = ReviewPolicy.MIN_PLAYBACK_MS),
            promptAllowed = true,
        )
        assertEquals(1, harness.launcher.launches)
    }

    @Test
    fun immediateBackOutDoesNotAsk() {
        val harness = Harness()
        harness.launchTwice()

        harness.controller.onWatchSessionEnded(harness.tracker(playbackMs = 0L), promptAllowed = true)

        assertEquals(0, harness.launcher.launches)
        assertFalse(harness.store.read().promptCount > 0)
    }

    private class Harness {
        val store = MemoryStore()
        val launcher = FakeLauncher()
        var now = 1_700_000_000_000L
        val controller = InAppReviewController(store, launcher) { now }

        fun launchTwice() {
            controller.recordLaunch()
            controller.recordLaunch()
        }

        fun tracker(
            playbackMs: Long,
            finished: Boolean = false,
            error: Boolean = false,
        ): PlaybackSessionTracker {
            val clock = ManualClock()
            val tracker = PlaybackSessionTracker { clock.now }
            if (playbackMs > 0L) {
                tracker.onPlaying()
                clock.advance(playbackMs)
            }
            if (finished) tracker.onMovieFinished() else if (playbackMs > 0L) tracker.onNotPlaying()
            if (error) tracker.onPlaybackError()
            return tracker
        }
    }

    private class MemoryStore : ReviewPromptStore {
        private var snapshot = ReviewSnapshot()

        override fun read(): ReviewSnapshot = snapshot

        override fun addPlaybackMs(ms: Long) {
            if (ms <= 0L) return
            snapshot = snapshot.copy(accumulatedPlaybackMs = snapshot.accumulatedPlaybackMs + ms)
        }

        override fun recordPromptAttempt(nowEpochMs: Long) {
            snapshot = snapshot.copy(
                lastPromptAtEpochMs = nowEpochMs,
                promptCount = snapshot.promptCount + 1,
            )
        }

        override fun recordLaunch() {
            snapshot = snapshot.copy(launchCount = snapshot.launchCount + 1)
        }
    }

    private class FakeLauncher : ReviewFlowLauncher {
        var launches = 0
        var fail = false
        var accept = true

        override fun launch(): Boolean {
            if (fail) throw IllegalStateException("Play Services unavailable")
            if (!accept) return false
            launches += 1
            return true
        }
    }

    private class ManualClock(var now: Long = 0L) {
        fun advance(ms: Long) {
            now += ms
        }
    }

    private companion object {
        const val MINUTE = 60_000L
    }
}
