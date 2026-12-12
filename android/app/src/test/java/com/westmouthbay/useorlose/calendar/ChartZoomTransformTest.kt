package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.unit.IntSize
import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * Issue #101: pins the pinch-zoom transform behind the full-screen chart
 * viewer. Scale 1 is the fitted default, zoom anchors on the pinch
 * centroid, pan tracks the fingers one-to-one, and the offset clamps so
 * the scaled chart always covers the container.
 */
class ChartZoomTransformTest {

    // Portrait phone and the shared renderer's 1610x1180 PNG.
    private val container = IntSize(1080, 2340)
    private val bitmap = IntSize(1610, 1180)

    @Test
    fun fitScaleMatchesContentScaleFit() {
        // Width-bound: the chart fills the screen width.
        assertEquals(1080f / 1610f, ChartZoomTransform.fitScaleFor(container, bitmap), 0.0001f)
        // Height-bound for a tall bitmap.
        assertEquals(
            2340f / 2500f,
            ChartZoomTransform.fitScaleFor(container, IntSize(1000, 2500)),
            0.0001f,
        )
        // Degenerate inputs never divide by zero.
        assertEquals(1f, ChartZoomTransform.fitScaleFor(IntSize.Zero, bitmap), 0.0001f)
        assertEquals(1f, ChartZoomTransform.fitScaleFor(container, IntSize.Zero), 0.0001f)
    }

    @Test
    fun pinchAboutTheCenterKeepsTheChartCentered() {
        val transform = ChartZoomTransform()
        transform.onGesture(
            centroid = Offset(540f, 1170f),
            pan = Offset.Zero,
            zoom = 2f,
            containerSize = container,
            bitmapSize = bitmap,
        )
        assertEquals(2f, transform.scale, 0.0001f)
        assertEquals(Offset.Zero, transform.offset)
    }

    @Test
    fun zoomOutBelowFitClampsToOneWithZeroOffset() {
        val transform = ChartZoomTransform()
        transform.onGesture(
            centroid = Offset(540f, 1170f),
            pan = Offset.Zero,
            zoom = 0.5f,
            containerSize = container,
            bitmapSize = bitmap,
        )
        assertEquals(1f, transform.scale, 0.0001f)
        assertEquals(Offset.Zero, transform.offset)
    }

    @Test
    fun zoomInIsCappedAtTheMaximumScale() {
        val transform = ChartZoomTransform()
        transform.onGesture(
            centroid = Offset(540f, 1170f),
            pan = Offset.Zero,
            zoom = 100f,
            containerSize = container,
            bitmapSize = bitmap,
        )
        assertEquals(ChartZoomTransform.DEFAULT_MAX_SCALE, transform.scale, 0.0001f)
        assertEquals(Offset.Zero, transform.offset)
    }

    @Test
    fun offCenterPinchKeepsTheBitmapPointUnderTheCentroidFixed() {
        val transform = ChartZoomTransform()
        val center = Offset(container.width / 2f, container.height / 2f)
        // Zoom to 3x first so both axes allow panning: the fitted chart's
        // height only covers the 2340px container from ~2.96x up, and the
        // offset clamp forbids panning on an axis that would expose a gap.
        transform.onGesture(center, Offset.Zero, 3f, container, bitmap)
        val centroid = Offset(300f, 500f)
        val scaleBefore = transform.scale
        val offsetBefore = transform.offset
        // The bitmap point that renders under the centroid before the pinch
        // (invert p' = o + L·(1-s) + s·p):
        val p = (centroid - offsetBefore - center * (1f - scaleBefore)) * (1f / scaleBefore)
        transform.onGesture(centroid, Offset.Zero, 1.2f, container, bitmap)
        // It must render exactly under the centroid after the pinch:
        val rendered = transform.offset + center * (1f - transform.scale) + p * transform.scale
        assertEquals(centroid.x, rendered.x, 0.01f)
        assertEquals(centroid.y, rendered.y, 0.01f)
    }

    @Test
    fun panTracksTheFingersOneToOneWhenZoomedIn() {
        val transform = ChartZoomTransform()
        transform.onGesture(
            centroid = Offset(540f, 1170f),
            pan = Offset.Zero,
            zoom = 2f,
            containerSize = container,
            bitmapSize = bitmap,
        )
        transform.onGesture(
            centroid = Offset(570f, 1170f),
            pan = Offset(30f, 0f),
            zoom = 1f,
            containerSize = container,
            bitmapSize = bitmap,
        )
        // z = 1: o' = o + pan.
        assertEquals(30f, transform.offset.x, 0.01f)
        assertEquals(0f, transform.offset.y, 0.01f)
    }

    @Test
    fun panAtFitIsIgnored() {
        val transform = ChartZoomTransform()
        transform.onGesture(
            centroid = Offset(540f, 1170f),
            pan = Offset(50f, 50f),
            zoom = 1f,
            containerSize = container,
            bitmapSize = bitmap,
        )
        assertEquals(Offset.Zero, transform.offset)
    }

    @Test
    fun offsetClampsSoTheChartStillCoversTheContainer() {
        val transform = ChartZoomTransform()
        val center = Offset(540f, 1170f)
        transform.onGesture(center, Offset.Zero, 6f, container, bitmap)
        transform.onGesture(center, Offset(-5000f, -5000f), 1f, container, bitmap)
        val fit = ChartZoomTransform.fitScaleFor(container, bitmap)
        val scaledWidth = bitmap.width * fit * transform.scale
        val scaledHeight = bitmap.height * fit * transform.scale
        val maxX = (scaledWidth - container.width) / 2f
        val maxY = (scaledHeight - container.height) / 2f
        assertEquals(-maxX, transform.offset.x, 0.01f)
        assertEquals(-maxY, transform.offset.y, 0.01f)
    }

    @Test
    fun resetToFitRestoresTheDefault() {
        val transform = ChartZoomTransform()
        transform.onGesture(Offset(540f, 1170f), Offset.Zero, 3f, container, bitmap)
        transform.onGesture(Offset(540f, 1170f), Offset(20f, 20f), 1f, container, bitmap)
        transform.resetToFit()
        assertEquals(1f, transform.scale, 0.0001f)
        assertEquals(Offset.Zero, transform.offset)
    }

    @Test
    fun degenerateContainerIsIgnored() {
        val transform = ChartZoomTransform()
        transform.onGesture(Offset(10f, 10f), Offset(5f, 5f), 2f, IntSize.Zero, bitmap)
        assertEquals(1f, transform.scale, 0.0001f)
        assertEquals(Offset.Zero, transform.offset)
    }
}
