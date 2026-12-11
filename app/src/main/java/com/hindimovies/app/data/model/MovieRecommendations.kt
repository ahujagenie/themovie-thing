package com.hindimovies.app.data.model

import kotlin.math.abs

/**
 * On-device "More Like This" ranking.
 *
 * Uses only fields already on [Movie] (category, starring, year, rating, channel).
 * No catalog schema change: older installs keep working, and a movie with no
 * strong neighbor still gets a filled row from the rest of the catalog.
 */
object MovieRecommendations {

    const val DEFAULT_LIMIT = 8

    private const val CATEGORY_SCORE = 50
    private const val CAST_OVERLAP_SCORE = 30
    private const val SAME_CHANNEL_SCORE = 8

    private val CAST_SPLIT = Regex("\\s*(?:,|&|\\band\\b)\\s*", RegexOption.IGNORE_CASE)

    private val GENERIC_CAST = setOf(
        "various", "cast", "others", "other", "n/a", "na", "unknown", "artist", "artists"
    )

    fun rank(movie: Movie, catalog: List<Movie>, limit: Int = DEFAULT_LIMIT): List<Movie> {
        if (limit <= 0) return emptyList()
        val candidates = catalog.filter { it.id != movie.id }
        if (candidates.isEmpty()) return emptyList()

        val seedCast = castTokens(movie.starring)
        val seedRating = movie.rating.toFloatOrNull()

        return candidates
            .map { other -> other to score(movie, other, seedCast, seedRating) }
            .sortedWith(
                compareByDescending<Pair<Movie, Int>> { it.second }
                    .thenByDescending { it.first.rating.toFloatOrNull() ?: 0f }
                    .thenBy { abs(it.first.year - movie.year) }
                    .thenBy { it.first.id }
            )
            .take(limit)
            .map { it.first }
    }

    private fun score(
        seed: Movie,
        other: Movie,
        seedCast: Set<String>,
        seedRating: Float?
    ): Int {
        var score = 0
        if (other.category == seed.category) score += CATEGORY_SCORE

        val overlap = castTokens(other.starring).intersect(seedCast).size
        score += overlap * CAST_OVERLAP_SCORE

        val yearDelta = abs(other.year - seed.year)
        score += when {
            yearDelta <= 2 -> 20
            yearDelta <= 5 -> 12
            yearDelta <= 10 -> 6
            else -> 0
        }

        val otherRating = other.rating.toFloatOrNull()
        if (seedRating != null && otherRating != null) {
            val ratingDelta = abs(otherRating - seedRating)
            score += when {
                ratingDelta <= 0.3f -> 10
                ratingDelta <= 0.8f -> 6
                ratingDelta <= 1.5f -> 2
                else -> 0
            }
        }

        if (other.channel.equals(seed.channel, ignoreCase = true)) {
            score += SAME_CHANNEL_SCORE
        }
        return score
    }

    private fun castTokens(starring: String): Set<String> {
        if (starring.isBlank()) return emptySet()
        return starring.split(CAST_SPLIT)
            .map { it.trim().lowercase() }
            .filter { it.length >= 3 && it !in GENERIC_CAST }
            .toSet()
    }
}

/**
 * Resolves [CatalogConfig.newThisWeekIds] against the catalog.
 *
 * Order is the config order. Unknown and duplicate ids are dropped.
 * An absent or empty list resolves to empty so the Home row can hide itself.
 */
object NewThisWeek {

    const val MAX_COUNT = 12

    fun resolve(catalog: MovieCatalog, limit: Int = MAX_COUNT): List<Movie> {
        if (limit <= 0) return emptyList()
        val ids = catalog.config.newThisWeekIds
        if (ids.isEmpty() || catalog.movies.isEmpty()) return emptyList()
        val byId = catalog.movies.associateBy { it.id }
        val seen = HashSet<String>()
        val result = ArrayList<Movie>(minOf(limit, ids.size))
        for (id in ids) {
            if (result.size >= limit) break
            if (!seen.add(id)) continue
            val movie = byId[id] ?: continue
            result.add(movie)
        }
        return result
    }
}
