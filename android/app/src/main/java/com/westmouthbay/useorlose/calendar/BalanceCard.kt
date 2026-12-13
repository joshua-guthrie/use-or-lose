package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import java.time.format.DateTimeFormatter
import java.util.Locale

private val CARD_DATE_FORMAT: DateTimeFormatter = DateTimeFormatter.ofPattern("MMM d, yyyy", Locale.getDefault())

@Composable
internal fun BalanceCard(
    state: CalendarUiState,
    onOpen: () -> Unit,
) {
    val context = LocalContext.current
    val header = when {
        state.balanceDate == null -> ""
        state.followsToday ->
            stringResource(R.string.calendar_as_of_today, state.balanceDate.format(CARD_DATE_FORMAT))
        else -> state.balanceDate.format(CARD_DATE_FORMAT)
    }
    // Issue #75: the card renders the configured top-4 summary categories,
    // always four slots (a configured category with no reported value shows
    // 0.00 h). The full Balances & date list keeps its own visibleBalances
    // semantics unchanged; the card's hint counts against that same total.
    val total = state.balance?.let {
        BalancePresentation.visibleBalances(it.balances, it.parental).size
    } ?: 0
    val hidden = (total - 4).coerceAtLeast(0)
    val slots = state.balance?.let { balance ->
        state.displaySettings.summaryCategories.take(4).map { key ->
            BalancePresentation.BalanceRow(
                category = key,
                value = BalancePresentation.summaryValue(key, balance.balances, balance.parental),
            )
        }
    } ?: emptyList()
    val columns = BalancePresentation.previewColumns(
        maxWidth = LocalConfiguration.current.screenWidthDp.dp,
        fontScale = LocalDensity.current.fontScale,
    )
    val spoken = buildString {
        append(header)
        slots.forEach { row ->
            append(". ")
            append(BalancePresentation.shortLabel(context, row.category))
            append(" ")
            append(BalancePresentation.valueText(context, row.value))
        }
        if (hidden > 0) {
            append(". ")
            append(
                context.getString(
                    R.string.calendar_view_all_balances,
                    total,
                    hidden,
                ),
            )
        }
        append(". ")
        append(context.getString(R.string.calendar_open_balances_action))
    }
    Surface(
        color = MaterialTheme.colorScheme.primaryContainer,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 8.dp)
            .clickable(onClick = onOpen)
            .semantics(mergeDescendants = true) { contentDescription = spoken }
            .testTag("calendar_balance_card"),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = header,
                    style = MaterialTheme.typography.titleMedium,
                    color = MaterialTheme.colorScheme.onPrimaryContainer,
                    modifier = Modifier.weight(1f),
                )
                // The card opens Balances & date.
                Text(
                    text = "\u203A",
                    style = MaterialTheme.typography.titleLarge,
                    color = MaterialTheme.colorScheme.onPrimaryContainer,
                )
            }
            Spacer(Modifier.height(12.dp))
            when {
                state.balanceLoading &&
                    (state.balanceFor != state.balanceDate || state.balance == null) -> {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(48.dp),
                        contentAlignment = Alignment.CenterStart,
                    ) {
                        CircularProgressIndicator(
                            modifier = Modifier
                                .width(24.dp)
                                .height(24.dp),
                            strokeWidth = 2.dp,
                        )
                    }
                }
                state.balance == null -> {
                    Text(
                        text = stringResource(R.string.unavailable),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onPrimaryContainer,
                    )
                }
                else -> {
                    // Four equal-width cells: one row at the reference width
                    // and text scale, 2 x 2 on narrow screens or large text.
                    slots.chunked(columns).forEach { chunk ->
                        Row(modifier = Modifier.fillMaxWidth()) {
                            chunk.forEach { row ->
                                BalanceValueCell(context, row, Modifier.weight(1f))
                            }
                            repeat(columns - chunk.size) {
                                Spacer(Modifier.weight(1f))
                            }
                        }
                    }
                    if (hidden > 0) {
                        Spacer(Modifier.height(8.dp))
                        Text(
                            text = stringResource(
                                R.string.calendar_view_all_balances,
                                total,
                                hidden,
                            ),
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.primary,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun BalanceValueCell(
    context: android.content.Context,
    row: BalancePresentation.BalanceRow,
    modifier: Modifier = Modifier,
) {
    Column(modifier = modifier) {
        Text(
            text = BalancePresentation.shortLabel(context, row.category),
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onPrimaryContainer,
        )
        Text(
            text = BalancePresentation.valueText(context, row.value),
            style = MaterialTheme.typography.titleMedium,
            color = MaterialTheme.colorScheme.onPrimaryContainer,
        )
    }
}
