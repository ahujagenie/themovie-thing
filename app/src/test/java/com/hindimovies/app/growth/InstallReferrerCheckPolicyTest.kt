package com.hindimovies.app.growth

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class InstallReferrerCheckPolicyTest {

    @Test
    fun `ok feature missing and developer error are definitive`() {
        assertTrue(InstallReferrerCheckPolicy.isDefinitiveResponse(InstallReferrerCheckPolicy.RESPONSE_OK))
        assertTrue(
            InstallReferrerCheckPolicy.isDefinitiveResponse(
                InstallReferrerCheckPolicy.RESPONSE_FEATURE_NOT_SUPPORTED
            )
        )
        assertTrue(
            InstallReferrerCheckPolicy.isDefinitiveResponse(
                InstallReferrerCheckPolicy.RESPONSE_DEVELOPER_ERROR
            )
        )
    }

    @Test
    fun `service unavailable is transient`() {
        assertFalse(
            InstallReferrerCheckPolicy.isDefinitiveResponse(
                InstallReferrerCheckPolicy.RESPONSE_SERVICE_UNAVAILABLE
            )
        )
    }

    @Test
    fun `transient failures retry until the attempt bound`() {
        assertFalse(
            InstallReferrerCheckPolicy.shouldMarkChecked(
                definitiveResult = false,
                transientAttempts = InstallReferrerCheckPolicy.MAX_TRANSIENT_ATTEMPTS - 1
            )
        )
        assertTrue(
            InstallReferrerCheckPolicy.shouldMarkChecked(
                definitiveResult = false,
                transientAttempts = InstallReferrerCheckPolicy.MAX_TRANSIENT_ATTEMPTS
            )
        )
        assertTrue(
            InstallReferrerCheckPolicy.shouldMarkChecked(
                definitiveResult = true,
                transientAttempts = 1
            )
        )
    }
}
