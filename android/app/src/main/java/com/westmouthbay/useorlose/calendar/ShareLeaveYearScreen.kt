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
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import java.time.format.DateTimeFormatter
import java.util.Locale

private val SHARE_YEAR_DATE_FORMAT: DateTimeFormatter =
    DateTimeFormatter.ofPattern("MMM d, yyyy", Locale.getDefault())

/**
 * The Share leave year selector (A6): one stored year, one bare JSON
 * attachment through the Sharesheet. Nothing is shared until the host
 * claims the prepared attachment for the live attempt.
 */
@Composable
fun ShareLeaveYearScreen(
    viewModel: ShareLeaveYearViewModel,
    onBack: () -> Unit,
    onLaunch: (PreparedAttachment) -> Unit,
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current
    BackHandler(onBack = onBack)

    LaunchedEffect(state.prepared) {
        val prepared = state.prepared ?: return@LaunchedEffect
        if (state.preparedClaimed) return@LaunchedEffect
        val claimed = viewModel.consumePrepared(prepared.attempt) ?: return@LaunchedEffect
        onLaunch(claimed)
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(56.dp)
                .padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack, modifier = Modifier.testTag("share_year_cancel")) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = stringResource(R.string.back))
            }
            Text(
                text = stringResource(R.string.share_year_title),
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
                text = stringResource(R.string.share_year_body),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(vertical = 8.dp),
            )
            when (state.step) {
                ShareYearStep.LOADING -> ProgressRow()
                ShareYearStep.PREPARING -> ProgressRow()
                ShareYearStep.UNAVAILABLE -> {
                    Text(
                        text = stringResource(R.string.share_year_unavailable),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier
                            .padding(vertical = 8.dp)
                            .testTag("share_year_unavailable"),
                    )
                }
                ShareYearStep.ERROR -> {
                    Text(
                        text = state.error?.message ?: stringResource(R.string.unavailable),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.error,
                        modifier = Modifier
                            .padding(vertical = 8.dp)
                            .testTag("share_year_error")
                            .semantics { liveRegion = LiveRegionMode.Polite },
                    )
                    SecondaryAction(
                        text = stringResource(R.string.share_year_retry),
                        onClick = viewModel::retry,
                        modifier = Modifier.padding(vertical = 4.dp).testTag("share_year_retry"),
                    )
                }
                ShareYearStep.PICKING -> Picker(viewModel, state, context)
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun ProgressRow() {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 12.dp)
            .testTag("share_year_progress"),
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

@Composable
private fun Picker(
    viewModel: ShareLeaveYearViewModel,
    state: ShareLeaveYearUiState,
    context: android.content.Context,
) {
    if (state.stale) {
        Text(
            text = stringResource(R.string.share_year_stale),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.error,
            modifier = Modifier
                .padding(vertical = 8.dp)
                .testTag("share_year_stale")
                .semantics { liveRegion = LiveRegionMode.Polite },
        )
    }
    Column(modifier = Modifier.testTag("share_year_picker")) {
        state.options.forEach { option ->
            Surface(
                color = if (state.selectedYear == option.year) {
                    MaterialTheme.colorScheme.primaryContainer
                } else {
                    MaterialTheme.colorScheme.surfaceVariant
                },
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 4.dp)
                    .clickable { viewModel.onSelectYear(option.year) }
                    .testTag("share_year_option_${option.year}")
                    .semantics { this.selected = state.selectedYear == option.year },
            ) {
                Row(
                    modifier = Modifier.padding(16.dp).testTag("share_year_row"),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = context.getString(
                            R.string.share_year_option,
                            option.year,
                            option.start.format(SHARE_YEAR_DATE_FORMAT),
                            option.end.format(SHARE_YEAR_DATE_FORMAT),
                        ),
                        style = MaterialTheme.typography.titleMedium,
                        modifier = Modifier.weight(1f),
                    )
                }
            }
        }
    }
    PrimaryAction(
        text = stringResource(R.string.share_year_confirm),
        onClick = viewModel::share,
        enabled = state.selectedYear != null && state.prepared == null,
        modifier = Modifier.padding(vertical = 4.dp).testTag("share_year_confirm"),
    )
    SecondaryAction(
        text = stringResource(R.string.share_year_cancel_label),
        onClick = viewModel::cancel,
        modifier = Modifier.padding(vertical = 4.dp).testTag("share_year_back"),
    )
}
