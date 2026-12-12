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
) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val shareIntent = state.shareIntent
    LaunchedEffect(shareIntent) {
        if (shareIntent != null) {
            context.startActivity(shareIntent)
            onShareIntentLaunched()
        }
    }
    // Issue #101: the zoom target ("chart" = the shared-renderer PNG,
    // "monthly" = the heatmap's 3x4 grid). rememberSaveable keeps the
    // viewer open across rotation, where it re-fits the new screen.
    var zoomTarget by rememberSaveable { mutableStateOf<String?>(null) }
    val zoomBytes = when (zoomTarget) {
        "chart" -> state.pngBytes
        "monthly" -> state.monthlyPngBytes
        else -> null
    }
    if (zoomBytes != null) {
        ChartZoomViewer(bytes = zoomBytes, onDismiss = { zoomTarget = null })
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
            state.pngBytes?.let { bytes ->
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp),
                ) {
                    ReportPng(
                        bytes = bytes,
                        onZoom = { zoomTarget = "chart" },
                    )
                }
            }
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .weight(1f)
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 16.dp),
            ) {
                // Issue #85: the heatmap also renders the 3x4 monthly-calendar
                // grid below the year strip, with a small visual separation.
                state.monthlyPngBytes?.let { bytes ->
                    Spacer(Modifier.height(8.dp))
                    MonthlyHeatmapPng(bytes = bytes, onZoom = { zoomTarget = "monthly" })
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

/**
 * Decode and display the issue #85 monthly-calendar grid PNG. Issue #101:
 * a tap opens the full-screen zoom viewer (the grid carries no Row 8
 * regions).
 */
@Composable
fun MonthlyHeatmapPng(bytes: ByteArray, onZoom: () -> Unit) {
    val bitmap = remember(bytes) { BitmapFactory.decodeByteArray(bytes, 0, bytes.size) }
    if (bitmap != null) {
        Image(
            bitmap = bitmap.asImageBitmap(),
            contentDescription = null,
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 8.dp)
                .clickable(onClick = onZoom)
                .testTag("report_monthly_png"),
            contentScale = ContentScale.FillWidth,
        )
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
