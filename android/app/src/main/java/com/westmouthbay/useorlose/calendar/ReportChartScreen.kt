package com.westmouthbay.useorlose.calendar

import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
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
 * selector row, the shared-renderer PNG (static until the hit-region seam
 * lands), and the family's exact table. A valid empty result renders its
 * explicit zero/empty rows, never "unavailable".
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
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
        ) {
            selector()
            val envelope = state.envelope
            if (envelope == null) {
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
                return@Column
            }
            state.pngBytes?.let { bytes -> ReportPng(bytes) }
            table(envelope.result)
            Spacer(Modifier.height(24.dp))
        }
    }
}

/** Decode and display the shared renderer's exact PNG bytes. */
@Composable
fun ReportPng(bytes: ByteArray) {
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
