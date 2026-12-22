package com.hindimovies.app.growth

import com.hindimovies.app.data.model.Movie
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ReferrerParserTest {

    @Test
    fun `extracts movieId from utm referrer string`() {
        val raw = "utm_source=share&utm_medium=app&utm_content=goldmines_my_dear_bhootham_2022&movieId=goldmines_my_dear_bhootham_2022"
        assertEquals("goldmines_my_dear_bhootham_2022", ReferrerParser.extractMovieId(raw))
    }

    @Test
    fun `returns null when movieId is absent or blank`() {
        assertNull(ReferrerParser.extractMovieId(null))
        assertNull(ReferrerParser.extractMovieId(""))
        assertNull(ReferrerParser.extractMovieId("utm_source=organic&utm_medium=play"))
        assertNull(ReferrerParser.extractMovieId("utm_source=share&movieId=   "))
    }

    @Test
    fun `decodes url-encoded movieId`() {
        val raw = "utm_source=share&movieId=movie%20id%2B1"
        assertEquals("movie id+1", ReferrerParser.extractMovieId(raw))
    }

    @Test
    fun `share url includes package id and encoded referrer`() {
        val url = MovieShareHelper.buildPlayStoreShareUrl("nh_bhoothnath_2008")
        assertTrue(url.startsWith("https://play.google.com/store/apps/details?id=com.southaction.hindimovies&referrer="))
        assertTrue(url.contains("movieId%3Dnh_bhoothnath_2008"))
        assertTrue(url.contains("utm_source%3Dshare"))
    }

    @Test
    fun `share message describes curation without channel or hosting claims`() {
        val movie = sampleMovie()
        val msg = MovieShareHelper.buildShareMessage(movie)
        assertTrue(msg.contains("\"Bhoothnath\" (2008) is on Hindi Cinema Movie Zone."))
        assertTrue(msg.contains("Watch it in Hindi on YouTube, no signup needed."))
        assertTrue(msg.contains("Get the app:"))
        assertTrue(msg.contains("https://play.google.com/store/apps/details?id=com.southaction.hindimovies"))
        assertTrue(!msg.contains("NH Studioz"))
        assertTrue(!msg.contains("Official"))
        assertTrue(!msg.contains("Free"))
        assertTrue(!msg.contains("stream"))
    }

    @Test
    fun `share subject omits Free and channel names`() {
        val movie = sampleMovie()
        val subject = MovieShareHelper.buildShareSubject(movie)
        assertEquals("\"Bhoothnath\" (2008) on Hindi Cinema Movie Zone", subject)
        assertTrue(!subject.contains("Free"))
        assertTrue(!subject.contains("NH Studioz"))
    }

    private fun sampleMovie() = Movie(
        id = "nh_bhoothnath_2008",
        title = "Bhoothnath",
        category = "😂 Bollywood Comedy Dhamaka",
        channel = "NH Studioz",
        youtubeId = "abc123",
        starring = "Amitabh Bachchan",
        year = 2008,
        duration = "2h 20m",
        rating = "7.5",
        description = "Test"
    )
}
