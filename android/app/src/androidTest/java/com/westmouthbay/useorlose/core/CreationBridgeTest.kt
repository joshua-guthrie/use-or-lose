package com.westmouthbay.useorlose.core

import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StorageSnapshot
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StoreDigest
import com.westmouthbay.useorlose.storage.StorePaths
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.nio.file.Files
import java.time.LocalDate

/**
 * The creation bridge on the device: the manual flow matches the desktop
 * CLI reference and the Today flow matches the T-YEAR-TODAY-01 acceptance
 * arithmetic, verified by reading the created candidate through the typed
 * read adapter.
 */
@RunWith(AndroidJUnit4::class)
class CreationBridgeTest {

    @Before
    fun startPython() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            if (!Python.isStarted()) {
                Python.start(AndroidPlatform(context))
            }
        }
    }

    @Test
    fun opmLookupReturnsAPublishedDateOrFailsSilently() = runBlocking {
        val bridge = CreationBridge()
        // Offline emulators and changed page structure must yield null, not
        // a crash; online runs return the published January beginning date.
        val start = bridge.opmLeaveYearStart(2026)
        if (start != null) {
            assertEquals(2026, start.year)
            assertEquals(1, start.monthValue)
        }
    }

    @Test
    fun manualCreationMatchesTheDesktopReference() = runBlocking {
        val bridge = CreationBridge()
        val result = bridge.previewManual(
            ManualCreateRequest(
                year = 2027,
                leaveYearStart = LocalDate.parse("2027-01-10"),
                payPeriods = 26,
                annualAccrual = 1.25,
                sickAccrual = 4.0,
                // Match CLI init's category order and explicit zero openings.
                balances = linkedMapOf(
                    "annual" to 0.0, "sick" to 0.0, "comp" to 0.0, "credit" to 0.0,
                    "travel_comp" to 40.0, "time_off_award" to 0.0,
                    "religious_comp" to 0.0, "restored_annual" to 0.0,
                ),
                configJson = null,
                timezone = "America/New_York",
            ),
        )
        val preview = result.preview
        assertEquals(2027, preview.year)
        assertEquals(LocalDate.parse("2027-01-10"), preview.start)
        assertEquals(LocalDate.parse("2028-01-08"), preview.end)
        assertEquals(26, preview.payPeriodCount)
        assertEquals(LocalDate.parse("2027-01-10"), preview.firstPayPeriod)
        assertEquals(1.25, preview.annualAccrual, 0.0)
        assertEquals(4.0, preview.sickAccrual, 0.0)
        assertEquals(40.0, preview.openings["travel_comp"]!!, 0.0)
        assertTrue(result.files.containsKey("config.json"))
        assertTrue(result.files.containsKey("leave_years/2027.json"))

        // SHA-256 of the produced files, not of reserialized Kotlin JSON.
        // The leave-year ledger is byte-identical to the desktop CLI:
        //   use-or-lose init --year 2027 --leave-year-start 2027-01-10
        //     --pay-periods 26 --annual-accrual 1.25 --travel-comp-start 40
        //     --data-dir <empty> --json
        // The fresh-store config.json is the plain shared default_config:
        // no activation year is written anymore (I277), so it matches plain
        // CLI init byte for byte.
        val expectedHashes = mapOf(
            "config.json" to "50e7fbf1f4d31e1cb8d5b26e449cb4953772741ef8bff92d950de3de24c0e3ff",
            "leave_years/2027.json" to "e1dbc5ead5a80600cf2f4cf48e2d46c176fbcf4fcd18e273435fe0ce43336d08",
        )
        assertEquals(expectedHashes, result.files.mapValues { StoreDigest.sha256(it.value.toByteArray(Charsets.UTF_8)) })

        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val root = Files.createTempDirectory(context.cacheDir.toPath(), "sc2-manual-").toFile()
        try {
            val store = StoreCoordinator(root)
            val published = store.publish(StoreCandidate(result.files), expectedBase = null, fingerprint = "sc2-manual")
            assertTrue("Expected publish, got $published", published is PublishResult.Published)
            val snapshot = (store.open() as OpenResult.Ready).snapshot
            val generation = StorePaths.generationDir(root, snapshot.generationId)
            assertEquals((published as PublishResult.Published).generationId, snapshot.generationId)
            assertEquals(expectedHashes, snapshot.files.mapValues { (name, _) ->
                StoreDigest.sha256(File(generation, name).readBytes())
            })
            assertEquals(result.files, snapshot.files)

            val read = CoreBridge().datedBalance(
                snapshot,
                DatedBalanceRequest(asOf = LocalDate.parse("2027-01-20")),
                LocalDate.parse("2027-01-20"),
            )
            assertEquals(40.0, read.balances["travel_comp"]!!, 0.0)
            assertEquals(0.0, read.balances["annual"]!!, 0.0)
        } finally {
            root.deleteRecursively()
        }
    }

    @Test
    fun todayCreationMatchesTheAcceptanceArithmetic() = runBlocking {
        val bridge = CreationBridge()
        val result = bridge.previewToday(
            TodayCreateRequest(
                year = 2026,
                leaveYearStart = LocalDate.parse("2026-01-11"),
                payPeriods = 26,
                annualAccrual = 6.0,
                sickAccrual = 4.0,
                today = LocalDate.parse("2026-02-10"),
                targets = mapOf("annual" to 80.0, "sick" to 24.0, "credit" to 2.25),
                configJson = null,
                timezone = "America/New_York",
            ),
        )
        assertEquals(LocalDate.parse("2026-02-21"), result.preview.nextAccrual?.date)
        assertEquals(6.0, result.preview.nextAccrual?.annual!!, 0.0)

        val snapshot = StorageSnapshot("created-today", result.files)
        val read = CoreBridge()
        val jan24 = read.datedBalance(
            snapshot,
            DatedBalanceRequest(asOf = LocalDate.parse("2026-01-24")),
            LocalDate.parse("2026-02-10"),
        )
        assertEquals(0.0, jan24.balances["annual"]!!, 0.0)
        assertEquals(0.0, jan24.balances["sick"]!!, 0.0)
        val feb10 = read.datedBalance(
            snapshot,
            DatedBalanceRequest(asOf = LocalDate.parse("2026-02-10")),
            LocalDate.parse("2026-02-10"),
        )
        assertEquals(80.0, feb10.balances["annual"]!!, 0.0)
        assertEquals(24.0, feb10.balances["sick"]!!, 0.0)
        assertEquals(2.25, feb10.balances["credit"]!!, 0.0)
        val feb21 = read.datedBalance(
            snapshot,
            DatedBalanceRequest(asOf = LocalDate.parse("2026-02-21")),
            LocalDate.parse("2026-02-10"),
        )
        assertEquals(86.0, feb21.balances["annual"]!!, 0.0)
        assertEquals(28.0, feb21.balances["sick"]!!, 0.0)
    }

    @Test
    fun invalidRequestsMapToStructuredErrors() = runBlocking {
        val bridge = CreationBridge()
        val failure = runCatching {
            bridge.previewManual(
                ManualCreateRequest(
                    year = 0,
                    leaveYearStart = LocalDate.parse("2027-01-10"),
                    payPeriods = 26,
                    annualAccrual = 1.25,
                    sickAccrual = 4.0,
                    balances = emptyMap(),
                    configJson = null,
                    timezone = "America/New_York",
                ),
            )
        }.exceptionOrNull()
        assertTrue("expected CoreError, got $failure", failure is CoreError.Read)
        assertEquals("INVALID_YEAR", (failure as CoreError.Read).code)
    }

    @Test
    fun creationModuleDoesNotLoadTheDesktopCliStack() {
        runBlocking {
        val python = Python.getInstance()
        val loaded = python.getModule("useorlose_creation").callAttr("loaded_modules").toString()
        val names = org.json.JSONArray(loaded)
        val top = (0 until names.length()).map { names.getString(it) }.toSet()
        for (name in listOf("typer", "rich", "mcp", "PySide6", "matplotlib", "pydantic", "PIL")) {
            assertFalse("$name must not load", name in top)
        }
        Log.i("CreationBridge", "loaded modules: ${top.sorted()}")
        }
    }

    @Test
    fun setupDefaultsMatchTheSharedStandardGridGoldens() = runBlocking {
        val bridge = CreationBridge()
        // 2023 starts Jan 1 with 27 periods; 2026 starts Jan 11 with 26.
        val twentySeven = bridge.setupDefaults(SetupDefaultsRequest(year = 2023))
            ?: error("setup defaults unavailable")
        assertEquals(LocalDate.parse("2023-01-01"), twentySeven.leaveYearStart)
        assertEquals(27, twentySeven.payPeriodCount)
        assertEquals(6.0, twentySeven.annualAccrual, 0.0)
        assertEquals(4.0, twentySeven.sickAccrual, 0.0)

        val twentySix = bridge.setupDefaults(SetupDefaultsRequest(year = 2026))
            ?: error("setup defaults unavailable")
        assertEquals(LocalDate.parse("2026-01-11"), twentySix.leaveYearStart)
        assertEquals(26, twentySix.payPeriodCount)

        val goldens = mapOf(
            2027 to LocalDate.parse("2027-01-10"),
            2028 to LocalDate.parse("2028-01-09"),
            2033 to LocalDate.parse("2033-01-02"),
        )
        for ((year, start) in goldens) {
            val result = bridge.setupDefaults(SetupDefaultsRequest(year = year))
                ?: error("setup defaults unavailable for $year")
            assertEquals(start, result.leaveYearStart)
            assertEquals(26, result.payPeriodCount)
        }
    }

    @Test
    fun setupDefaultsProjectTheSavedConfigAndTheSuccessor() = runBlocking {
        val bridge = CreationBridge()
        // A custom saved config: zero annual accrual stays zero; the custom
        // sick rate wins; nothing is written back.
        val custom = org.json.JSONObject()
            .put("schema_version", 1)
            .put(
                "defaults",
                org.json.JSONObject()
                    .put("annual_leave_accrual_hours", 0)
                    .put("sick_leave_accrual_hours", 3.5)
                    .put("time_increment_hours", 0.5),
            )
            .toString()
        val withConfig = bridge.setupDefaults(
            SetupDefaultsRequest(year = 2026, configJson = custom),
        ) ?: error("setup defaults unavailable")
        assertEquals(0.0, withConfig.annualAccrual, 0.0)
        assertEquals(3.5, withConfig.sickAccrual, 0.0)

        // The successor of a stored year ending Jan 2, 2027 proposes
        // Jan 3 / 26, not the grid's Jan 10.
        val successor = bridge.setupDefaults(
            SetupDefaultsRequest(year = 2027, successorStart = LocalDate.parse("2027-01-03")),
        ) ?: error("setup defaults unavailable")
        assertEquals(LocalDate.parse("2027-01-03"), successor.leaveYearStart)
        assertEquals(26, successor.payPeriodCount)
    }

    @Test
    fun publishedScheduleFailsSilentlyOffline() = runBlocking {
        // The emulator is offline by design: the live lookup must return
        // null (both fields), never a crash or a locally invented count.
        val schedule = CreationBridge().publishedSchedule(2026)
        if (schedule != null) {
            assertEquals(2026, schedule.leaveYearStart.year)
            assertEquals(1, schedule.leaveYearStart.monthValue)
            assertTrue(schedule.payPeriodCount in 26..27)
        }
    }

    @Test
    fun twentySevenPeriodYearPreviewsAndReadsBackThroughTheSharedCore() = runBlocking {
        val bridge = CreationBridge()
        // The 27-period standard year (2023 starting Jan 1) previews with
        // the shared-core bounds and the read adapter understands it. The
        // Android boundary credits the six-tier final period directly, so
        // the close is 100 + 26 x 6 + 10.
        val result = bridge.previewManual(
            ManualCreateRequest(
                year = 2023,
                leaveYearStart = LocalDate.parse("2023-01-01"),
                payPeriods = 27,
                annualAccrual = 6.0,
                sickAccrual = 4.0,
                balances = linkedMapOf(
                    "annual" to 100.0, "sick" to 20.0, "comp" to 0.0, "credit" to 0.0,
                    "travel_comp" to 0.0, "time_off_award" to 0.0,
                    "religious_comp" to 0.0, "restored_annual" to 0.0,
                ),
                configJson = null,
                timezone = "America/New_York",
            ),
        )
        val preview = result.preview
        assertEquals(2023, preview.year)
        assertEquals(LocalDate.parse("2023-01-01"), preview.start)
        assertEquals(LocalDate.parse("2024-01-13"), preview.end)
        assertEquals(27, preview.payPeriodCount)
        assertEquals(LocalDate.parse("2023-01-01"), preview.firstPayPeriod)

        val snapshot = StorageSnapshot("created-2023", result.files)
        val read = CoreBridge()
        val opening = read.datedBalance(
            snapshot,
            DatedBalanceRequest(asOf = LocalDate.parse("2023-01-01")),
            LocalDate.parse("2023-01-16"),
        )
        assertEquals(100.0, opening.balances["annual"]!!, 0.0)
        val lastAccrual = read.datedBalance(
            snapshot,
            DatedBalanceRequest(asOf = LocalDate.parse("2024-01-13")),
            LocalDate.parse("2024-01-13"),
        )
        assertEquals(100.0 + 26 * 6.0 + 10.0, lastAccrual.balances["annual"]!!, 0.0)
        assertEquals(20.0 + 27 * 4.0, lastAccrual.balances["sick"]!!, 0.0)
    }

    @Test
    fun sixTierCreationCreditsTheFinalPeriodThroughTheAndroidBoundary() = runBlocking {
        val bridge = CreationBridge()
        // 2026 starting Jan 11 with 26 periods: 25 x 6 + one 10 on the
        // existing final posting date 2027-01-09, totaling 160.
        val result = bridge.previewManual(
            ManualCreateRequest(
                year = 2026,
                leaveYearStart = LocalDate.parse("2026-01-11"),
                payPeriods = 26,
                annualAccrual = 6.0,
                sickAccrual = 4.0,
                balances = linkedMapOf(
                    "annual" to 0.0, "sick" to 0.0, "comp" to 0.0, "credit" to 0.0,
                    "travel_comp" to 0.0, "time_off_award" to 0.0,
                    "religious_comp" to 0.0, "restored_annual" to 0.0,
                ),
                configJson = null,
                timezone = "America/New_York",
            ),
        )
        val ledger = JSONObject(result.files.getValue("leave_years/2026.json"))
        val rows = ledger.getJSONArray("transactions")
        val annual = (0 until rows.length()).map { rows.getJSONObject(it) }.filter {
            it.optString("category") == "annual" && it.optString("source") == "auto_accrual"
        }
        assertEquals(26, annual.size)
        assertEquals(160.0, annual.sumOf { it.getDouble("hours") }, 0.0001)
        val final = annual.single { it.optString("date") == "2027-01-09" }
        assertEquals(10.0, final.getDouble("hours"), 0.0001)
        assertTrue(annual.count { it.getDouble("hours") == 6.0 } == 25)

        // The independent bridge year-end read agrees (the corrected close).
        val snapshot = StorageSnapshot("six-2026", result.files)
        val close = CoreBridge().datedBalance(
            snapshot,
            DatedBalanceRequest(asOf = LocalDate.parse("2027-01-09")),
            LocalDate.parse("2026-01-16"),
        )
        assertEquals(160.0, close.balances.getValue("annual"), 0.0)
        assertEquals(104.0, close.balances.getValue("sick"), 0.0)
    }
}
