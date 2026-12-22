package com.westmouthbay.useorlose.calendar

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.westmouthbay.useorlose.core.CoreBridge
import com.westmouthbay.useorlose.core.DatedBalanceRequest
import com.westmouthbay.useorlose.core.MonthViewRequest
import com.westmouthbay.useorlose.storage.StorageSnapshot
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.nio.file.Files
import java.time.LocalDate

/**
 * Issue #183 (owner decision D4) end-to-end evidence on the device: the
 * Python display strings the bridge sends (produced by the shared
 * half-up formatter) must agree to the last digit with the host Kotlin
 * [BalancePresentation] formatter on the same raw values, and raw JSON
 * precision must survive untouched. The snapshot is built in memory from
 * the pinned Calendar 2026 fixture with three tie-value transactions
 * appended, so this suite never writes the app-private store (the same
 * pattern as CoreBridgeTest) and no stored fixture digest can change.
 */
@RunWith(AndroidJUnit4::class)
class HourDisplayParityTest {

    private val frozen = LocalDate.parse(CalendarDeveloperConfig.FIXTURE_LOCAL_DATE)

    @Before
    fun startPythonOnMainThread() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            if (!Python.isStarted()) {
                Python.start(AndroidPlatform(context))
            }
        }
    }

    private fun targetContext() = InstrumentationRegistry.getInstrumentation().targetContext

    private fun assetsContext() = InstrumentationRegistry.getInstrumentation().context

    private fun storeTree(): Map<String, String> {
        val dir = StorePaths.forContext(targetContext())
        if (!dir.exists()) {
            return emptyMap()
        }
        return Files.walk(dir.toPath())
            .filter { Files.isRegularFile(it) }
            .toList()
            .associate { it.toString() to it.toFile().readText(Charsets.UTF_8) }
    }

    /**
     * The C fixture ledger with three extra time-off-award rows on
     * 2026-01-28 (an otherwise empty day): earned 1.125, earned 1.125,
     * earned 0.004 - the E09 sum case (1.125 + 1.125 + 0.004 = 2.254).
     * One more row on 2026-01-29 covers the negative tie: used 1.125.
     */
    private fun seededSnapshot(): StorageSnapshot {
        val ledger = JSONObject(
            assetsContext().assets.open("leave_years/2026.json")
                .bufferedReader(Charsets.UTF_8).use { it.readText() },
        )
        val transactions = ledger.getJSONArray("transactions")
        fun append(id: String, date: String, direction: String, hours: Double) {
            transactions.put(
                JSONObject()
                    .put("id", id).put("date", date).put("category", "time_off_award")
                    .put("direction", direction).put("hours", hours).put("description", "")
                    .put("status", "reconciled").put("source", "manual"),
            )
        }
        append("20260128-tie-a", "2026-01-28", "earned", 1.125)
        append("20260128-tie-b", "2026-01-28", "earned", 1.125)
        append("20260128-tie-c", "2026-01-28", "earned", 0.004)
        append("20260129-tie-d", "2026-01-29", "used", 1.125)
        return StorageSnapshot(
            generationId = "parity-snapshot",
            files = CalendarDeveloperConfig.calendarFixtureAssets.associateWith { relative ->
                if (relative == "leave_years/2026.json") ledger.toString()
                else assetsContext().assets.open(relative)
                    .bufferedReader(Charsets.UTF_8).use { it.readText() }
            },
        )
    }

    private fun monthDay(result: com.westmouthbay.useorlose.core.MonthViewResult, date: String) =
        result.days.first { it.date == LocalDate.parse(date) }

    @Test
    fun pythonDisplayLinesAndKotlinFormatterAgreeToTheLastDigit() = runBlocking {
        val snapshot = seededSnapshot()
        val before = storeTree()
        val bridge = CoreBridge()

        val month = bridge.monthView(snapshot, MonthViewRequest(year = 2026, month = 1), frozen)

        // January 28: the E09 tie cases. The core sends the shared
        // Python-formatted lines; Kotlin must format the same raw hours to
        // the same digits. (The label itself is not part of the parity
        // claim - Android labels come from string resources - so only the
        // signed numeric suffix is compared.)
        val day28 = monthDay(month, "2026-01-28")
        assertEquals(
            listOf("TOA +1.13", "TOA +1.13", "TOA +0.00"),
            day28.displayLines,
        )
        assertEquals(listOf(1.125, 1.125, 0.004), day28.entries.map { it.hours })
        for (index in day28.entries.indices) {
            val entry = day28.entries[index]
            val pythonLine = day28.displayLines[index]
            val expected =
                "${if (entry.direction == "used") "-" else "+"}${BalancePresentation.formatHours(entry.hours)}"
            assertTrue(
                "Kotlin and Python disagree on ${entry.hours}: line '$pythonLine'",
                pythonLine.endsWith(expected),
            )
        }

        // January 29: the negative tie, and the typographic-minus tile form.
        // The entry's raw hours stay positive (the sign lives in the
        // direction), so the negative tie is exercised by negating it.
        val day29 = monthDay(month, "2026-01-29")
        assertEquals(listOf("TOA -1.13"), day29.displayLines)
        assertEquals("-1.13", BalancePresentation.formatHours(-day29.entries[0].hours))
        assertEquals("TOA \u22121.13", BalancePresentation.formatDayTileLine(day29.displayLines[0]))

        // The sum case: rows display 1.13 + 1.13 + 0.00 = 2.26, but the
        // balance sums the unrounded 2.254 and displays 2.25 once.
        val balance = bridge.datedBalance(
            snapshot,
            DatedBalanceRequest(asOf = LocalDate.parse("2026-01-28")),
            frozen,
        )
        val raw = balance.balances.getValue("time_off_award")
        assertEquals(2.254, raw, 1e-9)
        assertEquals("2.25", BalancePresentation.formatHours(raw))
        assertEquals("2.26", BalancePresentation.formatHours(1.13 + 1.13 + 0.00))

        // Reading the month view and balances changed nothing on disk.
        assertEquals(before, storeTree())
    }

    @Test
    fun rawTieValuesSurviveTheBridgeUnchanged() = runBlocking {
        val snapshot = seededSnapshot()
        val before = storeTree()
        val bridge = CoreBridge()

        val month = bridge.monthView(snapshot, MonthViewRequest(year = 2026, month = 1), frozen)
        val day28 = monthDay(month, "2026-01-28")
        // The raw JSON numbers ride through exactly: 1.125 stays 1.125 and
        // 0.004 stays 0.004; only the display strings are rounded.
        assertEquals(1.125, day28.entries[0].hours, 0.0)
        assertEquals(1.125, day28.entries[1].hours, 0.0)
        assertEquals(0.004, day28.entries[2].hours, 0.0)
        assertTrue(day28.displayLines[0].endsWith("1.13"))
        assertTrue(day28.displayLines[2].endsWith("0.00"))

        assertEquals(before, storeTree())
    }
}
