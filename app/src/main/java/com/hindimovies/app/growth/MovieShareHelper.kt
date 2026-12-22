package com.hindimovies.app.growth

import android.content.Context
import android.content.Intent
import com.hindimovies.app.data.model.Movie
import java.net.URLEncoder
import java.nio.charset.StandardCharsets

object MovieShareHelper {
    private const val PLAY_STORE_PACKAGE = "com.southaction.hindimovies"
    private const val APP_NAME = "Hindi Cinema Movie Zone"

    fun buildPlayStoreShareUrl(movieId: String): String {
        val encodedMovieId = URLEncoder.encode(movieId, StandardCharsets.UTF_8.name())
        val rawReferrer = "utm_source=share&utm_medium=app&utm_content=$encodedMovieId&movieId=$encodedMovieId"
        val encodedReferrer = URLEncoder.encode(rawReferrer, StandardCharsets.UTF_8.name())
        return "https://play.google.com/store/apps/details?id=$PLAY_STORE_PACKAGE&referrer=$encodedReferrer"
    }

    fun buildShareSubject(movie: Movie): String {
        return "\"${movie.title}\" (${movie.year}) on $APP_NAME"
    }

    fun buildShareMessage(movie: Movie): String {
        val shareUrl = buildPlayStoreShareUrl(movie.id)
        return buildString {
            append("\"${movie.title}\" (${movie.year}) is on $APP_NAME. ")
            append("Watch it in Hindi on YouTube, no signup needed.\n\n")
            append("Get the app:\n")
            append(shareUrl)
        }
    }

    fun shareMovie(context: Context, movie: Movie) {
        val sendIntent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_SUBJECT, buildShareSubject(movie))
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
