package com.westmouthbay.useorlose.calendar

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.westmouthbay.useorlose.core.CoreBridge
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.DatedBalanceRequest
import com.westmouthbay.useorlose.storage.StorageSnapshot
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.nio.file.Files
import java.time.LocalDate

/**
 * H-5 / ACCT-003 end-to-end evidence on the device: the parental detail
 * route must resolve the same linked lineage snapshot as the dated balance
 * route and agree with the E06 oracle to the last digit. The store files
 * are built in memory (the device store is never written), using the same
 * shared Python modules the bridge ships, so this suite needs no stored
 * fixture digest and cannot disturb the app-private store.
 *
 * E06: 40 h tour, source reviewed from 2026-01-11, 19 x 8 = 152 explicit
 * FMLA hours Feb 2-27 excluding Feb 16, a 480 h PPL grant Sep 1, 8 h used
 * Oct 5, 8 h used Jan 11 in the linked 2027. For as-of Oct 5 / Jan 11 /
 * Feb 2 / Sep 1 the (PPL bank, FMLA remaining, usable) triple is
 * (472, 320, 320), (464, 312, 312), (464, 480, 464), (0, 480, 0).
 */
@RunWith(AndroidJUnit4::class)
class ParentalLineageTest {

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

    /** Run the shared Python builder and return `{name: json text}` files. */
    private fun buildFiles(function: String): Map<String, String> {
        val script = """
import json
from datetime import date, timedelta
from useorlose.cross_year import derive_carryover, source_fingerprint
from useorlose.payperiods import generate_pay_periods

WEEK = 40.0


def tx(id, day, category, direction, hours, **extra):
    row = {
        "id": id,
        "date": day,
        "category": category,
        "direction": direction,
        "hours": hours,
        "status": "reconciled",
        "source": "manual",
    }
    row.update(extra)
    return row


def e06_config():
    return {
        "schema_version": 1,
        "defaults": {
            "annual_leave_accrual_hours": 0,
            "sick_leave_accrual_hours": 0,
            "normal_workdays": ["mon", "tue", "wed", "thu", "fri"],
        },
        "rules": {"fmla": {"history_complete_from": "2026-01-11", "weekly_hours": WEEK}},
        "holidays": {"enabled": False},
    }


def explicit_fmla_152():
    rows = []
    day = date(2026, 2, 2)
    stop = date(2026, 2, 27)
    index = 0
    while day <= stop:
        if day.weekday() < 5 and day.isoformat() != "2026-02-16":
            rows.append(
                tx("fmla-%02d" % index, day.isoformat(), "fmla", "used", 8, scheduled_weekly_hours=WEEK)
            )
        index += 1
        day += timedelta(days=1)
    assert len(rows) == 19
    return rows


def e06_year_2026():
    return {
        "schema_version": 1,
        "leave_year": 2026,
        "leave_year_start": "2026-01-11",
        "leave_year_end": "2027-01-09",
        "pay_period_count": 26,
        "pay_periods": generate_pay_periods(date(2026, 1, 11), 26),
        "annual_leave_accrual_hours": 0,
        "sick_leave_accrual_hours": 0,
        "starting_balances": {},
        "transactions": [
            *explicit_fmla_152(),
            tx("ppl-grant", "2026-09-01", "ppl", "earned", 480, scheduled_weekly_hours=WEEK),
            tx("ppl-use-oct", "2026-10-05", "ppl", "used", 8, scheduled_weekly_hours=WEEK),
        ],
        "initialization": {"mode": "manual", "method": "manual", "source_leave_year": None},
    }


def build_e06_files():
    config = e06_config()
    source = e06_year_2026()
    target, _ = derive_carryover(source, 2027, config, pay_periods=26)
    target["transactions"].append(
        tx("ppl-use-jan", "2027-01-11", "ppl", "used", 8, scheduled_weekly_hours=WEEK)
    )
    target["initialization"]["source_fingerprint"] = source_fingerprint(source, config)
    files = {
        "config.json": config,
        "leave_years/2026.json": source,
        "leave_years/2027.json": target,
    }
    return {name: json.dumps(value) for name, value in files.items()}


def build_e10_files():
    config = e06_config()
    source = e06_year_2026()
    source["transactions"] = [
        tx("ppl-grant", "2026-09-01", "ppl", "earned", 480, scheduled_weekly_hours=WEEK),
        tx("ppl-planned-past", "2026-12-10", "ppl", "used", 8, scheduled_weekly_hours=WEEK, status="planned"),
        tx("ppl-future", "2026-12-20", "ppl", "used", 8, scheduled_weekly_hours=WEEK, status="reconciled"),
    ]
    files = {"config.json": config, "leave_years/2026.json": source}
    return {name: json.dumps(value) for name, value in files.items()}
"""
        val python = Python.getInstance()
        val builtins = python.getModule("builtins")
        val namespace = builtins.callAttr("dict")
        builtins.callAttr("exec", script, namespace)
        // The builder is a value in the namespace dict: fetch it, then call
        // it (callAttr would treat it as a dict method).
        val filesObject = namespace.callAttr("get", function).call()
        val text = python.getModule("json").callAttr("dumps", filesObject).toString()
        val root = JSONObject(text)
        val result = mutableMapOf<String, String>()
        for (key in root.keys()) {
            result[key] = root.getString(key)
        }
        return result
    }

    private fun snapshot(files: Map<String, String>) = StorageSnapshot(
        generationId = "parental-lineage-snapshot",
        files = files,
    )

    private fun assertClose(actual: Double?, expected: Double) {
        assertNotNull("expected a value, got null", actual)
        assertEquals(expected, actual!!, 1e-9)
    }

    private val e06Cases = listOf(
        Triple(LocalDate.parse("2026-10-05"), 2026, Triple(472.0, 320.0, 320.0)),
        Triple(LocalDate.parse("2027-01-11"), 2027, Triple(464.0, 312.0, 312.0)),
        Triple(LocalDate.parse("2027-02-02"), 2027, Triple(464.0, 480.0, 464.0)),
        Triple(LocalDate.parse("2027-09-01"), 2027, Triple(0.0, 480.0, 0.0)),
    )

    @Test
    fun e06DetailAndBalanceAgreeOnTheDevice() = runBlocking {
        val snapshot = snapshot(buildFiles("build_e06_files"))
        val before = storeTree()
        val bridge = CoreBridge()
        for ((asOf, year, expected) in e06Cases) {
            val detail = bridge.parental(snapshot, year, asOf, asOf)
            val balance = bridge.datedBalance(snapshot, DatedBalanceRequest(asOf, year), asOf)
            val (bank, fmlaRemaining, usable) = expected
            assertClose(detail.pplAvailableHours, bank)
            assertClose(detail.fmlaRemainingHours, fmlaRemaining)
            assertClose(detail.pplUsableHours, usable)
            assertClose(balance.parental?.pplAvailableHours, bank)
            assertClose(balance.parental?.fmlaRemainingHours, fmlaRemaining)
            // The two screens carry the identical numbers.
            assertEquals(detail.pplAvailableHours, balance.parental?.pplAvailableHours)
            assertEquals(detail.fmlaRemainingHours, balance.parental?.fmlaRemainingHours)
        }
        assertEquals(before, storeTree())
    }

    @Test
    fun detailCarriesTheLineageEvidence() = runBlocking {
        val snapshot = snapshot(buildFiles("build_e06_files"))
        val bridge = CoreBridge()
        val detail = bridge.parental(snapshot, 2027, LocalDate.parse("2027-01-11"), LocalDate.parse("2027-01-11"))

        assertEquals(1, detail.windows.size)
        val window = detail.windows.single()
        assertEquals(2026, window.sourceLeaveYear)
        assertEquals("ppl-grant", window.sourceTransactionId)
        assertEquals("2026-09-01", window.earnedDate)
        assertEquals("2027-08-31", window.lastEligibleUsageDate)
        assertEquals("2027-09-01", window.expirationEffectiveDate)

        assertClose(detail.derivedHours, 16.0)
        assertClose(detail.physicalAbsenceHours, 16.0)
        assertEquals("complete", detail.coverage)
        assertEquals("complete", detail.historyStatus)
        assertEquals("recorded", detail.scheduleStatus)
        assertEquals("2026-01-11", detail.historyCompleteFrom)
        val confirmed = detail.confirmedPeriod
        assertNotNull(confirmed)
        assertEquals("2026-02-02", confirmed?.startDate)
        assertEquals("2027-02-01", confirmed?.lastEligibleUsageDate)

        // On the first day after the old window closes, 480 h is capacity
        // conditional on eligible invocation, not a new confirmed period.
        val february = bridge.parental(snapshot, 2027, LocalDate.parse("2027-02-02"), LocalDate.parse("2027-02-02"))
        assertClose(february.fmlaRemainingHours, 480.0)
        assertNull(february.confirmedPeriod)
        assertClose(february.derivedHours, 0.0)

        // On the first ineligible day the unused 464 h are an expired loss.
        val september = bridge.parental(snapshot, 2027, LocalDate.parse("2027-09-01"), LocalDate.parse("2027-09-01"))
        val expired = september.windows.single()
        assertClose(expired.expiredUnusedHours, 464.0)
        assertClose(expired.availableHours, 0.0)
    }

    @Test
    fun missingSourceYearIsTypedUnavailableOnBothRoutes() = runBlocking {
        val files = buildFiles("build_e06_files") - "leave_years/2026.json"
        val snapshot = snapshot(files)
        val bridge = CoreBridge()

        val detailError = runCatching {
            bridge.parental(snapshot, 2027, LocalDate.parse("2027-01-11"), LocalDate.parse("2027-01-11"))
        }.exceptionOrNull()
        assertTrue(detailError is CoreError.Read)
        assertEquals("MISSING_SOURCE_YEAR", (detailError as CoreError.Read).code)

        val balanceError = runCatching {
            bridge.datedBalance(snapshot, DatedBalanceRequest(LocalDate.parse("2027-01-11"), 2027), LocalDate.parse("2027-01-11"))
        }.exceptionOrNull()
        assertTrue(balanceError is CoreError.Read)
        assertEquals("MISSING_SOURCE_YEAR", (balanceError as CoreError.Read).code)
    }

    @Test
    fun futureApprovedUseConfirmsOnlyOnItsDeviceDay() = runBlocking {
        val snapshot = snapshot(buildFiles("build_e10_files"))
        val bridge = CoreBridge()

        fun confirmed(result: com.westmouthbay.useorlose.core.ParentalResult, id: String): Boolean? =
            result.contributions.first { it.transactionId == id }.confirmed

        val before = bridge.parental(
            snapshot, 2026, LocalDate.parse("2026-12-21"), LocalDate.parse("2026-12-19"),
        )
        assertEquals(false, confirmed(before, "ppl-future"))
        assertNull(before.confirmedPeriod)
        assertEquals(listOf("ppl-future"), before.scheduledContributions.map { it.transactionId })

        val after = bridge.parental(
            snapshot, 2026, LocalDate.parse("2026-12-21"), LocalDate.parse("2026-12-20"),
        )
        assertEquals(true, confirmed(after, "ppl-future"))
        assertEquals("2026-12-20", after.confirmedPeriod?.startDate)
        assertEquals(emptyList<String>(), after.scheduledContributions.map { it.transactionId })
    }
}
