package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.CoreError
import java.time.LocalDate
import java.time.YearMonth
import java.time.format.DateTimeFormatter
import java.util.Locale

private val MONTH_HEADER_FORMAT: DateTimeFormatter = DateTimeFormatter.ofPattern("MMMM yyyy", Locale.getDefault())

@Composable
fun CalendarScreen(
    viewModel: CalendarViewModel,
    onOpenDay: (LocalDate) -> Unit,
    onOpenMonthPicker: () -> Unit,
    onOpenBalances: () -> Unit,
    onSetUpForMonth: ((YearMonth) -> Unit)? = null,
    onOpenHistory: () -> Unit = {},
    onReviewCarryover: (Int) -> Unit = {},
    onOpenForceBalance: () -> Unit = {},
    onOpenSettings: () -> Unit = {},
    onOpenAbbreviationsKey: () -> Unit = {},
) {
    val state by viewModel.state.collectAsState()
    var menuExpanded by remember { mutableStateOf(false) }
    androidx.compose.runtime.LaunchedEffect(state.displayMonth) {
        viewModel.checkCarryoverStatus()
    }
    // Manual "full list" mode: the user switches between the grid and the
    // full-width day list with the small toggle above the bottom bar. The
    // grid no longer switches itself on the system font scale.
    var fullListMode by rememberSaveable { mutableStateOf(false) }
    val context = LocalContext.current
    val shareIntent = state.shareIntent
    androidx.compose.runtime.LaunchedEffect(shareIntent) {
        if (shareIntent != null) {
            context.startActivity(shareIntent)
            viewModel.consumeShareIntent()
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .testTag("calendar_screen"),
    ) {
        // Top bar: Menu (dropdown with Today), the Calendar screen title
        // (issue #72) and the Share action (T-CAL-SHARE-01).
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(56.dp)
                .padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            CalendarMenu(
                expanded = menuExpanded,
                onExpandedChange = { menuExpanded = it },
                onMenuToday = viewModel::onMenuToday,
                onOpenHistory = onOpenHistory,
                onOpenForceBalance = onOpenForceBalance,
                onOpenSettings = onOpenSettings,
                onOpenAbbreviationsKey = onOpenAbbreviationsKey,
            )
            Text(
                text = stringResource(R.string.calendar_title),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier
                    .weight(1f)
                    .padding(start = 4.dp)
                    .testTag("calendar_top_bar_title"),
            )
            IconButton(
                onClick = viewModel::shareMonth,
                modifier = Modifier.testTag("calendar_share"),
            ) {
                Icon(
                    Icons.Filled.Share,
                    contentDescription = stringResource(R.string.share_action),
                )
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
        BalanceCard(state, onOpenBalances)
        state.carryoverWarning?.let { row ->
            CarryoverWarningCard(
                row = row,
                onReview = { onReviewCarryover(row.year) },
                onKeep = viewModel::acknowledgeCarryover,
            )
        }
        MonthRow(
            month = state.displayMonth,
            onOpenMonthPicker = onOpenMonthPicker,
        )
        val month = state.month
        Box(
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth(),
        ) {
            when {
                state.monthLoading && (state.monthFor != state.displayMonth || month == null) -> {
                    Box(
                        modifier = Modifier.fillMaxSize(),
                        contentAlignment = Alignment.Center,
                    ) {
                        CircularProgressIndicator()
                    }
                }
                month == null &&
                    state.monthError?.code == CoreError.LEAVE_YEAR_NOT_FOUND &&
                    state.displayMonth != null -> {
                    val uncovered = state.displayMonth
                    MonthUnavailable(
                        month = uncovered,
                        onCreateYear = { if (uncovered != null) onSetUpForMonth?.invoke(uncovered) },
                    )
                }
                month == null -> MonthUnavailable(month = null, onCreateYear = {})
                else -> CalendarGridOrList(
                    month = month,
                    displayMonth = state.displayMonth,
                    selectedDay = state.selectedDay,
                    today = state.today,
                    settings = state.displaySettings,
                    fullListMode = fullListMode,
                    periodNumberFor = { date -> month.payPeriods.firstOrNull { it.end == date }?.number },
                    yearEndFor = { date -> viewModel.leaveYearEndFor(date) },
                    yearNumberFor = { date -> viewModel.leaveYearNumberFor(date) },
                    context = context,
                    onOpenDay = onOpenDay,
                )
            }
        }
        FullListToggle(
            fullListMode = fullListMode,
            onToggle = { fullListMode = !fullListMode },
        )
    }
}

@Composable
private fun MonthRow(
    month: YearMonth?,
    onOpenMonthPicker: () -> Unit,
) {
    val label = month?.format(MONTH_HEADER_FORMAT) ?: ""
    Surface(
        color = MaterialTheme.colorScheme.primaryContainer,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 4.dp)
            .clickable(onClick = onOpenMonthPicker)
            .testTag("calendar_month_selector"),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = label,
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onPrimaryContainer,
                modifier = Modifier.weight(1f),
            )
            Icon(
                Icons.Filled.KeyboardArrowDown,
                contentDescription = stringResource(R.string.calendar_choose_month),
                tint = MaterialTheme.colorScheme.primary,
                modifier = Modifier.size(20.dp),
            )
        }
    }
}

@Composable
private fun MonthUnavailable(
    month: YearMonth?,
    onCreateYear: () -> Unit,
) {
    Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 24.dp)) {
        Text(
            text = stringResource(R.string.unavailable),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        if (month != null) {
            Spacer(Modifier.height(8.dp))
            Text(
                text = stringResource(R.string.month_uncovered_body, month.year),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(8.dp))
            PrimaryAction(
                text = stringResource(R.string.setup_action),
                onClick = onCreateYear,
                modifier = Modifier.testTag("month_setup_action"),
            )
        }
    }
}

@Composable
private fun FullListToggle(
    fullListMode: Boolean,
    onToggle: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 2.dp),
        horizontalArrangement = Arrangement.End,
    ) {
        Surface(
            color = MaterialTheme.colorScheme.surfaceVariant,
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier
                .clickable(onClick = onToggle)
                .testTag("calendar_full_list_toggle"),
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(
                    imageVector = if (fullListMode) {
                        Icons.Filled.DateRange
                    } else {
                        Icons.AutoMirrored.Filled.List
                    },
                    contentDescription = null,
                    tint = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.size(14.dp),
                )
                Spacer(Modifier.width(4.dp))
                Text(
                    text = if (fullListMode) {
                        stringResource(R.string.calendar_grid)
                    } else {
                        stringResource(R.string.calendar_full_list)
                    },
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.primary,
                )
            }
        }
    }
}
