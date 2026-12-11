package com.hindimovies.app.data.model

import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class MovieRecommendationsTest {

    private val south = "🔥 South Action (Hindi Dubbed)"
    private val comedy = "😂 Bollywood Comedy Dhamaka"
    private val family = "❤️ Family & Evergreen Romance"

    @Test
    fun rankExcludesTheCurrentMovieAndCapsTheRow() {
        val seed = movie("seed", south, "Allu Arjun", 2017, "8.5")
        val catalog = listOf(seed) + (1..20).map { index ->
            movie("m$index", south, "Someone Else", 2016, "7.0")
        }

        val ranked = MovieRecommendations.rank(seed, catalog)

        assertEquals(MovieRecommendations.DEFAULT_LIMIT, ranked.size)
        assertFalse(ranked.any { it.id == seed.id })
        assertEquals(ranked.size, ranked.map { it.id }.distinct().size)
    }

    @Test
    fun sameCategoryOutranksAnUnrelatedTitle() {
        val seed = movie("seed", south, "Allu Arjun", 2017, "8.5", "Goldmines")
        val sameCategory = movie("same", south, "Other Lead", 2016, "8.0", "Goldmines")
        val unrelated = movie("other", comedy, "Other Lead", 1975, "5.0", "Rajshri")

        val ranked = MovieRecommendations.rank(seed, listOf(unrelated, seed, sameCategory))

        assertEquals("same", ranked.first().id)
        assertTrue(ranked.indexOfFirst { it.id == "same" } < ranked.indexOfFirst { it.id == "other" })
    }

    @Test
    fun sharedLeadOutranksASameCategoryStranger() {
        val seed = movie("seed", south, "Allu Arjun, Pooja Hegde", 2017, "8.5", "Goldmines")
        val stranger = movie("stranger", south, "Someone Else", 1990, "5.0", "RKD Studios")
        val sameLead = movie("lead", comedy, "Allu Arjun", 2017, "8.4", "Shemaroo")

        val ranked = MovieRecommendations.rank(seed, listOf(stranger, sameLead, seed))

        assertEquals(listOf("lead", "stranger"), ranked.map { it.id })
    }

    @Test
    fun castOverlapMatchesFullNamesSplitOnCommaAndAnd() {
        val seed = movie("seed", family, "Amitabh Bachchan and Jaya Bachchan", 1975, "8.0")
        val match = movie("match", comedy, "Amitabh Bachchan, Neetu Singh", 1977, "7.5")
        val miss = movie("miss", comedy, "Neetu Singh", 1977, "7.5")

        val ranked = MovieRecommendations.rank(seed, listOf(miss, match, seed), limit = 2)

        assertEquals("match", ranked.first().id)
    }

    @Test
    fun fillsTheRowWhenNothingSharesASignal() {
        val seed = movie("seed", "Unique Category", "", 1800, "99.0", channel = "Seed Channel")
        val others = (1..10).map { index ->
            movie(
                "m$index",
                "Category $index",
                "",
                2020,
                "${10 - index}.0",
                channel = "Channel $index"
            )
        }

        val ranked = MovieRecommendations.rank(seed, listOf(seed) + others)

        assertEquals(MovieRecommendations.DEFAULT_LIMIT, ranked.size)
        assertFalse(ranked.any { it.id == "seed" })
        assertEquals("m1", ranked.first().id)
    }

    @Test
    fun newThisWeekKeepsConfigOrderAndSkipsUnknownOrDuplicateIds() {
        val catalog = MovieCatalog(
            config = CatalogConfig(
                newThisWeekIds = listOf("b", "missing", "a", "b", "c")
            ),
            movies = listOf(
                movie("a", south, "A", 2020, "7.0"),
                movie("b", south, "B", 2021, "7.0"),
                movie("c", comedy, "C", 2022, "7.0")
            )
        )

        val resolved = NewThisWeek.resolve(catalog)

        assertEquals(listOf("b", "a", "c"), resolved.map { it.id })
    }

    @Test
    fun newThisWeekIsEmptyWhenTheKeyIsAbsent() {
        val catalog = MovieCatalog(
            movies = listOf(movie("a", south, "A", 2020, "7.0"))
        )

        assertTrue(NewThisWeek.resolve(catalog).isEmpty())
    }

    @Test
    fun parserAcceptsTheNewKeyAndIgnoresUnknownKeys() {
        val json = Json {
            ignoreUnknownKeys = true
            isLenient = true
        }
        val withKey = json.decodeFromString<MovieCatalog>(
            """
            {
              "config": {
                "newThisWeekIds": ["rkd_zebra_2024"],
                "someFutureKey": true
              },
              "movies": []
            }
            """.trimIndent()
        )
        val withoutKey = json.decodeFromString<MovieCatalog>(
            """{"config": {}, "movies": []}"""
        )

        assertEquals(listOf("rkd_zebra_2024"), withKey.config.newThisWeekIds)
        assertTrue(withoutKey.config.newThisWeekIds.isEmpty())
    }

    @Test
    fun shippedCatalogRowResolvesToExistingMovies() {
        val file = listOf(
            File("src/main/assets/movies.json"),
            File("app/src/main/assets/movies.json")
        ).first { it.exists() }
        val json = Json { ignoreUnknownKeys = true; isLenient = true }
        val catalog = json.decodeFromString<MovieCatalog>(file.readText())

        val resolved = NewThisWeek.resolve(catalog)

        assertTrue(resolved.size in 8..12)
        assertEquals(catalog.config.newThisWeekIds.distinct(), resolved.map { it.id })
        assertEquals(
            catalog.config.newThisWeekIds.size,
            catalog.config.newThisWeekIds.toSet().size
        )
    }

    private fun movie(
        id: String,
        category: String,
        starring: String,
        year: Int,
        rating: String,
        channel: String = "Goldmines"
    ) = Movie(
        id = id,
        title = id,
        category = category,
        channel = channel,
        youtubeId = "yt-$id",
        starring = starring,
        year = year,
        duration = "2h 0m",
        rating = rating,
        description = "Test synopsis"
    )
}
