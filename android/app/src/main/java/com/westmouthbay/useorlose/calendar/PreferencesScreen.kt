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
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import org.json.JSONArray
import org.json.JSONObject

private val CAP_PATHS = listOf(
    "rules.annual.carryover_limit_hours",
    "rules.sick.carryover_limit_hours",
    "rules.credit.max_carryover_hours",
)

private val CREDIT_CAP_PATH = "rules.credit.max_carryover_hours"

private val EXPIRY_PATHS = listOf(
    "rules.comp.expires",
    "rules.travel_comp.expires",
    "rules.restored_annual.expires",
    "rules.time_off_award.expires",
)

private val EXTENSION_PATHS = listOf(
    "rules.comp.allow_extension",
    "rules.travel_comp.allow_extension",
    "rules.restored_annual.allow_extension",
    "rules.time_off_award.allow_extension",
)

private val CLOCK_PATHS = listOf(
    "defaults.workday_start",
    "defaults.workday_end",
    "defaults.lunch_start",
    "defaults.lunch_end",
)

private val ACCRUAL_PATHS = listOf(
    "defaults.annual_leave_accrual_hours",
    "defaults.sick_leave_accrual_hours",
)

private val WORKDAYS_PATH = "defaults.normal_workdays"
private val INCREMENT_PATH = "defaults.time_increment_hours"
private val HISTORY_START_PATH = "rules.fmla.history_complete_from"
private val STANDARD_SCHEDULE_PATH = "rules.annual.standard_schedule_from_leave_year"
private val WORKDAY_TOKENS = listOf("mon", "tue", "wed", "thu", "fri", "sat", "sun")

/**
 * The accounting-preferences editor (6B, T-PREF-RULE-01): renders the shared
 * settings view with effective values and origins, collects explicit intents,
 * and previews through the shared planner before one config-only publish.
 * Display and reminder preferences use their own store and never enter the
 * accounting review.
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
            if (state.step == PreferencesStep.FORM) {
                FormStep(viewModel, state)
            } else {
                ReviewStep(viewModel, state)
            }
            state.error?.let { error ->
                Text(
                    text = error.message.orEmpty().ifBlank { context.getString(R.string.unavailable) },
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(vertical = 8.dp),
                )
            }
            if (state.stale) {
                Text(
                    text = stringResource(R.string.setup_stale),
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
                enabled = !state.loading,
                onClick = {
                    val thresholds = buildList {
                        if (reminderOne) add(1)
                        if (reminderThree) add(3)
                    }
                    displayPrefs?.save(displaySettings)
                    displayPrefs?.saveReminderThresholds(thresholds)
                    onDisplaySettingsChanged(displaySettings)
                    viewModel.onPreview()
                },
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 8.dp)
                    .testTag("preferences_review"),
            ) {
                Text(stringResource(R.string.preferences_review_changes))
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun FormStep(viewModel: PreferencesViewModel, state: PreferencesUiState) {
    SectionHeading(R.string.preferences_caps_heading)
    CAP_PATHS.forEach { path ->
        val field = state.fields[path] ?: return@forEach
        val effective = viewModel.effective(field)
        val intent = state.draft[path]
        val text = if (intent?.optString("op") == "set" && intent.has("text")) intent.getString("text") else ""
        val showNoCap = path == "rules.sick.carryover_limit_hours"
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
            OutlinedTextField(
                value = text,
                onValueChange = { viewModel.onSetText(path, it) },
                label = { Text(stringResource(labelFor(path))) },
                singleLine = true,
                keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(
                    keyboardType = androidx.compose.ui.text.input.KeyboardType.Decimal,
                ),
                modifier = Modifier.weight(1f).padding(vertical = 4.dp).testTag("preferences_field_${path.replace('.', '_')}"),
            )
        }
        OriginAndActions(viewModel, state, path, effective)
        if (path == CREDIT_CAP_PATH) {
            Text(
                text = stringResource(R.string.preferences_credit_cap_hint),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(start = 16.dp, bottom = 4.dp),
            )
        }
    }

    SectionHeading(R.string.preferences_expiry_heading)
    EXPIRY_PATHS.forEach { path ->
        val field = state.fields[path] ?: return@forEach
        FlagRow(viewModel, state, path, field)
        val category = path.removePrefix("rules.").removeSuffix(".expires")
        state.readOnlyPolicy.durationLines[category]?.let { line ->
            Text(
                text = stringResource(R.string.preferences_policy_line, line),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(start = 16.dp, bottom = 4.dp),
            )
        }
        if (path == "rules.travel_comp.expires") {
            Text(
                text = stringResource(R.string.preferences_travel_expiry_hint),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(start = 16.dp, bottom = 4.dp),
            )
        }
    }

    SectionHeading(R.string.preferences_extensions_heading)
    EXTENSION_PATHS.forEach { path ->
        val field = state.fields[path] ?: return@forEach
        FlagRow(viewModel, state, path, field)
    }

    SectionHeading(R.string.preferences_tour_heading)
    val workdays = state.fields[WORKDAYS_PATH]
    if (workdays != null) {
        Text(
            text = stringResource(R.string.preferences_workdays),
            style = MaterialTheme.typography.bodyLarge,
            modifier = Modifier.padding(top = 4.dp),
        )
        val current = workdayList(state, WORKDAYS_PATH)
        Row(modifier = Modifier.fillMaxWidth()) {
            WORKDAY_TOKENS.forEach { token ->
                TextButton(
                    onClick = {
                        val next = if (token in current) current - token else current + token
                        viewModel.onSetWorkdays(WORKDAYS_PATH, WORKDAY_TOKENS.filter { it in next })
                    },
                    modifier = Modifier.testTag("preferences_workday_$token"),
                ) {
                    Text(
                        text = token.take(3),
                        color = if (token in current) MaterialTheme.colorScheme.primary
                        else MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
        OriginAndActions(viewModel, state, WORKDAYS_PATH, viewModel.effective(workdays))
    }
    CLOCK_PATHS.forEach { path ->
        val field = state.fields[path] ?: return@forEach
        TextFieldRow(viewModel, state, path, field)
    }

    SectionHeading(R.string.preferences_defaults_heading)
    listOf(INCREMENT_PATH).plus(ACCRUAL_PATHS).forEach { path ->
        val field = state.fields[path] ?: return@forEach
        TextFieldRow(viewModel, state, path, field, keyboardType = androidx.compose.ui.text.input.KeyboardType.Decimal)
    }

    SectionHeading(R.string.preferences_history_heading)
    state.readOnlyPolicy.fmlaWeeklyHours?.let { weekly ->
        Text(
            text = stringResource(R.string.preferences_fmla_weekly, weekly),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(bottom = 4.dp),
        )
    }
    val historyStart = state.fields[HISTORY_START_PATH]
    if (historyStart != null) {
        TextFieldRow(viewModel, state, HISTORY_START_PATH, historyStart)
        OriginAndActions(viewModel, state, HISTORY_START_PATH, viewModel.effective(historyStart))
    }

    // ACCT-001 (D1): the standard-schedule profile activation for existing
    // stores. Entering the currently open leave year (or a later one) credits
    // 10 h in the covered six-hour tier's final period; "Use default" removes
    // a pending (not yet effective) setting. The shared planner refuses
    // closed years and ambiguous final-period ledgers.
    SectionHeading(R.string.preferences_standard_heading)
    val standardSchedule = state.fields[STANDARD_SCHEDULE_PATH]
    if (standardSchedule != null) {
        Text(
            text = stringResource(R.string.preferences_standard_schedule_hint),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(bottom = 4.dp),
        )
        TextFieldRow(
            viewModel,
            state,
            STANDARD_SCHEDULE_PATH,
            standardSchedule,
            keyboardType = androidx.compose.ui.text.input.KeyboardType.Number,
        )
        OriginAndActions(viewModel, state, STANDARD_SCHEDULE_PATH, viewModel.effective(standardSchedule))
    }
}

@Composable
private fun TextFieldRow(
    viewModel: PreferencesViewModel,
    state: PreferencesUiState,
    path: String,
    field: SettingsFieldRow,
    keyboardType: androidx.compose.ui.text.input.KeyboardType = androidx.compose.ui.text.input.KeyboardType.Text,
) {
    val intent = state.draft[path]
    val text = if (intent?.optString("op") == "set" && intent.has("text")) intent.getString("text") else ""
    OutlinedTextField(
        value = text,
        onValueChange = { viewModel.onSetText(path, it) },
        label = { Text(stringResource(labelFor(path))) },
        singleLine = true,
        keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(keyboardType = keyboardType),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag("preferences_field_${path.replace('.', '_')}"),
    )
    OriginAndActions(viewModel, state, path, field)
}

@Composable
private fun FlagRow(viewModel: PreferencesViewModel, state: PreferencesUiState, path: String, field: SettingsFieldRow) {
    val intent = state.draft[path]
    val draftValue = if (intent?.optString("op") == "set" && intent.has("value")) intent.optBoolean("value") else null
    val current = (draftValue ?: (field.value as? Boolean) ?: false)
    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
    ) {
        Text(
            text = stringResource(labelFor(path)),
            style = MaterialTheme.typography.bodyLarge,
            modifier = Modifier.weight(1f),
        )
        Switch(
            checked = current,
            onCheckedChange = { viewModel.onSetFlag(path, it) },
            modifier = Modifier.testTag("preferences_field_${path.replace('.', '_')}"),
        )
    }
    OriginAndActions(viewModel, state, path, field)
}

@Composable
private fun OriginAndActions(viewModel: PreferencesViewModel, state: PreferencesUiState, path: String, effective: SettingsFieldRow) {
    val context = LocalContext.current
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().padding(bottom = 2.dp)) {
        Text(
            text = context.getString(
                if (effective.origin == "override") R.string.preferences_origin_override else R.string.preferences_origin_default,
                formatValue(effective.value),
            ),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.weight(1f),
        )
        if (path !in setOf(WORKDAYS_PATH)) {
            TextButton(
                onClick = { viewModel.onUseDefault(path) },
                modifier = Modifier.testTag("preferences_use_default_${path.replace('.', '_')}"),
            ) {
                Text(stringResource(R.string.preferences_use_default))
            }
        }
        if (path == "rules.sick.carryover_limit_hours") {
            TextButton(
                onClick = { viewModel.onNoCap(path) },
                modifier = Modifier.testTag("preferences_no_cap"),
            ) {
                Text(stringResource(R.string.preferences_no_cap))
            }
        }
        if (path in state.draft) {
            TextButton(onClick = { viewModel.onClearDraft(path) }) {
                Text(stringResource(R.string.preferences_keep_saved))
            }
        }
    }
}

@Composable
private fun ReviewStep(viewModel: PreferencesViewModel, state: PreferencesUiState) {
    val context = LocalContext.current
    Text(
        text = stringResource(R.string.preferences_review_title),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(top = 12.dp),
    )
    if (state.review.isEmpty()) {
        Text(
            text = stringResource(R.string.preferences_review_none),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(vertical = 8.dp),
        )
    }
    state.review.forEach { row ->
        Surface(
            color = MaterialTheme.colorScheme.surfaceVariant,
            shape = MaterialTheme.shapes.small,
            modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
        ) {
            Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp)) {
                Text(
                    text = stringResource(labelFor(row.field)),
                    style = MaterialTheme.typography.titleMedium,
                )
                Text(
                    text = context.getString(
                        R.string.preferences_review_row,
                        context.getString(
                            if (row.beforeOrigin == "override") R.string.preferences_origin_override else R.string.preferences_origin_default,
                            formatValue(row.before),
                        ),
                        context.getString(
                            if (row.afterOrigin == "override") R.string.preferences_origin_override else R.string.preferences_origin_default,
                            formatValue(row.after),
                        ),
                    ),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
    Button(
        enabled = !state.loading,
        onClick = viewModel::onConfirm,
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp)
            .testTag("preferences_save"),
    ) {
        Text(stringResource(R.string.preferences_save))
    }
    TextButton(
        enabled = !state.loading,
        onClick = viewModel::onBackToDraft,
        modifier = Modifier.fillMaxWidth().testTag("preferences_back_draft"),
    ) {
        Text(stringResource(R.string.day_back_draft))
    }
}

@Composable
private fun SectionHeading(label: Int) {
    Text(
        text = stringResource(label),
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(top = 12.dp, bottom = 4.dp),
    )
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
        Switch(
            checked = checked,
            onCheckedChange = onChange,
            modifier = Modifier.testTag(tag),
        )
    }
}

private fun workdayList(state: PreferencesUiState, path: String): List<String> {
    val intent = state.draft[path]
    if (intent?.optString("op") == "set" && intent.has("value")) {
        val array = intent.optJSONArray("value") ?: return emptyList()
        return (0 until array.length()).map { array.getString(it) }
    }
    val stored = state.fields[path]?.value as? JSONArray ?: return emptyList()
    return (0 until stored.length()).map { stored.getString(it) }
}

private fun labelFor(path: String): Int = when (path) {
    "rules.annual.carryover_limit_hours" -> R.string.preferences_annual_cap
    "rules.sick.carryover_limit_hours" -> R.string.preferences_sick_cap
    "rules.credit.max_carryover_hours" -> R.string.preferences_credit_cap
    "rules.comp.expires" -> R.string.preferences_comp_expires
    "rules.travel_comp.expires" -> R.string.preferences_travel_expires
    "rules.restored_annual.expires" -> R.string.preferences_restored_expires
    "rules.time_off_award.expires" -> R.string.preferences_award_expires
    "rules.comp.allow_extension" -> R.string.preferences_comp_extend
    "rules.travel_comp.allow_extension" -> R.string.preferences_travel_extend
    "rules.restored_annual.allow_extension" -> R.string.preferences_restored_extend
    "rules.time_off_award.allow_extension" -> R.string.preferences_award_extend
    "defaults.workday_start" -> R.string.preferences_workday_start
    "defaults.workday_end" -> R.string.preferences_workday_end
    "defaults.lunch_start" -> R.string.preferences_lunch_start
    "defaults.lunch_end" -> R.string.preferences_lunch_end
    "defaults.time_increment_hours" -> R.string.preferences_increment
    "defaults.annual_leave_accrual_hours" -> R.string.preferences_annual_accrual
    "defaults.sick_leave_accrual_hours" -> R.string.preferences_sick_accrual
    "rules.fmla.history_complete_from" -> R.string.preferences_history_start
    "rules.annual.standard_schedule_from_leave_year" -> R.string.preferences_standard_schedule
    else -> R.string.category
}

private fun formatValue(value: Any?): String = when (value) {
    null, JSONObject.NULL -> "—"
    is Boolean -> if (value) "On" else "Off"
    is JSONArray -> (0 until value.length()).joinToString(", ") { value.getString(it).take(3) }
    else -> value.toString()
}
