package com.westmouthbay.useorlose.calendar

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
import com.westmouthbay.useorlose.core.ParentalWarning

/** The typed code for a missing linked source year (ACCT-003 / issue #178). */
private const val MISSING_SOURCE_YEAR_CODE = "MISSING_SOURCE_YEAR"

/**
 * The parental details (I12): the active PPL windows with their deadlines
 * and the FMLA summary (derived versus manual hours). Read-only; window
 * identities are internal and never rendered.
 */
@Composable
fun ParentalScreen(
    viewModel: ParentalViewModel,
    onBack: () -> Unit,
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current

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
            Text(
                text = stringResource(R.string.parental_title),
                style = MaterialTheme.typography.headlineMedium,
                modifier = Modifier.padding(vertical = 12.dp),
            )
            val result = state.result
            if (result == null) {
                if (state.loading) {
                    CircularProgressIndicator(modifier = Modifier.padding(vertical = 12.dp).height(20.dp))
                } else {
                    val error = state.error
                    Text(
                        text = when {
                            error == null -> stringResource(R.string.parental_unavailable)
                            error.code == CoreError.LEAVE_YEAR_NOT_FOUND ->
                                stringResource(R.string.parental_unavailable_year)
                            error.code == MISSING_SOURCE_YEAR_CODE ->
                                stringResource(R.string.parental_unavailable_source)
                            else -> error.message ?: stringResource(R.string.parental_unavailable)
                        },
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 12.dp),
                    )
                }
                Spacer(Modifier.height(24.dp))
                return@Column
            }
            ParentalRow(
                context,
                context.getString(R.string.parental_available),
                result.pplAvailableHours?.let { BalancePresentation.formatHours(it) + " h" } ?: "—",
            )
            ParentalRow(
                context,
                context.getString(R.string.parental_usable),
                result.pplUsableHours?.let { BalancePresentation.formatHours(it) + " h" } ?: "—",
            )
            ParentalRow(
                context,
                context.getString(R.string.parental_fmla_remaining),
                result.fmlaRemainingHours?.let { BalancePresentation.formatHours(it) + " h" } ?: "—",
            )
            ParentalRow(
                context,
                context.getString(R.string.parental_absence),
                result.physicalAbsenceHours?.let { BalancePresentation.formatHours(it) + " h" } ?: "—",
            )
            if (result.windows.isNotEmpty()) {
                Text(
                    text = stringResource(R.string.parental_windows_title),
                    style = MaterialTheme.typography.titleMedium,
                    modifier = Modifier.padding(vertical = 8.dp),
                )
                result.windows.forEach { window ->
                    Surface(
                        color = MaterialTheme.colorScheme.surfaceVariant,
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 4.dp)
                            .testTag("parental_window"),
                    ) {
                        Column(modifier = Modifier.padding(12.dp)) {
                            Text(
                                text = context.getString(
                                    R.string.parental_window_line,
                                    window.earnedDate ?: "—",
                                    window.lastEligibleUsageDate ?: "—",
                                ),
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            Text(
                                text = context.getString(
                                    R.string.parental_window_hours,
                                    window.remainingHours?.let { BalancePresentation.formatHours(it) } ?: "—",
                                    window.scheduledUsedHours?.let { BalancePresentation.formatHours(it) } ?: "—",
                                ),
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
            }
            result.warnings.forEach { warning ->
                ParentalWarningText(warning)
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun ParentalRow(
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

/**
 * How the parental screen presents one core warning (I43). Informational
 * notices are not errors, so they use the plain text color; problems the
 * user must act on keep the error color and their mapped string says what
 * to do.
 */
sealed interface ParentalWarningPresentation {
    /** Informational: not an error, so not red. */
    data class Notice(val messageRes: Int) : ParentalWarningPresentation

    /** Something to act on: red, and the mapped text says what to do. */
    data class Action(val messageRes: Int) : ParentalWarningPresentation

    /** A code the app does not know; show the core's own message. */
    data class Raw(val message: String) : ParentalWarningPresentation
}

/** Maps the core's parental warning codes to plain-language presentation. */
fun ParentalWarning.presentation(): ParentalWarningPresentation = when (code) {
    "INCOMPLETE_FMLA_HISTORY" ->
        ParentalWarningPresentation.Notice(R.string.parental_warning_history_incomplete)
    "UNVERIFIED_HISTORICAL_TOUR" ->
        ParentalWarningPresentation.Notice(R.string.parental_warning_unverified_tour)
    "PROVISIONAL_FMLA_USAGE" ->
        ParentalWarningPresentation.Notice(R.string.parental_warning_provisional)
    "FMLA_LIMIT_EXCEEDED" ->
        ParentalWarningPresentation.Action(R.string.parental_warning_limit_exceeded)
    "POSSIBLE_DUPLICATE_FMLA" ->
        ParentalWarningPresentation.Action(R.string.parental_warning_duplicate)
    "INVALID_PARENTAL_HISTORY" ->
        ParentalWarningPresentation.Action(R.string.parental_warning_invalid_history)
    "MISSING_LOT_PROVENANCE" ->
        ParentalWarningPresentation.Action(R.string.parental_warning_usage_no_lot)
    else -> ParentalWarningPresentation.Raw(message)
}

@Composable
private fun ParentalWarningText(warning: ParentalWarning) {
    when (val presentation = warning.presentation()) {
        is ParentalWarningPresentation.Notice -> Text(
            text = stringResource(presentation.messageRes),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(vertical = 4.dp),
        )
        is ParentalWarningPresentation.Action -> Text(
            text = stringResource(presentation.messageRes),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.error,
            modifier = Modifier.padding(vertical = 4.dp),
        )
        is ParentalWarningPresentation.Raw -> Text(
            text = presentation.message,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.error,
            modifier = Modifier.padding(vertical = 4.dp),
        )
    }
}
