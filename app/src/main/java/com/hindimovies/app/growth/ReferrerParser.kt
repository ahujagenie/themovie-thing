package com.hindimovies.app.growth

import java.net.URLDecoder
import java.nio.charset.StandardCharsets

object ReferrerParser {
    private const val KEY_MOVIE_ID = "movieId"

    fun extractMovieId(rawReferrer: String?): String? {
        if (rawReferrer.isNullOrBlank()) return null

        val pairs = rawReferrer.split("&")
        for (pair in pairs) {
            val idx = pair.indexOf('=')
            if (idx <= 0) continue
            val key = decode(pair.substring(0, idx))
            if (key == KEY_MOVIE_ID) {
                val value = decode(pair.substring(idx + 1)).trim()
                if (value.isNotEmpty()) return value
            }
        }
        return null
    }

    private fun decode(value: String): String {
        return try {
            URLDecoder.decode(value, StandardCharsets.UTF_8.name())
        } catch (_: IllegalArgumentException) {
            value
        }
    }
}
