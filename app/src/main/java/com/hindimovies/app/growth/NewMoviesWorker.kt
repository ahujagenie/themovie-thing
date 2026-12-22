package com.hindimovies.app.growth

import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import com.hindimovies.app.MainActivity
import com.hindimovies.app.MoviesApplication
import com.hindimovies.app.R

class NewMoviesWorker(
    appContext: Context,
    params: WorkerParameters
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        if (!NewMoviesNotificationManager.isEnabled(applicationContext)) {
            return Result.success()
        }

        val app = applicationContext as? MoviesApplication ?: return Result.success()
        val freshCatalog = app.movieRepository.syncRemoteCatalog() ?: return Result.retry()

        val previousIds = NewMoviesNotificationManager.getLastSeenIds(applicationContext)
        val evaluation = NewMoviesNotifierLogic.evaluate(previousIds, freshCatalog)
        NewMoviesNotificationManager.saveLastSeenIds(applicationContext, evaluation.updatedIds)

        val alert = evaluation.alert ?: return Result.success()
        postNotification(alert)
        return Result.success()
    }

    private fun postNotification(alert: NewMoviesAlert) {
        if (!NewMoviesNotificationManager.hasNotificationPermission(applicationContext)) return
        NewMoviesNotificationManager.ensureChannel(applicationContext)

        val tapIntent = Intent(applicationContext, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra(NewMoviesNotificationManager.EXTRA_MOVIE_ID, alert.leadMovieId)
        }
        val pendingIntent = PendingIntent.getActivity(
            applicationContext,
            NewMoviesNotificationManager.NOTIFICATION_ID,
            tapIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val notification = NotificationCompat.Builder(
            applicationContext,
            NewMoviesNotificationManager.CHANNEL_ID
        )
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentTitle(alert.title)
            .setContentText(alert.body)
            .setPriority(NotificationCompat.PRIORITY_DEFAULT)
            .setContentIntent(pendingIntent)
            .setAutoCancel(true)
            .build()

        val manager = applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager
        manager?.notify(NewMoviesNotificationManager.NOTIFICATION_ID, notification)
    }
}
