package com.hindimovies.app.growth

import android.content.Context
import android.content.Intent
import com.hindimovies.app.data.model.Movie
import java.net.URLEncoder
import java.nio.charset.StandardCharsets

object MovieShareHelper {
    private const val PLAY_STORE_PACKAGE = "com.southaction.hindimovies"

    fun buildPlayStoreShareUrl(movieId: String): String {
        val encodedMovieId = URLEncoder.encode(movieId, StandardCharsets.UTF_8.name())
        val rawReferrer = "utm_source=share&utm_medium=app&utm_content=$encodedMovieId&movieId=$encodedMovieId"
        val encodedReferrer = URLEncoder.encode(rawReferrer, StandardCharsets.UTF_8.name())
        return "https://play.google.com/store/apps/details?id=$PLAY_STORE_PACKAGE&referrer=$encodedReferrer"
    }

    fun buildShareMessage(movie: Movie): String {
        val shareUrl = buildPlayStoreShareUrl(movie.id)
        return buildString {
            append("Watch \"${movie.title}\" (${movie.year}) full movie free in Hindi!\n")
            append("Official ${movie.channel} stream • No signup needed\n\n")
            append("Watch on Hindi Cinema Movie Zone:\n")
            append(shareUrl)
        }
    }

    fun shareMovie(context: Context, movie: Movie) {
        val sendIntent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_SUBJECT, "Watch ${movie.title} Free in Hindi")
            putExtra(Intent.EXTRA_TEXT, buildShareMessage(movie))
        }
        val chooser = Intent.createChooser(sendIntent, "Share ${movie.title}")
        try {
            context.startActivity(chooser)
        } catch (_: android.content.ActivityNotFoundException) {
            // No share target available on device
        }
    }
}
