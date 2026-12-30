package com.westmouthbay.useorlose.calendar

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExposedDropdownMenuBox
import androidx.compose.material3.ExposedDropdownMenuDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.error
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.LinkInteractionListener
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.CoreError
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale

private val SETUP_DATE_DISPLAY: DateTimeFormatter =
    DateTimeFormatter.ofPattern("EEEE, MMMM d, yyyy", Locale.getDefault())
private val SETUP_SHORT_NOTE_FORMAT: DateTimeFormatter =
    DateTimeFormatter.ofPattern("MMM d", Locale.getDefault())
private val SETUP_RANGE_FORMAT: DateTimeFormatter =
    DateTimeFormatter.ofPattern("MMMM d, yyyy", Locale.getDefault())
private val SETUP_NOTE_FORMAT: DateTimeFormatter =
    DateTimeFormatter.ofPattern("MMM d, yyyy", Locale.getDefault())
private val SETUP_FIELD_DATE_FORMAT: DateTimeFormatter =
    DateTimeFormatter.ofPattern("MMM d, yyyy", Locale.getDefault())

/**
 * The leave-year setup flow: method choice, the start-of-year or Today
 * balance forms, and the review, per the annotated setup boards. The
 * created year publishes once through the setup view model.
 */
@Composable
fun SetupScreen(
    viewModel: SetupViewModel,
    entryId: Any?,
    onExit: () -> Unit,
    onCreated: () -> Unit,
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current
    // Only the currently composed entry's session may render a live form or
    // complete the flow: the previous session's state (including a stale
    // REVIEW with published=true) is gated out on the very first frame,
    // before the entry's load even starts (I219-REV-01).
    val currentSession = state.isCurrentEntry(entryId)
    BackHandler(onBack = onExit)

    LaunchedEffect(state.published, currentSession) {
        // Only a publish from the current session completes the flow; a
        // stale published flag from a previous session (or the defaults
        // load still being in flight) never fires (I219-REV-01).
        if (state.published && currentSession && !state.defaultsLoading) {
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
            androidx.compose.material3.IconButton(onClick = onExit) {
                androidx.compose.material3.Icon(
                    Icons.AutoMirrored.Filled.ArrowBack,
                    contentDescription = stringResource(R.string.back_to_calendar),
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
            if (!currentSession || state.defaultsLoading) {
                // A stale session or the in-flight defaults load: the
                // existing loading feedback shows instead of any live form
                // or stale content; Back stays available above.
                Text(
                    text = stringResource(R.string.setup_title),
                    style = MaterialTheme.typography.headlineMedium,
                    modifier = Modifier.padding(vertical = 12.dp),
                )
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
                return@Column
            }
            when (state.step) {
                SetupStep.METHOD -> MethodStep(viewModel, state, onExit)
                SetupStep.START_FORM -> StartFormStep(viewModel, state)
                SetupStep.TODAY_FORM -> TodayFormStep(viewModel, state)
                SetupStep.REVIEW -> ReviewStep(viewModel, state, context)
                SetupStep.CARRYOVER_REVIEW -> CarryoverReviewStep(viewModel, state, context)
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
                    Text(
                        text = stringResource(R.string.calendar_choose_date),
                        style = MaterialTheme.typography.bodyMedium,
                    )
                }
            }
        }
    }
}

private fun errorText(context: android.content.Context, error: CoreError): String =
    if (error.message.isNullOrBlank()) {
        context.getString(R.string.unavailable)
    } else {
        error.message.orEmpty()
    }

@Composable
private fun MethodStep(viewModel: SetupViewModel, state: SetupUiState, onExit: () -> Unit) {
    Text(
        text = stringResource(R.string.setup_title),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    Text(
        text = stringResource(R.string.setup_new_year, state.year),
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(bottom = 8.dp),
    )
    ScheduleRows(viewModel, state)
    RateSection(viewModel, state)
    Spacer(Modifier.height(12.dp))
    if (state.carryoverSourceYear != null) {
        SecondaryAction(
            text = stringResource(R.string.setup_carryover_choice, state.carryoverSourceYear.toString()),
            onClick = viewModel::onChooseCarryover,
            modifier = Modifier.padding(vertical = 4.dp).testTag("setup_carryover_choice"),
        )
    }
    state.carryoverBlocked?.let { blocked ->
        Text(
            text = stringResource(R.string.setup_carryover_blocked, blocked),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(vertical = 4.dp),
        )
    }
    Text(
        text = stringResource(R.string.setup_which_balances),
        style = MaterialTheme.typography.titleSmall,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(vertical = 4.dp),
    )
    SecondaryAction(
        text = stringResource(R.string.setup_start_choice),
        onClick = viewModel::onChooseStartOfYear,
        modifier = Modifier.padding(vertical = 4.dp).testTag("setup_start_choice"),
    )
    if (viewModel.todayInRange()) {
        SecondaryAction(
            text = stringResource(R.string.setup_today_choice),
            onClick = viewModel::onChooseToday,
            modifier = Modifier.padding(vertical = 4.dp).testTag("setup_today_choice"),
        )
    }
    SecondaryAction(
        text = stringResource(R.string.cancel),
        onClick = {
            viewModel.onCancel()
            onExit()
        },
        modifier = Modifier.padding(vertical = 4.dp),
    )
}

@Composable
private fun ScheduleRows(viewModel: SetupViewModel, state: SetupUiState) {
    SetupDateRow(
        label = stringResource(R.string.setup_first_period),
        value = state.leaveYearStart,
        initialMonth = state.todayIso?.let { runCatching { LocalDate.parse(it) }.getOrNull() },
        onChange = viewModel::onStartChanged,
        tag = "setup_start_date",
        error = state.fieldErrors["start"],
    )
    PayPeriodRow(state.payPeriods, state.fieldErrors["payPeriods"], viewModel::onPayPeriodsChanged)
    // The provenance note appears only while the fields hold auto-detected
    // defaults; it disappears once the user edits the schedule.
    when (state.opmSource) {
        SetupOpmSource.FETCHED -> stringResource(R.string.setup_opm_fetched_note)
        SetupOpmSource.STANDARD -> stringResource(R.string.setup_opm_defaults_note)
        SetupOpmSource.NONE -> null
    }?.let { note ->
        Text(
            text = note,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier
                .padding(vertical = 4.dp)
                .testTag("setup_opm_note"),
        )
    }
    // Issue #216: the display-only OPM guidance link below the schedule and
    // its provenance note. It is separate from the note and always visible,
    // even after manual edits hide the note; tapping it opens the pinned
    // schedule page in the browser and never touches the schedule.
    OpmGuidanceLink(
        label = stringResource(R.string.setup_opm_guidance_link),
        url = OPM_LEAVE_YEAR_URL,
        tag = "setup_opm_guidance_link",
    )
}

/** The pinned OPM leave-year schedule fact sheet (issue #216). */
internal const val OPM_LEAVE_YEAR_URL =
    "https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/fact-sheets/leave-year-beginning-and-ending-dates"

/**
 * Issue #216: a display-only outbound OPM guidance link. The whole label is
 * a single [LinkAnnotation.Url] on an underlined, theme-colored standalone
 * text, so the platform exposes exactly one focusable link (a screen reader
 * announces the label with its link role, as one focus stop) and a tap hands
 * the pinned HTTPS destination to the platform URI handler. When no browser
 * handler exists the screen stays put and shows the shared unavailable
 * note, announced politely for screen readers. Nothing is read or written
 * on activation; only a user tap leaves the screen for the browser.
 */
@Composable
internal fun OpmGuidanceLink(
    label: String,
    url: String,
    tag: String,
    modifier: Modifier = Modifier,
) {
    val uriHandler = LocalUriHandler.current
    val currentHandler by rememberUpdatedState(uriHandler)
    var unavailable by remember { mutableStateOf(false) }
    val linkColor = MaterialTheme.colorScheme.primary
    // A stable AnnotatedString (the documented LinkAnnotation pattern):
    // rebuilding it every recomposition resets the link scope's layout
    // result and can leave the link range unmeasured (no click target).
    val annotated = remember(label, url, linkColor) {
        buildAnnotatedString {
            append(label)
            addLink(
                LinkAnnotation.Url(
                    url = url,
                    styles = TextLinkStyles(
                        style = SpanStyle(
                            color = linkColor,
                            textDecoration = TextDecoration.Underline,
                        ),
                    ),
                    linkInteractionListener = LinkInteractionListener { link ->
                        val target = (link as? LinkAnnotation.Url)?.url
                            ?: return@LinkInteractionListener
                        try {
                            currentHandler.openUri(target)
                        } catch (_: android.content.ActivityNotFoundException) {
                            // No activity can handle the VIEW intent.
                            unavailable = true
                        } catch (_: IllegalArgumentException) {
                            // The platform AndroidUriHandler wraps the no-handler
                            // ActivityNotFoundException as "Can't open $uri."
                            unavailable = true
                        }
                    },
                ),
                start = 0,
                end = label.length,
            )
        }
    }
    Column(modifier = modifier.fillMaxWidth()) {
        Text(
            text = annotated,
            style = MaterialTheme.typography.bodyLarge,
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 12.dp)
                .testTag(tag),
        )
        if (unavailable) {
            Text(
                text = stringResource(R.string.opm_link_unavailable),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier
                    .padding(bottom = 4.dp)
                    .semantics { liveRegion = LiveRegionMode.Polite },
            )
        }
    }
}

/**
 * The reusable accrual-rate section (I277): one dropdown per category with
 * its own selection state. Only Custom exposes the category's numeric input.
 * The same section renders on the method step, both independent-start forms
 * and stays on the one draft across them.
 */
@Composable
private fun RateSection(viewModel: SetupViewModel, state: SetupUiState) {
    RateSelectorRow(
        label = stringResource(R.string.setup_annual_accrual),
        choice = state.annualRate,
        customText = state.annualCustom,
        options = AccrualRateChoice.ANNUAL_CHOICES,
        tag = "setup_annual",
        error = rateErrorText(state.fieldErrors["annual"]),
        onSelect = viewModel::onAnnualRateSelected,
        onCustomChange = viewModel::onAnnualCustomChanged,
    )
    RateSelectorRow(
        label = stringResource(R.string.setup_sick_accrual),
        choice = state.sickRate,
        customText = state.sickCustom,
        options = AccrualRateChoice.SICK_CHOICES,
        tag = "setup_sick",
        error = rateErrorText(state.fieldErrors["sick"]),
        onSelect = viewModel::onSickRateSelected,
        onCustomChange = viewModel::onSickCustomChanged,
    )
}

/** The localized copy for the rate field errors; other errors pass through. */
@Composable
private fun rateErrorText(error: String?): String? = when (error) {
    SetupRateErrors.CHOOSE_ANNUAL -> stringResource(R.string.setup_rate_choose_annual)
    SetupRateErrors.CHOOSE_SICK -> stringResource(R.string.setup_rate_choose_sick)
    SetupRateErrors.INVALID -> stringResource(R.string.setup_rate_invalid)
    else -> error
}

@Composable
private fun rateChoiceText(choice: AccrualRateChoice): String = when (choice) {
    AccrualRateChoice.FOUR -> stringResource(R.string.setup_rate_option_four)
    AccrualRateChoice.SIX -> stringResource(R.string.setup_rate_option_six)
    AccrualRateChoice.EIGHT -> stringResource(R.string.setup_rate_option_eight)
    AccrualRateChoice.CUSTOM -> stringResource(R.string.setup_rate_option_custom)
}

/**
 * One rate selector: a labeled Material 3 dropdown with a clear selected
 * state and accessible menu items (each at least 48 dp tall), the Custom
 * numeric field shown only for the Custom choice, and the inline field error
 * underneath. Controls stack vertically and never shrink their text. The
 * category label is the control's accessible name (both categories are
 * distinguishable), the units ride as supporting text, the chosen menu item
 * exposes its selected state, and the field error is attached to the
 * affected control's semantics (I277-REV-05).
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun RateSelectorRow(
    label: String,
    choice: AccrualRateChoice?,
    customText: String,
    options: List<AccrualRateChoice>,
    tag: String,
    error: String?,
    onSelect: (AccrualRateChoice) -> Unit,
    onCustomChange: (String) -> Unit,
) {
    var expanded by remember { mutableStateOf(false) }
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp),
    ) {
        ExposedDropdownMenuBox(
            expanded = expanded,
            onExpandedChange = { expanded = it },
        ) {
            OutlinedTextField(
                value = choice?.let { rateChoiceText(it) } ?: "",
                onValueChange = {},
                readOnly = true,
                singleLine = true,
                label = { Text(label) },
                supportingText = { Text(stringResource(R.string.setup_rate_units)) },
                isError = error != null,
                trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = expanded) },
                modifier = Modifier
                    .menuAnchor()
                    .fillMaxWidth()
                    .semantics { error?.let { error(it) } }
                    .testTag("${tag}_rate"),
            )
            ExposedDropdownMenu(
                expanded = expanded,
                onDismissRequest = { expanded = false },
            ) {
                options.forEach { option ->
                    DropdownMenuItem(
                        text = { Text(rateChoiceText(option)) },
                        onClick = {
                            expanded = false
                            onSelect(option)
                        },
                        modifier = Modifier
                            .heightIn(min = 48.dp)
                            .semantics { selected = option == choice }
                            .testTag("${tag}_option_${option.name.lowercase()}"),
                    )
                }
            }
        }
        if (choice == AccrualRateChoice.CUSTOM) {
            OutlinedTextField(
                value = customText,
                onValueChange = onCustomChange,
                singleLine = true,
                label = { Text(label) },
                supportingText = { Text(stringResource(R.string.setup_rate_units)) },
                isError = error != null,
                keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(
                    keyboardType = androidx.compose.ui.text.input.KeyboardType.Decimal,
                    imeAction = androidx.compose.ui.text.input.ImeAction.Done,
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(top = 4.dp)
                    .semantics { error?.let { error(it) } }
                    .testTag("${tag}_custom"),
            )
        }
        error?.let {
            Text(
                text = it,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(start = 4.dp, top = 2.dp),
            )
        }
    }
}

@Composable
private fun SetupDateRow(
    label: String,
    value: String,
    initialMonth: LocalDate?,
    onChange: (String) -> Unit,
    tag: String,
    error: String?,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 2.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = label,
                style = MaterialTheme.typography.bodyLarge,
                modifier = Modifier.weight(1f),
            )
            DatePickerField(
                value = value,
                initialMonth = initialMonth,
                label = null,
                tag = tag,
                onDateSelected = onChange,
                isError = error != null,
                displayText = { raw ->
                    runCatching { LocalDate.parse(raw) }.getOrNull()
                        ?.format(SETUP_FIELD_DATE_FORMAT) ?: raw
                },
                modifier = Modifier.width(160.dp),
            )
        }
        error?.let {
            Text(
                text = it,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(start = 4.dp, top = 2.dp),
            )
        }
    }
}

@Composable
private fun PayPeriodRow(selectedCount: Int?, error: String?, onSelect: (Int) -> Unit) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = stringResource(R.string.setup_pay_periods),
                style = MaterialTheme.typography.bodyLarge,
                modifier = Modifier.weight(1f),
            )
            listOf(26, 27).forEach { count ->
                FilterChip(
                    selected = selectedCount == count,
                    onClick = { onSelect(count) },
                    label = { Text(count.toString()) },
                    modifier = Modifier.padding(start = 4.dp),
                )
            }
        }
        // An unfilled count (the shared defaults could not load) blocks the
        // review through the same field feedback the other rows use; no
        // phone-side 26/27 default is substituted.
        error?.let {
            Text(
                text = it,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(start = 4.dp, top = 2.dp),
            )
        }
    }
}

@Composable
private fun SetupFieldRow(
    label: String,
    value: String,
    onChange: (String) -> Unit,
    tag: String,
    suffix: String? = null,
    error: String? = null,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 2.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = label,
                style = MaterialTheme.typography.bodyLarge,
                modifier = Modifier.weight(1f),
            )
            OutlinedTextField(
                value = value,
                onValueChange = onChange,
                singleLine = true,
                isError = error != null,
                keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(
                    keyboardType = androidx.compose.ui.text.input.KeyboardType.Decimal,
                    imeAction = androidx.compose.ui.text.input.ImeAction.Done,
                ),
                modifier = Modifier
                    .width(140.dp)
                    .testTag(tag),
            )
            if (suffix != null) {
                Text(
                    text = suffix,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(start = 4.dp),
                )
            }
        }
        error?.let {
            Text(
                text = it,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(start = 4.dp, top = 2.dp),
            )
        }
    }
}

@Composable
private fun StartFormStep(viewModel: SetupViewModel, state: SetupUiState) {
    Text(
        text = stringResource(R.string.setup_start_title),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    Text(
        text = stringResource(R.string.setup_new_year, state.year),
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(bottom = 8.dp),
    )
    ScheduleRows(viewModel, state)
    RateSection(viewModel, state)
    SetupFieldRow(
        label = stringResource(R.string.setup_annual_opening),
        value = state.openings["annual"] ?: "",
        onChange = { viewModel.onOpeningChanged("annual", it) },
        tag = "setup_opening_annual",
        suffix = "h",
        error = state.fieldErrors["hours:annual"],
    )
    SetupFieldRow(
        label = stringResource(R.string.setup_sick_opening),
        value = state.openings["sick"] ?: "",
        onChange = { viewModel.onOpeningChanged("sick", it) },
        tag = "setup_opening_sick",
        suffix = "h",
        error = state.fieldErrors["hours:sick"],
    )
    SecondaryAction(
        text = stringResource(R.string.setup_other_starting),
        onClick = viewModel::onShowOtherOpenings,
        modifier = Modifier.padding(vertical = 4.dp),
    )
    if (state.showOtherOpenings) {
        SetupUiState.OTHER_CATEGORIES.forEach { category ->
            SetupFieldRow(
                label = BalancePresentation.fullLabel(LocalContext.current, category),
                value = state.openings[category] ?: "",
                onChange = { viewModel.onOpeningChanged(category, it) },
                tag = "setup_opening_$category",
                error = state.fieldErrors["hours:$category"],
            )
        }
    }
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = stringResource(R.string.setup_independent_card),
                style = MaterialTheme.typography.titleMedium,
            )
            Spacer(Modifier.height(4.dp))
            Text(
                text = stringResource(R.string.setup_independent_body),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
    PrimaryAction(
        text = stringResource(R.string.setup_review_action),
        onClick = viewModel::onPreview,
        modifier = Modifier.padding(vertical = 4.dp).testTag("setup_review_action"),
    )
    SecondaryAction(
        text = stringResource(R.string.setup_back_form),
        onClick = viewModel::onBackToMethod,
        modifier = Modifier.padding(vertical = 4.dp),
    )
}

@Composable
private fun TodayFormStep(viewModel: SetupViewModel, state: SetupUiState) {
    val today = LocalDate.parse(state.todayIso ?: java.time.LocalDate.now().toString())
    Text(
        text = stringResource(R.string.setup_today_title),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    Text(
        text = today.format(SETUP_DATE_DISPLAY),
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(bottom = 8.dp),
    )
    Text(
        text = stringResource(R.string.setup_today_hint),
        style = MaterialTheme.typography.bodyMedium,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(bottom = 8.dp),
    )
    // The selected rates become the accrual changes effective Today (I277).
    RateSection(viewModel, state)
    SetupFieldRow(
        label = BalancePresentation.fullLabel(LocalContext.current, "annual"),
        value = state.todayTargets["annual"] ?: "",
        onChange = { viewModel.onTargetChanged("annual", it) },
        tag = "setup_today_annual",
        suffix = "h",
        error = state.fieldErrors["hours:annual"],
    )
    SetupFieldRow(
        label = BalancePresentation.fullLabel(LocalContext.current, "sick"),
        value = state.todayTargets["sick"] ?: "",
        onChange = { viewModel.onTargetChanged("sick", it) },
        tag = "setup_today_sick",
        suffix = "h",
        error = state.fieldErrors["hours:sick"],
    )
    SetupFieldRow(
        label = BalancePresentation.fullLabel(LocalContext.current, "credit"),
        value = state.todayTargets["credit"] ?: "",
        onChange = { viewModel.onTargetChanged("credit", it) },
        tag = "setup_today_credit",
        suffix = "h",
        error = state.fieldErrors["hours:credit"],
    )
    SecondaryAction(
        text = stringResource(R.string.setup_other_balances),
        onClick = viewModel::onShowOtherTargets,
        modifier = Modifier.padding(vertical = 4.dp),
    )
    if (state.showOtherTargets) {
        SetupUiState.OTHER_CATEGORIES.forEach { category ->
            SetupFieldRow(
                label = BalancePresentation.fullLabel(LocalContext.current, category),
                value = state.todayTargets[category] ?: "",
                onChange = { viewModel.onTargetChanged(category, it) },
                tag = "setup_today_$category",
                error = state.fieldErrors["hours:$category"],
            )
        }
    }
    PrimaryAction(
        text = stringResource(R.string.setup_review_action),
        onClick = viewModel::onPreview,
        modifier = Modifier.padding(vertical = 4.dp).testTag("setup_review_action"),
    )
    SecondaryAction(
        text = stringResource(R.string.setup_back_form),
        onClick = viewModel::onBackToMethod,
        modifier = Modifier.padding(vertical = 4.dp),
    )
}

@Composable
private fun ReviewStep(
    viewModel: SetupViewModel,
    state: SetupUiState,
    context: android.content.Context,
) {
    val preview = state.preview
    if (preview == null) {
        return
    }
    Text(
        text = context.getString(R.string.setup_review_title, state.year),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    Text(
        text = context.getString(
            R.string.setup_review_range,
            preview.start.format(SETUP_RANGE_FORMAT),
            preview.end.format(SETUP_RANGE_FORMAT),
            preview.payPeriodCount,
        ),
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(bottom = 8.dp),
    )
    // The two rates exactly as they will be saved, without rounding a Custom
    // value into a different rate; the annual six tier shows the short
    // 6 h / 10 h final-period rule (I277).
    RateReviewRow(
        context = context,
        label = stringResource(R.string.setup_annual_accrual),
        rate = preview.annualAccrual,
        note = if (java.math.BigDecimal.valueOf(preview.annualAccrual)
                .compareTo(java.math.BigDecimal("6")) == 0
        ) {
            stringResource(R.string.setup_review_six_rule)
        } else {
            null
        },
    )
    RateReviewRow(
        context = context,
        label = stringResource(R.string.setup_sick_accrual),
        rate = preview.sickAccrual,
    )
    when (state.previewKind) {
        SetupKind.MANUAL -> {
            Surface(
                color = MaterialTheme.colorScheme.surfaceVariant,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 8.dp),
            ) {
                Column(modifier = Modifier.padding(16.dp)) {
                    Text(
                        text = stringResource(R.string.setup_independent_card),
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = stringResource(R.string.setup_independent_body),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            preview.openings.forEach { (category, hours) ->
                ReviewRow(
                    label = BalancePresentation.fullLabel(context, category),
                    value = BalancePresentation.formatHours(hours),
                )
            }
            if ((preview.openings["travel_comp"] ?: 0.0) > 0.0) {
                Text(
                    text = stringResource(R.string.setup_travel_comp_warning),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(vertical = 8.dp),
                )
            }
        }
        SetupKind.TODAY -> {
            val today = LocalDate.parse(state.todayIso ?: state.previewedToday ?: return)
            val zeroStart = preview.start
            val zeroEnd = today.minusDays(1)
            Surface(
                color = MaterialTheme.colorScheme.surfaceVariant,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 8.dp),
            ) {
                Column(modifier = Modifier.padding(16.dp)) {
                    Text(
                        text = context.getString(
                            R.string.setup_review_today_card,
                            today.format(SETUP_NOTE_FORMAT),
                        ),
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = context.getString(
                            R.string.setup_zero_window,
                            zeroStart.format(SETUP_SHORT_NOTE_FORMAT),
                            zeroEnd.format(SETUP_SHORT_NOTE_FORMAT),
                        ),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            state.todayTargets.forEach { (category, text) ->
                val hours = text.trim().toDoubleOrNull() ?: return@forEach
                ReviewRow(
                    label = BalancePresentation.fullLabel(context, category),
                    value = BalancePresentation.formatHours(hours),
                )
            }
            preview.nextAccrual?.let { next ->
                Surface(
                    color = MaterialTheme.colorScheme.surfaceVariant,
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 8.dp),
                ) {
                    Column(modifier = Modifier.padding(16.dp)) {
                        Text(
                            text = context.getString(
                                R.string.setup_next_accrual,
                                next.date.format(SETUP_SHORT_NOTE_FORMAT),
                            ),
                            style = MaterialTheme.typography.titleMedium,
                        )
                        Spacer(Modifier.height(4.dp))
                        Text(
                            text = context.getString(
                                R.string.setup_next_accrual_body,
                                BalancePresentation.formatHours(next.annual),
                                BalancePresentation.formatHours(next.sick),
                            ),
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        }
        null, SetupKind.CARRYOVER -> Unit
    }
    if (!state.loading && state.previewedFiles != null) {
        PrimaryAction(
            text = stringResource(R.string.setup_create),
            onClick = viewModel::onConfirm,
            modifier = Modifier.padding(vertical = 4.dp).testTag("setup_create"),
        )
    }
    SecondaryAction(
        text = if (state.previewKind == SetupKind.TODAY) {
            stringResource(R.string.setup_back_balances)
        } else {
            stringResource(R.string.setup_back_form)
        },
        onClick = viewModel::onBackToForm,
        modifier = Modifier.padding(vertical = 4.dp),
    )
}

@Composable
private fun CarryoverReviewStep(
    viewModel: SetupViewModel,
    state: SetupUiState,
    context: android.content.Context,
) {
    val preview = state.carryoverPreview
    if (preview == null) {
        return
    }
    var showDetail by remember { mutableStateOf(false) }
    Text(
        text = context.getString(R.string.carryover_review_title, state.year),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(vertical = 12.dp),
    )
    val resumeDate = state.resumeDate?.let { runCatching { LocalDate.parse(it) }.getOrNull() }
    Text(
        text = if (resumeDate != null) {
            context.getString(R.string.carryover_review_subtitle, resumeDate.format(SETUP_NOTE_FORMAT))
        } else {
            context.getString(
                R.string.setup_review_range,
                preview.start.format(SETUP_NOTE_FORMAT),
                preview.end.format(SETUP_NOTE_FORMAT),
                preview.payPeriodCount,
            )
        },
        style = MaterialTheme.typography.titleMedium,
        modifier = Modifier.padding(bottom = 8.dp),
    )
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp)
            .testTag("carryover_source_card"),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = context.getString(R.string.carryover_source_card, preview.sourceYear),
                style = MaterialTheme.typography.titleMedium,
            )
            Spacer(Modifier.height(4.dp))
            Text(
                text = context.getString(
                    R.string.carryover_source_body,
                    preview.start.format(SETUP_NOTE_FORMAT),
                    preview.end.format(SETUP_NOTE_FORMAT),
                    preview.payPeriodCount,
                    preview.sourceEnd.format(SETUP_NOTE_FORMAT),
                ),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
    val categoryOrder = listOf(
        "annual", "sick", "credit", "comp", "travel_comp", "time_off_award", "restored_annual", "ppl",
    )
    // The target rates the source year passes down (I277): inherited from the
    // predecessor, never the independent-start draft rates.
    RateReviewRow(
        context = context,
        label = context.getString(R.string.setup_carryover_rate_label, context.getString(R.string.setup_annual_accrual)),
        rate = preview.annualAccrual,
    )
    RateReviewRow(
        context = context,
        label = context.getString(R.string.setup_carryover_rate_label, context.getString(R.string.setup_sick_accrual)),
        rate = preview.sickAccrual,
    )
    preview.openings
        .filter { (_, hours) -> hours != 0.0 }
        .entries
        .sortedBy { categoryOrder.indexOf(it.key).let { index -> if (index == -1) categoryOrder.size else index } }
        .forEach { (category, hours) ->
            ReviewRow(
                label = context.getString(R.string.carryover_opening, BalancePresentation.fullLabel(context, category)),
                value = BalancePresentation.formatHours(hours),
            )
        }
    if (preview.reductions.isNotEmpty()) {
        Text(
            text = reductionText(context, preview.reductions),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.error,
            modifier = Modifier.padding(vertical = 8.dp),
        )
    }
    SecondaryAction(
        text = stringResource(R.string.carryover_lots_action),
        onClick = { showDetail = !showDetail },
        modifier = Modifier.padding(vertical = 4.dp).testTag("carryover_lots"),
    )
    if (showDetail) {
        Surface(
            color = MaterialTheme.colorScheme.surfaceVariant,
            shape = RoundedCornerShape(12.dp),
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 8.dp),
        ) {
            Column(modifier = Modifier.padding(16.dp)) {
                Text(
                    text = stringResource(R.string.carryover_lots_title),
                    style = MaterialTheme.typography.titleMedium,
                )
                Spacer(Modifier.height(4.dp))
                if (preview.lots.isEmpty()) {
                    Text(
                        text = stringResource(R.string.carryover_no_lots),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                preview.lots.forEach { lot ->
                    ReviewRow(
                        label = BalancePresentation.fullLabel(context, lot.category) +
                            (lot.originLeaveYear?.let { " \u00b7 $it" } ?: ""),
                        value = BalancePresentation.formatHours(lot.hours) +
                            (lot.expirationDate?.let { " \u00b7 $it" } ?: ""),
                    )
                }
                Spacer(Modifier.height(8.dp))
                Text(
                    text = stringResource(R.string.carryover_warnings_title),
                    style = MaterialTheme.typography.titleMedium,
                )
                Spacer(Modifier.height(4.dp))
                if (preview.warnings.isEmpty()) {
                    Text(
                        text = stringResource(R.string.carryover_no_warnings),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                preview.warnings.forEach { warning ->
                    Text(
                        text = warning,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 2.dp),
                    )
                }
                Spacer(Modifier.height(8.dp))
                Text(
                    text = stringResource(R.string.carryover_schedule_override),
                    style = MaterialTheme.typography.titleMedium,
                )
                Spacer(Modifier.height(4.dp))
                PayPeriodRow(state.carryoverPayPeriods ?: preview.payPeriodCount, null, viewModel::onCarryoverPayPeriodsChanged)
            }
        }
    }
    if (!state.loading && state.previewedFiles != null) {
        PrimaryAction(
            text = stringResource(R.string.setup_create),
            onClick = viewModel::onCarryoverConfirm,
            modifier = Modifier.padding(vertical = 4.dp).testTag("carryover_create"),
        )
    }
    SecondaryAction(
        text = stringResource(R.string.setup_back_date),
        onClick = viewModel::onCarryoverBack,
        modifier = Modifier.padding(vertical = 4.dp).testTag("carryover_back"),
    )
    Spacer(Modifier.height(24.dp))
}

private fun reductionText(
    context: android.content.Context,
    reductions: List<com.westmouthbay.useorlose.core.CarryoverReduction>,
): String {
    val items = reductions.joinToString(context.getString(R.string.carryover_reduction_join)) { reduction ->
        context.getString(
            R.string.carryover_reduction_item,
            BalancePresentation.fullLabel(context, reduction.category),
            BalancePresentation.formatHours(reduction.hours),
        )
    }
    return "$items ${context.getString(R.string.carryover_reduction_suffix)}"
}

@Composable
private fun ReviewRow(label: String, value: String) {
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
                text = "$value h",
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

/**
 * One reviewed accrual rate: the exact value with its per-period unit, never
 * rounded into a different rate (a Custom 5.9999 stays 5.9999, I277), plus
 * an optional rule note under the annual-six tier.
 */
@Composable
private fun RateReviewRow(
    context: android.content.Context,
    label: String,
    rate: Double,
    note: String? = null,
) {
    val valueText = java.math.BigDecimal.valueOf(rate).stripTrailingZeros().toPlainString()
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(8.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 3.dp),
    ) {
        Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = label,
                    style = MaterialTheme.typography.bodyLarge,
                    modifier = Modifier.weight(1f),
                )
                Text(
                    text = context.getString(R.string.setup_review_rate_value, valueText),
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            note?.let {
                Text(
                    text = it,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 4.dp),
                )
            }
        }
    }
}
