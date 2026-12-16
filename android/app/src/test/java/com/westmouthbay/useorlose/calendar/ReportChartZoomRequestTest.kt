package com.westmouthbay.useorlose.calendar

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Issue #142: after an activity recreation the zoom viewer reopens with no
 * bytes and nothing in flight; that state must re-request the hi-res
 * render instead of staying blank.
 */
class ReportChartZoomRequestTest {

    @Test
    fun needsZoomRenderIsTrueOnlyWithNoBytesNoLoadingNoError() {
        val empty = ReportChartUiState(zoomBytes = null, zoomLoading = false, zoomError = false)
        assertTrue(empty.needsZoomRender())
        assertFalse(empty.copy(zoomBytes = ByteArray(1)).needsZoomRender())
        assertFalse(empty.copy(zoomLoading = true).needsZoomRender())
        assertFalse(empty.copy(zoomError = true).needsZoomRender())
        assertFalse(empty.copy(zoomBytes = ByteArray(1), zoomError = true).needsZoomRender())
    }
}
