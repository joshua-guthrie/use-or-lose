package com.westmouthbay.useorlose.calendar

import android.content.pm.ActivityInfo
import androidx.activity.ComponentActivity
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChanged
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.toSize
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import com.westmouthbay.useorlose.R
import org.json.JSONObject
import java.time.LocalDate

/**
 * The landscape pay-period report (issue #83): the shared renderer's Excel-style
 * sheet, one row per pay period for the whole selected year. The screen requests
 * landscape while it is open (the owner's landscape-only rule), shares the
 * sheet as PNG or PDF, and (issue #101) opens the sheet in the full-screen
 * pinch-zoom viewer on touch.
 */
@Composable
fun PayPeriodReportScreen(
    viewModel: ReportChartViewModel,
    year: Int,
    onBack: () -> Unit,
    today: LocalDate,
) {
    val state by viewModel.state.collectAsState()
    var shareMenu by remember { mutableStateOf(false) }

    // Issue #101: touching the sheet opens the full-screen pinch-zoom
    // viewer; rememberSaveable keeps it open across rotation (the viewer
    // re-fits the new screen itself). Issue #109: the tap also starts the
    // hi-res render; the viewer shows the loading state until it lands.
    var zoomOpen by rememberSaveable { mutableStateOf(false) }
    if (zoomOpen) {
        ChartZoomViewer(
            bytes = state.zoomBytes,
            loading = state.zoomLoading,
            failed = state.zoomError && !state.zoomLoading,
            onDismiss = { zoomOpen = false },
        )
    }

    // Landscape-only (issue #83): request landscape for the lifetime of this
    // route and restore the prior orientation when it closes.
    val activity = LocalActivity.current as? ComponentActivity
    DisposableEffect(Unit) {
        val previous = activity?.requestedOrientation
        activity?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
        onDispose {
            activity?.requestedOrientation = previous ?: ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
        }
    }

    LaunchedEffect(year) {
        viewModel.begin(
            "pay_period",
            year,
            JSONObject().put("family", "pay_period").put("year", year).put("profile", "pay-period-2200"),
            today,
        )
    }

    val shareIntent = state.shareIntent
    val context = androidx.compose.ui.platform.LocalContext.current
    LaunchedEffect(shareIntent) {
        if (shareIntent != null) {
            context.startActivity(shareIntent)
            viewModel.consumeShareIntent()
        }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack, modifier = Modifier.padding(4.dp).testTag("pay_period_back")) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = stringResource(R.string.back))
            }
            Text(
                text = stringResource(R.string.report_pay_period_open),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.weight(1f).padding(top = 14.dp),
            )
            if (state.envelope != null && !state.loading) {
                Box {
                    IconButton(
                        onClick = { shareMenu = true },
                        modifier = Modifier.padding(4.dp).testTag("pay_period_share"),
                    ) {
                        Icon(Icons.Filled.Share, contentDescription = stringResource(R.string.share_action))
                    }
                    DropdownMenu(expanded = shareMenu, onDismissRequest = { shareMenu = false }) {
                        DropdownMenuItem(
                            text = { Text(stringResource(R.string.share_as_pdf)) },
                            onClick = {
                                shareMenu = false
                                viewModel.sharePdf()
                            },
                        )
                        DropdownMenuItem(
                            text = { Text(stringResource(R.string.share_as_png)) },
                            onClick = {
                                shareMenu = false
                                viewModel.sharePng()
                            },
                        )
                    }
                }
            }
        }
        if (state.shareError) {
            Text(
                text = stringResource(R.string.share_retry),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(horizontal = 16.dp).testTag("share_retry"),
            )
        }
        Column(
            modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp),
        ) {
            val bytes = state.pngBytes
            if (bytes == null) {
                when {
                    state.loading -> CircularProgressIndicator(
                        modifier = Modifier.padding(vertical = 12.dp).height(20.dp),
                    )
                    else -> Text(
                        text = state.error?.message ?: stringResource(R.string.unavailable),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 12.dp),
                    )
                }
            } else {
                // Issue #114: the inline pinch-zoom displays the true 4x
                // re-render once it lands (fetch started on the first
                // zoom-in and on the tap-to-fullscreen gesture); at rest the
                // report view keeps the standard-resolution sheet.
                PayPeriodPng(
                    bytes = bytes,
                    zoomBytes = state.zoomBytes,
                    onZoom = {
                        viewModel.beginZoom()
                        zoomOpen = true
                    },
                    onZoomStarted = viewModel::beginZoom,
                )
            }
            Spacer(Modifier.height(16.dp))
        }
    }
}

@Composable
private fun PayPeriodPng(
    bytes: ByteArray,
    zoomBytes: ByteArray?,
    onZoom: () -> Unit,
    onZoomStarted: () -> Unit,
) {
    val bitmap = remember(bytes) { BitmapFactory.decodeByteArray(bytes, 0, bytes.size) }
    // Issue #114: the zoomed display uses the true 4x re-render, decoded off
    // the main thread in RGB_565 (half the memory of ARGB_8888 on the
    // RAM-constrained emulator). Until it lands the pinch zooms the
    // standard-resolution sheet; the swap preserves scale and offset because
    // both bitmaps share the same aspect ratio.
    val hiRes by produceState<Bitmap?>(initialValue = null, zoomBytes) {
        value = decodeZoomBitmap(zoomBytes)
    }
    if (bitmap != null) {
        var scale by remember { mutableFloatStateOf(PayPeriodZoom.MIN_SCALE) }
        var offset by remember { mutableStateOf(Offset.Zero) }
        val display = hiRes ?: bitmap
        Box(modifier = Modifier.fillMaxWidth().clipToBounds()) {
            Image(
                bitmap = display.asImageBitmap(),
                contentDescription = null,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 8.dp)
                    .graphicsLayer {
                        scaleX = scale
                        scaleY = scale
                        translationX = offset.x
                        translationY = offset.y
                    }
                    .payPeriodPinchZoom(
                        scaleState = { scale },
                        onScaleChange = {
                            // The first zoom-in starts the hi-res render so
                            // the pinch-zoomed sheet is crisp (issue #114).
                            if (it > PayPeriodZoom.MIN_SCALE) {
                                onZoomStarted()
                            }
                            scale = it
                        },
                        offsetState = { offset },
                        onOffsetChange = { offset = it },
                        bitmap = bitmap,
                    )
                    // Issue #101: a plain tap (not consumed by the pinch
                    // gesture) opens the full-screen zoom viewer.
                    .clickable(onClick = onZoom)
                    .testTag("pay_period_png"),
                contentScale = ContentScale.FillWidth,
            )
        }
    }
}

/**
 * Issue #105: pinch-zoom on the pay-period table. Two-finger gestures zoom
 * and pan; once zoomed, a one-finger drag pans. At fit-to-screen the
 * one-finger drag is left to the page's vertical scroll, and Back is
 * untouched (the top bar is outside this modifier).
 */
private fun Modifier.payPeriodPinchZoom(
    scaleState: () -> Float,
    onScaleChange: (Float) -> Unit,
    offsetState: () -> Offset,
    onOffsetChange: (Offset) -> Unit,
    bitmap: android.graphics.Bitmap,
): Modifier = pointerInput(bitmap) {
    awaitEachGesture {
        awaitFirstDown(requireUnconsumed = false)
        do {
            val event = awaitPointerEvent()
            val pressed = event.changes.count { it.pressed }
            val zoomChange = event.calculateZoom()
            val panChange = event.calculatePan()
            val zoomed = scaleState() > PayPeriodZoom.MIN_SCALE || pressed >= 2
            if (zoomed && (zoomChange != 1f || panChange != Offset.Zero)) {
                event.changes.forEach { if (it.positionChanged()) it.consume() }
                val viewport = size.toSize()
                val content = Size(
                    viewport.width,
                    viewport.width * bitmap.height / bitmap.width.toFloat(),
                )
                val nextScale = PayPeriodZoom.clampedScale(scaleState(), zoomChange)
                onScaleChange(nextScale)
                onOffsetChange(PayPeriodZoom.clampedOffset(offsetState() + panChange, nextScale, viewport, content))
            }
        } while (event.changes.any { it.pressed })
    }
}
