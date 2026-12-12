package com.hindimovies.app.review

import android.app.Activity
import android.content.Context
import android.util.Log
import com.google.android.play.core.ktx.launchReview
import com.google.android.play.core.ktx.requestReview
import com.google.android.play.core.review.ReviewManagerFactory
import java.lang.ref.WeakReference
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * Play's [ReviewManager] flow. The activity is a weak reference updated by
 * the navigation host, so this object can live on the application without
 * pinning an activity.
 *
 * Any failure — missing Play Services, a sideload, an emulator, quota, or a
 * destroyed activity — is ignored. The API does not say whether the sheet
 * was shown or whether the user rated, and the app does not ask.
 */
class PlayReviewFlowLauncher(
    context: Context,
) : ReviewFlowLauncher {

    private val appContext = context.applicationContext
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    @Volatile
    private var activityRef: WeakReference<Activity>? = null

    fun attach(activity: Activity) {
        activityRef = WeakReference(activity)
    }

    fun detach(activity: Activity) {
        if (activityRef?.get() === activity) {
            activityRef = null
        }
    }

    override fun launch(): Boolean {
        val activity = activityRef?.get() ?: return false
        if (activity.isFinishing || activity.isDestroyed) return false
        // Post so the sheet is requested after the player destination has
        // left the frame, not on top of the video.
        val decor = activity.window?.decorView
        if (decor != null) {
            decor.post { startFlow(activity) }
        } else {
            startFlow(activity)
        }
        return true
    }

    private fun startFlow(activity: Activity) {
        if (activity.isFinishing || activity.isDestroyed) return
        scope.launch {
            try {
                if (activity.isFinishing || activity.isDestroyed) return@launch
                val manager = ReviewManagerFactory.create(appContext)
                val reviewInfo = manager.requestReview()
                if (activity.isFinishing || activity.isDestroyed) return@launch
                manager.launchReview(activity, reviewInfo)
            } catch (t: Throwable) {
                Log.d(TAG, "Play review flow unavailable; ignoring", t)
            }
        }
    }

    private companion object {
        const val TAG = "InAppReview"
    }
}
