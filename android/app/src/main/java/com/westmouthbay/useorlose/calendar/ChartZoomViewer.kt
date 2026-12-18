package com.westmouthbay.useorlose.calendar

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.westmouthbay.useorlose.R
import kotlin.math.min
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Issue #114: decode the hi-res zoom render off the main thread. The 4x
 * profiles are 18-30 MB PNGs that expand to 52-61 MB ARGB_8888 bitmaps on
 * the RAM-constrained emulator; RGB_565 halves that (the charts use a
 * small fixed palette with no alpha, so nothing visible is lost).
 */
internal suspend fun decodeZoomBitmap(bytes: ByteArray?): Bitmap? {
    if (bytes == null) {
        return null
    }
    return withContext(Dispatchers.Default) {
        BitmapFactory.decodeByteArray(
            bytes,
            0,
            bytes.size,
            BitmapFactory.Options().apply { inPreferredConfig = Bitmap.Config.RGB_565 },
        )
    }
}

/**
 * Issue #101: the full-screen chart viewer. Touching a report chart opens
 * its PNG here instead of the old Row 8 tap-to-entries layer. The chart
 * defaults to fit the screen (uniform scale, aspect ratio preserved, no
 * stretch), two fingers pinch-zoom it, and the OS back button returns to
 * the report screen. The viewer has no controls of its own.
 *
 * Issue #114: the viewer shows the true 4x re-render (real larger glyphs,
 * not a pixel blow-up), decoded off the main thread. While it renders or
 * decodes, a small spinner is shown; if the render fails, an unavailable
 * message; the chart appears as soon as the bitmap is ready. Back always
 * closes it.
 */
@Composable
fun ChartZoomViewer(
    bytes: ByteArray?,
    onDismiss: () -> Unit,
    loading: Boolean = false,
    failed: Boolean = false,
) {
    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(
            usePlatformDefaultWidth = false,
            dismissOnBackPress = true,
            dismissOnClickOutside = false,
        ),
    ) {
        val bitmap by produceState<Bitmap?>(initialValue = null, bytes) {
            value = decodeZoomBitmap(bytes)
        }
        // Local copy: the delegated property cannot be smart-cast.
        val decoded = bitmap
        var containerSize by remember { mutableStateOf(IntSize.Zero) }
        val transform = remember { ChartZoomTransform() }
        // Rotation or any relayout re-fits the chart to the new screen
        // (issue #101: "if the phone is rotated landscape after touched, it
        // should zoom to fill that screen").
        LaunchedEffect(containerSize) {
            if (containerSize != IntSize.Zero) {
                transform.resetToFit()
            }
        }
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(Color.Black)
                .testTag("report_chart_zoom")
                .onSizeChanged { containerSize = it }
                .pointerInput(decoded) {
                    if (decoded != null) {
                        val bitmapSize = IntSize(decoded.width, decoded.height)
                        detectTransformGestures { centroid, pan, zoom, _ ->
                            transform.onGesture(centroid, pan, zoom, containerSize, bitmapSize)
                        }
                    }
                },
        ) {
            when {
                decoded != null -> {
                    Image(
                        bitmap = decoded.asImageBitmap(),
                        contentDescription = null,
                        modifier = Modifier
                            .fillMaxSize()
                            .graphicsLayer {
                                scaleX = transform.scale
                                scaleY = transform.scale
                                translationX = transform.offset.x
                                translationY = transform.offset.y
                            }
                            .testTag("report_chart_zoom_image"),
                        contentScale = ContentScale.Fit,
                    )
                }
                loading -> {
                    CircularProgressIndicator(
                        modifier = Modifier
                            .align(Alignment.Center)
                            .testTag("report_chart_zoom_loading"),
                    )
                }
                failed -> {
                    Text(
                        text = stringResource(R.string.unavailable),
                        color = Color.White,
                        style = MaterialTheme.typography.bodyMedium,
                        modifier = Modifier
                            .align(Alignment.Center)
                            .testTag("report_chart_zoom_failed"),
                    )
                }
                // Issue #142: no bytes, no load in flight, and no error
                // means the render is still on its way (for example right
                // after an activity recreation). Show the spinner instead
                // of a blank black screen; the re-request lands the bytes.
                else -> {
                    CircularProgressIndicator(
                        modifier = Modifier
                            .align(Alignment.Center)
                            .testTag("report_chart_zoom_loading"),
                    )
                }
            }
        }
    }
}

/**
 * The pinch-zoom/pan transform behind [ChartZoomViewer]. Scale 1 is the
 * fitted default (the uniform `ContentScale.Fit` scale), so the chart can
 * never zoom out below fit. The zoom anchors on the pinch centroid: the
 * bitmap point under the fingers stays under the fingers while the fingers
 * also pan it one-to-one (the anchor math is pinned by
 * ChartZoomTransformTest). The offset clamps so the scaled bitmap always
 * covers the container (no letterbox gaps at the edges), and [resetToFit]
 * returns to the fitted default after a rotation/relayout.
 */
class ChartZoomTransform(
    private val minScale: Float = 1f,
    private val maxScale: Float = DEFAULT_MAX_SCALE,
) {
    var scale by mutableFloatStateOf(1f)
        private set
    var offset by mutableStateOf(Offset.Zero)
        private set

    /**
     * One transform-gesture event. [centroid] and [pan] are in container
     * pixels (the `pointerInput` node's local space); [zoom] is the
     * multiplicative zoom delta since the last event.
     */
    fun onGesture(
        centroid: Offset,
        pan: Offset,
        zoom: Float,
        containerSize: IntSize,
        bitmapSize: IntSize,
    ) {
        if (containerSize.width <= 0 || containerSize.height <= 0 ||
            bitmapSize.width <= 0 || bitmapSize.height <= 0
        ) {
            return
        }
        val oldScale = scale
        val newScale = (oldScale * zoom).coerceIn(minScale, maxScale)
        val zoomFactor = newScale / oldScale
        val center = Offset(containerSize.width / 2f, containerSize.height / 2f)
        // o' = z·o + (1−z)·(c − L) + z·pan, with L the layer center. This
        // keeps the bitmap point under the centroid fixed across the scale
        // change while pan still tracks the fingers 1:1 (derived in
        // ChartZoomTransformTest).
        val anchored =
            offset * zoomFactor + (centroid - center) * (1f - zoomFactor) + pan * zoomFactor
        scale = newScale
        offset = if (newScale <= minScale + FIT_EPSILON) {
            Offset.Zero
        } else {
            clampOffset(anchored, newScale, containerSize, bitmapSize)
        }
    }

    /** Back to the fitted default (no zoom, no pan). */
    fun resetToFit() {
        scale = minScale
        offset = Offset.Zero
    }

    private fun clampOffset(
        candidate: Offset,
        scale: Float,
        containerSize: IntSize,
        bitmapSize: IntSize,
    ): Offset {
        val fit = fitScaleFor(containerSize, bitmapSize)
        val scaledWidth = bitmapSize.width * fit * scale
        val scaledHeight = bitmapSize.height * fit * scale
        val maxX = ((scaledWidth - containerSize.width) / 2f).coerceAtLeast(0f)
        val maxY = ((scaledHeight - containerSize.height) / 2f).coerceAtLeast(0f)
        return Offset(candidate.x.coerceIn(-maxX, maxX), candidate.y.coerceIn(-maxY, maxY))
    }

    companion object {
        const val DEFAULT_MAX_SCALE = 6f
        private const val FIT_EPSILON = 0.001f

        /**
         * The uniform scale `ContentScale.Fit` applies to [bitmap] inside
         * [container] (the chart's drawn size at scale 1).
         */
        fun fitScaleFor(container: IntSize, bitmap: IntSize): Float {
            if (container.width <= 0 || container.height <= 0 ||
                bitmap.width <= 0 || bitmap.height <= 0
            ) {
                return 1f
            }
            return min(
                container.width / bitmap.width.toFloat(),
                container.height / bitmap.height.toFloat(),
            )
        }
    }
}
