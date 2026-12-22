package com.hindimovies.app.growth

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.ContextCompat
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import java.util.concurrent.TimeUnit

object NewMoviesNotificationManager {
    const val CHANNEL_ID = "new_movies_weekly"
    const val EXTRA_MOVIE_ID = "extra_notification_movie_id"
    const val NOTIFICATION_ID = 1001

    private const val PREFS_NAME = "notification_prefs"
    private const val KEY_ENABLED = "new_movies_enabled"
    private const val KEY_LAST_IDS = "last_new_this_week_ids"
    private const val KEY_LAST_NOTIFIED_AT = "last_new_movies_notified_at"
    private const val UNIQUE_WORK_NAME = "new_movies_weekly_check"

    fun ensureChannel(context: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                "New Movies & Weekly Drops",
                NotificationManager.IMPORTANCE_DEFAULT
            ).apply {
                description = "Alerts when new verified Hindi movies are added to New This Week"
            }
            val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager
            manager?.createNotificationChannel(channel)
        }
    }

    fun hasNotificationPermission(context: Context): Boolean {
        return Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
            ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED
    }

    fun isEnabled(context: Context): Boolean {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        return prefs.getBoolean(KEY_ENABLED, false) && hasNotificationPermission(context)
    }

    fun enable(context: Context, baselineMovieIds: List<String> = emptyList()) {
        val appContext = context.applicationContext
        ensureChannel(appContext)
        val prefs = appContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val editor = prefs.edit().putBoolean(KEY_ENABLED, true)
        if (prefs.getString(KEY_LAST_IDS, null).isNullOrBlank() && baselineMovieIds.isNotEmpty()) {
            editor.putString(KEY_LAST_IDS, baselineMovieIds.joinToString(","))
        }
        editor.apply()
        scheduleWorker(appContext)
    }

    fun disable(context: Context) {
        val appContext = context.applicationContext
        appContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putBoolean(KEY_ENABLED, false)
            .apply()
        WorkManager.getInstance(appContext).cancelUniqueWork(UNIQUE_WORK_NAME)
    }

    fun syncOnAppStart(context: Context) {
        val appContext = context.applicationContext
        ensureChannel(appContext)
        if (isEnabled(appContext)) {
            scheduleWorker(appContext)
        }
    }

    fun getLastSeenIds(context: Context): List<String> {
        val raw = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getString(KEY_LAST_IDS, null)
            .orEmpty()
        if (raw.isBlank()) return emptyList()
        return raw.split(",").map { it.trim() }.filter { it.isNotEmpty() }
    }

    fun saveLastSeenIds(context: Context, ids: List<String>) {
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_LAST_IDS, ids.joinToString(","))
            .apply()
    }

    fun getLastNotifiedAtEpochMs(context: Context): Long {
        return context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getLong(KEY_LAST_NOTIFIED_AT, 0L)
    }

    fun saveLastNotifiedAtEpochMs(context: Context, epochMs: Long) {
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putLong(KEY_LAST_NOTIFIED_AT, epochMs)
            .apply()
    }

    private fun scheduleWorker(context: Context) {
        val constraints = Constraints.Builder()
            .setRequiredNetworkType(NetworkType.CONNECTED)
            .build()

        val request = PeriodicWorkRequestBuilder<NewMoviesWorker>(
            NewMoviesCadence.CHECK_INTERVAL_DAYS,
            TimeUnit.DAYS
        )
            .setConstraints(constraints)
            .build()

        // UPDATE migrates installs that already have the previous daily unique work.
        WorkManager.getInstance(context).enqueueUniquePeriodicWork(
            UNIQUE_WORK_NAME,
            ExistingPeriodicWorkPolicy.UPDATE,
            request
        )
    }
}
