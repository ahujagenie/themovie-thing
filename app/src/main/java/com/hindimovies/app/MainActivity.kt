package com.hindimovies.app

import android.content.Intent
import android.content.pm.ActivityInfo
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import com.hindimovies.app.growth.NewMoviesNotificationManager
import com.hindimovies.app.ui.navigation.AppNavigation
import com.hindimovies.app.ui.screens.splash.SplashScreen
import com.hindimovies.app.ui.theme.HindiMoviesTheme

class MainActivity : ComponentActivity() {
    private var pendingNotificationMovieId by mutableStateOf<String?>(null)
    private var notificationMovieConsumed = false

    override fun onCreate(savedInstanceState: Bundle?) {
        setTheme(R.style.Theme_HindiMovies)
        super.onCreate(savedInstanceState)
        notificationMovieConsumed = savedInstanceState?.getBoolean(KEY_NOTIFICATION_CONSUMED) == true
        pendingNotificationMovieId = if (notificationMovieConsumed) {
            null
        } else {
            extractNotificationMovieId(intent)
        }
        try {
            requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
        } catch (_: Exception) { }
        enableEdgeToEdge()
        setContent {
            HindiMoviesTheme {
                var showSplash by rememberSaveable { mutableStateOf(pendingNotificationMovieId == null) }

                AnimatedContent(
                    targetState = showSplash,
                    transitionSpec = {
                        fadeIn(animationSpec = tween(250)) togetherWith
                                fadeOut(animationSpec = tween(250))
                    },
                    label = "SplashToHomeTransition"
                ) { isSplash ->
                    if (isSplash) {
                        SplashScreen(onSplashFinished = { showSplash = false })
                    } else {
                        AppNavigation(
                            notificationMovieId = pendingNotificationMovieId,
                            onNotificationMovieConsumed = { consumeNotificationMovieId() }
                        )
                    }
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        extractNotificationMovieId(intent)?.let { movieId ->
            notificationMovieConsumed = false
            pendingNotificationMovieId = movieId
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putBoolean(KEY_NOTIFICATION_CONSUMED, notificationMovieConsumed)
    }

    private fun consumeNotificationMovieId() {
        pendingNotificationMovieId = null
        notificationMovieConsumed = true
        intent?.removeExtra(NewMoviesNotificationManager.EXTRA_MOVIE_ID)
        intent?.let { setIntent(it) }
    }

    private fun extractNotificationMovieId(intent: Intent?): String? {
        return intent?.getStringExtra(NewMoviesNotificationManager.EXTRA_MOVIE_ID)
            ?.takeIf { it.isNotBlank() }
    }

    private companion object {
        const val KEY_NOTIFICATION_CONSUMED = "notification_movie_consumed"
    }
}
