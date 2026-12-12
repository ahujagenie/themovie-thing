package com.hindimovies.app.review

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PlaybackSessionTrackerTest {

    @Test
    fun playingThenPausingBanksOnlyTheActiveSegment() {
        val clock = ManualClock()
        val tracker = PlaybackSessionTracker { clock.now }

        tracker.onPlaying()
        clock.advance(10 * MINUTE)
        tracker.onNotPlaying()
        clock.advance(5 * MINUTE)

        assertEquals(10 * MINUTE, tracker.snapshot().playbackMs)
        assertFalse(tracker.snapshot().movieFinished)
        assertFalse(tracker.snapshot().hadPlaybackError)
    }

    @Test
    fun resumeAddsAnotherSegment() {
        val clock = ManualClock()
        val tracker = PlaybackSessionTracker { clock.now }

        tracker.onPlaying()
        clock.advance(4 * MINUTE)
        tracker.onNotPlaying()
        clock.advance(MINUTE)
        tracker.onPlaying()
        clock.advance(6 * MINUTE)

        assertEquals(10 * MINUTE, tracker.snapshot().playbackMs)
    }

    @Test
    fun openSegmentCountsWhileStillPlaying() {
        val clock = ManualClock()
        val tracker = PlaybackSessionTracker { clock.now }

        tracker.onPlaying()
        clock.advance(3 * MINUTE)

        assertEquals(3 * MINUTE, tracker.snapshot().playbackMs)
        assertEquals(3 * MINUTE, tracker.snapshot().playbackMs)
    }

    @Test
    fun backwardClockDoesNotSubtractWatchTime() {
        val clock = ManualClock(now = 50_000L)
        val tracker = PlaybackSessionTracker { clock.now }

        tracker.onPlaying()
        clock.now = 1_000L
        tracker.onNotPlaying()

        assertEquals(0L, tracker.snapshot().playbackMs)
    }

    @Test
    fun movieFinishedStopsTheClockAndSetsTheFlag() {
        val clock = ManualClock()
        val tracker = PlaybackSessionTracker { clock.now }

        tracker.onPlaying()
        clock.advance(2 * MINUTE)
        tracker.onMovieFinished()
        clock.advance(10 * MINUTE)

        val session = tracker.snapshot()
        assertTrue(session.movieFinished)
        assertEquals(2 * MINUTE, session.playbackMs)
    }

    @Test
    fun playbackErrorStaysSetWhenPlaybackResumes() {
        val clock = ManualClock()
        val tracker = PlaybackSessionTracker { clock.now }

        tracker.onPlaying()
        clock.advance(MINUTE)
        tracker.onPlaybackError()
        tracker.onPlaying()
        clock.advance(20 * MINUTE)

        val session = tracker.snapshot()
        assertTrue(session.hadPlaybackError)
        assertEquals(21 * MINUTE, session.playbackMs)
    }

    @Test
    fun consumeUncommittedReturnsOnlyTheNewDelta() {
        val clock = ManualClock()
        val tracker = PlaybackSessionTracker { clock.now }

        tracker.onPlaying()
        clock.advance(10 * MINUTE)
        assertEquals(10 * MINUTE, tracker.consumeUncommittedMs())

        tracker.onPlaying()
        clock.advance(6 * MINUTE)
        assertEquals(6 * MINUTE, tracker.consumeUncommittedMs())
        assertEquals(0L, tracker.consumeUncommittedMs())
        assertEquals(16 * MINUTE, tracker.snapshot().playbackMs)
    }

    @Test
    fun markEndedBanksTheOpenSegmentAndRejectsASecondClose() {
        val clock = ManualClock()
        val tracker = PlaybackSessionTracker { clock.now }

        tracker.onPlaying()
        clock.advance(5 * MINUTE)

        assertTrue(tracker.markEnded())
        assertEquals(5 * MINUTE, tracker.snapshot().playbackMs)
        assertFalse(tracker.markEnded())
        tracker.onPlaying()
        clock.advance(MINUTE)
        assertEquals(5 * MINUTE, tracker.snapshot().playbackMs)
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
