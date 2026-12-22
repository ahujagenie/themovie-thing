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
     * Reads the Play Install Referrer once a definitive result is available
     * and returns a shared movieId if present. Transient failures (timeout,
     * SERVICE_UNAVAILABLE, disconnect) leave the check unmarked so a later
     * launch can retry, up to [InstallReferrerCheckPolicy.MAX_TRANSIENT_ATTEMPTS].
     */
    suspend fun consumePendingMovieId(): String? = withContext(Dispatchers.IO) {
        if (prefs.getBoolean(KEY_CHECKED, false)) {
            return@withContext null
        }

        val fetchResult = withTimeoutOrNull(REFERRER_TIMEOUT_MS) {
            fetchInstallReferrer()
        } ?: ReferrerFetchResult.TransientFailure

        val attempts = prefs.getInt(KEY_TRANSIENT_ATTEMPTS, 0)
        when (fetchResult) {
            is ReferrerFetchResult.Definitive -> {
                prefs.edit()
                    .putBoolean(KEY_CHECKED, true)
                    .putInt(KEY_TRANSIENT_ATTEMPTS, 0)
                    .apply()
                ReferrerParser.extractMovieId(fetchResult.rawReferrer)
            }
            ReferrerFetchResult.TransientFailure -> {
                val nextAttempts = attempts + 1
                val editor = prefs.edit().putInt(KEY_TRANSIENT_ATTEMPTS, nextAttempts)
                if (InstallReferrerCheckPolicy.shouldMarkChecked(
                        definitiveResult = false,
                        transientAttempts = nextAttempts
                    )
                ) {
                    editor.putBoolean(KEY_CHECKED, true)
                }
                editor.apply()
                null
            }
        }
    }

    private suspend fun fetchInstallReferrer(): ReferrerFetchResult = suspendCancellableCoroutine { cont ->
        val client = try {
            InstallReferrerClient.newBuilder(context.applicationContext).build()
        } catch (_: Throwable) {
            cont.resume(ReferrerFetchResult.TransientFailure)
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
                    val result = try {
                        if (responseCode == InstallReferrerClient.InstallReferrerResponse.OK) {
                            ReferrerFetchResult.Definitive(client.installReferrer?.installReferrer)
                        } else if (InstallReferrerCheckPolicy.isDefinitiveResponse(responseCode)) {
                            ReferrerFetchResult.Definitive(null)
                        } else {
                            ReferrerFetchResult.TransientFailure
                        }
                    } catch (_: Throwable) {
                        ReferrerFetchResult.TransientFailure
                    } finally {
                        try {
                            client.endConnection()
                        } catch (_: Throwable) {
                        }
                    }
                    if (cont.isActive) {
                        cont.resume(result)
                    }
                }

                override fun onInstallReferrerServiceDisconnected() {
                    if (cont.isActive) {
                        cont.resume(ReferrerFetchResult.TransientFailure)
                    }
                }
            })
        } catch (_: Throwable) {
            try {
                client.endConnection()
            } catch (_: Throwable) {
            }
            if (cont.isActive) {
                cont.resume(ReferrerFetchResult.TransientFailure)
            }
        }
    }

    private sealed class ReferrerFetchResult {
        data class Definitive(val rawReferrer: String?) : ReferrerFetchResult()
        data object TransientFailure : ReferrerFetchResult()
    }

    private companion object {
        const val PREFS_NAME = "growth_prefs"
        const val KEY_CHECKED = "install_referrer_checked"
        const val KEY_TRANSIENT_ATTEMPTS = "install_referrer_transient_attempts"
        const val REFERRER_TIMEOUT_MS = 2500L
    }
}
