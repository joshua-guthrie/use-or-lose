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
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.RestoreSummary

/**
 * The restore review (I17, T-DATA-RESTORE-01): the Merge/Replace choice,
 * the planner's change list, and the conflict block. A conflicting Merge
 * blocks publication and preserves the active store; Apply re-runs the
 * planner against the current generation.
 */
@Composable
fun RestoreReviewScreen(
    viewModel: RestoreViewModel,
    onBack: () -> Unit,
    onApplied: (RestoreCompletion) -> Unit,
    onReselect: () -> Unit = {},
    onRecoverStore: () -> Unit = {},
) {
    val state by viewModel.state.collectAsState()
    val context = LocalContext.current
    // Navigation and cancellation are locked while publication and
    // verification are in flight (SC3-D2-03).
    BackHandler(enabled = !state.loading, onBack = onBack)
    LaunchedEffect(state.completion) {
        state.completion?.let(onApplied)
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(56.dp)
                .padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(
                onClick = onBack,
                enabled = !state.loading,
                modifier = Modifier.testTag("restore_back"),
            ) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = stringResource(R.string.back))
            }
            Text(
                text = stringResource(R.string.restore_review_title),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.weight(1f),
            )
        }
        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
        ) {
            val summary = state.review?.summary
            state.archiveName?.let { name ->
                Text(
                    text = if (name.isBlank()) stringResource(R.string.restore_selected_backup) else name,
                    style = MaterialTheme.typography.titleMedium,
                    modifier = Modifier.padding(top = 12.dp),
                )
                ModeSelector(state.mode, enabled = !state.loading, onMode = viewModel::switchMode)
            }
            if (state.stale) {
                Text(
                    text = stringResource(R.string.restore_stale),
                    style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.padding(vertical = 8.dp).semantics { liveRegion = LiveRegionMode.Polite },
                )
            }
            if (state.loading) {
                CircularProgressIndicator(modifier = Modifier.padding(vertical = 12.dp).height(20.dp))
            }
            state.error?.let { error ->
                Text(
                    text = error.message ?: stringResource(R.string.unavailable),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(vertical = 12.dp).testTag("restore_error")
                        .semantics { liveRegion = LiveRegionMode.Polite },
                )
                if (error.code == "RECOVERY_REQUIRED") {
                    TextButton(onClick = onRecoverStore) {
                        Text(stringResource(R.string.maintenance_reconcile_open_store))
                    }
                }
            }
            if (summary?.blocked == true) {
                ConflictBlock(summary)
            } else if (summary?.needsDecision == true) {
                DecisionList(summary.decisions, onChoose = viewModel::chooseBasis)
            } else if (summary != null) {
                if (summary.defaultsStaged && summary.stagedDefaults != null) {
                    StagedDefaultsBlock(summary)
                }
                ChangeList(summary, state.review?.writeOrigins.orEmpty(), context)
                summary.warnings.forEach { warning ->
                    Text(
                        text = warning,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 2.dp),
                    )
                }
            }
            if (!state.loading) {
                TextButton(onClick = onReselect, modifier = Modifier.testTag("restore_reselect")) {
                    Text(stringResource(R.string.restore_choose_another))
                }
            }
            Row(modifier = Modifier.padding(vertical = 12.dp)) {
                TextButton(
                    onClick = onBack,
                    enabled = !state.loading,
                    modifier = Modifier.testTag("restore_cancel"),
                ) {
                    Text(stringResource(R.string.cancel))
                }
                if (summary != null && !summary.blocked && !summary.needsDecision) {
                    TextButton(
                        onClick = viewModel::requestApply,
                        enabled = !state.loading && state.completion == null,
                        modifier = Modifier.testTag("restore_apply"),
                    ) {
                        Text(stringResource(if (state.error == null) R.string.restore_apply else R.string.retry))
                    }
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
    if (state.confirmingReplace) {
        ReplaceConfirmDialog(
            years = state.basisResolutions.filterValues { it == "replace" }.keys.sorted(),
            onConfirm = viewModel::confirmReplace,
            onDismiss = viewModel::dismissReplaceConfirm,
        )
    }
}

@Composable
private fun DecisionList(
    decisions: List<com.westmouthbay.useorlose.core.RestoreDecision>,
    onChoose: (Int, String) -> Unit,
) {
    val context = LocalContext.current
    decisions.forEach { decision ->
        Surface(
            color = MaterialTheme.colorScheme.surfaceVariant,
            shape = RoundedCornerShape(12.dp),
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 8.dp)
                .testTag("restore_decision"),
        ) {
            Column(modifier = Modifier.padding(16.dp)) {
                Text(
                    text = stringResource(R.string.restore_decision_title),
                    style = MaterialTheme.typography.titleMedium,
                )
                Text(
                    text = stringResource(R.string.restore_decision_body, decision.leaveYear),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(vertical = 4.dp),
                )
                if ("replace" in decision.options) {
                    DecisionOption(
                        title = stringResource(R.string.restore_decision_replace),
                        body = stringResource(R.string.restore_decision_replace_body),
                        tag = "restore_decision_replace",
                        onClick = { onChoose(decision.leaveYear, "replace") },
                    )
                }
                if ("merge_as_new_data" in decision.options) {
                    DecisionOption(
                        title = stringResource(R.string.restore_decision_merge),
                        body = stringResource(R.string.restore_decision_merge_body),
                        tag = "restore_decision_merge",
                        onClick = { onChoose(decision.leaveYear, "merge_as_new_data") },
                    )
                } else {
                    Text(
                        text = stringResource(R.string.restore_decision_merge_unavailable),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 4.dp),
                    )
                }
                if ("skip" in decision.options) {
                    DecisionOption(
                        title = stringResource(R.string.restore_decision_skip),
                        body = stringResource(R.string.restore_decision_skip_body),
                        tag = "restore_decision_skip",
                        onClick = { onChoose(decision.leaveYear, "skip") },
                    )
                }
            }
        }
    }
}

@Composable
private fun DecisionOption(title: String, body: String, tag: String, onClick: () -> Unit) {
    Surface(
        color = MaterialTheme.colorScheme.surface,
        shape = RoundedCornerShape(8.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .clickable(onClick = onClick)
            .testTag(tag),
    ) {
        Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp)) {
            Text(
                text = title,
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.primary,
            )
            Text(
                text = body,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
private fun ReplaceConfirmDialog(
    years: List<Int>,
    onConfirm: () -> Unit,
    onDismiss: () -> Unit,
) {
    androidx.compose.material3.AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.restore_replace_confirm_title, years.joinToString())) },
        text = { Text(stringResource(R.string.restore_replace_confirm_body)) },
        confirmButton = {
            TextButton(
                onClick = onConfirm,
                modifier = Modifier.testTag("restore_replace_confirm_replace"),
            ) {
                Text(stringResource(R.string.restore_replace_confirm_replace))
            }
        },
        dismissButton = {
            TextButton(
                onClick = onDismiss,
                modifier = Modifier.testTag("restore_replace_confirm_cancel"),
            ) {
                Text(stringResource(R.string.cancel))
            }
        },
        modifier = Modifier.testTag("restore_replace_confirm"),
    )
}

@Composable
private fun ModeSelector(mode: String, enabled: Boolean, onMode: (String) -> Unit) {
    Row(modifier = Modifier.padding(vertical = 8.dp)) {
        ModeButton(
            label = stringResource(R.string.restore_mode_merge),
            selected = mode == "merge",
            enabled = enabled,
            tag = "restore_mode_merge",
            onClick = { onMode("merge") },
        )
        ModeButton(
            label = stringResource(R.string.restore_mode_replace),
            selected = mode == "replace",
            enabled = enabled,
            tag = "restore_mode_replace",
            onClick = { onMode("replace") },
        )
    }
}

@Composable
private fun ModeButton(label: String, selected: Boolean, enabled: Boolean, tag: String, onClick: () -> Unit) {
    Surface(
        color = if (selected) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(8.dp),
        modifier = Modifier
            .padding(end = 8.dp)
            .testTag(tag),
    ) {
        TextButton(onClick = onClick, enabled = enabled, modifier = Modifier.semantics { this.selected = selected }) {
            Text(text = label, color = MaterialTheme.colorScheme.onSurface)
        }
    }
}

@Composable
private fun ConflictBlock(summary: RestoreSummary) {
    val context = LocalContext.current
    Surface(
        color = MaterialTheme.colorScheme.errorContainer,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp)
            .testTag("restore_conflicts"),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = stringResource(R.string.restore_blocked_title),
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onErrorContainer,
            )
            summary.conflicts.forEach { conflict ->
                val message = if (conflict.currentHours != null && conflict.incomingHours != null &&
                    conflict.category != null && conflict.date != null
                ) {
                    stringResource(
                        R.string.restore_balance_conflict,
                        BalancePresentation.fullLabel(context, conflict.category),
                        conflict.date,
                        BalancePresentation.formatHours(conflict.currentHours),
                        BalancePresentation.formatHours(conflict.incomingHours),
                    )
                } else {
                    conflict.message
                }
                Text(
                    text = message,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onErrorContainer,
                    modifier = Modifier.padding(vertical = 2.dp),
                )
            }
        }
    }
}

@Composable
private fun StagedDefaultsBlock(summary: RestoreSummary) {
    val context = LocalContext.current
    Surface(
        color = MaterialTheme.colorScheme.secondaryContainer,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp)
            .testTag("restore_defaults_staged"),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = stringResource(R.string.restore_defaults_staged_title),
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onSecondaryContainer,
            )
            Text(
                text = stringResource(R.string.restore_defaults_staged_body),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSecondaryContainer,
                modifier = Modifier.padding(vertical = 2.dp),
            )
            summary.stagedDefaults?.let { defaults ->
                Text(
                    text = stringResource(
                        R.string.restore_defaults_rates,
                        BalancePresentation.formatHours(defaults.annualAccrualHours),
                        BalancePresentation.formatHours(defaults.sickAccrualHours),
                    ),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSecondaryContainer,
                )
                Text(
                    text = stringResource(R.string.restore_defaults_zone, defaults.zoneId),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSecondaryContainer,
                )
            }
            Text(
                text = stringResource(R.string.restore_defaults_authoritative),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSecondaryContainer,
                modifier = Modifier.padding(vertical = 2.dp),
            )
        }
    }
}

@Composable
private fun ChangeList(
    summary: RestoreSummary,
    writeOrigins: Map<String, com.westmouthbay.useorlose.core.RestoreWriteOrigin>,
    context: android.content.Context,
) {
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp)
            .testTag("restore_changes"),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = stringResource(R.string.restore_changes_title),
                style = MaterialTheme.typography.titleMedium,
            )
            val kept = summary.changes.count { it.action == "keep" || it.action == "unchanged" }
            Text(stringResource(R.string.restore_change_counts, summary.changes.size - kept, kept))
            if (summary.affectedYears.isNotEmpty()) {
                Text(stringResource(R.string.restore_affected_years, summary.affectedYears.joinToString()))
            }
            summary.changes.forEach { change ->
                ReportRow(
                    context,
                    change.file,
                    change.action,
                )
                val origin = writeOrigins[change.file]
                if (origin != null && origin != com.westmouthbay.useorlose.core.RestoreWriteOrigin.ARCHIVE_VERBATIM) {
                    Text(
                        text = stringResource(
                            when (origin) {
                                com.westmouthbay.useorlose.core.RestoreWriteOrigin.ARCHIVE_NORMALIZED -> R.string.restore_change_normalized
                                com.westmouthbay.useorlose.core.RestoreWriteOrigin.MERGED -> R.string.restore_change_merged
                                else -> R.string.restore_change_normalized
                            },
                        ),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(start = 16.dp, bottom = 2.dp),
                    )
                }
            }
        }
    }
}
