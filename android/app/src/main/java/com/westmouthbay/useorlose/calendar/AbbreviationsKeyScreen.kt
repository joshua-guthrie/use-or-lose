package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R

/**
 * The issue #135 Abbreviations Key: a tidy, scrollable reference for every
 * short code the Calendar screen shows. The leave-entry table derives from
 * the live code surfaces (see [AbbreviationsKey]) and takes the bridge's
 * tile-code table in [tileCodes]; null (bridge unavailable) renders the
 * day-tile column as "—" for every row and the rest of the key still
 * reads correctly.
 *
 * Layout: the standard top bar (back arrow, title), then one scrollable
 * column with the leave-entry table (Day tile / Balance card / Meaning),
 * the hidden-tile footnote, the day-marker legend drawn with the real grid
 * glyphs, and the other short forms ("+N", "h").
 */
@Composable
fun AbbreviationsKeyScreen(
    tileCodes: Map<String, String>?,
    onBack: () -> Unit,
) {
    val context = LocalContext.current
    val entryRows = remember(tileCodes) {
        AbbreviationsKey.entryRows(
            categoryPool = CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES,
            tileCodes = tileCodes,
            shortLabel = { BalancePresentation.shortLabel(context, it) },
            fullLabel = { BalancePresentation.fullLabel(context, it) },
        )
    }
    val markerRows = remember { AbbreviationsKey.markerRows(context) }
    val shortFormRows = remember { AbbreviationsKey.shortFormRows(context) }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(56.dp)
                .padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack, modifier = Modifier.testTag("abbreviations_key_back")) {
                Icon(
                    Icons.AutoMirrored.Filled.ArrowBack,
                    contentDescription = stringResource(R.string.back_to_calendar),
                )
            }
            Text(
                text = stringResource(R.string.abbreviations_key_title),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier
                    .weight(1f)
                    .testTag("abbreviations_key_title"),
            )
        }
        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp)
                .testTag("abbreviations_key_screen"),
        ) {
            SectionHeader(stringResource(R.string.abbreviations_key_entries_header))
            Spacer(Modifier.height(8.dp))
            ColumnHeaderRow()
            HorizontalDivider()
            entryRows.forEach { row ->
                EntryTableRow(row)
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant, thickness = 0.5.dp)
            }
            Text(
                text = stringResource(R.string.abbreviations_key_tile_hidden),
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(top = 8.dp),
            )
            Spacer(Modifier.height(20.dp))
            SectionHeader(stringResource(R.string.abbreviations_key_markers_header))
            Spacer(Modifier.height(4.dp))
            markerRows.forEach { row ->
                MarkerLegendRow(row)
            }
            Spacer(Modifier.height(20.dp))
            SectionHeader(stringResource(R.string.abbreviations_key_other_header))
            Spacer(Modifier.height(4.dp))
            shortFormRows.forEach { row ->
                ShortFormRow(row)
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun SectionHeader(text: String) {
    Text(
        text = text,
        style = MaterialTheme.typography.titleMedium,
        color = MaterialTheme.colorScheme.onSurface,
    )
}

@Composable
private fun ColumnHeaderRow() {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp),
    ) {
        Text(
            text = stringResource(R.string.abbreviations_key_tile_column),
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.width(TILE_COLUMN_WIDTH),
        )
        Text(
            text = stringResource(R.string.abbreviations_key_card_column),
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.width(CARD_COLUMN_WIDTH),
        )
        Text(
            text = stringResource(R.string.abbreviations_key_meaning_column),
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.weight(1f),
        )
    }
}

@Composable
private fun EntryTableRow(row: AbbreviationsKey.EntryRow) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 6.dp)
            .testTag("abbreviations_key_row_${row.category}"),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = row.tileCode ?: "\u2014",
            style = MaterialTheme.typography.bodyMedium,
            color = if (row.tileCode == null) {
                MaterialTheme.colorScheme.onSurfaceVariant
            } else {
                MaterialTheme.colorScheme.onSurface
            },
            modifier = Modifier
                .width(TILE_COLUMN_WIDTH)
                .testTag("abbreviations_key_tile_${row.category}"),
        )
        Text(
            text = row.cardLabel,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurface,
            modifier = Modifier
                .width(CARD_COLUMN_WIDTH)
                .testTag("abbreviations_key_card_${row.category}"),
        )
        Text(
            text = row.meaning,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurface,
            modifier = Modifier
                .weight(1f)
                .testTag("abbreviations_key_meaning_${row.category}"),
        )
    }
}

@Composable
private fun MarkerLegendRow(row: AbbreviationsKey.MarkerRow) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            modifier = Modifier.width(TILE_COLUMN_WIDTH),
            contentAlignment = Alignment.CenterStart,
        ) {
            val color = MaterialTheme.colorScheme.onSurface
            when (row.kind) {
                MarkerKind.HOLIDAY -> HolidayStarGlyph(color = color, glyphSize = KEY_GLYPH_SIZE)
                MarkerKind.PAYDAY -> PaydayCoinGlyph(color = color, glyphSize = KEY_GLYPH_SIZE)
                MarkerKind.PERIOD_END -> PayPeriodEndFlagGlyph(color = color, glyphSize = KEY_GLYPH_SIZE)
                MarkerKind.YEAR_END -> LeaveYearEndGlyph(color = color, glyphSize = KEY_GLYPH_SIZE)
            }
        }
        Text(
            text = row.meaning,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurface,
            modifier = Modifier
                .weight(1f)
                .testTag("abbreviations_key_marker_${row.kind.name}"),
        )
    }
}

@Composable
private fun ShortFormRow(row: AbbreviationsKey.ShortFormRow) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = row.code,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurface,
            modifier = Modifier
                .width(TILE_COLUMN_WIDTH)
                .testTag("abbreviations_key_short_code_${row.code}"),
        )
        Text(
            text = row.meaning,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurface,
            modifier = Modifier
                .weight(1f)
                .testTag("abbreviations_key_short_meaning_${row.code}"),
        )
    }
}

/**
 * The table's two fixed columns: wide enough for the longest card label
 * ("Restored AL") and the longest code ("Comp") at body size, so rows stay
 * on one line like the issue's tidy-table ask.
 */
private val TILE_COLUMN_WIDTH = 64.dp
private val CARD_COLUMN_WIDTH = 104.dp

/** The marker legend draws the real grid glyphs at table scale. */
private val KEY_GLYPH_SIZE = 20.dp
