package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import java.time.LocalDate
import java.time.Month
import java.time.format.DateTimeFormatter
import java.util.Locale

/** The category list drives T-REP-YOY-01's seven supported categories. */
private val YOY_CATEGORIES = YOY_COMPARISON_CATEGORIES

/** Issue #110: each row shows the full date in the History screen's style. */
private val YOY_ROW_DATE: DateTimeFormatter =
    DateTimeFormatter.ofPattern("MMM d, yyyy", Locale.getDefault())

/**
 * The year-over-year comparison (I15, T-REP-YOY-01): pick the category and
 * the day of year; the rows show each stored year's clamped day and balance.
 * The default day is always today's date (issue #57). Issue #126 Part A:
 * that default now follows the live Calendar "today" (state.today) instead
 * of a value frozen in a `remember` at first open, so an overnight date
 * advance refreshes the default selectors and the rows.
 */
@Composable
fun YearOverYearScreen(
    viewModel: YearOverYearViewModel,
    onBack: () -> Unit,
    /** The live Calendar today; null only before a store is open. */
    today: LocalDate? = null,
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current
    // Issue #126 Part A: the default comparison day follows the live today;
    // an explicit user pick of the month or day overrides that default.
    val liveToday = today ?: viewModel.today()
    var pickedMonth by remember { mutableStateOf<Int?>(null) }
    var pickedDay by remember { mutableStateOf<Int?>(null) }
    val month = pickedMonth ?: liveToday.monthValue
    val day = pickedDay ?: liveToday.dayOfMonth
    var category by remember { mutableStateOf("annual") }
    var categoryMenu by remember { mutableStateOf(false) }
    var monthMenu by remember { mutableStateOf(false) }
    var dayMenu by remember { mutableStateOf(false) }

    // The entry load, and every advance of the live today while the user
    // has not picked a custom day, re-derive the comparison from the live
    // date. A custom pick keeps its rows.
    LaunchedEffect(liveToday, pickedMonth, pickedDay) {
        if (pickedMonth == null && pickedDay == null) {
            viewModel.select(month, day, category, liveToday)
        }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(56.dp)
                .padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack, modifier = Modifier.testTag("yoy_back")) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = stringResource(R.string.back))
            }
            Text(
                text = stringResource(R.string.report_yoy_title),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.weight(1f),
            )
        }
        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
        ) {
            Surface(
                color = MaterialTheme.colorScheme.surfaceVariant,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 8.dp)
                    .testTag("yoy_selectors"),
            ) {
                Column(modifier = Modifier.padding(16.dp)) {
                    SelectorRow(
                        label = stringResource(R.string.category),
                        value = BalancePresentation.fullLabel(context, category),
                        testTag = "yoy_category",
                        onClick = { categoryMenu = true },
                    )
                    DropdownMenu(expanded = categoryMenu, onDismissRequest = { categoryMenu = false }) {
                        YOY_CATEGORIES.forEach { candidate ->
                            DropdownMenuItem(
                                text = { Text(BalancePresentation.fullLabel(context, candidate)) },
                                onClick = {
                                    categoryMenu = false
                                    if (candidate != category) {
                                        category = candidate
                                        viewModel.select(month, day, candidate, liveToday)
                                    }
                                },
                            )
                        }
                    }
                    SelectorRow(
                        label = stringResource(R.string.month_label),
                        value = Month.of(month).getDisplayName(java.time.format.TextStyle.FULL, java.util.Locale.getDefault()),
                        testTag = "yoy_month",
                        onClick = { monthMenu = true },
                    )
                    DropdownMenu(expanded = monthMenu, onDismissRequest = { monthMenu = false }) {
                        (1..12).forEach { candidate ->
                            DropdownMenuItem(
                                text = { Text(Month.of(candidate).getDisplayName(java.time.format.TextStyle.FULL, java.util.Locale.getDefault())) },
                                onClick = {
                                    monthMenu = false
                                    if (candidate != month) {
                                        pickedMonth = candidate
                                        viewModel.select(candidate, day, category, liveToday)
                                    }
                                },
                            )
                        }
                    }
                    SelectorRow(
                        label = stringResource(R.string.day_label),
                        value = day.toString(),
                        testTag = "yoy_day",
                        onClick = { dayMenu = true },
                    )
                    DropdownMenu(expanded = dayMenu, onDismissRequest = { dayMenu = false }) {
                        (1..31).forEach { candidate ->
                            DropdownMenuItem(
                                text = { Text(candidate.toString()) },
                                onClick = {
                                    dayMenu = false
                                    if (candidate != day) {
                                        pickedDay = candidate
                                        viewModel.select(month, candidate, category, liveToday)
                                    }
                                },
                            )
                        }
                    }
                }
            }
            val result = state.result
            if (result == null) {
                if (state.loading) {
                    CircularProgressIndicator(modifier = Modifier.padding(vertical = 12.dp).height(20.dp))
                } else {
                    Text(
                        text = state.error?.message ?: stringResource(R.string.unavailable),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 12.dp),
                    )
                }
            } else {
                Text(
                    text = stringResource(R.string.report_yoy_day, Month.of(result.month).getDisplayName(java.time.format.TextStyle.FULL, java.util.Locale.getDefault()), result.day),
                    style = MaterialTheme.typography.titleMedium,
                    modifier = Modifier.padding(vertical = 8.dp),
                )
                // Issue #110: a row shows only the full date and the hours
                // (the year appears exactly once, inside the date). The
                // header above still identifies the comparison.
                result.rows.forEach { row ->
                    ReportRow(
                        context,
                        YOY_ROW_DATE.format(row.date),
                        BalancePresentation.formatHours(row.hours) + " h",
                        testTag = "yoy_row_${row.year}",
                    )
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun SelectorRow(
    label: String,
    value: String,
    testTag: String,
    onClick: () -> Unit,
) {
    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick)
            .padding(vertical = 8.dp)
            .testTag(testTag),
    ) {
        Text(text = label, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
        Text(text = value, style = MaterialTheme.typography.bodyMedium)
        Icon(Icons.Filled.KeyboardArrowDown, contentDescription = null)
    }
}
