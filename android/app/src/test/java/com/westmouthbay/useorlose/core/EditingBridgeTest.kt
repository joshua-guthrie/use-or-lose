package com.westmouthbay.useorlose.core

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.time.LocalDate
import kotlinx.coroutines.runBlocking

/**
 * The 6A bridge wire against the real packaged-source Python bridge: the
 * additional-FMLA question, its replay, hard blocks and stale reviews run
 * through the isolated host transport (`Row06HostBridge`), not Kotlin fakes.
 */
class EditingBridgeTest {

    private fun fixtureFiles(): Map<String, String> {
        val root = listOf(File("qa/fixtures/calendar-2026"), File("../qa/fixtures/calendar-2026"))
            .firstOrNull { it.isDirectory } ?: error("Calendar fixture not found")
        return mapOf(
            "config.json" to File(root, "config.json").readText(Charsets.UTF_8),
            "leave_years/2026.json" to File(root, "leave_years/2026.json").readText(Charsets.UTF_8),
        )
    }

    private fun fixtureConfig(): String = fixtureFiles().getValue("config.json")

    private fun bridge(): EditingBridge = EditingBridge { payload ->
        Row06HostBridge.call("editing", JSONObject(payload)).toString()
    }

    private fun addRequest(
        files: Map<String, String>,
        date: String,
        category: String,
        direction: String,
        hours: Double,
        status: String = "planned",
        reviewId: String? = null,
        writeTimestamp: String? = null,
    ) = AddEntryRequest(
        year = 2026,
        date = LocalDate.parse(date),
        category = category,
        direction = direction,
        hours = hours,
        comment = "row6 test",
        status = status,
        files = files,
        reviewId = reviewId,
        writeTimestamp = writeTimestamp,
    )

    private fun acceptedLedger(files: Map<String, String>): String {
        assertTrue(files.containsKey("leave_years/2026.json"))
        return files.getValue("leave_years/2026.json")
    }

    @Test
    fun parentalQuestionAndReplayUseSameSnapshot() = runBlocking {
        val bridge = bridge()
        var files = fixtureFiles()

        // Establish the 480 h PPL grant (Jun 1) and the 8 h use (Jul 1).
        files = files + bridge.previewAddEntry(
            addRequest(files, "2026-06-01", "ppl", "earned", 480.0, status = "approved"),
        ).files
        files = files + bridge.previewAddEntry(
            addRequest(files, "2026-07-01", "ppl", "used", 8.0, status = "approved"),
        ).files

        // Manual FMLA on the same date must ask before it can publish.
        val preview = bridge.previewAddEntry(addRequest(files, "2026-07-01", "fmla", "used", 4.0))
        assertTrue(preview.files.isEmpty())
        assertEquals(1, preview.questions.size)
        assertEquals("POSSIBLE_DUPLICATE_FMLA", preview.questions[0].code)
        assertEquals(LocalDate.parse("2026-07-01"), preview.questions[0].date)
        val reviewId = checkNotNull(preview.reviewId)
        val timestamp = checkNotNull(preview.writeTimestamp)

        // Yes: replay the same request with the returned ID/timestamp pair.
        val replay = bridge.previewAddEntry(
            addRequest(files, "2026-07-01", "fmla", "used", 4.0, reviewId = reviewId, writeTimestamp = timestamp),
        )
        assertTrue(replay.questions.isEmpty())
        val ledger = JSONObject(acceptedLedger(replay.files))
        val fmla = (0 until ledger.getJSONArray("transactions").length())
            .map { ledger.getJSONArray("transactions").getJSONObject(it) }
            .first { it.optString("date") == "2026-07-01" && it.optString("category") == "fmla" }
        assertEquals(4.0, fmla.getDouble("hours"), 0.0001)
        assertTrue(fmla.optBoolean("fmla_overlap_acknowledged"))
    }

    @Test
    fun blockedOrStaleNeverReturnsFiles() = runBlocking {
        val bridge = bridge()
        var files = fixtureFiles()
        files = files + bridge.previewAddEntry(
            addRequest(files, "2026-06-01", "ppl", "earned", 480.0, status = "approved"),
        ).files

        // A duplicate dated grant hard-blocks before any review.
        val duplicate = runCatching {
            bridge.previewAddEntry(addRequest(files, "2026-06-01", "ppl", "earned", 480.0, status = "approved"))
        }.exceptionOrNull()
        assertTrue(duplicate is CoreError.Read)
        assertEquals("DUPLICATE_PPL_EVENT", (duplicate as CoreError).code)

        // A pending question replayed against a changed ledger goes stale.
        files = files + bridge.previewAddEntry(
            addRequest(files, "2026-07-01", "ppl", "used", 8.0, status = "approved"),
        ).files
        val preview = bridge.previewAddEntry(addRequest(files, "2026-07-01", "fmla", "used", 4.0))
        assertEquals(1, preview.questions.size)
        val changed = files + (
            "leave_years/2026.json" to JSONObject(files.getValue("leave_years/2026.json"))
                .put("changed_marker", true).toString()
            )
        val stale = runCatching {
            bridge.previewAddEntry(
                addRequest(
                    changed,
                    "2026-07-01",
                    "fmla",
                    "used",
                    4.0,
                    reviewId = preview.reviewId,
                    writeTimestamp = preview.writeTimestamp,
                ),
            )
        }.exceptionOrNull()
        assertTrue(stale is CoreError.Read)
        assertEquals("STALE_REVIEW", (stale as CoreError).code)
    }

    @Test
    fun dayOptionsCarryTheStoredDescription() = runBlocking {
        // Issue #100: the day-options rows surface the transaction
        // description so the edit screen can show it per instance.
        val bridge = bridge()
        val config = fixtureConfig()
        val ledger = fixtureFiles().getValue("leave_years/2026.json")
        val accrual = bridge.dayOptions(2026, LocalDate.parse("2026-01-24"), ledger, config)
        val annual = accrual.rows.single { it.category == "annual" }
        assertEquals("Automatic annual leave accrual for pay period 1", annual.description)
        val sick = accrual.rows.single { it.category == "sick" }
        assertEquals("Automatic sick leave accrual for pay period 1", sick.description)
        // A user-entered row without a comment stays blank.
        val manual = bridge.dayOptions(2026, LocalDate.parse("2026-01-13"), ledger, config)
            .rows.single { it.category == "annual" && it.direction == "used" }
        assertEquals("", manual.description)
    }

    @Test
    fun dayOptionsResolveTheIncrementFromTheSavedDefaults() = runBlocking {
        // The fixture's saved 0.25 h increment flows through the shared
        // defaults projection, not a Kotlin fallback.
        val bridge = bridge()
        val ledger = fixtureFiles().getValue("leave_years/2026.json")
        val fixture = bridge.dayOptions(2026, LocalDate.parse("2026-01-16"), ledger, fixtureConfig())
        assertEquals(0.25, fixture.timeIncrementHours, 0.0)

        // A custom saved increment rides along for the hour hint.
        val custom = JSONObject()
            .put("schema_version", 1)
            .put(
                "defaults",
                JSONObject().put("time_increment_hours", 0.5),
            )
            .toString()
        val options = bridge.dayOptions(2026, LocalDate.parse("2026-01-16"), ledger, custom)
        assertEquals(0.5, options.timeIncrementHours, 0.0)

        // An absent config falls back to the shared 0.25 h default.
        val absent = bridge.dayOptions(2026, LocalDate.parse("2026-01-16"), ledger, null)
        assertEquals(0.25, absent.timeIncrementHours, 0.0)

        // An unusable saved increment falls back individually.
        val broken = JSONObject()
            .put("schema_version", 1)
            .put(
                "defaults",
                JSONObject().put("time_increment_hours", "nonsense"),
            )
            .toString()
        val fallback = bridge.dayOptions(2026, LocalDate.parse("2026-01-16"), ledger, broken)
        assertEquals(0.25, fallback.timeIncrementHours, 0.0)
    }
}
