package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.HitRegion
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Test

/**
 * Row 8 tap wiring, admission brief §3: the single uniform FillWidth scale,
 * the tap-to-PNG mapping, and inclusive-rectangle hit-testing. Pure - no
 * device, no Compose.
 */
class ReportHitTestTest {

    private fun region(key: String, x0: Int, y0: Int, x1: Int, y1: Int) =
        HitRegion(key = key, x0 = x0, y0 = y0, x1 = x1, y1 = y1)

    @Test
    fun scaleDividesTheDisplayedWidthByTheBitmapWidth() {
        // balance-1610 displayed at 350 px width.
        assertEquals(350f / 1610f, ReportHitTest.scaleFor(350f, 1610), 0f)
        // analytics-1610 displayed at 1080 px width.
        assertEquals(1080f / 1610f, ReportHitTest.scaleFor(1080f, 1610), 0f)
    }

    @Test
    fun scaleRejectsDegenerateInputs() {
        assertThrows(IllegalArgumentException::class.java) {
            ReportHitTest.scaleFor(0f, 1610)
        }
        assertThrows(IllegalArgumentException::class.java) {
            ReportHitTest.scaleFor(350f, 0)
        }
    }

    @Test
    fun tapMapsThroughTheUniformScale() {
        val scale = ReportHitTest.scaleFor(350f, 1610)
        val (pngX, pngY) = ReportHitTest.toPng(scale, 35f, 70f)
        assertEquals(161f, pngX, 0.001f)
        assertEquals(322f, pngY, 0.001f)
    }

    @Test
    fun regionContainmentIsInclusiveOnBothEnds() {
        val regions = listOf(region("a", 10, 20, 30, 40))
        // Corners are inside.
        assertEquals("a", ReportHitTest.regionAt(regions, 10f, 20f)?.key)
        assertEquals("a", ReportHitTest.regionAt(regions, 30f, 40f)?.key)
        assertEquals("a", ReportHitTest.regionAt(regions, 20f, 30f)?.key)
    }

    @Test
    fun tapOutsideEveryRegionSelectsNothing() {
        val regions = listOf(region("a", 10, 20, 30, 40))
        assertNull(ReportHitTest.regionAt(regions, 9f, 30f))
        assertNull(ReportHitTest.regionAt(regions, 31f, 30f))
        assertNull(ReportHitTest.regionAt(regions, 20f, 19f))
        assertNull(ReportHitTest.regionAt(regions, 20f, 41f))
    }

    @Test
    fun firstRegionInDrawOrderWinsWhenRectsTouch() {
        val regions = listOf(region("first", 10, 20, 30, 40), region("second", 10, 20, 30, 40))
        assertEquals("first", ReportHitTest.regionAt(regions, 15f, 25f)?.key)
    }

    @Test
    fun anEmptyRegionListSelectsNothing() {
        assertNull(ReportHitTest.regionAt(emptyList(), 0f, 0f))
    }
}
