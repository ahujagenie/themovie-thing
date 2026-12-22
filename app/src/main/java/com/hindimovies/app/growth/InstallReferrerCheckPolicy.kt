package com.hindimovies.app.growth

/**
 * Decides when an Install Referrer lookup is finished versus worth retrying.
 *
 * Response codes match [com.android.installreferrer.api.InstallReferrerClient.InstallReferrerResponse]:
 * OK = 0, SERVICE_UNAVAILABLE = 1, FEATURE_NOT_SUPPORTED = 2, DEVELOPER_ERROR = 3.
 */
object InstallReferrerCheckPolicy {
    const val RESPONSE_OK = 0
    const val RESPONSE_SERVICE_UNAVAILABLE = 1
    const val RESPONSE_FEATURE_NOT_SUPPORTED = 2
    const val RESPONSE_DEVELOPER_ERROR = 3
    const val MAX_TRANSIENT_ATTEMPTS = 5

    fun isDefinitiveResponse(responseCode: Int): Boolean {
        return responseCode == RESPONSE_OK ||
            responseCode == RESPONSE_FEATURE_NOT_SUPPORTED ||
            responseCode == RESPONSE_DEVELOPER_ERROR
    }

    fun shouldMarkChecked(
        definitiveResult: Boolean,
        transientAttempts: Int
    ): Boolean {
        return definitiveResult || transientAttempts >= MAX_TRANSIENT_ATTEMPTS
    }
}
