package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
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
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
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
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.DayEditorRow
import com.westmouthbay.useorlose.core.EditPreview
import com.westmouthbay.useorlose.core.CoreError
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale

private val DAY_EDIT_DATE_FORMAT: DateTimeFormatter =
    DateTimeFormatter.ofPattern("EEEE, MMM d, yyyy", Locale.getDefault())

/**
 * The day editor from I08: the group selector, the hours/comment form, the
 * save review with the exact replaced and created IDs, and the add-entry
 * form. When the tapped date is uncovered, the form offers setup instead.
 */
@Composable
fun DayEditScreen(
    viewModel: DayEditViewModel,
    onBack: () -> Unit,
    onSetUp: (LocalDate) -> Unit,
    onCreated: () -> Unit,
    onAddEntry: (() -> Unit)? = null,
    onCorrectEntry: (year: Int, row: com.westmouthbay.useorlose.core.MixedMetadataRow) -> Unit = { _, _ -> },
    onOpenOrigin: (year: Int, row: com.westmouthbay.useorlose.core.MixedMetadataRow) -> Unit = { _, _ -> },
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current
    val date = state.date

    androidx.compose.runtime.LaunchedEffect(state.published) {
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
            if (state.mode == EditMode.EDIT && state.step == DayEditStep.FORM) {
                Spacer(Modifier.weight(1f))
                androidx.compose.material3.TextButton(
                    onClick = { onAddEntry?.invoke() },
                    modifier = Modifier.testTag("day_edit_top_add"),
                ) {
                    Text(stringResource(R.string.day_add_title))
                }
            }
        }
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .imePadding()
                .padding(horizontal = 16.dp),
        ) {
            if (state.step == DayEditStep.FORM) {
                Text(
                    text = stringResource(
                        if (state.mode == EditMode.ADD) R.string.day_add_title else R.string.day_edit_title,
                    ),
                    style = MaterialTheme.typography.headlineMedium,
                    modifier = Modifier.padding(vertical = 12.dp),
                )
                date?.let {
                    Text(
                        text = it.format(DAY_EDIT_DATE_FORMAT),
                        style = MaterialTheme.typography.titleMedium,
                        modifier = Modifier.padding(bottom = 8.dp),
                    )
                }
            }

            if (state.yearMissing) {
                Text(
                    text = stringResource(R.string.day_edit_uncovered),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(vertical = 8.dp),
                )
                PrimaryAction(
                    text = stringResource(R.string.setup_action),
                    onClick = { date?.let(onSetUp) },
                    modifier = Modifier.padding(vertical = 4.dp).testTag("day_edit_setup"),
                )
                return@Column
            }

            when (state.step) {
                DayEditStep.FORM -> if (state.mode == EditMode.ADD) {
                    AddEntryForm(
                        viewModel,
                        state,
                        context,
                        onCancel = {
                            viewModel.onCancel()
                            onBack()
                        },
                    )
                } else {
                    EditDayForm(
                        viewModel,
                        state,
                        context,
                        onCancel = {
                            viewModel.onCancel()
                            onBack()
                        },
                    )
                }
                DayEditStep.REVIEW -> ReviewStep(viewModel, state, context, onCorrectEntry, onOpenOrigin)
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
                }
            }
        }
    }
}

private fun errorText(context: android.content.Context, error: CoreError): String =
    error.message.orEmpty().ifBlank { context.getString(R.string.unavailable) }

@Composable
private fun GroupSelector(viewModel: DayEditViewModel, state: DayEditUiState) {
    var expanded by remember { mutableStateOf(false) }
    val context = LocalContext.current
    val selected = state.selectedCategory?.let { category ->
        state.selectedDirection?.let { direction ->
            category to direction
        }
    }
    Surface(
        shape = RoundedCornerShape(8.dp),
        color = MaterialTheme.colorScheme.surfaceVariant,
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag("day_edit_group"),
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Text(
                text = stringResource(R.string.day_edit_group_label),
                style = MaterialTheme.typography.titleSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            androidx.compose.material3.TextButton(
                onClick = { expanded = true },
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(
                    text = selected?.let { (category, direction) ->
                        context.getString(
                            R.string.day_edit_group_value,
                            BalancePresentation.fullLabel(context, category),
                            BalancePresentation.directionLabel(context, direction),
                        )
                    } ?: stringResource(R.string.day_edit_group_choose),
                    modifier = Modifier.weight(1f),
                )
            }
            DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                state.groups.forEach { group ->
                    DropdownMenuItem(
                        text = {
                            Text(
                                context.getString(
                                    R.string.day_edit_group_value,
                                    BalancePresentation.fullLabel(context, group.category),
                                    BalancePresentation.directionLabel(context, group.direction),
                                ),
                            )
                        },
                        onClick = {
                            expanded = false
                            viewModel.onSelectGroup(group.category, group.direction)
                        },
                    )
                }
            }
        }
    }
}

@Composable
private fun EditDayForm(
    viewModel: DayEditViewModel,
    state: DayEditUiState,
    context: android.content.Context,
    onCancel: () -> Unit,
) {
    GroupSelector(viewModel, state)
    OutlinedTextField(
        value = state.hoursText,
        onValueChange = viewModel::onHoursChanged,
        label = {
            // The hour hint uses the shared defaults once the day options
            // are loaded; before that (or after an error) the plain label
            // shows and no increment is invented.
            Text(
                state.incrementHours?.let { increment ->
                    context.getString(R.string.day_edit_hours_label, BalancePresentation.formatHours(increment))
                } ?: context.getString(R.string.day_add_hours_label),
            )
        },
        singleLine = true,
        keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(
            keyboardType = androidx.compose.ui.text.input.KeyboardType.Decimal,
        ),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag("day_edit_hours"),
    )
    OutlinedTextField(
        value = state.comment,
        onValueChange = viewModel::onCommentChanged,
        label = { Text(stringResource(R.string.day_edit_comment_label)) },
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag("day_edit_comment"),
    )
    val selected = state.selectedCategory?.let { c -> state.selectedDirection?.let { d -> c to d } }
    val groupCount = state.groups.firstOrNull { it.category == state.selectedCategory && it.direction == state.selectedDirection }?.entryCount
    if (selected != null && groupCount != null && groupCount > 0) {
        SecondaryAction(
            text = context.getString(R.string.day_edit_view_entries, groupCount.toInt()),
            onClick = { viewModel.onViewEntries() },
            modifier = Modifier.padding(vertical = 4.dp).testTag("day_edit_view_entries"),
        )
    }
    state.entryDetails.forEach { detail ->
        Text(
            text = "${detail.hours} h \u00b7 ${detail.status}",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(vertical = 2.dp),
        )
        // Issue #100: the stored comment shows under the entry, smaller.
        if (detail.description.isNotBlank()) {
            Text(
                text = entryCommentText(detail.description),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(start = 8.dp, bottom = 2.dp),
            )
        }
    }
    state.untouchedRows.forEach { row -> UntouchedActivityRow(row) }
    if (selected != null) {
        PrimaryAction(
            text = stringResource(R.string.day_edit_review_action),
            onClick = viewModel::onPreview,
            modifier = Modifier.padding(vertical = 4.dp).testTag("day_edit_review"),
        )
    }
    SecondaryAction(
        text = stringResource(R.string.cancel),
        onClick = onCancel,
        modifier = Modifier.padding(vertical = 4.dp).testTag("day_edit_cancel"),
    )
}

@Composable
private fun UntouchedActivityRow(row: DayEditorRow) {
    val context = LocalContext.current
    Text(
        text = stringResource(
            if (row.effective) R.string.day_edit_untouched else R.string.day_edit_inactive_untouched,
            BalancePresentation.fullLabel(context, row.category),
            BalancePresentation.formatHours(row.hours),
        ),
        style = MaterialTheme.typography.bodyMedium,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(vertical = 4.dp),
    )
    // Issue #100: the stored comment shows under the instance, smaller.
    if (row.description.isNotBlank()) {
        Text(
            text = entryCommentText(row.description),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(start = 8.dp, bottom = 2.dp),
        )
    }
}

@Composable
private fun AddTypeDirectionRows(viewModel: DayEditViewModel, state: DayEditUiState) {
    val context = LocalContext.current
    var typeExpanded by remember { mutableStateOf(false) }
    val categories = state.addDirections.keys.sortedBy { BalancePresentation.fullLabel(context, it) }
    val selectedCategory = state.selectedCategory
    val directions = selectedCategory?.let { state.addDirections[it] }.orEmpty()
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(8.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp),
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Text(
                text = stringResource(R.string.day_add_group_label),
                style = MaterialTheme.typography.titleSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            androidx.compose.material3.TextButton(
                onClick = { typeExpanded = true },
                enabled = categories.isNotEmpty(),
                modifier = Modifier.fillMaxWidth().testTag("day_add_type"),
            ) {
                Text(
                    text = state.selectedCategory?.let { BalancePresentation.fullLabel(context, it) }
                        ?: stringResource(R.string.day_add_category_choose),
                    modifier = Modifier.weight(1f),
                )
            }
            DropdownMenu(expanded = typeExpanded, onDismissRequest = { typeExpanded = false }) {
                categories.forEach { category ->
                    DropdownMenuItem(
                        text = { Text(BalancePresentation.fullLabel(context, category)) },
                        onClick = {
                            typeExpanded = false
                            viewModel.onSelectCategory(category)
                        },
                    )
                }
            }
            // Issue #90: the Direction section is a second step. It stays
            // hidden until a leave category is picked, and even then it
            // only appears when the category offers more than one
            // direction. Use-only categories (holiday, admin, ...) record
            // Use without any selector, so there is nothing to confuse.
            if (selectedCategory != null && directions.size > 1) {
                Text(
                    text = stringResource(R.string.day_add_direction_label),
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                // Issue #78: both directions are on screen at once as a
                // radio row, so the user never opens a dropdown. Selecting
                // one deselects the other; the default is Use. The options
                // sit adjacent and left-aligned with the standard 32dp
                // radio-group gap, and the row's top padding matches the
                // heading-to-content gap of the other rows in this card.
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(top = 16.dp)
                        .selectableGroup()
                        .testTag("day_add_direction"),
                    horizontalArrangement = Arrangement.spacedBy(32.dp),
                ) {
                    directions.forEach { direction ->
                        val selected = state.selectedDirection == direction
                        Row(
                            modifier = Modifier
                                .selectable(
                                    selected = selected,
                                    enabled = true,
                                    role = Role.RadioButton,
                                    onClick = {
                                        state.selectedCategory?.let { category ->
                                            viewModel.onSelectGroup(category, direction)
                                        }
                                    },
                                )
                                .testTag("day_add_direction_$direction"),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            RadioButton(selected = selected, onClick = null)
                            Text(
                                text = BalancePresentation.directionLabel(context, direction),
                                style = MaterialTheme.typography.bodyLarge,
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun AddEntryForm(
    viewModel: DayEditViewModel,
    state: DayEditUiState,
    context: android.content.Context,
    onCancel: () -> Unit,
) {
    // The add form picks the leave type and direction directly; the
    // stored default status applies to the new entry.
    AddTypeDirectionRows(viewModel, state)
    val selected = state.selectedCategory?.let { c -> state.selectedDirection?.let { d -> c to d } }
    OutlinedTextField(
        value = state.hoursText,
        onValueChange = viewModel::onHoursChanged,
        label = { Text(context.getString(R.string.day_add_hours_label)) },
        suffix = { Text(context.getString(R.string.hours_suffix)) },
        singleLine = true,
        keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(
            keyboardType = androidx.compose.ui.text.input.KeyboardType.Decimal,
        ),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag("day_add_hours"),
    )
    OutlinedTextField(
        value = state.comment,
        onValueChange = viewModel::onCommentChanged,
        label = { Text(stringResource(R.string.day_edit_comment_label)) },
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag("day_add_comment"),
    )
    if (selected != null) {
        PrimaryAction(
            text = stringResource(R.string.day_add_submit),
            onClick = viewModel::onPreview,
            modifier = Modifier.padding(vertical = 4.dp).testTag("day_add_submit"),
        )
    }
    SecondaryAction(
        text = stringResource(R.string.cancel),
        onClick = onCancel,
        modifier = Modifier.padding(vertical = 4.dp).testTag("day_add_cancel"),
    )
}

@Composable
private fun ReviewStep(
    viewModel: DayEditViewModel,
    state: DayEditUiState,
    context: android.content.Context,
    onCorrectEntry: (year: Int, row: com.westmouthbay.useorlose.core.MixedMetadataRow) -> Unit,
    onOpenOrigin: (year: Int, row: com.westmouthbay.useorlose.core.MixedMetadataRow) -> Unit,
) {
    Text(
        text = stringResource(R.string.day_review_title),
        style = MaterialTheme.typography.headlineMedium,
        modifier = Modifier.padding(top = 12.dp),
    )
    state.date?.let { date ->
        Text(
            text = date.format(DAY_EDIT_DATE_FORMAT),
            style = MaterialTheme.typography.titleMedium,
            modifier = Modifier.padding(bottom = 8.dp),
        )
    }
    if (state.questions.isNotEmpty()) {
        state.questions.forEach { question ->
            Surface(
                color = MaterialTheme.colorScheme.errorContainer,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 8.dp)
                    .testTag("day_edit_fmla_question"),
            ) {
                Column(modifier = Modifier.padding(16.dp)) {
                    Text(
                        text = stringResource(R.string.day_review_fmla_title),
                        style = MaterialTheme.typography.titleMedium,
                        color = MaterialTheme.colorScheme.onErrorContainer,
                    )
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = question.message,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onErrorContainer,
                    )
                }
            }
        }
    }
    when (val preview = state.preview) {
        is EditPreview.Day -> {
            Surface(
                color = MaterialTheme.colorScheme.surfaceVariant,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 8.dp)
                    .testTag("day_edit_review"),
            ) {
                Column(modifier = Modifier.padding(16.dp)) {
                    Text(
                        text = context.getString(
                            R.string.day_review_card,
                            BalancePresentation.fullLabel(context, preview.value.category),
                            BalancePresentation.directionLabel(context, preview.value.direction),
                        ),
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = context.getString(
                            R.string.day_review_body,
                            preview.value.removedTransactionIds.size,
                            context.getString(
                                R.string.day_review_use_label,
                                BalancePresentation.fullLabel(context, preview.value.category),
                                BalancePresentation.directionLabel(context, preview.value.direction),
                            ),
                            BalancePresentation.formatHours(preview.value.beforeHours),
                            BalancePresentation.formatHours(preview.value.afterHours),
                        ),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            if (preview.value.comment.isNotBlank()) {
                Surface(
                    color = MaterialTheme.colorScheme.surfaceVariant,
                    shape = RoundedCornerShape(8.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 4.dp),
                ) {
                    // I136: cap the intrinsic comment at half the row so a
                    // long comment can never squeeze the weighted label
                    // ("Comment") to zero width.
                    BoxWithConstraints(
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp),
                    ) {
                        val commentMax = maxWidth / 2
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = stringResource(R.string.day_edit_comment_label),
                                style = MaterialTheme.typography.bodyLarge,
                                modifier = Modifier.weight(1f),
                            )
                            Text(
                                text = preview.value.comment,
                                style = MaterialTheme.typography.bodyLarge,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.widthIn(max = commentMax),
                            )
                        }
                    }
                }
            }
            state.untouchedRows.forEach { row -> UntouchedActivityRow(row) }
            if (state.questions.isNotEmpty()) {
                PrimaryAction(
                    text = stringResource(R.string.day_review_fmla_yes),
                    onClick = viewModel::onConfirmAdditionalFmla,
                    modifier = Modifier.padding(vertical = 4.dp).testTag("day_edit_fmla_yes"),
                )
                SecondaryAction(
                    text = stringResource(R.string.day_review_fmla_no),
                    onClick = viewModel::onBackToDraft,
                    modifier = Modifier.padding(vertical = 4.dp),
                )
            } else {
                PrimaryAction(
                    text = stringResource(R.string.day_save),
                    onClick = viewModel::onConfirm,
                    modifier = Modifier.padding(vertical = 4.dp).testTag("day_edit_save"),
                )
                SecondaryAction(
                    text = stringResource(R.string.day_back_draft),
                    onClick = viewModel::onBackToDraft,
                    modifier = Modifier.padding(vertical = 4.dp),
                )
            }
        }
        is EditPreview.Add -> {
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
                            R.string.day_review_add_card,
                            BalancePresentation.fullLabel(context, preview.value.category),
                            BalancePresentation.directionLabel(context, preview.value.direction),
                            BalancePresentation.formatHours(preview.value.hours),
                        ),
                        style = MaterialTheme.typography.titleMedium,
                    )
                    if (preview.value.comment.isNotBlank()) {
                        Spacer(Modifier.height(4.dp))
                        Text(
                            text = context.getString(R.string.day_review_comment, preview.value.comment),
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
            if (state.questions.isNotEmpty()) {
                PrimaryAction(
                    text = stringResource(R.string.day_review_fmla_yes),
                    onClick = viewModel::onConfirmAdditionalFmla,
                    modifier = Modifier.padding(vertical = 4.dp).testTag("day_edit_fmla_yes"),
                )
                SecondaryAction(
                    text = stringResource(R.string.day_review_fmla_no),
                    onClick = viewModel::onBackToDraft,
                    modifier = Modifier.padding(vertical = 4.dp),
                )
            } else {
                PrimaryAction(
                    text = stringResource(R.string.day_save),
                    onClick = viewModel::onConfirm,
                    modifier = Modifier.padding(vertical = 4.dp).testTag("day_edit_save"),
                )
                SecondaryAction(
                    text = stringResource(R.string.day_back_draft),
                    onClick = viewModel::onBackToDraft,
                    modifier = Modifier.padding(vertical = 4.dp),
                )
            }
        }
        is EditPreview.Correct, is EditPreview.Delete -> Unit
        is EditPreview.Mixed -> {
            if (state.reviewChanged) {
                Text(
                    text = stringResource(R.string.day_mixed_review_changed),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(vertical = 8.dp),
                )
            }
            Text(
                text = stringResource(R.string.day_edit_mixed),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(vertical = 8.dp),
            )
            preview.value.rows.forEach { row ->
                MixedRowCard(
                    context = context,
                    row = row,
                    year = preview.value.year,
                    title = context.getString(
                        R.string.history_row_title,
                        preview.value.date.format(DAY_EDIT_DATE_FORMAT),
                        BalancePresentation.fullLabel(context, row.category),
                    ),
                    onCorrect = { onCorrectEntry(preview.value.year, row) },
                )
            }
            val protectedRows = preview.value.protectedRows
            if (protectedRows.isNotEmpty()) {
                Text(
                    text = stringResource(R.string.day_mixed_protected),
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(vertical = 8.dp),
                )
                protectedRows.forEach { row ->
                    MixedRowCard(
                        context = context,
                        row = row,
                        year = preview.value.year,
                        title = context.getString(
                            R.string.history_row_title,
                            preview.value.date.format(DAY_EDIT_DATE_FORMAT),
                            BalancePresentation.fullLabel(context, row.category),
                        ),
                        onCorrect = null,
                        onOpenOrigin = { onOpenOrigin(preview.value.year, row) },
                    )
                }
            }
            SecondaryAction(
                text = stringResource(R.string.day_back_draft),
                onClick = viewModel::onBackToDraft,
                modifier = Modifier.padding(vertical = 4.dp),
            )
        }
        null -> Unit
    }
}

/** One descriptive mixed-review row; the internal id is never displayed. */
@Composable
private fun MixedRowCard(
    context: android.content.Context,
    row: com.westmouthbay.useorlose.core.MixedMetadataRow,
    year: Int,
    title: String,
    onCorrect: (() -> Unit)?,
    onOpenOrigin: (() -> Unit)? = null,
) {
    val rowTag = row.id?.let { "day_mixed_row_$it" } ?: "day_mixed_row"
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .testTag(rowTag),
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Text(
                text = title,
                style = MaterialTheme.typography.titleMedium,
            )
            Spacer(Modifier.height(2.dp))
            Text(
                text = context.getString(
                    R.string.history_row_activity,
                    BalancePresentation.formatHours(row.hours),
                    row.direction?.let { directionWord(context, it) } ?: "",
                ),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text(
                text = context.getString(
                    R.string.day_mixed_status,
                    row.status?.let { BalancePresentation.statusLabel(context, it) }
                        ?: context.getString(R.string.entry_value_not_recorded),
                ),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text(
                text = context.getString(
                    R.string.day_mixed_source,
                    row.source?.replace("_", " ")?.replaceFirstChar { it.uppercase() }
                        ?.takeIf { it.isNotBlank() } ?: context.getString(R.string.entry_value_not_recorded),
                ),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (row.description.isNotBlank()) {
                Text(
                    text = context.getString(R.string.day_mixed_comment, row.description),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (onCorrect != null) {
                SecondaryAction(
                    text = stringResource(R.string.day_mixed_correct),
                    onClick = onCorrect,
                    modifier = Modifier
                        .padding(vertical = 4.dp)
                        .testTag(row.id?.let { "day_mixed_correct_$it" } ?: "day_mixed_correct"),
                )
            } else {
                val origin = resolveHistoryOrigin(
                    row.source,
                    year,
                    generated = row.carryoverGenerated ||
                        row.source in setOf("auto_accrual", "forced-balance", "expiration-engine", "expiration-rollover"),
                )
                if (origin != null && onOpenOrigin != null) {
                    SecondaryAction(
                        text = stringResource(origin.labelRes),
                        onClick = onOpenOrigin,
                        modifier = Modifier
                            .padding(vertical = 4.dp)
                            .testTag(row.id?.let { "day_mixed_origin_$it" } ?: "day_mixed_origin"),
                    )
                }
            }
        }
    }
}

private fun directionWord(context: android.content.Context, direction: String): String =
    BalancePresentation.directionLabel(context, direction)

