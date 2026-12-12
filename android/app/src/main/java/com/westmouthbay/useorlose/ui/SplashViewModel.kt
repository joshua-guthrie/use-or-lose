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

    private fun maybeStartTimer() {
        if (!configured || !autoDismissEnabled || !currentlyResumed) return
        if (!_visible.value || timerJob != null) return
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
