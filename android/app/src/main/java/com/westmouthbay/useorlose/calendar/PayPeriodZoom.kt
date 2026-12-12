package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size

/**
 * Issue #105: the pure pinch-zoom math for the pay-period table display.
 *
 * The UI applies one uniform scale to both axes (aspect preserved) and pans
 * the zoomed sheet; this object carries only the clamping rules so the JVM
 * unit tests can pin them without a device:
 *
 * - the scale stays between [MIN_SCALE] (fit to screen, the default) and
 *   [MAX_SCALE];
 * - at fit-to-screen the offset is always zero (the sheet cannot drift);
 * - while zoomed, the pan is clamped so the sheet always still covers the
 *   viewport (no gaps at the edges).
 */
object PayPeriodZoom {

    /** Fit-to-screen default: the table fills the width, no zoom. */
    const val MIN_SCALE: Float = 1f

    /** The most the user can zoom in on the table. */
    const val MAX_SCALE: Float = 6f

    fun clampedScale(current: Float, zoomFactor: Float): Float =
        (current * zoomFactor).coerceIn(MIN_SCALE, MAX_SCALE)

    /**
     * Clamp a pan offset for [scale] over a [viewport] showing [content] at
     * fit width. At scale 1 the result is always [Offset.Zero]; while zoomed
     * the sheet may move up to half of its overflow in either direction.
     */
    fun clampedOffset(offset: Offset, scale: Float, viewport: Size, content: Size): Offset {
        val scaled = Size(content.width * scale, content.height * scale)
        val maxX = ((scaled.width - viewport.width) / 2f).coerceAtLeast(0f)
        val maxY = ((scaled.height - viewport.height) / 2f).coerceAtLeast(0f)
        return Offset(offset.x.coerceIn(-maxX, maxX), offset.y.coerceIn(-maxY, maxY))
    }
}
