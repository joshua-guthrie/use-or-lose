package com.westmouthbay.useorlose.core

import org.json.JSONObject
import org.json.JSONTokener
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Byte-parity matrix between the bridged renderer subset and the desktop
 * goldens: the exact typed results and fixture stores recorded under
 * `tests/goldens/` must render to the exact bytes the desktop capture tools
 * recorded (`tests/goldens/renderer/manifest.json`). Any difference fails the
 * test - there is no skip path.
 */
class RendererByteParityTest {

    private fun repoRoot(): File {
        for (candidate in listOf(File("."), File(".."), File("../.."))) {
            if (File(candidate, "tests/goldens/renderer/manifest.json").isFile) return candidate
        }
        error("Repository root not found from ${File(".").absolutePath}")
    }

    private fun json(path: File): JSONObject = JSONObject(JSONTokener(path.readText()))

    private fun manifestEntry(id: String): JSONObject {
        val manifest = json(File(repoRoot(), "tests/goldens/renderer/manifest.json"))
        val entries = manifest.getJSONArray("entries")
        for (index in 0 until entries.length()) {
            val entry = entries.getJSONObject(index)
            if (entry.getString("id") == id) return entry
        }
        error("No renderer golden entry: $id")
    }

    private fun typedResult(name: String): JSONObject =
        json(File(repoRoot(), "tests/goldens/results/$name.json"))

    private fun fixtureFiles(): JSONObject {
        val names = listOf("config.json", "leave_years/2026.json", "holiday_cache/federal_holidays_2026.json")
        val root = listOf(File("qa/fixtures/calendar-2026"), File("../qa/fixtures/calendar-2026"))
            .first { File(it, names.first()).isFile }
        val files = JSONObject()
        for (name in names) files.put(name, json(File(root, name)))
        return files
    }

    private fun assertParity(entryId: String, payload: JSONObject, operation: String = "render_png") {
        val entry = manifestEntry(entryId)
        val response = Row08HostBridge.call(operation, payload)
        assertTrue("Bridge call failed: $response", response.getBoolean("ok"))
        assertEquals(
            "Byte mismatch for $entryId (bridged bytes differ from the desktop golden)",
            entry.getString("sha256"),
            response.getString("sha256"),
        )
        assertEquals(entry.getLong("size"), response.getLong("size"))
    }

    @Test
    fun balanceAnnualBytesMatchDesktopGolden() {
        val entry = manifestEntry("balance-annual")
        val payload = JSONObject()
            .put("family", "balance")
            .put("profile", "balance-1610")
            .put("renderer_version", entry.getString("renderer_version"))
            .put("assets_version", entry.getString("assets_version"))
            .put("result", typedResult("balance-annual"))
        assertParity("balance-annual", payload)
    }

    @Test
    fun monthGraphicBytesMatchDesktopGolden() {
        val entry = manifestEntry("month-2026-01")
        val payload = JSONObject()
            .put("family", "month")
            .put("profile", "month-1920")
            .put("renderer_version", entry.getString("renderer_version"))
            .put("assets_version", entry.getString("assets_version"))
            .put("result", typedResult("month-2026-01"))
        assertParity("month-2026-01", payload)
    }

    @Test
    fun calendarPdfBytesMatchDesktopGolden() {
        val payload = JSONObject()
            .put("files", fixtureFiles())
            .put("year", 2026)
            .put("month", 1)
            .put("local_date", "2026-01-16")
            .put("first_weekday", 6)
        assertParity("calendar-pdf", payload, operation = "render_calendar_pdf")
    }
}
