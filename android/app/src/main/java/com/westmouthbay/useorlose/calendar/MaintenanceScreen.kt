package com.westmouthbay.useorlose.calendar

import androidx.activity.compose.BackHandler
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
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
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
import com.westmouthbay.useorlose.core.CarryoverStatusRow

/**
 * The maintenance screens (I10): the 02-02 carryover warning card, the
 * reconciliation review, and the force-balance, accrual-change and
 * starting-balance forms. Every action recomputes through the shared core
 * and publishes once.
 */
@Composable
fun MaintenanceScreen(
    viewModel: MaintenanceViewModel,
    onBack: () -> Unit,
    onCreated: () -> Unit,
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current
    BackHandler(onBack = onBack)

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
            IconButton(onClick = onBack) {
                Icon(
                    Icons.AutoMirrored.Filled.ArrowBack,
                    contentDescription = context.getString(R.string.back_to_calendar),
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
            when (state.kind) {
                MaintenanceKind.RECONCILE -> ReconcileStep(viewModel, state, context)
                MaintenanceKind.FORCE_BALANCE -> ForceBalanceForm(viewModel, state)
                MaintenanceKind.ACCRUAL_CHANGE -> AccrualChangeForm(viewModel, state)
                MaintenanceKind.STARTING_BALANCE -> StartingBalanceForm(viewModel, state)
                MaintenanceKind.CARRYOVER_STATUS -> Unit
            }
            if (state.stale) {
                Text(
                    text = stringResource(R.string.setup_stale),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(vertical = 8.dp),
                )
            }
            state.error?.let { error ->
                Text(
                    text = error.message.orEmpty().ifBlank { context.getString(R.string.unavailable) },
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(vertical = 8.dp),
                )
            }
            if (state.loading) {
                CircularProgressIndicator(modifier = Modifier.padding(vertical = 12.dp).height(20.dp))
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun ReconcileStep(
    viewModel: MaintenanceViewModel,
    state: MaintenanceUiState,
    context: android.content.Context,
) {
    Text(
        text = stringResource(R.string.maintenance_reconcile_title),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    if (state.reviewOpenings.isEmpty() && state.status == null) {
        Text(
            text = stringResource(R.string.maintenance_reconcile_prompt),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        return
    }
    state.reviewOpenings.forEach { (year, openings) ->
        Surface(
            color = MaterialTheme.colorScheme.surfaceVariant,
            shape = RoundedCornerShape(12.dp),
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 8.dp),
        ) {
            Column(modifier = Modifier.padding(16.dp)) {
                Text(
                    text = context.getString(R.string.maintenance_reconcile_year, year),
                    style = MaterialTheme.typography.titleMedium,
                )
                openings.filter { it.value != 0.0 }.forEach { (category, hours) ->
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(vertical = 2.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = BalancePresentation.fullLabel(context, category),
                            style = MaterialTheme.typography.bodyLarge,
                            modifier = Modifier.weight(1f),
                        )
                        Text(
                            text = BalancePresentation.formatHours(hours) + " h",
                            style = MaterialTheme.typography.bodyLarge,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        }
    }
    MaintenanceAction(
        text = stringResource(R.string.maintenance_apply),
        onClick = { state.year?.let(viewModel::applyReconcile) },
        modifier = Modifier.padding(vertical = 4.dp).testTag("maintenance_apply"),
    )
}

@Composable
private fun ForceBalanceForm(viewModel: MaintenanceViewModel, state: MaintenanceUiState) {
    val context = LocalContext.current
    Text(
        text = stringResource(R.string.maintenance_force_title),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    if (state.preview != null) {
        Surface(
            color = MaterialTheme.colorScheme.surfaceVariant,
            shape = RoundedCornerShape(12.dp),
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 8.dp),
        ) {
            Column(modifier = Modifier.padding(16.dp)) {
                Text(
                    text = stringResource(R.string.maintenance_force_review_title),
                    style = MaterialTheme.typography.titleMedium,
                )
                state.preview.preview.let { preview ->
                    val previous = preview.optDouble("previous_balance", 0.0)
                    val target = preview.optDouble("target_hours", 0.0)
                    val adjustment = preview.optDouble("adjustment", 0.0)
                    Text(
                        text = context.getString(
                            R.string.maintenance_force_review_body,
                            BalancePresentation.formatHours(previous),
                            BalancePresentation.formatHours(target),
                            BalancePresentation.formatHours(kotlin.math.abs(adjustment)),
                            if (adjustment >= 0) context.getString(R.string.direction_earn) else context.getString(R.string.direction_use),
                        ),
                        style = MaterialTheme.typography.bodyLarge,
                    )
                }
            }
        }
        if (!state.loading) {
            MaintenanceAction(
                text = stringResource(R.string.maintenance_apply),
                onClick = viewModel::applyReviewed,
                modifier = Modifier.padding(vertical = 4.dp).testTag("maintenance_apply"),
            )
        }
        SecondaryAction(
            text = stringResource(R.string.history_back_details),
            onClick = viewModel::backToForm,
            modifier = Modifier.padding(vertical = 4.dp),
        )
        return
    }
    if (state.currentBalanceLoaded) {
        Text(
            text = context.getString(
                R.string.maintenance_current_balance,
                BalancePresentation.formatHours(state.currentBalance),
            ),
            style = MaterialTheme.typography.bodyLarge,
            modifier = Modifier.padding(vertical = 4.dp).testTag("maintenance_current_balance"),
        )
    }
    FormFields(viewModel, state, includeDate = true, hoursLabel = R.string.maintenance_target_balance)
    MaintenanceAction(
        text = stringResource(R.string.maintenance_review_adjustment),
        onClick = viewModel::submit,
        modifier = Modifier.padding(vertical = 4.dp).testTag("maintenance_save"),
    )
    SecondaryAction(
        text = stringResource(R.string.cancel),
        onClick = backToFormOrExit(viewModel),
        modifier = Modifier.padding(vertical = 4.dp),
    )
}

/** The form's Cancel: discard the draft state and clear the preview. */
private fun backToFormOrExit(viewModel: MaintenanceViewModel): () -> Unit = { viewModel.backToForm() }

@Composable
private fun AccrualChangeForm(viewModel: MaintenanceViewModel, state: MaintenanceUiState) {
    Text(
        text = stringResource(R.string.maintenance_accrual_title),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    FormFields(viewModel, state, includeDate = true, dateLabel = R.string.maintenance_effective_date)
    MaintenanceAction(
        text = stringResource(R.string.maintenance_accrual_save),
        onClick = viewModel::submit,
        modifier = Modifier.padding(vertical = 4.dp).testTag("maintenance_save"),
    )
}

@Composable
private fun StartingBalanceForm(viewModel: MaintenanceViewModel, state: MaintenanceUiState) {
    Text(
        text = stringResource(R.string.maintenance_starting_title),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    FormFields(viewModel, state, includeDate = false)
    MaintenanceAction(
        text = stringResource(R.string.maintenance_starting_save),
        onClick = viewModel::submit,
        modifier = Modifier.padding(vertical = 4.dp).testTag("maintenance_save"),
    )
}

@Composable
private fun FormFields(
    viewModel: MaintenanceViewModel,
    state: MaintenanceUiState,
    includeDate: Boolean,
    dateLabel: Int = R.string.maintenance_date,
    hoursLabel: Int = R.string.maintenance_hours,
) {
    if (includeDate) {
        OutlinedTextField(
            value = state.date,
            onValueChange = viewModel::onDateChanged,
            label = { Text(stringResource(dateLabel)) },
            singleLine = true,
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 4.dp)
                .testTag("maintenance_date"),
        )
    }
    OutlinedTextField(
        value = state.category,
        onValueChange = viewModel::onCategoryChanged,
        label = { Text(stringResource(R.string.maintenance_category)) },
        singleLine = true,
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag("maintenance_category"),
    )
    OutlinedTextField(
        value = state.hours,
        onValueChange = viewModel::onHoursChanged,
        label = { Text(stringResource(hoursLabel)) },
        singleLine = true,
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag("maintenance_hours"),
    )
    OutlinedTextField(
        value = state.reason,
        onValueChange = viewModel::onReasonChanged,
        label = { Text(stringResource(R.string.maintenance_reason)) },
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag("maintenance_reason"),
    )
}

/** The 02-02 warning card rendered on the Calendar. */
@Composable
fun CarryoverWarningCard(
    row: CarryoverStatusRow,
    onReview: () -> Unit,
    onKeep: () -> Unit,
) {
    val context = LocalContext.current
    Surface(
        color = MaterialTheme.colorScheme.errorContainer,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 8.dp)
            .testTag("carryover_warning"),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = context.getString(
                    R.string.maintenance_warning_title,
                    row.sourceYear ?: 0,
                    row.year,
                ),
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onErrorContainer,
            )
            row.recomputedOpenings.filterValues { it != 0.0 }.entries.take(3).forEach { (category, hours) ->
                Text(
                    text = context.getString(
                        R.string.maintenance_warning_opening,
                        BalancePresentation.fullLabel(context, category),
                        BalancePresentation.formatHours(hours),
                    ),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onErrorContainer,
                )
            }
            Spacer(Modifier.height(8.dp))
            Row {
                androidx.compose.material3.Button(
                    onClick = onReview,
                    modifier = Modifier.padding(end = 8.dp).testTag("carryover_review"),
                ) {
                    Text(stringResource(R.string.maintenance_review_change))
                }
                androidx.compose.material3.TextButton(
                    onClick = onKeep,
                    modifier = Modifier.testTag("carryover_keep"),
                ) {
                    Text(stringResource(R.string.maintenance_keep))
                }
            }
        }
    }
}

@Composable
private fun MaintenanceAction(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    androidx.compose.material3.Button(
        onClick = onClick,
        modifier = modifier.fillMaxWidth(),
    ) {
        Text(text)
    }
}
