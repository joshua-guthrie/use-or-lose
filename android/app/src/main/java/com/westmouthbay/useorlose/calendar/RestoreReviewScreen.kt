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
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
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
    onApplied: () -> Unit,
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
            IconButton(onClick = onBack, modifier = Modifier.testTag("restore_back")) {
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
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
        ) {
            val summary = state.summary
            when {
                state.loading -> CircularProgressIndicator(modifier = Modifier.padding(vertical = 12.dp).height(20.dp))
                summary == null -> Text(
                    text = state.error?.message ?: stringResource(R.string.unavailable),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(vertical = 12.dp),
                )
                else -> {
                    ModeSelector(summary, viewModel::switchMode)
                    if (summary.blocked) {
                        ConflictBlock(summary)
                    } else {
                        ChangeList(summary, context)
                        summary.warnings.forEach { warning ->
                            Text(
                                text = warning,
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(vertical = 2.dp),
                            )
                        }
                    }
                    Row(modifier = Modifier.padding(vertical = 12.dp)) {
                        TextButton(
                            onClick = onBack,
                            modifier = Modifier.testTag("restore_cancel"),
                        ) {
                            Text(stringResource(R.string.cancel))
                        }
                        if (!summary.blocked) {
                            TextButton(
                                onClick = viewModel::apply,
                                modifier = Modifier.testTag("restore_apply"),
                            ) {
                                Text(stringResource(R.string.restore_apply))
                            }
                        }
                    }
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
    if (state.applied) {
        onApplied()
    }
}

@Composable
private fun ModeSelector(summary: RestoreSummary, onMode: (String) -> Unit) {
    Row(modifier = Modifier.padding(vertical = 8.dp)) {
        ModeButton(
            label = stringResource(R.string.restore_mode_merge),
            selected = summary.mode == "merge",
            tag = "restore_mode_merge",
            onClick = { onMode("merge") },
        )
        ModeButton(
            label = stringResource(R.string.restore_mode_replace),
            selected = summary.mode == "replace",
            tag = "restore_mode_replace",
            onClick = { onMode("replace") },
        )
    }
}

@Composable
private fun ModeButton(label: String, selected: Boolean, tag: String, onClick: () -> Unit) {
    Surface(
        color = if (selected) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(8.dp),
        modifier = Modifier
            .padding(end = 8.dp)
            .testTag(tag),
    ) {
        TextButton(onClick = onClick) {
            Text(text = label, color = MaterialTheme.colorScheme.onSurface)
        }
    }
}

@Composable
private fun ConflictBlock(summary: RestoreSummary) {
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
            Text(
                text = stringResource(R.string.restore_blocked_body),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onErrorContainer,
            )
            summary.conflicts.forEach { conflict ->
                Text(
                    text = conflict.message,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onErrorContainer,
                    modifier = Modifier.padding(vertical = 2.dp),
                )
            }
        }
    }
}

@Composable
private fun ChangeList(summary: RestoreSummary, context: android.content.Context) {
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
            summary.changes.forEach { change ->
                ReportRow(
                    context,
                    change.file,
                    change.action,
                )
            }
        }
    }
}
