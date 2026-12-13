package com.westmouthbay.useorlose.core

import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

/**
 * Issue #126 Part A: the TodayTicker's resume/pause loop over the pinned
 * clock. The sleeper seam gates every loop iteration so the tests drive
 * each tick deterministically (no real time, no Android main looper), the
 * same way SplashViewModelTest gates its timer.
 */
class TodayTickerTest {

    private var today = "2026-01-16"
    private val fired = mutableListOf<LocalDate>()
    private val sleptFor = mutableListOf<Long>()
    private val pendingGates = mutableListOf<CompletableDeferred<Unit>>()
    private lateinit var ticker: TodayTicker
    private lateinit var scope: CoroutineScope

    private fun startTicker() {
        today = "2026-01-16"
        fired.clear()
        sleptFor.clear()
        pendingGates.clear()
        scope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
        ticker = TodayTicker(
            scope = scope,
            tickIntervalMillis = 3_600_000L,
            timeSource = TimeSource { LocalDate.parse(today) },
            onDateChange = { fired += it },
            sleeper = { millis ->
                sleptFor += millis
                val gate = CompletableDeferred<Unit>()
                pendingGates += gate
                gate.await()
            },
        )
    }

    /** Release [count] waiting loop iterations; each runs to the next gate. */
    private fun releaseTicks(count: Int) {
        repeat(count) {
            assertTrue("no tick waiting", pendingGates.isNotEmpty())
            pendingGates.removeAt(0).complete(Unit)
        }
    }

    /** Complete every abandoned gate (a cancelled loop ignores them). */
    private fun releaseAbandonedGates() {
        val abandoned = pendingGates.toList()
        pendingGates.clear()
        abandoned.forEach { it.complete(Unit) }
    }

    private fun advanceTo(date: String) {
        today = date
    }

    @Test
    fun firstResumeSeedsTheBaselineWithoutFiringAndStartsTheLoop() {
        startTicker()
        ticker.onResumed()

        // The first check only records the baseline: the Calendar ViewModel
        // already captured the same date at store open, so a fire would be
        // a redundant reload.
        assertTrue(fired.isEmpty())
        // The hourly loop is running, parked in its first sleeper.
        assertEquals(listOf(3_600_000L), sleptFor)
        scope.cancel()
    }

    @Test
    fun hourlyTickFiresOnlyWhenTheDateChanged() {
        startTicker()
        ticker.onResumed()

        // Two same-day hourly ticks: no fire.
        releaseTicks(2)
        assertTrue(fired.isEmpty())
        assertEquals(listOf(3_600_000L, 3_600_000L, 3_600_000L), sleptFor)

        // The next hour crosses midnight: exactly one fire with the new day.
        advanceTo("2026-01-17")
        releaseTicks(1)
        assertEquals(listOf(LocalDate.parse("2026-01-17")), fired)

        // Another same-day tick: still exactly one fire.
        releaseTicks(1)
        assertEquals(listOf(LocalDate.parse("2026-01-17")), fired)
        scope.cancel()
    }

    @Test
    fun resumeAfterMidnightChecksImmediately() {
        startTicker()
        ticker.onResumed()
        assertTrue(fired.isEmpty())
        ticker.onPaused()

        advanceTo("2026-01-17")
        ticker.onResumed()

        // The immediate check fired before any loop tick ran.
        assertEquals(listOf(LocalDate.parse("2026-01-17")), fired)
        // The loop restarted behind it.
        assertEquals(listOf(3_600_000L, 3_600_000L), sleptFor)
        scope.cancel()
    }

    @Test
    fun pauseStopsTheLoopSoNothingTicksWhileBackgrounded() {
        startTicker()
        ticker.onResumed()
        releaseTicks(1)
        assertEquals(2, sleptFor.size)
        ticker.onPaused()

        // A midnight crossing while paused: the abandoned in-flight tick is
        // cancelled and no further sleeper is ever requested.
        advanceTo("2026-01-17")
        releaseAbandonedGates()
        assertTrue(fired.isEmpty())
        assertEquals(2, sleptFor.size)

        // Resuming re-checks immediately and catches the missed midnight.
        ticker.onResumed()
        assertEquals(listOf(LocalDate.parse("2026-01-17")), fired)
        assertEquals(3, sleptFor.size)
        scope.cancel()
    }

    @Test
    fun repeatedPauseResumeCyclesReCheckTheDateEachTime() {
        startTicker()
        ticker.onResumed()
        ticker.onPaused()
        ticker.onResumed()
        ticker.onPaused()
        advanceTo("2026-01-18")
        ticker.onResumed()

        assertEquals(listOf(LocalDate.parse("2026-01-18")), fired)
        scope.cancel()
    }

    @Test
    fun cancelForgetsTheBaselineAndStopsTheLoop() {
        startTicker()
        ticker.onResumed()
        releaseTicks(1)
        assertEquals(2, sleptFor.size)
        ticker.cancel()
        releaseAbandonedGates()
        assertEquals(2, sleptFor.size)

        // A fresh lifetime after cancel seeds a new baseline (no stale fire)
        // and starts its own loop.
        advanceTo("2026-01-17")
        ticker.onResumed()
        assertTrue(fired.isEmpty())
        assertEquals(3, sleptFor.size)
        scope.cancel()
    }
}
