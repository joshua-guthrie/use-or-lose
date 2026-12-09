package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.HitRegion

/**
 * Row 8 tap wiring, admission brief §3: the only allowed inverse of the
 * displayed chart is the single uniform `ContentScale.FillWidth` scale.
 * No per-family geometry, no native-size re-render.
 */
object ReportHitTest {

    /** The uniform display scale for a bitmap shown at [displayedWidthPx]. */
    fun scaleFor(displayedWidthPx: Float, bitmapWidth: Int): Float {
        require(displayedWidthPx > 0f && bitmapWidth > 0) {
            "invalid size: displayedWidthPx=$displayedWidthPx bitmapWidth=$bitmapWidth"
        }
        return displayedWidthPx / bitmapWidth
    }

    /** Map an image-local tap to PNG coordinates through the uniform scale. */
    fun toPng(scale: Float, tapX: Float, tapY: Float): Pair<Float, Float> =
        tapX / scale to tapY / scale

    /**
     * The region containing (pngX, pngY), inclusive on both ends, top-left
     * origin - the same space the PNG bytes use. Returns null when the tap
     * falls outside every region.
     */
    fun regionAt(regions: List<HitRegion>, pngX: Float, pngY: Float): HitRegion? =
        regions.firstOrNull { region ->
            pngX >= region.x0 && pngX <= region.x1 && pngY >= region.y0 && pngY <= region.y1
        }
}
