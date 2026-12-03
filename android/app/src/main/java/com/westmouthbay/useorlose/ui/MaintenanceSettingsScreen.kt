package com.westmouthbay.useorlose.ui

import android.content.Intent
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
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
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.calendar.ShareBackupUiState

/**
 * The Settings tab's leave-year maintenance entries (I10): Force Balance,
 * Change accrual, Correct starting balance and the carryover review. The
 * remaining settings arrive in I18.
 */
@Composable
fun MaintenanceSettingsScreen(
    onExpirations: () -> Unit = {},
    onParental: () -> Unit = {},
    onPreferences: () -> Unit = {},
    onForceBalance: () -> Unit,
    onAccrualChange: () -> Unit,
    onStartingBalance: () -> Unit,
    onCarryoverReview: () -> Unit,
    onRestoreBackup: () -> Unit = {},
    onDataCheck: () -> Unit = {},
    onRepair: () -> Unit = {},
    onHelp: () -> Unit = {},
    shareBackupState: ShareBackupUiState? = null,
    onConfirmShareBackup: () -> Unit = {},
    onShareLeaveYear: () -> Unit = {},
    onCancelShareBackup: () -> Unit = {},
    onCompleteShareHandoff: (Intent, Boolean) -> Unit = { _, _ -> },
) {
    val context = LocalContext.current
    val cancelShare by rememberUpdatedState(onCancelShareBackup)
    var shareBackupNoticeVisible by remember { mutableStateOf(false) }
    DisposableEffect(Unit) {
        onDispose { cancelShare() }
    }
    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(56.dp)
                .padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = {}) {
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
                .verticalScroll(
                    rememberSaveable(saver = androidx.compose.foundation.ScrollState.Saver) {
                        androidx.compose.foundation.ScrollState(0)
                    },
                )
                .padding(horizontal = 16.dp),
        ) {
            Text(
                text = stringResource(R.string.settings_title),
                style = MaterialTheme.typography.headlineMedium,
                modifier = Modifier.padding(vertical = 12.dp),
            )
            Text(
                text = stringResource(R.string.settings_maintenance_heading),
                style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.padding(vertical = 4.dp),
            )
            MaintenanceRow(stringResource(R.string.menu_force_balance), onForceBalance, "settings_force")
            MaintenanceRow(stringResource(R.string.maintenance_accrual_title), onAccrualChange, "settings_accrual")
            MaintenanceRow(stringResource(R.string.maintenance_starting_title), onStartingBalance, "settings_starting")
            MaintenanceRow(stringResource(R.string.maintenance_reconcile_title), onCarryoverReview, "settings_reconcile")
            MaintenanceRow(stringResource(R.string.settings_expirations), onExpirations, "settings_expirations")
            MaintenanceRow(stringResource(R.string.settings_parental), onParental, "settings_parental")
            MaintenanceRow(stringResource(R.string.settings_preferences), onPreferences, "settings_preferences")
            Text(
                text = stringResource(R.string.settings_data_heading),
                style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.padding(vertical = 4.dp),
            )
            MaintenanceRow(stringResource(R.string.settings_share_backup), {
                onCancelShareBackup()
                shareBackupNoticeVisible = true
            }, "settings_share_backup")
            MaintenanceRow(stringResource(R.string.share_year_title), onShareLeaveYear, "settings_share_leave_year")
            if (shareBackupState?.loading == true) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator()
                    TextButton(onClick = onCancelShareBackup) { Text(stringResource(R.string.cancel)) }
                }
            }
            shareBackupState?.error?.let { error ->
                val message = if (error.code == "SHARE_UNAVAILABLE") {
                    R.string.share_backup_launch_failed
                } else {
                    R.string.share_backup_export_failed
                }
                Text(
                    text = stringResource(message),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.error,
                )
                TextButton(
                    onClick = onConfirmShareBackup,
                    modifier = Modifier.testTag("share_backup_retry"),
                ) {
                    Text(stringResource(R.string.retry))
                }
            }
            MaintenanceRow(stringResource(R.string.restore_pick), onRestoreBackup, "settings_restore_backup")
            MaintenanceRow(stringResource(R.string.data_check_title), onDataCheck, "settings_data_check")
            MaintenanceRow(stringResource(R.string.repair_title), onRepair, "settings_repair")
            MaintenanceRow(stringResource(R.string.help_title), onHelp, "settings_help")
        }
    }
    val shareIntent = shareBackupState?.shareIntent
    LaunchedEffect(shareIntent) {
        if (shareIntent != null) {
            val started = runCatching { context.startActivity(shareIntent) }.isSuccess
            onCompleteShareHandoff(shareIntent, started)
        }
    }
    if (shareBackupNoticeVisible) {
        AlertDialog(
            onDismissRequest = {
                shareBackupNoticeVisible = false
            },
            title = { Text(stringResource(R.string.settings_share_backup)) },
            text = { Text(stringResource(R.string.share_backup_notice)) },
            confirmButton = {
                TextButton(
                    onClick = {
                        shareBackupNoticeVisible = false
                        onConfirmShareBackup()
                    },
                    modifier = Modifier.testTag("share_backup_confirm"),
                ) {
                    Text(stringResource(R.string.share_backup_continue))
                }
            },
            dismissButton = {
                TextButton(
                    onClick = {
                        shareBackupNoticeVisible = false
                    },
                    modifier = Modifier.testTag("share_backup_cancel"),
                ) {
                    Text(stringResource(R.string.cancel))
                }
            },
            modifier = Modifier.testTag("share_backup_notice"),
        )
    }
}

@Composable
private fun MaintenanceRow(
    label: String,
    onClick: () -> Unit,
    tag: String,
) {
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(8.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 4.dp)
            .clickable(onClick = onClick)
            .testTag(tag),
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyLarge,
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 14.dp),
        )
    }
}
