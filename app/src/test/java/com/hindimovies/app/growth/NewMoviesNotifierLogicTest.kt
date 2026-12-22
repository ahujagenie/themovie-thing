package com.hindimovies.app.growth

import com.hindimovies.app.data.model.CatalogConfig
import com.hindimovies.app.data.model.Movie
import com.hindimovies.app.data.model.MovieCatalog
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class NewMoviesNotifierLogicTest {

    private fun movie(id: String, title: String, channel: String = "Goldmines") = Movie(
        id = id,
        title = title,
        category = "🔥 South Action (Hindi Dubbed)",
        channel = channel,
        youtubeId = "yt_$id",
        starring = "Actor",
        year = 2023,
        duration = "2h 15m",
        rating = "7.8",
        description = "Test"
    )

    @Test
    fun `first baseline sync records ids without emitting alert`() {
        val catalog = MovieCatalog(
            config = CatalogConfig(newThisWeekIds = listOf("m1", "m2")),
            movies = listOf(movie("m1", "One"), movie("m2", "Two"))
        )

        val result = NewMoviesNotifierLogic.evaluate(emptyList(), catalog)
        assertNull(result.alert)
        assertEquals(listOf("m1", "m2"), result.updatedIds)
    }

    @Test
    fun `no alert when newThisWeekIds is unchanged`() {
        val catalog = MovieCatalog(
            config = CatalogConfig(newThisWeekIds = listOf("m1", "m2")),
            movies = listOf(movie("m1", "One"), movie("m2", "Two"))
        )

        val result = NewMoviesNotifierLogic.evaluate(listOf("m1", "m2"), catalog)
        assertNull(result.alert)
        assertEquals(listOf("m1", "m2"), result.updatedIds)
    }

    @Test
    fun `single new movie produces focused alert`() {
        val catalog = MovieCatalog(
            config = CatalogConfig(newThisWeekIds = listOf("m3", "m1", "m2")),
            movies = listOf(
                movie("m1", "One"),
                movie("m2", "Two"),
                movie("m3", "Vikram", "RKD Studios")
            )
        )

        val result = NewMoviesNotifierLogic.evaluate(listOf("m1", "m2"), catalog)
        val alert = result.alert!!
        assertEquals("New This Week: Vikram", alert.title)
        assertTrue(alert.body.contains("RKD Studios"))
        assertEquals("m3", alert.leadMovieId)
        assertEquals(listOf("m3", "m1", "m2"), result.updatedIds)
    }

    @Test
    fun `multiple new movies show count and lead with first new title`() {
        val catalog = MovieCatalog(
            config = CatalogConfig(newThisWeekIds = listOf("m3", "m4", "m1")),
            movies = listOf(
                movie("m1", "One"),
                movie("m3", "Vikram"),
                movie("m4", "KGF")
            )
        )

        val result = NewMoviesNotifierLogic.evaluate(listOf("m1"), catalog)
        val alert = result.alert!!
        assertEquals("New This Week: Vikram + 1 more", alert.title)
        assertEquals("m3", alert.leadMovieId)
    }
}
