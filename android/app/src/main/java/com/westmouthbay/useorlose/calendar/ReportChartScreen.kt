package com.westmouthbay.useorlose.calendar

import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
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
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.HitRegion
import org.json.JSONObject

/**
 * The shared 8B report-chart viewer shell: back arrow + title, the family's
 * selector row, the shared-renderer PNG (with the Row 8 tap layer), and the
 * family's exact table. The chart is fixed above a scrollable table sub-panel
 * (issue #82), so a long or wide table scrolls without moving the image. A
 * valid empty result renders its explicit zero/empty rows, never
 * "unavailable".
 */
@Composable
fun ReportChartScreen(
    title: String,
    state: ReportChartUiState,
    onBack: () -> Unit,
    onShare: (() -> Unit)? = null,
    onShareIntentLaunched: () -> Unit = {},
    onRegionTapped: (String) -> Unit = {},
    onDismissEntries: () -> Unit = {},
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
    if (state.entriesVisible) {
        ReportEntriesScreen(
            title = stringResource(R.string.report_entries_title),
            entries = state.entries,
            onBack = onDismissEntries,
        )
        return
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
                        regions = state.regions,
                        selectedKey = state.selectedKey,
                        onRegionTap = onRegionTapped,
                    )
                }
            }
            // Issue #85: the heatmap also renders the 3x4 monthly-calendar
            // grid below the year strip, with a small visual separation.
            state.monthlyPngBytes?.let { bytes ->
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp),
                ) {
                    Spacer(Modifier.height(8.dp))
                    MonthlyHeatmapPng(bytes)
                }
            }
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .weight(1f)
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 16.dp),
            ) {
                table(envelope.result)
                Spacer(Modifier.height(24.dp))
            }
        }
    }
}

/**
 * Display the shared renderer's exact PNG bytes with the Row 8 tap layer:
 * taps are mapped to PNG coordinates through the single uniform FillWidth
 * scale and hit-tested against the seam's inclusive rectangles. The selected
 * region draws a tagged highlight overlay - the chart itself is never
 * re-drawn or re-rendered.
 */
@Composable
fun ReportPng(
    bytes: ByteArray,
    regions: List<HitRegion>,
    selectedKey: String?,
    onRegionTap: (String) -> Unit,
) {
    val bitmap = remember(bytes) { BitmapFactory.decodeByteArray(bytes, 0, bytes.size) }
    var displayedWidthPx by remember { mutableFloatStateOf(0f) }
    if (bitmap != null) {
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 8.dp)
                .onSizeChanged { displayedWidthPx = it.width.toFloat() }
                .pointerInput(regions, bitmap) {
                    detectTapGestures { offset ->
                        if (displayedWidthPx <= 0f) return@detectTapGestures
                        val scale = ReportHitTest.scaleFor(displayedWidthPx, bitmap.width)
                        val (pngX, pngY) = ReportHitTest.toPng(scale, offset.x, offset.y)
                        ReportHitTest.regionAt(regions, pngX, pngY)?.let { region ->
                            onRegionTap(region.key)
                        }
                    }
                }
                .testTag("report_png"),
        ) {
            Image(
                bitmap = bitmap.asImageBitmap(),
                contentDescription = null,
                modifier = Modifier.fillMaxWidth(),
                contentScale = ContentScale.FillWidth,
            )
            val selected = regions.firstOrNull { it.key == selectedKey }
            if (selected != null && displayedWidthPx > 0f) {
                val density = LocalDensity.current
                val scale = ReportHitTest.scaleFor(displayedWidthPx, bitmap.width)
                Box(
                    modifier = Modifier
                        .offset(
                            x = with(density) { (selected.x0 * scale).toDp() },
                            y = with(density) { (selected.y0 * scale).toDp() },
                        )
                        .size(
                            width = with(density) { ((selected.x1 - selected.x0 + 1) * scale).toDp() },
                            height = with(density) { ((selected.y1 - selected.y0 + 1) * scale).toDp() },
                        )
                        .border(2.dp, MaterialTheme.colorScheme.primary, RoundedCornerShape(2.dp))
                        .testTag("report_selected_region"),
                )
            }
        }
    }
}

/** Decode and display the issue #85 monthly-calendar grid PNG (no tap layer). */
@Composable
fun MonthlyHeatmapPng(bytes: ByteArray) {
    val bitmap = remember(bytes) { BitmapFactory.decodeByteArray(bytes, 0, bytes.size) }
    if (bitmap != null) {
        Image(
            bitmap = bitmap.asImageBitmap(),
            contentDescription = null,
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 8.dp),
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
