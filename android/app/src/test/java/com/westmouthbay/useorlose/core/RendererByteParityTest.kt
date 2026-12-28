package com.westmouthbay.useorlose.core

import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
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

    private fun combinedPayload(entryId: String, family: String, profile: String, resultName: String): JSONObject {
        val entry = manifestEntry(entryId)
        return JSONObject()
            .put("family", family)
            .put("profile", profile)
            .put("renderer_version", entry.getString("renderer_version"))
            .put("assets_version", entry.getString("assets_version"))
            .put("result", typedResult(resultName))
    }

    private fun assertCombinedParity(entryId: String, payload: JSONObject, expectEmptyRegions: Boolean = false) {
        val entry = manifestEntry(entryId)
        val response = Row08HostBridge.call("render_png_with_hit_regions", payload)
        assertTrue("Bridge call failed: $response", response.getBoolean("ok"))
        // Issue #221: the combined route draws exactly once.
        assertEquals("Combined route must draw exactly once ($entryId)", 1, response.getInt("draw_count"))
        // The probe's self-reported hash/size describe the raw PNG bytes, not
        // the JSON - and the driver recomputed both independently, so two
        // equal self-reported values never decide parity alone.
        assertEquals(response.getString("sha256"), response.getString("probe_sha256"))
        assertEquals(response.getLong("size"), response.getLong("probe_size"))
        assertEquals(
            "Byte mismatch for $entryId (combined PNG bytes differ from the desktop golden)",
            entry.getString("sha256"),
            response.getString("sha256"),
        )
        assertEquals(entry.getLong("size"), response.getLong("size"))
        assertEquals(entry.getJSONArray("dimensions").getInt(0), response.getInt("width"))
        assertEquals(entry.getJSONArray("dimensions").getInt(1), response.getInt("height"))
        // RenderedArtifact.fromJson on the real combined envelope result.
        val artifact = RenderedArtifact.fromJson(response.getJSONObject("combined_result"))
        assertArrayEquals(
            "Combined PNG bytes differ from the legacy render_png bytes",
            java.util.Base64.getDecoder().decode(response.getString("legacy_b64")),
            artifact.bytes,
        )
        assertEquals(entry.getString("sha256"), artifact.sha256)
        assertEquals(entry.getLong("size"), artifact.size)
        // Every ordered (key,x0,y0,x1,y1) matches the old region-only path.
        val combinedRegions = artifact.regions
        assertNotNull("Combined envelope must carry a regions array", combinedRegions)
        val legacyRegions = response.getJSONArray("legacy_regions")
        assertEquals("Region count for $entryId", legacyRegions.length(), combinedRegions!!.size)
        for (index in 0 until legacyRegions.length()) {
            val legacy = legacyRegions.getJSONObject(index)
            val combined = combinedRegions[index]
            assertEquals("key[$index]", legacy.getString("key"), combined.key)
            assertEquals("x0[$index]", legacy.getInt("x0"), combined.x0)
            assertEquals("y0[$index]", legacy.getInt("y0"), combined.y0)
            assertEquals("x1[$index]", legacy.getInt("x1"), combined.x1)
            assertEquals("y1[$index]", legacy.getInt("y1"), combined.y1)
        }
        if (expectEmptyRegions) {
            assertTrue("$entryId regions must be a present empty array", combinedRegions.isEmpty())
        }
    }

    private fun assertCompactParity(entryId: String, payload: JSONObject) {
        // Hi-res combined parity: the raw bytes and regions are compared in
        // the Python driver (it fails on inequality), so only the recomputed
        // hash/size, IHDR dimensions, region data and draw count travel to
        // this JVM - the ~27 MiB pay-period PNG is never Base64'd twice into
        // a host JVM JSONObject.
        val entry = manifestEntry(entryId)
        val response = Row08HostBridge.call("render_png_with_hit_regions_compact", payload)
        assertTrue("Bridge call failed: $response", response.getBoolean("ok"))
        assertEquals("Combined route must draw exactly once ($entryId)", 1, response.getInt("draw_count"))
        assertEquals(response.getString("sha256"), response.getString("probe_sha256"))
        assertEquals(response.getLong("size"), response.getLong("probe_size"))
        assertEquals(
            "Byte mismatch for $entryId (combined hi-res PNG bytes differ from the desktop golden)",
            entry.getString("sha256"),
            response.getString("sha256"),
        )
        assertEquals(entry.getLong("size"), response.getLong("size"))
        assertEquals(entry.getJSONArray("dimensions").getInt(0), response.getInt("width"))
        assertEquals(entry.getJSONArray("dimensions").getInt(1), response.getInt("height"))
        assertFalse("hi-res Base64 must not travel through the host JVM", response.has("combined_result"))
        assertFalse("hi-res Base64 must not travel through the host JVM", response.has("legacy_b64"))
        val combinedRegions = response.getJSONArray("regions")
        val legacyRegions = response.getJSONArray("legacy_regions")
        assertEquals(legacyRegions.length(), combinedRegions.length())
        for (index in 0 until legacyRegions.length()) {
            assertEquals(
                "region[$index]",
                legacyRegions.getJSONObject(index).toString(),
                combinedRegions.getJSONObject(index).toString(),
            )
        }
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

    @Test
    fun combinedFormatMatchesLegacyBytesAndRegionsAcrossTheStandardMatrix() {
        // Issue #221 matrix (standard profiles): one combined call draws once
        // and returns the exact legacy PNG bytes and ordered regions. The
        // month graphic legitimately carries a present empty regions array.
        val cases = listOf(
            listOf("balance-annual", "balance", "balance-1610", "balance-annual"),
            listOf("comparison-annual", "comparison", "balance-1610", "comparison-annual"),
            listOf("seasonality-month", "seasonality", "analytics-1610", "seasonality-month"),
            listOf("heatmap-year", "heatmap", "analytics-1610", "heatmap-year"),
            listOf("heatmap-monthly", "heatmap", "analytics-1610", "heatmap-monthly"),
            listOf("cumulative-annual", "cumulative", "analytics-1610", "cumulative-annual"),
            listOf("month-2026-01", "month", "month-1920", "month-2026-01"),
            listOf("pay_period", "pay_period", "pay-period-2200", "pay-period-2026"),
        )
        for ((entryId, family, profile, resultName) in cases) {
            assertCombinedParity(
                entryId,
                combinedPayload(entryId, family, profile, resultName),
                expectEmptyRegions = entryId == "month-2026-01",
            )
        }
    }

    @Test
    fun combinedRegionsMatchTheIndependentRegionGoldens() {
        // The combined route's ordered regions must match the independent
        // committed region files where they exist - not only the old path's
        // regions for the same draw. (heatmap-month has a region golden but
        // no frozen typed result file, so it is covered by the desktop
        // hit-region suite instead.)
        val cases = listOf(
            listOf("balance-annual", "balance", "balance-1610"),
            listOf("heatmap-year", "heatmap", "analytics-1610"),
        )
        for ((entryId, family, profile) in cases) {
            val response = Row08HostBridge.call(
                "render_png_with_hit_regions",
                combinedPayload(entryId, family, profile, entryId),
            )
            assertTrue("Bridge call failed: $response", response.getBoolean("ok"))
            assertEquals("Combined route must draw exactly once ($entryId)", 1, response.getInt("draw_count"))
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
    }

    @Test
    fun combinedCompactHiResMatchesTheDesktopGoldensWithoutShippingBase64() {
        // Issue #221 matrix (hi-res profiles): the driver compares the raw
        // bytes and regions against the legacy paths in Python and fails on
        // inequality; the JVM pins the recomputed hash/size and IHDR
        // dimensions to the manifest. Large draws run sequentially.
        val cases = listOf(
            listOf("balance-annual-hi", "balance", "balance-6440", "balance-annual"),
            listOf("heatmap-monthly-hi", "heatmap", "heatmap-monthly-3456", "heatmap-monthly"),
            listOf("pay_period-hi", "pay_period", "pay-period-8800", "pay-period-2026"),
        )
        for ((entryId, family, profile, resultName) in cases) {
            assertCompactParity(entryId, combinedPayload(entryId, family, profile, resultName))
        }
    }

    @Test
    fun fourXBalanceRegionsScaleLikeTheStandardGolden() {
        // Issue #221 + #114: the 4x balance re-render's inclusive rectangles
        // expand an inclusive base span [x0..x1] to the canvas pixels
        // [x0*4 .. (x1+1)*4 - 1], and the IHDR is exactly 4x the standard
        // canvas. The hi-res bytes pin the hi-res golden via the compact
        // route (see combinedCompactHiResMatchesTheDesktopGoldensWithoutShippingBase64).
        val standard = Row08HostBridge.call(
            "render_png_with_hit_regions",
            combinedPayload("balance-annual", "balance", "balance-1610", "balance-annual"),
        )
        assertTrue("Bridge call failed: $standard", standard.getBoolean("ok"))
        val hiRes = Row08HostBridge.call(
            "render_png_with_hit_regions_compact",
            combinedPayload("balance-annual-hi", "balance", "balance-6440", "balance-annual"),
        )
        assertTrue("Bridge call failed: $hiRes", hiRes.getBoolean("ok"))
        assertEquals("4x balance IHDR width", standard.getInt("width") * 4, hiRes.getInt("width"))
        assertEquals("4x balance IHDR height", standard.getInt("height") * 4, hiRes.getInt("height"))
        assertEquals(
            "4x balance bytes pin the hi-res golden",
            manifestEntry("balance-annual-hi").getString("sha256"),
            hiRes.getString("sha256"),
        )

        val expected = hitRegionGolden("balance-annual")
        val actual = hiRes.getJSONArray("regions")
        assertEquals(expected.length(), actual.length())
        for (index in 0 until expected.length()) {
            val golden = expected.getJSONObject(index)
            val region = actual.getJSONObject(index)
            val scale = 4
            assertEquals("key[$index]", golden.getString("key"), region.getString("key"))
            assertEquals("x0[$index]", golden.getInt("x0") * scale, region.getInt("x0"))
            assertEquals("y0[$index]", golden.getInt("y0") * scale, region.getInt("y0"))
            assertEquals("x1[$index]", (golden.getInt("x1") + 1) * scale - 1, region.getInt("x1"))
            assertEquals("y1[$index]", (golden.getInt("y1") + 1) * scale - 1, region.getInt("y1"))
        }
    }

    @Test
    fun emptyDataComparisonMatchesTheLegacyEmptyPath() {
        // Issue #221: an empty-data chart (the comparison result with only
        // its points removed) renders identically through the combined and
        // the legacy paths - same bytes, same regions - and provably differs
        // from the populated golden (the modification took effect).
        val payload = combinedPayload("comparison-annual", "comparison", "balance-1610", "comparison-annual")
        payload.getJSONObject("result").put("points", JSONArray())
        val response = Row08HostBridge.call("render_png_with_hit_regions", payload)
        assertTrue("Bridge call failed: $response", response.getBoolean("ok"))
        assertEquals(1, response.getInt("draw_count"))
        assertEquals(response.getString("sha256"), response.getString("probe_sha256"))
        assertEquals(response.getLong("size"), response.getLong("probe_size"))
        assertTrue(
            "the emptied chart must differ from the populated golden",
            response.getString("sha256") != manifestEntry("comparison-annual").getString("sha256"),
        )
        val artifact = RenderedArtifact.fromJson(response.getJSONObject("combined_result"))
        assertArrayEquals(
            "combined empty-data bytes differ from the legacy empty path",
            java.util.Base64.getDecoder().decode(response.getString("legacy_b64")),
            artifact.bytes,
        )
        val combinedRegions = response.getJSONArray("regions")
        val legacyRegions = response.getJSONArray("legacy_regions")
        assertEquals(legacyRegions.length(), combinedRegions.length())
        for (index in 0 until legacyRegions.length()) {
            assertEquals(
                "empty-data region[$index]",
                legacyRegions.getJSONObject(index).toString(),
                combinedRegions.getJSONObject(index).toString(),
            )
        }
    }

    @Test
    fun combinedFormatRejectsInvalidRequestsWithTypedFailures() {
        // Issue #221: the combined format keeps the exact "png" validation
        // contract - a non-dict payload, an unknown profile and an unknown
        // family are each INVALID_REQUEST on field payload with no partial
        // result. These run through the real useorlose_probe.call in the
        // packaged bridge subset.
        fun probe(envelope: JSONObject): JSONObject =
            Row08HostBridge.call(
                "probe_render_artifact",
                JSONObject().put("envelope", envelope),
            ).getJSONObject("probe")

        fun assertTypedFailure(probeResponse: JSONObject) {
            assertFalse("expected a failed envelope: $probeResponse", probeResponse.getBoolean("ok"))
            assertEquals("INVALID_REQUEST", probeResponse.getJSONObject("error").getString("code"))
            assertEquals("payload", probeResponse.getJSONObject("error").getString("field"))
            assertFalse("no partial result may be present", probeResponse.has("result"))
        }

        val nonDictPayload = probe(
            JSONObject()
                .put("schema_version", 1)
                .put("operation", "render_artifact")
                .put(
                    "request",
                    JSONObject().put("format", "png_with_hit_regions").put("payload", "not-an-object"),
                ),
        )
        assertTypedFailure(nonDictPayload)

        val unknownProfile = combinedPayload("balance-annual", "balance", "balance-1610", "balance-annual")
        unknownProfile.put("profile", "nope-1610")
        assertTypedFailure(
            probe(
                JSONObject()
                    .put("schema_version", 1)
                    .put("operation", "render_artifact")
                    .put(
                        "request",
                        JSONObject().put("format", "png_with_hit_regions").put("payload", unknownProfile),
                    ),
            ),
        )

        val unknownFamily = combinedPayload("balance-annual", "balance", "balance-1610", "balance-annual")
        unknownFamily.put("family", "bogus")
        assertTypedFailure(
            probe(
                JSONObject()
                    .put("schema_version", 1)
                    .put("operation", "render_artifact")
                    .put(
                        "request",
                        JSONObject().put("format", "png_with_hit_regions").put("payload", unknownFamily),
                    ),
            ),
        )
    }
}
