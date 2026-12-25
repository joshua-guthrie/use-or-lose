package com.westmouthbay.useorlose.calendar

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
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import java.time.LocalDate
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.CoreWarning
import com.westmouthbay.useorlose.core.ExpirationExtendProposal
import com.westmouthbay.useorlose.core.ExpiringLot

/**
 * The expiring-leave list and the extension review (I11). Lots show their
 * remaining hours and the inclusive last-eligible date; the detail offers
 * the extension review for extension-enabled categories. Transaction ids
 * are internal and never rendered.
 */
@Composable
fun ExpirationsScreen(
    viewModel: ExpirationsViewModel,
    onBack: () -> Unit,
    onCreated: () -> Unit,
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current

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
        // D15: ask once before saving an unusual travel-comp deadline. The
        // dialog names the date and offers Continue or Go back and change.
        state.unusualProposal?.let { proposal ->
            UnusualDateConfirmationDialog(proposal, viewModel, context)
        }
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
        ) {
            Text(
                text = stringResource(R.string.expirations_title),
                style = MaterialTheme.typography.headlineMedium,
                modifier = Modifier.padding(vertical = 12.dp),
            )
            when (val selected = state.selected) {
                null -> {
                    WarningList(state.warnings)
                    if (state.rows.isEmpty()) {
                        Text(
                            text = stringResource(R.string.expirations_empty),
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(vertical = 12.dp),
                        )
                    }
                    state.rows.forEach { lot ->
                        LotRow(lot, context) { viewModel.onSelect(lot) }
                    }
                }
                else -> ExtensionReview(viewModel, state, selected, context)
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

/** The read-side unusual/unverified warnings (legacy disabled travel,
 *  stored deadlines beyond the standard limit). */
@Composable
private fun WarningList(warnings: List<CoreWarning>) {
    if (warnings.isEmpty()) {
        return
    }
    Text(
        text = stringResource(R.string.expirations_warnings_heading),
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(top = 12.dp, bottom = 4.dp),
    )
    warnings.forEach { warning ->
        Text(
            text = warning.message,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(bottom = 2.dp),
        )
    }
}

/** The D15 unusual-date confirmation: names the date, says it is beyond the
 *  standard 26-pay-period travel-comp limit, and offers Continue or Go back
 *  and change. Continue publishes the already-computed candidate; going
 *  back saves nothing. */
@Composable
private fun UnusualDateConfirmationDialog(
    proposal: ExpirationExtendProposal,
    viewModel: ExpirationsViewModel,
    context: android.content.Context,
) {
    AlertDialog(
        onDismissRequest = viewModel::goBackAndChange,
        title = { Text(stringResource(R.string.expirations_unusual_title)) },
        text = {
            Text(
                text = context.getString(
                    R.string.expirations_unusual_body,
                    proposal.proposedExpirationDate.orEmpty(),
                    proposal.maximumExpirationDate.orEmpty(),
                ),
            )
        },
        confirmButton = {
            TextButton(
                onClick = viewModel::confirmUnusualDate,
                modifier = Modifier.testTag("expirations_unusual_continue"),
            ) {
                Text(stringResource(R.string.expirations_unusual_continue))
            }
        },
        dismissButton = {
            TextButton(
                onClick = viewModel::goBackAndChange,
                modifier = Modifier.testTag("expirations_unusual_go_back"),
            ) {
                Text(stringResource(R.string.expirations_unusual_go_back))
            }
        },
        modifier = Modifier.testTag("expirations_unusual_dialog"),
    )
}

@Composable
private fun LotRow(
    lot: ExpiringLot,
    context: android.content.Context,
    onClick: () -> Unit,
) {
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .clickable(onClick = onClick)
            .testTag("expiring_lot_${lot.category}"),
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Text(
                text = BalancePresentation.fullLabel(context, lot.category),
                style = MaterialTheme.typography.titleMedium,
            )
            Spacer(Modifier.height(2.dp))
            Text(
                text = if (lot.expirationDate != null) {
                    context.getString(
                        R.string.expirations_lot_line,
                        BalancePresentation.formatHours(lot.remainingHours),
                        lot.expirationDate,
                    )
                } else {
                    context.getString(R.string.expirations_nonexpiring, BalancePresentation.formatHours(lot.remainingHours))
                },
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            // H-8/ACCT-006 owner-directed display amendment (2026-12-24): a
            // settled lot shows its disposition status only - one eligibility
            // date on the surface, no trailing first-ineligible date. The
            // deadline itself stays usable. Absent fields on old responses
            // mean unknown - nothing guessed.
            lot.status?.let { status ->
                if (status != "active" && status != "warning") {
                    Spacer(Modifier.height(2.dp))
                    Text(
                        text = context.getString(
                            R.string.expirations_lot_status,
                            status,
                        ),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
    }
}

@Composable
private fun ExtensionReview(
    viewModel: ExpirationsViewModel,
    state: ExpirationsUiState,
    lot: ExpiringLot,
    context: android.content.Context,
) {
    Text(
        text = stringResource(R.string.expirations_detail_title),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    Text(
        text = context.getString(
            R.string.expirations_detail_subtitle,
            BalancePresentation.fullLabel(context, lot.category),
            BalancePresentation.formatHours(lot.remainingHours),
        ),
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(bottom = 8.dp),
    )
    lot.expirationDate?.let { deadline ->
        Text(
            text = context.getString(R.string.expirations_last_eligible, deadline),
            style = MaterialTheme.typography.bodyLarge,
            modifier = Modifier.padding(vertical = 4.dp),
        )
    }
    if (lot.allowExtension) {
        DatePickerField(
            value = state.newDate,
            initialMonth = runCatching { LocalDate.parse(state.newDate) }.getOrNull()
                ?: lot.expirationDate?.let { runCatching { LocalDate.parse(it) }.getOrNull() },
            label = stringResource(R.string.expirations_new_date),
            tag = "expirations_new_date",
            onDateSelected = viewModel::onNewDateChanged,
        )
        OutlinedTextField(
            value = state.reason,
            onValueChange = viewModel::onReasonChanged,
            label = { Text(stringResource(R.string.maintenance_reason)) },
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 4.dp)
                .testTag("expirations_reason"),
        )
        androidx.compose.material3.Button(
            onClick = viewModel::submit,
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 4.dp)
                .testTag("expirations_save"),
        ) {
            Text(stringResource(R.string.expirations_save))
        }
    } else {
        Text(
            text = stringResource(R.string.expirations_extension_disabled),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(vertical = 8.dp),
        )
    }
    androidx.compose.material3.TextButton(
        onClick = viewModel::onBack,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Text(stringResource(R.string.cancel))
    }
}

/** The expirations state and the extension publish contract. */
data class ExpirationsUiState(
    val year: Int? = null,
    val rows: List<ExpiringLot> = emptyList(),
    val warnings: List<CoreWarning> = emptyList(),
    val selected: ExpiringLot? = null,
    val newDate: String = "",
    val reason: String = "",
    val loading: Boolean = false,
    val error: CoreError? = null,
    val published: Boolean = false,
    val stale: Boolean = false,
    /** D15: the unusual-date proposal awaiting the user's confirmation. */
    val unusualProposal: ExpirationExtendProposal? = null,
    val confirmingUnusual: Boolean = false,
)
