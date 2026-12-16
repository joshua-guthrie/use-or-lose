package com.westmouthbay.useorlose.calendar

import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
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
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import org.json.JSONObject

/**
 * The shared 8B report-chart viewer shell: back arrow + title, the family's
 * selector row, the shared-renderer PNG, and the family's exact table. The
 * chart is fixed above a scrollable table sub-panel (issue #82), so a long
 * or wide table scrolls without moving the image. A valid empty result
 * renders its explicit zero/empty rows, never "unavailable".
 *
 * Issue #101: touching a chart PNG no longer resolves Row 8 hit regions to
 * contributor entries - it opens the full-screen pinch-zoom viewer
 * ([ChartZoomViewer]) instead. The Row 8 entries machinery stays in
 * [ReportChartViewModel] (still JVM-tested) but no chart tap reaches it.
 *
 * Issue #108: the heatmap family now sends view=monthly as its one request,
 * so [ReportChartUiState.pngBytes] IS the monthly grid and the shell shows a
 * single chart for it (an empty [table] slot). The old #85 second-PNG
 * (`monthlyPngBytes`) slot and its zoom target are removed.
 *
 * Issue #108 (layout): the heatmap's monthly grid is a tall portrait graphic
 * that does not fit in the fixed chart slot beside the report screen's
 * chrome (top bar + chips + the bottom tab bar), where FillWidth would
 * center-crop its title and legend. The heatmap therefore passes
 * [chartScrollable] = true so the graphic renders inside the scrollable
 * panel at its natural size; every other family keeps the fixed chart.
 *
 * Issue #109: [onZoomRequest] starts the hi-res render when the chart is
 * tapped; the viewer shows the loading state until the hi-res bytes land.
 */
@Composable
fun ReportChartScreen(
    title: String,
    state: ReportChartUiState,
    onBack: () -> Unit,
    onShare: (() -> Unit)? = null,
    onShareIntentLaunched: () -> Unit = {},
    selector: @Composable ColumnScope.() -> Unit,
    table: @Composable ColumnScope.(JSONObject) -> Unit,
    chartScrollable: Boolean = false,
    onZoomRequest: (() -> Unit)? = null,
) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val shareIntent = state.shareIntent
    LaunchedEffect(shareIntent) {
        if (shareIntent != null) {
            context.startActivity(shareIntent)
            onShareIntentLaunched()
        }
    }
    // Issue #101: the zoom target is the shared-renderer PNG (for the
    // heatmap that PNG is the monthly grid). rememberSaveable keeps the
    // viewer open across rotation, where it re-fits the new screen.
    // Issue #109: the tap also starts the hi-res render; the viewer shows
    // the loading state until the hi-res bytes land.
    var zoomOpen by rememberSaveable { mutableStateOf(false) }
    val openZoom: () -> Unit = {
        onZoomRequest?.invoke()
        zoomOpen = true
    }
    if (zoomOpen) {
        // Issue #142: on activity recreation (rotation) the saved "open"
        // state survives but the in-memory hi-res render does not - the
        // viewer reopened with nothing to show and stayed blank. Re-request
        // the render whenever the viewer is open and has no bytes, error,
        // or load in flight (the viewmodel ignores duplicate requests).
        LaunchedEffect(zoomOpen, state.zoomBytes, state.zoomLoading, state.zoomError) {
            if (state.zoomBytes == null && !state.zoomLoading && !state.zoomError) {
                onZoomRequest?.invoke()
            }
        }
        ChartZoomViewer(
            bytes = state.zoomBytes,
            loading = state.zoomLoading,
            failed = state.zoomError && !state.zoomLoading,
            onDismiss = { zoomOpen = false },
        )
    }
    Column(modifier = Modifier.fillMaxSize()) {
        Row {
            IconButton(onClick = onBack, modifier = Modifier.padding(4.dp)) {
                Icon(
                    Icons.AutoMirrored.Filled.ArrowBack,
                    contentDescription = stringResource(R.string.back),
                )
            }
            Text(
                text = title,
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier
                    .weight(1f)
                    .padding(top = 14.dp),
            )
            if (onShare != null && state.pngBytes != null) {
                IconButton(
                    onClick = onShare,
                    modifier = Modifier
                        .padding(4.dp)
                        .testTag("report_share"),
                ) {
                    Icon(
                        Icons.Filled.Share,
                        contentDescription = stringResource(R.string.share_action),
                    )
                }
            }
        }
        if (state.shareError) {
            Text(
                text = stringResource(R.string.share_retry),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier
                    .padding(horizontal = 16.dp)
                    .testTag("share_retry"),
            )
        }
        // The selector and the chart are fixed (issue #82): the selector row
        // and the shared-renderer image stay put while the data table scrolls
        // in its own sub-panel below, so reading a long table never moves the
        // chart off screen.
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp),
        ) {
            selector()
        }
        val envelope = state.envelope
        if (envelope == null) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp),
            ) {
                when {
                    state.loading -> CircularProgressIndicator(
                        modifier = Modifier
                            .padding(vertical = 12.dp)
                            .height(20.dp),
                    )
                    else -> Text(
                        text = state.error?.message ?: stringResource(R.string.unavailable),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 12.dp),
                    )
                }
                Spacer(Modifier.height(24.dp))
            }
        } else {
            if (!chartScrollable) {
                state.pngBytes?.let { bytes ->
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 16.dp),
                    ) {
                        ReportPng(
                            bytes = bytes,
                            onZoom = openZoom,
                        )
                    }
                }
            }
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .weight(1f)
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 16.dp),
            ) {
                // Issue #108: the heatmap's tall monthly grid renders here in
                // the scrollable panel so nothing is cropped.
                if (chartScrollable) {
                    state.pngBytes?.let { bytes ->
                        ReportPng(
                            bytes = bytes,
                            onZoom = openZoom,
                        )
                    }
                }
                table(envelope.result)
                Spacer(Modifier.height(24.dp))
            }
        }
    }
}

/**
 * Display the shared renderer's exact PNG bytes. Issue #101: the whole
 * chart is one tap surface that opens the full-screen pinch-zoom viewer;
 * the Row 8 hit-region tap layer (region -> contributor entries) is
 * replaced by that zoom. The chart itself is never re-drawn or re-rendered.
 */
@Composable
fun ReportPng(
    bytes: ByteArray,
    onZoom: () -> Unit,
) {
    val bitmap = remember(bytes) { BitmapFactory.decodeByteArray(bytes, 0, bytes.size) }
    if (bitmap != null) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 8.dp)
                .clickable(onClick = onZoom)
                .testTag("report_png"),
        ) {
            Image(
                bitmap = bitmap.asImageBitmap(),
                contentDescription = null,
                modifier = Modifier.fillMaxWidth(),
                contentScale = ContentScale.FillWidth,
            )
        }
    }
}

/** A compact dropdown selector shared by the report-family screens. */
@Composable
fun SelectorDropdown(
    label: String,
    tag: String,
    modifier: Modifier = Modifier,
    items: @Composable ((close: () -> Unit) -> Unit),
) {
    var menu by remember { mutableStateOf(false) }
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = MaterialTheme.shapes.medium,
        modifier = modifier
            .clickable { menu = true }
            .testTag(tag),
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyLarge,
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
        )
    }
    DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
        items { menu = false }
    }
}
