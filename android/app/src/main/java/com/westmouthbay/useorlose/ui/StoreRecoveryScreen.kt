package com.westmouthbay.useorlose.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.calendar.StoreRecoveryUiState
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.time.format.DateTimeParseException

@Composable
fun StoreRecoveryScreen(
    state: StoreRecoveryUiState,
    onRecover: (String) -> Unit,
    onRetry: () -> Unit,
    onHelp: () -> Unit,
) {
    var selectedId by rememberSaveable { mutableStateOf<String?>(null) }
    val selected = state.choices.firstOrNull { it.generationId == selectedId } ?: state.choices.singleOrNull()

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(24.dp)
            .testTag("store_recovery"),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(
            text = stringResource(R.string.recovery_title),
            style = MaterialTheme.typography.headlineMedium,
            modifier = Modifier.semantics { heading() },
        )
        Surface(
            color = MaterialTheme.colorScheme.tertiaryContainer,
            contentColor = MaterialTheme.colorScheme.onTertiaryContainer,
            shape = MaterialTheme.shapes.medium,
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text(
                text = stringResource(R.string.recovery_explanation),
                modifier = Modifier.padding(16.dp),
            )
        }
        if (state.choices.isEmpty()) {
            Text(
                text = stringResource(R.string.recovery_no_copy),
                modifier = Modifier.testTag("recovery_no_copy"),
            )
        } else {
            Column(modifier = Modifier.selectableGroup()) {
                state.choices.forEachIndexed { index, choice ->
                    val isSelected = choice == selected
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(min = 48.dp)
                            .selectable(
                                selected = isSelected,
                                enabled = !state.busy,
                                role = Role.RadioButton,
                                onClick = { selectedId = choice.generationId },
                            )
                            .padding(vertical = 8.dp)
                            .testTag("recovery_choice_${index + 1}"),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        RadioButton(selected = isSelected, onClick = null, enabled = !state.busy)
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = stringResource(R.string.recovery_copy, index + 1),
                                style = MaterialTheme.typography.titleMedium,
                            )
                            Text(
                                text = stringResource(R.string.recovery_years, choice.years.joinToString()),
                                style = MaterialTheme.typography.bodyMedium,
                            )
                            savedDate(choice.committedAt)?.let { date ->
                                Text(
                                    text = date,
                                    style = MaterialTheme.typography.bodyMedium,
                                )
                            }
                        }
                    }
                }
            }
            Button(
                onClick = { selected?.let { onRecover(it.generationId) } },
                enabled = selected != null && !state.busy,
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("recovery_confirm"),
            ) {
                Text(stringResource(R.string.recovery_confirm))
            }
        }
        if (state.failed || state.busy) {
            Text(
                text = stringResource(if (state.busy) R.string.recovery_checking else R.string.recovery_failed),
                modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite },
            )
        }
        TextButton(
            onClick = onRetry,
            enabled = !state.busy,
            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("recovery_retry"),
        ) {
            Text(stringResource(R.string.recovery_retry))
        }
        TextButton(
            onClick = onHelp,
            enabled = !state.busy,
            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp).testTag("recovery_help"),
        ) {
            Text(stringResource(R.string.help_title))
        }
    }
}

private fun savedDate(timestamp: String?): String? = timestamp?.let {
    try {
        DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM, FormatStyle.SHORT)
            .withZone(ZoneId.systemDefault())
            .format(Instant.parse(it))
    } catch (_: DateTimeParseException) {
        null
    }
}
