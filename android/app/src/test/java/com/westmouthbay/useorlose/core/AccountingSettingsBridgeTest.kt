package com.westmouthbay.useorlose.core

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.time.LocalDate
import kotlinx.coroutines.runBlocking

/**
 * The 6B bridge wire against the real packaged-source Python bridge: the
 * settings view/preview run through the isolated host transport with the
 * shared validator deciding every value and error.
 */
class AccountingSettingsBridgeTest {

    private fun fixtureFiles(): Map<String, String> {
        val root = listOf(File("qa/fixtures/calendar-2026"), File("../qa/fixtures/calendar-2026"))
            .firstOrNull { it.isDirectory } ?: error("Calendar fixture not found")
        return mapOf(
            "config.json" to File(root, "config.json").readText(Charsets.UTF_8),
            "leave_years/2026.json" to File(root, "leave_years/2026.json").readText(Charsets.UTF_8),
        )
    }

    private fun bridge(): MaintenanceBridge = MaintenanceBridge { payload ->
        Row06HostBridge.call("maintenance", JSONObject(payload)).toString()
    }

    private fun storeFiles(): StoreFiles = StoreFiles(fixtureFiles())

    @Test
    fun clearNoCapAndZeroMatchPython() = runBlocking {
        val bridge = bridge()
        val store = storeFiles()

        // Set an annual override, then clear it back to the default.
        val setAnnual = bridge.previewSettings(
            store,
            JSONObject().put(
                "rules.annual.carryover_limit_hours",
                JSONObject().put("op", "set").put("value", 300),
            ),
            LocalDate.parse("2026-10-01"),
        )
        val configWithOverride = setAnnual.files.getValue("config.json")
        val view = bridge.settingsView(StoreFiles(store.files + ("config.json" to configWithOverride)))
        val annualEntry = view.preview.getJSONObject("fields").getJSONObject("rules.annual.carryover_limit_hours")
        assertEquals(300, annualEntry.getInt("value"))
        assertEquals("override", annualEntry.getString("origin"))

        val cleared = bridge.previewSettings(
            StoreFiles(store.files + ("config.json" to configWithOverride)),
            JSONObject().put("rules.annual.carryover_limit_hours", JSONObject().put("op", "use_default")),
            LocalDate.parse("2026-10-01"),
        )
        val clearedView = cleared.preview.getJSONObject("fields").getJSONObject("rules.annual.carryover_limit_hours")
        assertEquals(240, clearedView.getInt("value"))
        assertEquals("default", clearedView.getString("origin"))
        val clearedConfig = JSONObject(cleared.files.getValue("config.json"))
        assertTrue(!clearedConfig.getJSONObject("rules").getJSONObject("annual").has("carryover_limit_hours"))

        // Sick no-cap writes explicit null; explicit zero is a value.
        val noCap = bridge.previewSettings(
            StoreFiles(store.files + ("config.json" to configWithOverride)),
            JSONObject().put("rules.sick.carryover_limit_hours", JSONObject().put("op", "no_cap")),
            LocalDate.parse("2026-10-01"),
        )
        val sickAfter = noCap.preview.getJSONObject("fields").getJSONObject("rules.sick.carryover_limit_hours")
        assertTrue(sickAfter.isNull("value"))

        val zero = bridge.previewSettings(
            StoreFiles(store.files + ("config.json" to configWithOverride)),
            JSONObject().put("rules.credit.max_carryover_hours", JSONObject().put("op", "set").put("value", 0)),
            LocalDate.parse("2026-10-01"),
        )
        val creditAfter = zero.preview.getJSONObject("fields").getJSONObject("rules.credit.max_carryover_hours")
        assertEquals(0, creditAfter.getInt("value"))
        assertEquals("override", creditAfter.getString("origin"))
    }

    @Test
    fun policyErrorsKeepPythonFieldAndCode() = runBlocking {
        val bridge = bridge()
        val store = storeFiles()

        // Enabling time-off award expiry without a duration fails with the
        // frozen conflict message on the requested field.
        val awardExpiry = runCatching {
            bridge.previewSettings(
                store,
                JSONObject().put("rules.time_off_award.expires", JSONObject().put("op", "set").put("value", true)),
                LocalDate.parse("2026-10-01"),
            )
        }.exceptionOrNull()
        assertTrue(awardExpiry is CoreError.Read)
        assertEquals("SETTINGS_CONFLICT", (awardExpiry as CoreError).code)
        assertEquals("rules.time_off_award.expires", awardExpiry.field)

        // A negative cap is refused with the hours code on the cap field.
        val negativeCap = runCatching {
            bridge.previewSettings(
                store,
                JSONObject().put("rules.annual.carryover_limit_hours", JSONObject().put("op", "set").put("value", -1)),
                LocalDate.parse("2026-10-01"),
            )
        }.exceptionOrNull()
        assertTrue(negativeCap is CoreError.Read)
        assertEquals("SETTINGS_INVALID_HOURS", (negativeCap as CoreError).code)

        // PPL policy is not editable here.
        val pplEdit = runCatching {
            bridge.previewSettings(
                store,
                JSONObject().put("rules.ppl.expires", JSONObject().put("op", "set").put("value", false)),
                LocalDate.parse("2026-10-01"),
            )
        }.exceptionOrNull()
        assertTrue(pplEdit is CoreError.Read)
        assertEquals("SETTINGS_UNSUPPORTED_FIELD", (pplEdit as CoreError).code)
    }

    @Test
    fun previewContainsOnlyReviewedConfig() = runBlocking {
        val bridge = bridge()
        val store = storeFiles()

        val preview = bridge.previewSettings(
            store,
            JSONObject().put("rules.annual.carryover_limit_hours", JSONObject().put("op", "set").put("value", 300)),
            LocalDate.parse("2026-10-01"),
        )
        // Only config.json is ever returned for a settings change.
        assertEquals(setOf("config.json"), preview.files.keys)
        val review = preview.preview.getJSONArray("review")
        assertEquals(1, review.length())
        assertEquals("rules.annual.carryover_limit_hours", review.getJSONObject(0).getString("field"))

        // A true no-op returns no files at all.
        val noOp = bridge.previewSettings(
            store,
            JSONObject().put("rules.annual.carryover_limit_hours", JSONObject().put("op", "set").put("value", 240)),
            LocalDate.parse("2026-10-01"),
        )
        assertTrue(noOp.files.isEmpty())
    }
}
