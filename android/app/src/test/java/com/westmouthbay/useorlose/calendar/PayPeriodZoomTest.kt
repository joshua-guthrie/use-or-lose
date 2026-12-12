package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * Issue #105: the pinch-zoom clamping rules, pinned without a device:
 * fit-to-screen default, aspect-preserving uniform scale, bounded pan.
 */
class PayPeriodZoomTest {

    @Test
    fun scaleStaysInsideTheFitToScreenAndMaximumBounds() {
        assertEquals(1f, PayPeriodZoom.clampedScale(1f, 1f))
        assertEquals(2f, PayPeriodZoom.clampedScale(1f, 2f))
        assertEquals(6f, PayPeriodZoom.clampedScale(3f, 4f))
        assertEquals(1f, PayPeriodZoom.clampedScale(2f, 0.25f))
    }

    @Test
    fun offsetIsZeroAtFitToScreen() {
        assertEquals(
            Offset.Zero,
            PayPeriodZoom.clampedOffset(Offset(500f, 300f), 1f, Size(1080f, 350f), Size(1080f, 350f)),
        )
    }

    @Test
    fun offsetIsClampedToHalfTheOverflowWhileZoomed() {
        // Content fits the 1080x350 viewport at 349.09 h (the sheet's 712/2200
        // aspect). At 2x the sheet is 2160x698.18, overflowing 1080x348.18 ->
        // max pan +-540 / +-174.09.
        val clamped = PayPeriodZoom.clampedOffset(
            Offset(5000f, -2000f),
            2f,
            Size(1080f, 350f),
            Size(1080f, 349.09f),
        )
        assertEquals(540f, clamped.x, 0.01f)
        assertEquals(-174.09f, clamped.y, 0.01f)
        // A small pan inside the bounds passes through unchanged.
        assertEquals(
            Offset(40f, -25f),
            PayPeriodZoom.clampedOffset(Offset(40f, -25f), 2f, Size(1080f, 350f), Size(1080f, 349.09f)),
        )
    }
}
