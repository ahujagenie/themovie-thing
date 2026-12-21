package com.hindimovies.app.growth

import android.content.Context
import com.android.installreferrer.api.InstallReferrerClient
import com.android.installreferrer.api.InstallReferrerStateListener
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import kotlin.coroutines.resume

class InstallReferrerManager(private val context: Context) {

    private val prefs by lazy {
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
    }

    /**
     * Reads the Play Install Referrer once on first launch and returns a shared
     * movieId if present. Subsequent launches return null immediately.
     */
    suspend fun consumePendingMovieId(): String? = withContext(Dispatchers.IO) {
        if (prefs.getBoolean(KEY_CHECKED, false)) {
            return@withContext null
        }

        val rawReferrer = withTimeoutOrNull(REFERRER_TIMEOUT_MS) {
            fetchInstallReferrer()
        }

        prefs.edit().putBoolean(KEY_CHECKED, true).apply()
        ReferrerParser.extractMovieId(rawReferrer)
    }

    private suspend fun fetchInstallReferrer(): String? = suspendCancellableCoroutine { cont ->
        val client = try {
            InstallReferrerClient.newBuilder(context.applicationContext).build()
        } catch (_: Throwable) {
            cont.resume(null)
            return@suspendCancellableCoroutine
        }

        cont.invokeOnCancellation {
            try {
                client.endConnection()
            } catch (_: Throwable) {
            }
        }

        try {
            client.startConnection(object : InstallReferrerStateListener {
                override fun onInstallReferrerSetupFinished(responseCode: Int) {
                    val referrer = try {
                        if (responseCode == InstallReferrerClient.InstallReferrerResponse.OK) {
                            client.installReferrer?.installReferrer
                        } else {
                            null
                        }
                    } catch (_: Throwable) {
                        null
                    } finally {
                        try {
                            client.endConnection()
                        } catch (_: Throwable) {
                        }
                    }
                    if (cont.isActive) {
                        cont.resume(referrer)
                    }
                }

                override fun onInstallReferrerServiceDisconnected() {
                    if (cont.isActive) {
                        cont.resume(null)
                    }
                }
            })
        } catch (_: Throwable) {
            try {
                client.endConnection()
            } catch (_: Throwable) {
            }
            if (cont.isActive) {
                cont.resume(null)
            }
        }
    }

    private companion object {
        const val PREFS_NAME = "growth_prefs"
        const val KEY_CHECKED = "install_referrer_checked"
        const val REFERRER_TIMEOUT_MS = 2500L
    }
}
