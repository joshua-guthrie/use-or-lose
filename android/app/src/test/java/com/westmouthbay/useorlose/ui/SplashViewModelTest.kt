package com.westmouthbay.useorlose.ui

import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * I103: the splash auto-dismiss timer counts foreground time only, starts
 * once the policy is configured, pauses across backgrounding, and never
 * restarts after dismissal. The constructor seams (scope, sleeper, fake
 * clock) keep the tests free of real time and the Android main looper.
 */
class SplashViewModelTest {

    private var nowMillis = 0L
    private val sleptFor = mutableListOf<Long>()
    private var release: CompletableDeferred<Unit>? = null
    private lateinit var scope: CoroutineScope

    /**
     * [blocking] gates the sleeper so a started timer stays in flight until
     * the test pauses or dismisses; otherwise the sleeper returns at once
     * and the timer fires synchronously on the unconfined dispatcher.
     */
    private fun viewModel(blocking: Boolean = true): SplashViewModel {
        nowMillis = 0L
        sleptFor.clear()
        release = if (blocking) CompletableDeferred() else null
        scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        return SplashViewModel(
            scope = scope,
            sleeper = { millis ->
                sleptFor += millis
                release?.await()
            },
            elapsedRealtimeMillis = { nowMillis },
        )
    }

    @Test
    fun startsVisibleAndDismissSticks() {
        val vm = viewModel()
        assertTrue(vm.visible.value)
        vm.dismiss()
        assertFalse(vm.visible.value)
        vm.dismiss()
        assertFalse(vm.visible.value)
        scope.cancel()
    }

    @Test
    fun autoDismissFiresAfterTheFullTimeout() {
        val vm = viewModel(blocking = false)
        vm.configureAutoDismiss(enabled = true, timeoutMillis = 3_000)
        vm.onResumed()
        assertEquals(listOf(3_000L), sleptFor)
        assertFalse(vm.visible.value)
        scope.cancel()
    }

    @Test
    fun dismissCancelsAPendingTimer() {
        val vm = viewModel()
        vm.configureAutoDismiss(enabled = true, timeoutMillis = 3_000)
        vm.onResumed()
        assertEquals(listOf(3_000L), sleptFor)
        vm.dismiss()
        assertFalse(vm.visible.value)
        scope.cancel()
    }

    @Test
    fun backgroundingPausesAndAccumulatesForegroundTime() {
        val vm = viewModel()
        vm.configureAutoDismiss(enabled = true, timeoutMillis = 3_000)

        vm.onResumed()
        assertEquals(listOf(3_000L), sleptFor)
        nowMillis = 1_000
        vm.onPaused()

        // Resuming restarts with the time that was left.
        vm.onResumed()
        assertEquals(listOf(3_000L, 2_000L), sleptFor)
        nowMillis = 3_000
        vm.onPaused()

        // No foreground time left: the next resume dismisses immediately.
        vm.onResumed()
        assertFalse(vm.visible.value)
        scope.cancel()
    }

    @Test
    fun resumeBeforeConfigurationStartsTheTimerOnceConfigured() {
        val vm = viewModel()
        vm.onResumed()
        assertEquals(emptyList<Long>(), sleptFor)
        vm.configureAutoDismiss(enabled = true, timeoutMillis = 3_000)
        assertEquals(listOf(3_000L), sleptFor)
        scope.cancel()
    }

    @Test
    fun disabledAutoDismissNeverFires() {
        val vm = viewModel()
        vm.configureAutoDismiss(enabled = false, timeoutMillis = 3_000)
        vm.onResumed()
        vm.onPaused()
        vm.onResumed()
        assertEquals(emptyList<Long>(), sleptFor)
        assertTrue(vm.visible.value)
        scope.cancel()
    }

    @Test
    fun firstConfigurationWins() {
        val vm = viewModel()
        vm.configureAutoDismiss(enabled = true, timeoutMillis = 1_000)
        vm.configureAutoDismiss(enabled = false, timeoutMillis = 999)
        vm.onResumed()
        assertEquals(listOf(1_000L), sleptFor)
        scope.cancel()
    }

    @Test
    fun dismissedSplashIgnoresLaterResumes() {
        val vm = viewModel(blocking = false)
        vm.configureAutoDismiss(enabled = true, timeoutMillis = 3_000)
        vm.onResumed()
        assertFalse(vm.visible.value)
        vm.onPaused()
        vm.onResumed()
        assertEquals(listOf(3_000L), sleptFor)
        assertFalse(vm.visible.value)
        scope.cancel()
    }

    @Test
    fun nonPositiveTimeoutStillDismisses() {
        val vm = viewModel(blocking = false)
        vm.configureAutoDismiss(enabled = true, timeoutMillis = 0)
        vm.onResumed()
        assertEquals(listOf(1L), sleptFor)
        assertFalse(vm.visible.value)
        scope.cancel()
    }

    @Test
    fun openLicenseStopsAPendingTimerAndKeepsTheSplashVisible() {
        val vm = viewModel()
        vm.configureAutoDismiss(enabled = true, timeoutMillis = 3_000)
        vm.onResumed()
        assertEquals(listOf(3_000L), sleptFor)

        vm.openLicense()
        assertTrue(vm.licenseVisible.value)
        assertTrue(vm.visible.value)

        // Background/resume cycles while the license is on screen must not
        // start a new countdown.
        nowMillis = 1_000
        vm.onPaused()
        vm.onResumed()
        assertEquals(listOf(3_000L), sleptFor)
        assertTrue(vm.visible.value)

        // The overlay's OK is a plain dismissal into the app.
        vm.dismiss()
        assertFalse(vm.visible.value)
        scope.cancel()
    }

    @Test
    fun openLicenseAfterDismissalIsIgnored() {
        val vm = viewModel(blocking = false)
        vm.configureAutoDismiss(enabled = true, timeoutMillis = 3_000)
        vm.onResumed()
        assertFalse(vm.visible.value)

        vm.openLicense()
        assertFalse(vm.licenseVisible.value)
        assertFalse(vm.visible.value)
        scope.cancel()
    }

    @Test
    fun openLicenseBeforeConfigurationHoldsAgainstTheTimer() {
        val vm = viewModel(blocking = false)
        vm.openLicense()
        assertTrue(vm.licenseVisible.value)
        assertTrue(vm.visible.value)

        // Even a later configuration must not start a countdown while the
        // license is on screen (the gate in maybeStartTimer wins).
        vm.configureAutoDismiss(enabled = true, timeoutMillis = 3_000)
        vm.onResumed()
        assertEquals(emptyList<Long>(), sleptFor)
        assertTrue(vm.visible.value)
        scope.cancel()
    }

    @Test
    fun openDisclaimerStopsAPendingTimerAndKeepsTheSplashVisible() {
        val vm = viewModel()
        vm.configureAutoDismiss(enabled = true, timeoutMillis = 3_000)
        vm.onResumed()
        assertEquals(listOf(3_000L), sleptFor)

        vm.openDisclaimer()
        assertTrue(vm.disclaimerVisible.value)
        assertTrue(vm.visible.value)

        // Background/resume cycles while the disclaimer is on screen must
        // not start a new countdown.
        nowMillis = 1_000
        vm.onPaused()
        vm.onResumed()
        assertEquals(listOf(3_000L), sleptFor)
        assertTrue(vm.visible.value)

        // The overlay's OK is a plain dismissal into the app.
        vm.dismiss()
        assertFalse(vm.visible.value)
        scope.cancel()
    }

    @Test
    fun openDisclaimerAfterDismissalIsIgnored() {
        val vm = viewModel(blocking = false)
        vm.configureAutoDismiss(enabled = true, timeoutMillis = 3_000)
        vm.onResumed()
        assertFalse(vm.visible.value)

        vm.openDisclaimer()
        assertFalse(vm.disclaimerVisible.value)
        assertFalse(vm.visible.value)
        scope.cancel()
    }

    @Test
    fun openDisclaimerBeforeConfigurationHoldsAgainstTheTimer() {
        val vm = viewModel(blocking = false)
        vm.openDisclaimer()
        assertTrue(vm.disclaimerVisible.value)
        assertTrue(vm.visible.value)

        // Even a later configuration must not start a countdown while the
        // disclaimer is on screen (the gate in maybeStartTimer wins).
        vm.configureAutoDismiss(enabled = true, timeoutMillis = 3_000)
        vm.onResumed()
        assertEquals(emptyList<Long>(), sleptFor)
        assertTrue(vm.visible.value)
        scope.cancel()
    }
}
