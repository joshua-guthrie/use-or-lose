package com.westmouthbay.useorlose.core

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.LocalDate

/**
 * Issue #126 Part A: the local-date ticker that keeps the app's captured
 * "today" fresh while it stays open overnight.
 *
 * The date is read only through the [TimeSource] seam — never
 * `LocalDate.now()` directly. While the app is foregrounded the ticker
 * checks the date once per [tickIntervalMillis]; the first check after
 * every [onResumed] runs immediately, so a midnight crossed in the
 * background is caught the moment the app returns. [onPaused] cancels the
 * loop, so nothing runs while backgrounded.
 *
 * The ticker only reports an actual change: it remembers the last date it
 * saw and calls [onDateChange] exactly when that date differs. The first
 * check of a ticker's lifetime seeds the baseline without firing, so a
 * fresh launch (whose Calendar ViewModel already captured the date at store
 * open) never triggers a redundant reload.
 *
 * The constructor seams mirror [com.westmouthbay.useorlose.ui.SplashViewModel]:
 * the scope and the interval come from the caller, the sleeper defaults to
 * a real [delay] and can be replaced with a controllable gate in tests.
 */
class TodayTicker(
    private val scope: CoroutineScope,
    private val tickIntervalMillis: Long,
    private val timeSource: TimeSource,
    private val onDateChange: (LocalDate) -> Unit,
    private val sleeper: suspend (Long) -> Unit = { millis -> delay(millis) },
) {

    private var lastSeen: LocalDate? = null
    private var tickJob: Job? = null

    /** Foreground: check immediately, then start the hourly loop. */
    fun onResumed() {
        checkNow()
        startLoop()
    }

    /** Background: cancel the loop. [onResumed] re-checks immediately. */
    fun onPaused() {
        tickJob?.cancel()
        tickJob = null
    }

    /** Full stop: cancel the loop and forget the baseline. */
    fun cancel() {
        tickJob?.cancel()
        tickJob = null
        lastSeen = null
    }

    private fun checkNow() {
        val today = timeSource.today()
        val previous = lastSeen
        lastSeen = today
        if (previous != null && today != previous) {
            onDateChange(today)
        }
    }

    private fun startLoop() {
        if (tickJob != null) return
        tickJob = scope.launch {
            while (true) {
                sleeper(tickIntervalMillis)
                checkNow()
            }
        }
    }

    companion object {
        /** The production cadence: one local-date check per hour. */
        const val HOURLY_INTERVAL_MILLIS: Long = 60L * 60L * 1000L
    }
}
