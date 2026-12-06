package com.westmouthbay.useorlose.calendar

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.clickable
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
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.EditPreview
import com.westmouthbay.useorlose.core.HistoryRow
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale

private val HISTORY_DATE_FORMAT: DateTimeFormatter =
    DateTimeFormatter.ofPattern("MMM d, yyyy", Locale.getDefault())

/** The maintenance workflow a generated row links back to. */
enum class HistoryOriginKind {
    EXPIRATIONS,
    FORCE_BALANCE,
    CARRYOVER,
    ACCRUAL,
}

/** The resolved origin of a generated row, or null when unknown/unmapped. */
data class HistoryOrigin(
    val kind: HistoryOriginKind,
    val year: Int,
    val labelRes: Int,
    val tag: String,
)

/** Map a generated row's provenance to its maintenance workflow. */
fun resolveHistoryOrigin(source: String?, year: Int?, generated: Boolean): HistoryOrigin? {
    if (year == null) return null
    return when (source) {
        "expiration-engine", "expiration-rollover" -> HistoryOrigin(
            HistoryOriginKind.EXPIRATIONS, year, R.string.history_origin_expirations, "history_origin_expirations",
        )
        "forced-balance" -> HistoryOrigin(
            HistoryOriginKind.FORCE_BALANCE, year, R.string.history_origin_force_balance, "history_origin_force_balance",
        )
        "carryover" -> if (generated) {
            HistoryOrigin(HistoryOriginKind.CARRYOVER, year, R.string.history_origin_carryover, "history_origin_carryover")
        } else {
            null
        }
        "auto_accrual" -> HistoryOrigin(
            HistoryOriginKind.ACCRUAL, year, R.string.history_origin_accrual, "history_origin_accrual",
        )
        else -> null
    }
}

/**
 * The Transactions history (I09): the inclusive date range, every entry in
 * initial date/id order, per-row details, and single-row correction or
 * deletion. Transaction ids are internal and never rendered.
 */
@Composable
fun HistoryScreen(
    viewModel: HistoryViewModel,
    onBack: () -> Unit,
    onCreated: () -> Unit,
    onOpenOrigin: (HistoryRow) -> Unit,
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current
    val leaveHistory = {
        viewModel.onBackToList()
        onBack()
    }
    BackHandler(onBack = leaveHistory)

    LaunchedEffect(state.published) {
        if (state.published) {
            onCreated()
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
            IconButton(onClick = leaveHistory) {
                Icon(
                    Icons.AutoMirrored.Filled.ArrowBack,
                    contentDescription = context.getString(
                        if (state.directEntry) R.string.history_back_day_review else R.string.back_to_calendar,
                    ),
                )
            }
            Text(
                text = stringResource(R.string.app_name),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.padding(start = 4.dp),
            )
        }
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
        ) {
            when (state.step) {
                HistoryStep.LIST -> HistoryListStep(viewModel, state, context)
                HistoryStep.DETAIL -> HistoryDetailStep(viewModel, state, context, onOpenOrigin)
                HistoryStep.CORRECT -> HistoryCorrectStep(viewModel, state, context, leaveHistory)
                HistoryStep.DELETE -> HistoryDeleteStep(viewModel, state, context)
            }
            if (state.stale) {
                Text(
                    text = stringResource(R.string.history_entry_stale),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(vertical = 8.dp),
                )
            }
            state.error?.let { error ->
                Text(
                    text = errorText(context, error),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(vertical = 8.dp),
                )
            }
            if (state.loading) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    CircularProgressIndicator(
                        modifier = Modifier
                            .padding(end = 8.dp)
                            .height(20.dp),
                        strokeWidth = 2.dp,
                    )
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

private fun errorText(context: android.content.Context, error: CoreError): String =
    error.message.orEmpty().ifBlank { context.getString(R.string.unavailable) }

@Composable
private fun HistoryListStep(
    viewModel: HistoryViewModel,
    state: HistoryUiState,
    context: android.content.Context,
) {
    Text(
        text = stringResource(R.string.history_title),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    state.start?.let { start ->
        state.end?.let { end ->
            var editing by remember { mutableStateOf(false) }
            var startText by remember { mutableStateOf(start.toString()) }
            var endText by remember { mutableStateOf(end.toString()) }
            Surface(
                color = MaterialTheme.colorScheme.surfaceVariant,
                shape = RoundedCornerShape(8.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 4.dp)
                    .clickable { editing = !editing }
                    .testTag("history_range"),
            ) {
                Column(modifier = Modifier.padding(12.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = stringResource(R.string.history_range_label),
                            style = MaterialTheme.typography.bodyLarge,
                            modifier = Modifier.weight(1f),
                        )
                        Text(
                            text = context.getString(
                                R.string.history_range,
                                start.format(HISTORY_DATE_FORMAT),
                                end.format(HISTORY_DATE_FORMAT),
                            ),
                            style = MaterialTheme.typography.bodyLarge,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    if (editing) {
                        Spacer(Modifier.height(8.dp))
                        DatePickerField(
                            value = startText,
                            initialMonth = runCatching { LocalDate.parse(startText) }.getOrNull() ?: start,
                            label = stringResource(R.string.history_range_start),
                            tag = "history_start",
                            onDateSelected = { startText = it },
                        )
                        DatePickerField(
                            value = endText,
                            initialMonth = runCatching { LocalDate.parse(endText) }.getOrNull() ?: end,
                            label = stringResource(R.string.history_range_end),
                            tag = "history_end",
                            onDateSelected = { endText = it },
                        )
                        PrimaryAction(
                            text = stringResource(R.string.history_range_apply),
                            onClick = {
                                val parsedStart = runCatching { LocalDate.parse(startText) }.getOrNull()
                                val parsedEnd = runCatching { LocalDate.parse(endText) }.getOrNull()
                                if (parsedStart != null && parsedEnd != null) {
                                    editing = false
                                    viewModel.onRangeChanged(parsedStart, parsedEnd)
                                }
                            },
                            modifier = Modifier.padding(vertical = 4.dp).testTag("history_apply"),
                        )
                    }
                }
            }
        }
    }
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(8.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = stringResource(R.string.history_sort),
                style = MaterialTheme.typography.bodyLarge,
                modifier = Modifier.weight(1f),
            )
            Text(
                text = stringResource(R.string.history_sort_date),
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
    if (state.rows.isEmpty()) {
        Text(
            text = stringResource(R.string.history_empty),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(vertical = 12.dp),
        )
        return
    }
    state.rows.forEach { row ->
        Surface(
            color = MaterialTheme.colorScheme.surfaceVariant,
            shape = RoundedCornerShape(12.dp),
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 4.dp)
                .clickable { viewModel.onSelectRow(row) }
                .testTag("history_row_${row.date}_${row.category}_${row.direction}"),
        ) {
            Column(modifier = Modifier.padding(12.dp)) {
                Text(
                    text = context.getString(
                        R.string.history_row_title,
                        row.date.format(HISTORY_DATE_FORMAT),
                        BalancePresentation.fullLabel(context, row.category),
                    ),
                    style = MaterialTheme.typography.titleMedium,
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    text = rowDescription(context, row),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

private fun directionWord(direction: String?): String = when (direction) {
        "earned" -> "earned"
        "used" -> "used"
        "worked" -> "worked"
        "starting_balance" -> "starting balance"
        "paid_out" -> "paid out"
        "adjusted" -> "adjusted"
        "expired" -> "expired"
        "forfeited" -> "forfeited"
        else -> direction?.replace("_", " ") ?: ""
    }

private fun rowDescription(context: android.content.Context, row: HistoryRow): String {
    val activity = context.getString(
        R.string.history_row_activity,
        BalancePresentation.formatHours(row.hours),
        directionWord(row.direction),
    )
    return when (row.kind) {
        "system" -> context.getString(R.string.history_system_label, activity)
        else -> activity
    }
}

@Composable
private fun HistoryDetailStep(
    viewModel: HistoryViewModel,
    state: HistoryUiState,
    context: android.content.Context,
    onOpenOrigin: (HistoryRow) -> Unit,
) {
    val row = state.selected ?: return
    Text(
        text = stringResource(R.string.history_detail_title),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    Text(
        text = context.getString(
            R.string.history_detail_subtitle,
            row.date.format(HISTORY_DATE_FORMAT),
            BalancePresentation.fullLabel(context, row.category),
        ),
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(bottom = 8.dp),
    )
    DetailRow(
        context = context,
        label = context.getString(R.string.history_detail_activity),
        value = rowDescription(context, row),
    )
    DetailRow(
        context = context,
        label = context.getString(R.string.history_detail_status),
        value = row.status?.let { BalancePresentation.statusLabel(context, it) } ?: context.getString(R.string.entry_value_not_recorded),
    )
    DetailRow(
        context = context,
        label = context.getString(R.string.history_detail_source),
        value = (row.source ?: "").replace("_", " ").replaceFirstChar { it.uppercase() }
            .ifBlank { context.getString(R.string.entry_value_not_recorded) },
    )
    if (row.description.isNotBlank()) {
        DetailRow(
            context = context,
            label = context.getString(R.string.history_detail_comment),
            value = row.description,
        )
    }
    if (row.kind == "system") {
        Text(
            text = stringResource(R.string.history_system_notice),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(vertical = 8.dp),
        )
        resolveHistoryOrigin(row.source, row.year, generated = true)?.let { origin ->
            SecondaryAction(
                text = stringResource(origin.labelRes),
                onClick = { onOpenOrigin(row) },
                modifier = Modifier.padding(vertical = 4.dp).testTag(origin.tag),
            )
        }
    } else if (row.editable) {
        PrimaryAction(
            text = stringResource(R.string.history_correct),
            onClick = viewModel::onOpenCorrect,
            modifier = Modifier.padding(vertical = 4.dp).testTag("history_correct"),
        )
        SecondaryAction(
            text = stringResource(R.string.history_delete),
            onClick = viewModel::onOpenDelete,
            modifier = Modifier.padding(vertical = 4.dp).testTag("history_delete"),
        )
    } else {
        Text(
            text = stringResource(R.string.history_system_notice),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(vertical = 8.dp),
        )
    }
}

@Composable
private fun HistoryCorrectStep(
    viewModel: HistoryViewModel,
    state: HistoryUiState,
    context: android.content.Context,
    onDirectBack: () -> Unit,
) {
    val row = state.selected ?: return
    Text(
        text = stringResource(R.string.history_correct_title),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    Text(
        text = context.getString(
            R.string.history_detail_subtitle,
            row.date.format(HISTORY_DATE_FORMAT),
            BalancePresentation.fullLabel(context, row.category),
        ),
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(bottom = 8.dp),
    )
    DetailRow(
        context = context,
        label = context.getString(
            R.string.history_current,
            BalancePresentation.fullLabel(context, row.category),
        ),
        value = context.getString(
            R.string.history_row_activity,
            BalancePresentation.formatHours(row.hours),
            directionWord(row.direction),
        ),
    )
    if (row.description.isNotBlank()) {
        DetailRow(
            context = context,
            label = context.getString(R.string.history_current_comment),
            value = row.description,
        )
    }
    OutlinedTextField(
        value = state.correctedHours,
        onValueChange = viewModel::onCorrectedHoursChanged,
        label = { Text(stringResource(R.string.history_corrected)) },
        suffix = { Text(context.getString(R.string.hours_suffix)) },
        singleLine = true,
        keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(
            keyboardType = androidx.compose.ui.text.input.KeyboardType.Decimal,
        ),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag("history_corrected_hours"),
    )
    val parentalLocked = row.category in setOf("ppl", "fmla")
    if (parentalLocked) {
        DetailRow(
            context = context,
            label = context.getString(R.string.history_correct_date),
            value = row.date.toString(),
        )
        DetailRow(
            context = context,
            label = context.getString(R.string.history_correct_direction),
            value = BalancePresentation.directionLabel(context, row.direction.orEmpty()),
        )
        Text(
            text = stringResource(R.string.history_parental_locked),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(vertical = 4.dp),
        )
    } else {
        DatePickerField(
            value = state.correctedDate,
            initialMonth = row.year?.let { LocalDate.of(it, 1, 1) } ?: row.date,
            label = stringResource(R.string.history_correct_date),
            tag = "history_corrected_date",
            onDateSelected = viewModel::onCorrectedDateChanged,
        )
        state.correctedDateError?.let { error ->
            Text(
                text = error,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(vertical = 2.dp),
            )
        }
        if (state.directionChoices.size > 1) {
            DirectionSelector(viewModel, state, context)
        } else {
            DetailRow(
                context = context,
                label = context.getString(R.string.history_correct_direction),
                value = BalancePresentation.directionLabel(context, row.direction.orEmpty()),
            )
        }
    }
    OutlinedTextField(
        value = state.reason,
        onValueChange = viewModel::onReasonChanged,
        label = { Text(stringResource(R.string.history_reason)) },
        supportingText = { Text(stringResource(R.string.history_reason_replaces_comment)) },
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag("history_reason"),
    )
    PrimaryAction(
        text = stringResource(R.string.history_save_correction),
        onClick = viewModel::onSaveCorrection,
        modifier = Modifier.padding(vertical = 4.dp).testTag("history_save_correction"),
    )
    SecondaryAction(
        text = stringResource(
            if (state.directEntry) R.string.history_back_day_review else R.string.history_back_details,
        ),
        onClick = {
            if (state.directEntry) {
                viewModel.onBackToList()
                // Direct-entry Back returns to the day editor's review.
                onDirectBack()
            } else {
                viewModel.onBackToDetails()
            }
        },
        modifier = Modifier.padding(vertical = 4.dp).testTag("history_back_details"),
    )
}

@Composable
private fun DirectionSelector(
    viewModel: HistoryViewModel,
    state: HistoryUiState,
    context: android.content.Context,
) {
    var expanded by remember { mutableStateOf(false) }
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(8.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp),
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Text(
                text = stringResource(R.string.history_correct_direction),
                style = MaterialTheme.typography.titleSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            androidx.compose.material3.TextButton(
                onClick = { expanded = true },
                modifier = Modifier.fillMaxWidth().testTag("history_corrected_direction"),
            ) {
                Text(
                    text = BalancePresentation.directionLabel(context, state.correctedDirection.ifBlank { "used" }),
                    modifier = Modifier.weight(1f),
                )
            }
            DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                state.directionChoices.forEach { direction ->
                    DropdownMenuItem(
                        text = { Text(BalancePresentation.directionLabel(context, direction)) },
                        onClick = {
                            expanded = false
                            viewModel.onCorrectedDirectionChanged(direction)
                        },
                    )
                }
            }
        }
    }
}

@Composable
private fun HistoryDeleteStep(
    viewModel: HistoryViewModel,
    state: HistoryUiState,
    context: android.content.Context,
) {
    val row = state.selected ?: return
    val deletePreview = (state.preview as? EditPreview.Delete)?.value
    Text(
        text = stringResource(R.string.history_delete_title),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    Text(
        text = context.getString(
            R.string.history_detail_subtitle,
            row.date.format(HISTORY_DATE_FORMAT),
            BalancePresentation.fullLabel(context, row.category),
        ),
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(bottom = 8.dp),
    )
    Surface(
        color = MaterialTheme.colorScheme.errorContainer,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = context.getString(
                    R.string.history_delete_card,
                    BalancePresentation.fullLabel(context, row.category),
                    context.getString(
                        R.string.history_row_activity,
                        BalancePresentation.formatHours(row.hours),
                        directionWord(row.direction),
                    ),
                ),
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onErrorContainer,
            )
            Spacer(Modifier.height(4.dp))
            Text(
                text = context.getString(
                    R.string.history_delete_body,
                    row.date.format(HISTORY_DATE_FORMAT),
                ),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onErrorContainer,
            )
        }
    }
    DetailRow(
        context = context,
        label = context.getString(R.string.history_detail_status),
        value = row.status?.let { BalancePresentation.statusLabel(context, it) } ?: context.getString(R.string.entry_value_not_recorded),
    )
    DetailRow(
        context = context,
        label = context.getString(R.string.history_detail_source),
        value = (row.source ?: "").replace("_", " ").replaceFirstChar { it.uppercase() }
            .ifBlank { context.getString(R.string.entry_value_not_recorded) },
    )
    if (row.description.isNotBlank()) {
        DetailRow(
            context = context,
            label = context.getString(R.string.history_detail_comment),
            value = row.description,
        )
    }
    if (state.deleteBalanceUnavailable) {
        Text(
            text = stringResource(R.string.history_delete_balance_unavailable),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.error,
            modifier = Modifier.padding(vertical = 8.dp),
        )
    }
    deletePreview?.let { preview ->
        preview.entryDateBalanceHours?.let { hours ->
            Text(
                text = context.getString(
                    R.string.history_delete_balance_on_entry_date,
                    (preview.entryDate ?: row.date).format(HISTORY_DATE_FORMAT),
                    BalancePresentation.formatHours(hours),
                    BalancePresentation.fullLabel(context, row.category),
                ),
                style = MaterialTheme.typography.bodyLarge,
                modifier = Modifier
                    .padding(vertical = 6.dp)
                    .testTag("history_delete_balance_on_entry_date"),
            )
        }
        preview.yearEndBalanceHours?.let { hours ->
            Text(
                text = context.getString(
                    R.string.history_delete_balance_year_end,
                    (preview.leaveYearEnd ?: row.date).format(HISTORY_DATE_FORMAT),
                    BalancePresentation.formatHours(hours),
                    BalancePresentation.fullLabel(context, row.category),
                ),
                style = MaterialTheme.typography.bodyLarge,
                modifier = Modifier
                    .padding(vertical = 6.dp)
                    .testTag("history_delete_balance_year_end"),
            )
        }
        Text(
            text = stringResource(R.string.history_delete_linked_year_note),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(vertical = 4.dp),
        )
    }
    val canConfirm = !state.loading &&
        !state.deleteBalanceUnavailable &&
        state.previewedFiles != null &&
        state.previewedBase != null
    PrimaryAction(
        text = stringResource(R.string.history_delete),
        onClick = viewModel::onDelete,
        enabled = canConfirm,
        modifier = Modifier.padding(vertical = 4.dp).testTag("history_delete"),
    )
    SecondaryAction(
        text = stringResource(R.string.history_keep),
        onClick = viewModel::onBackToDetails,
        modifier = Modifier.padding(vertical = 4.dp),
    )
}

@Composable
private fun DetailRow(
    context: android.content.Context,
    label: String,
    value: String,
) {
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(8.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 3.dp),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = label,
                style = MaterialTheme.typography.bodyLarge,
                modifier = Modifier.weight(1f),
            )
            Text(
                text = value,
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}
