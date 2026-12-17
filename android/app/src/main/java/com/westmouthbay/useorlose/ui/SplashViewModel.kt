package com.westmouthbay.useorlose.ui

import android.os.SystemClock
import androidx.lifecycle.ViewModel
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/**
 * Activity-scoped state for the issue #103 launch splash: the visible flag
 * and the auto-dismiss timer. A cold start always begins visible; rotation
 * and resume never re-show a dismissed splash because the flag lives here,
 * not in composition.
 *
 * The timer counts foreground time only. It starts when the content is on
 * screen ([configureAutoDismiss] arrives after the first layout), pauses
 * while the app is backgrounded ([onPaused]) and resumes with the time that
 * was left ([onResumed]). OK, Back and a successful website handoff all call
 * [dismiss] immediately; touch exploration and content that needs scrolling
 * configure auto-dismiss off, so those users close the splash themselves.
 *
 * Issue #113: [openLicense] swaps the splash content for the bundled license
 * overlay. The splash stays visible underneath (no dismiss-then-replay) and
 * the countdown stops while the license is on screen; the overlay's OK or
 * Back then dismisses the splash flow into the app like any other exit.
 *
 * Issue #139: [openDisclaimer] mirrors [openLicense] for the "Additional
 * Terms of Use" overlay. The two overlays are mutually exclusive by
 * construction — the splash footer that hosts both links is only rendered
 * when neither flag is set — so the timer gate simply checks both flags.
 *
 * The constructor parameters are test seams; production uses the no-arg
 * constructor (real time, Main dispatcher).
 */
class SplashViewModel internal constructor(
    private val scope: CoroutineScope,
    private val sleeper: suspend (Long) -> Unit,
    private val elapsedRealtimeMillis: () -> Long,
) : ViewModel() {

    constructor() : this(
        scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate),
        sleeper = { delay(it) },
        elapsedRealtimeMillis = SystemClock::elapsedRealtime,
    )

    private val _visible = MutableStateFlow(true)
    val visible: StateFlow<Boolean> = _visible.asStateFlow()

    private val _licenseVisible = MutableStateFlow(false)
    val licenseVisible: StateFlow<Boolean> = _licenseVisible.asStateFlow()

    private val _disclaimerVisible = MutableStateFlow(false)
    val disclaimerVisible: StateFlow<Boolean> = _disclaimerVisible.asStateFlow()

    private var configured = false
    private var autoDismissEnabled = false
    private var remainingMillis = 0L
    private var currentlyResumed = false
    private var resumeStartedAtMillis: Long? = null
    private var timerJob: Job? = null

    /**
     * First call wins: rotation or a re-measurement cannot change the
     * auto-dismiss policy once it has been decided.
     */
    fun configureAutoDismiss(enabled: Boolean, timeoutMillis: Long) {
        if (configured) return
        configured = true
        autoDismissEnabled = enabled
        remainingMillis = timeoutMillis.coerceAtLeast(1L)
        maybeStartTimer()
    }

    fun onResumed() {
        currentlyResumed = true
        maybeStartTimer()
    }

    fun onPaused() {
        currentlyResumed = false
        val job = timerJob ?: return
        timerJob = null
        job.cancel()
        val startedAt = resumeStartedAtMillis ?: return
        resumeStartedAtMillis = null
        val elapsed = (elapsedRealtimeMillis() - startedAt).coerceAtLeast(0L)
        remainingMillis = (remainingMillis - elapsed).coerceAtLeast(0L)
    }

    /** OK, Back or a successful website handoff. */
    fun dismiss() {
        timerJob?.cancel()
        timerJob = null
        resumeStartedAtMillis = null
        _visible.value = false
    }

    /**
     * Issue #113: shows the bundled license overlay in place of the splash
     * content. The splash itself stays visible (the overlay dismisses the
     * flow later via [dismiss]), and the pending countdown is stopped so
     * the timer can never fire while the user is reading. A stale tap after
     * the splash is already gone is ignored.
     */
    fun openLicense() {
        if (!_visible.value) return
        timerJob?.cancel()
        timerJob = null
        resumeStartedAtMillis = null
        _licenseVisible.value = true
    }

    /**
     * Issue #139: shows the "Additional Terms of Use" overlay in place of
     * the splash content, mirroring [openLicense]. The splash itself stays
     * visible and the pending countdown is stopped so the timer can never
     * fire while the user is reading. A stale tap after the splash is
     * already gone is ignored.
     */
    fun openDisclaimer() {
        if (!_visible.value) return
        timerJob?.cancel()
        timerJob = null
        resumeStartedAtMillis = null
        _disclaimerVisible.value = true
    }

    private fun maybeStartTimer() {
        if (!configured || !autoDismissEnabled || !currentlyResumed) return
        if (!_visible.value || timerJob != null) return
        // Reading the license or the disclaimer pauses the countdown; the
        // overlay's OK or Back is the only way out of the splash flow from
        // there.
        if (_licenseVisible.value || _disclaimerVisible.value) return
        if (remainingMillis <= 0L) {
            dismiss()
            return
        }
        resumeStartedAtMillis = elapsedRealtimeMillis()
        timerJob = scope.launch {
            sleeper(remainingMillis)
            if (resumeStartedAtMillis != null) {
                dismiss()
            }
        }
    }

    override fun onCleared() {
        timerJob?.cancel()
        timerJob = null
        scope.cancel()
    }
}
