package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.Switch
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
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

/**
 * The accounting-preferences editor (I12, T-PREF-RULE-01): the annual
 * carryover cap and the sick/credit caps, validated through the shared
 * config and published once.
 */
@Composable
fun PreferencesScreen(
    viewModel: PreferencesViewModel,
    displayPrefs: DisplayPrefsStore?,
    onDisplaySettingsChanged: (CalendarDisplaySettings) -> Unit,
    onBack: () -> Unit,
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current
    var displaySettings by remember { mutableStateOf(displayPrefs?.load() ?: CalendarDisplaySettings()) }
    var reminderOne by remember { mutableStateOf(displayPrefs?.loadReminderThresholds()?.contains(1) ?: true) }
    var reminderThree by remember { mutableStateOf(displayPrefs?.loadReminderThresholds()?.contains(3) ?: true) }

    LaunchedEffect(state.published) {
        if (state.published) {
            onBack()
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
            Text(
                text = stringResource(R.string.preferences_title),
                style = MaterialTheme.typography.headlineMedium,
                modifier = Modifier.padding(vertical = 12.dp),
            )
            RuleField(viewModel, state.annualCap, "preferences_annual_cap") { viewModel.onAnnualCapChanged(it) }
            RuleField(viewModel, state.sickCap, "preferences_sick_cap") { viewModel.onSickCapChanged(it) }
            RuleField(viewModel, state.creditCap, "preferences_credit_cap") { viewModel.onCreditCapChanged(it) }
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
            Text(
                text = stringResource(R.string.preferences_display_heading),
                style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.padding(top = 12.dp, bottom = 4.dp),
            )
            DisplaySwitch(displaySettings.showHolidays, R.string.preferences_show_holidays, "preferences_show_holidays") {
                displaySettings = displaySettings.copy(showHolidays = it)
            }
            DisplaySwitch(displaySettings.showPaydays, R.string.preferences_show_paydays, "preferences_show_paydays") {
                displaySettings = displaySettings.copy(showPaydays = it)
            }
            DisplaySwitch(displaySettings.showPayPeriodEnds, R.string.preferences_show_period_ends, "preferences_show_period_ends") {
                displaySettings = displaySettings.copy(showPayPeriodEnds = it)
            }
            DisplaySwitch(displaySettings.showAccruals, R.string.preferences_show_accruals, "preferences_show_accruals") {
                displaySettings = displaySettings.copy(showAccruals = it)
            }
            Text(
                text = stringResource(R.string.preferences_reminder_heading),
                style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.padding(top = 12.dp, bottom = 4.dp),
            )
            DisplaySwitch(reminderOne, R.string.preferences_reminder_one, "preferences_reminder_one") {
                reminderOne = it
            }
            DisplaySwitch(reminderThree, R.string.preferences_reminder_three, "preferences_reminder_three") {
                reminderThree = it
            }
            Button(
                onClick = {
                    val thresholds = buildList {
                        if (reminderOne) add(1)
                        if (reminderThree) add(3)
                    }
                    displayPrefs?.save(displaySettings)
                    displayPrefs?.saveReminderThresholds(thresholds)
                    onDisplaySettingsChanged(displaySettings)
                    viewModel.save()
                },
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 8.dp)
                    .testTag("preferences_save"),
            ) {
                Text(stringResource(R.string.preferences_save))
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun DisplaySwitch(
    checked: Boolean,
    labelRes: Int,
    tag: String,
    onChange: (Boolean) -> Unit,
) {
    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp),
    ) {
        Text(
            text = stringResource(labelRes),
            style = MaterialTheme.typography.bodyLarge,
            modifier = Modifier.weight(1f),
        )
        androidx.compose.material3.Switch(
            checked = checked,
            onCheckedChange = onChange,
            modifier = Modifier.testTag(tag),
        )
    }
}

@Composable
private fun RuleField(
    viewModel: PreferencesViewModel,
    value: String,
    tag: String,
    onChange: (String) -> Unit,
) {
    OutlinedTextField(
        value = value,
        onValueChange = onChange,
        label = { Text(stringResource(R.string.preferences_carryover_limit)) },
        singleLine = true,
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag(tag),
    )
}
