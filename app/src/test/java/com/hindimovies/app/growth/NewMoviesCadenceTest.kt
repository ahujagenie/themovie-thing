package com.hindimovies.app.growth

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NewMoviesCadenceTest {

    @Test
    fun `first notification is allowed when nothing has been posted yet`() {
        assertTrue(NewMoviesCadence.shouldNotify(nowEpochMs = 1_000L, lastNotifiedAtEpochMs = 0L))
    }

    @Test
    fun `second notification inside seven days is blocked`() {
        val last = 1_700_000_000_000L
        val sixDaysLater = last + (6L * 24L * 60L * 60L * 1000L)
        assertFalse(NewMoviesCadence.shouldNotify(sixDaysLater, last))
    }

    @Test
    fun `notification is allowed once seven days have elapsed`() {
        val last = 1_700_000_000_000L
        val sevenDaysLater = last + NewMoviesCadence.MIN_NOTIFY_INTERVAL_MS
        assertTrue(NewMoviesCadence.shouldNotify(sevenDaysLater, last))
    }
}
