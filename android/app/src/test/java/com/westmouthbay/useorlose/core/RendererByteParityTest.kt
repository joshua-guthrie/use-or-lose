package com.westmouthbay.useorlose.core

import org.json.JSONArray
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

    private fun hitRegionEntry(id: String): JSONObject {
        val manifest = json(File(repoRoot(), "tests/goldens/renderer/hit_regions/manifest.json"))
        val entries = manifest.getJSONArray("entries")
        for (index in 0 until entries.length()) {
            val entry = entries.getJSONObject(index)
            if (entry.getString("id") == id) return entry
        }
        error("No hit-region golden entry: $id")
    }

    private fun hitRegionGolden(id: String): JSONArray =
        JSONArray(JSONTokener(File(repoRoot(), "tests/goldens/renderer/hit_regions/$id.json").readText()))

    private fun assertHitRegionParity(entryId: String, payload: JSONObject) {
        val entry = hitRegionEntry(entryId)
        val response = Row08HostBridge.call("render_png_hit_regions", payload)
        assertTrue("Bridge call failed: $response", response.getBoolean("ok"))
        assertEquals(
            "Hit-region mismatch for $entryId (bridged regions differ from the desktop golden)",
            entry.getString("sha256"),
            response.getString("sha256"),
        )
        assertEquals(entry.getInt("count"), response.getInt("count"))
        assertEquals(entry.getLong("size"), response.getLong("size"))
        // Exact ordered region list (key + rect), so a hash collision or a
        // reordered list cannot hide a geometry difference.
        val expected = hitRegionGolden(entryId)
        val actual = response.getJSONArray("regions")
        assertEquals("Region count for $entryId", expected.length(), actual.length())
        for (index in 0 until expected.length()) {
            val expectedRegion = expected.getJSONObject(index)
            val actualRegion = actual.getJSONObject(index)
            assertEquals("key[$index]", expectedRegion.getString("key"), actualRegion.getString("key"))
            assertEquals("x0[$index]", expectedRegion.getInt("x0"), actualRegion.getInt("x0"))
            assertEquals("y0[$index]", expectedRegion.getInt("y0"), actualRegion.getInt("y0"))
            assertEquals("x1[$index]", expectedRegion.getInt("x1"), actualRegion.getInt("x1"))
            assertEquals("y1[$index]", expectedRegion.getInt("y1"), actualRegion.getInt("y1"))
        }
    }

    private fun hitRegionPayload(family: String, profile: String, resultName: String): JSONObject {
        val entry = manifestEntry(resultName)
        return JSONObject()
            .put("family", family)
            .put("profile", profile)
            .put("renderer_version", entry.getString("renderer_version"))
            .put("assets_version", entry.getString("assets_version"))
            .put("result", typedResult(resultName))
    }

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

    @Test
    fun balanceAnnualHitRegionsMatchDesktopGolden() {
        assertHitRegionParity(
            "balance-annual",
            hitRegionPayload("balance", "balance-1610", "balance-annual"),
        )
    }

    @Test
    fun heatmapYearHitRegionsMatchDesktopGolden() {
        assertHitRegionParity(
            "heatmap-year",
            hitRegionPayload("heatmap", "analytics-1610", "heatmap-year"),
        )
    }

    @Test
    fun hiResRendersMatchDesktopGoldens() {
        // Issue #114: the zoom/share hi-res artifacts are TRUE re-renders at
        // a larger canvas scale (4x for the zoomable families, 2x for the
        // month graphic), pinned to the desktop goldens like every other
        // render. The typed results are the same files the standard entries
        // use.
        val cases = listOf(
            Triple("balance-annual-hi", "balance-6440", "balance-annual"),
            Triple("seasonality-month-hi", "analytics-6440", "seasonality-month"),
            Triple("heatmap-monthly-hi", "heatmap-monthly-3456", "heatmap-monthly"),
            Triple("cumulative-annual-hi", "analytics-6440", "cumulative-annual"),
            Triple("month-2026-01-hi", "month-3840", "month-2026-01"),
            Triple("pay_period-hi", "pay-period-8800", "pay-period-2026"),
        )
        for ((entryId, profile, resultName) in cases) {
            val entry = manifestEntry(entryId)
            val payload = JSONObject()
                .put("family", entry.getString("family"))
                .put("profile", profile)
                .put("renderer_version", entry.getString("renderer_version"))
                .put("assets_version", entry.getString("assets_version"))
                .put("result", typedResult(resultName))
            assertParity(entryId, payload)
        }
    }
}
