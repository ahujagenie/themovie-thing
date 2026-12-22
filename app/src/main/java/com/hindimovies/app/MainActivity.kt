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

    override fun onCreate(savedInstanceState: Bundle?) {
        setTheme(R.style.Theme_HindiMovies)
        super.onCreate(savedInstanceState)
        pendingNotificationMovieId = extractNotificationMovieId(intent)
        try {
            requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
        } catch (_: Exception) { }
        enableEdgeToEdge()
        setContent {
            HindiMoviesTheme {
                var showSplash by rememberSaveable { mutableStateOf(true) }

                AnimatedContent(
                    targetState = showSplash,
                    transitionSpec = {
                        fadeIn(animationSpec = tween(450)) togetherWith
                                fadeOut(animationSpec = tween(450))
                    },
                    label = "SplashToHomeTransition"
                ) { isSplash ->
                    if (isSplash) {
                        SplashScreen(onSplashFinished = { showSplash = false })
                    } else {
                        AppNavigation(
                            notificationMovieId = pendingNotificationMovieId,
                            onNotificationMovieConsumed = { pendingNotificationMovieId = null }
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
            pendingNotificationMovieId = movieId
        }
    }

    private fun extractNotificationMovieId(intent: Intent?): String? {
        return intent?.getStringExtra(NewMoviesNotificationManager.EXTRA_MOVIE_ID)
            ?.takeIf { it.isNotBlank() }
    }
}
