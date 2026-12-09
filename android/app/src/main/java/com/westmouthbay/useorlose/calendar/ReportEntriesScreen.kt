package com.westmouthbay.useorlose.calendar

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.DayEntry
import java.time.format.DateTimeFormatter
import java.util.Locale

/**
 * Row 8 tap wiring, admission brief §2.2: the read-only contributor list for
 * one tapped chart region, in the effective-entry layout. Rows are sorted
 * (date, id); the internal id is never shown. Back returns to the chart with
 * the selected region intact. No correction, no deletion, no ledger writes.
 */
@Composable
fun ReportEntriesScreen(
    title: String,
    entries: List<ReportEntry>,
    onBack: () -> Unit,
) {
    BackHandler(onBack = onBack)
    Column(modifier = Modifier.fillMaxSize()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            IconButton(
                onClick = onBack,
                modifier = Modifier
                    .padding(4.dp)
                    .testTag("report_entries_back"),
            ) {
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
        }
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (entries.isEmpty()) {
                Text(
                    text = stringResource(R.string.report_entries_empty),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier
                        .padding(vertical = 12.dp)
                        .testTag("report_entries_empty"),
                )
            }
            entries.forEachIndexed { index, reportEntry ->
                EntryRow(
                    entry = reportEntry.entry,
                    date = reportEntry.date,
                    index = index,
                )
            }
            Spacer(Modifier.padding(vertical = 24.dp))
        }
    }
}

/** One contributor row: date, category, direction, hours, status, source. */
@Composable
private fun EntryRow(entry: DayEntry, date: java.time.LocalDate, index: Int) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val dateText = date.format(DateTimeFormatter.ofPattern("EEE, MMM d, yyyy", Locale.getDefault()))
    val direction = entry.direction ?: ""
    val status = entry.status ?: ""
    val source = entry.source ?: ""
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = MaterialTheme.shapes.medium,
        modifier = Modifier
            .fillMaxWidth()
            .testTag("report_entry_row_$index"),
    ) {
        Column(modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) {
            Text(
                text = dateText,
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text(
                text = "${BalancePresentation.fullLabel(context, entry.category)} · " +
                    "${BalancePresentation.formatHours(entry.hours)} h $direction",
                style = MaterialTheme.typography.bodyLarge,
            )
            val detail = listOf(status, source, entry.description)
                .filter { it.isNotBlank() }
                .joinToString(" · ")
            if (detail.isNotBlank()) {
                Text(
                    text = detail,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}
