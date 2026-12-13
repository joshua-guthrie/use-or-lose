package com.westmouthbay.useorlose.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R

/**
 * The leave-year maintenance entries on the Settings screen (I10): Force
 * Balance, Change accrual, Correct starting balance, the carryover review
 * and the balance/date preferences (I18).
 */
@Composable
internal fun LeaveYearMaintenanceRows(
    onForceBalance: () -> Unit,
    onAccrualChange: () -> Unit,
    onStartingBalance: () -> Unit,
    onCarryoverReview: () -> Unit,
    onExpirations: () -> Unit,
    onParental: () -> Unit,
    onPreferences: () -> Unit,
    onSummaryCategories: () -> Unit,
) {
    MaintenanceRow(stringResource(R.string.menu_force_balance), onForceBalance, "settings_force")
    MaintenanceRow(stringResource(R.string.maintenance_accrual_title), onAccrualChange, "settings_accrual")
    MaintenanceRow(stringResource(R.string.maintenance_starting_title), onStartingBalance, "settings_starting")
    MaintenanceRow(stringResource(R.string.maintenance_reconcile_title), onCarryoverReview, "settings_reconcile")
    MaintenanceRow(stringResource(R.string.settings_expirations), onExpirations, "settings_expirations")
    MaintenanceRow(stringResource(R.string.settings_parental), onParental, "settings_parental")
    MaintenanceRow(stringResource(R.string.settings_preferences), onPreferences, "settings_preferences")
    MaintenanceRow(stringResource(R.string.settings_summary_categories), onSummaryCategories, "settings_summary_categories")
}

/**
 * The Settings screen's Data group: sharing, restore, the data check,
 * repair, the holiday download and the Help and License entries.
 */
@Composable
internal fun DataGroupRows(
    onShareLeaveYear: () -> Unit,
    onRestoreBackup: () -> Unit,
    onDownloadHolidays: () -> Unit,
    onDataCheck: () -> Unit,
    onRepair: () -> Unit,
    onHelp: () -> Unit,
    onLicense: () -> Unit,
) {
    MaintenanceRow(stringResource(R.string.share_year_title), onShareLeaveYear, "settings_share_leave_year")
    MaintenanceRow(stringResource(R.string.restore_pick), onRestoreBackup, "settings_restore_backup")
    MaintenanceRow(
        label = stringResource(R.string.settings_download_holidays),
        onClick = onDownloadHolidays,
        tag = "settings_download_holidays",
    )
    MaintenanceRow(stringResource(R.string.data_check_title), onDataCheck, "settings_data_check")
    MaintenanceRow(stringResource(R.string.repair_title), onRepair, "settings_repair")
    MaintenanceRow(stringResource(R.string.help_title), onHelp, "settings_help")
    MaintenanceRow(stringResource(R.string.settings_license), onLicense, "settings_license")
}

@Composable
internal fun MaintenanceRow(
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
