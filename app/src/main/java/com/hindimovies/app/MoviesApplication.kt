package com.hindimovies.app

import android.app.Application
import coil.ImageLoader
import coil.ImageLoaderFactory
import coil.disk.DiskCache
import coil.memory.MemoryCache
import com.hindimovies.app.data.repository.MovieRepository
import com.hindimovies.app.review.InAppReviewController
import com.hindimovies.app.review.PlayReviewFlowLauncher
import com.hindimovies.app.review.SharedPrefsReviewPromptStore
import okhttp3.OkHttpClient

class MoviesApplication : Application(), ImageLoaderFactory {

    lateinit var movieRepository: MovieRepository
        private set

    lateinit var reviewController: InAppReviewController
        private set

    lateinit var playReviewLauncher: PlayReviewFlowLauncher
        private set

    override fun onCreate() {
        super.onCreate()
        movieRepository = MovieRepository(this)
        playReviewLauncher = PlayReviewFlowLauncher(this)
        reviewController = InAppReviewController(
            store = SharedPrefsReviewPromptStore(this),
            launcher = playReviewLauncher,
        )
        // First process start is launch 1. The review policy waits for a later
        // cold start, so a movie watched immediately after install does not ask.
        try {
            reviewController.recordLaunch()
        } catch (_: Throwable) {
        }
        try {
            com.hindimovies.app.growth.NewMoviesNotificationManager.syncOnAppStart(this)
        } catch (_: Throwable) {
        }
    }

    override fun newImageLoader(): ImageLoader {
        val okHttpClient = OkHttpClient.Builder()
            .addInterceptor { chain ->
                val request = chain.request().newBuilder()
                    .header("User-Agent", "HindiMoviesApp/1.0 (Android; native; contact@backlinks.fyi)")
                    .build()
                chain.proceed(request)
            }
            .build()

        return ImageLoader.Builder(this)
            .okHttpClient(okHttpClient)
            .memoryCache {
                MemoryCache.Builder(this)
                    .maxSizePercent(0.25)
                    .build()
            }
            .diskCache {
                DiskCache.Builder()
                    .directory(cacheDir.resolve("image_cache"))
                    .maxSizeBytes(50L * 1024 * 1024)
                    .build()
            }
            .crossfade(true)
            .build()
    }
}
