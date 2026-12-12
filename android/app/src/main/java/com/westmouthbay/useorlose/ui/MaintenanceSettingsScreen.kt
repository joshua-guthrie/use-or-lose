package com.westmouthbay.useorlose.ui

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
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R

/**
 * Placeholders until the coordinator lands these in strings.xml:
 *   settings_download_holidays  "Download holidays"
 *   settings_license            "License"
 */
private const val SETTINGS_DOWNLOAD_HOLIDAYS_ROW = "Download holidays"
private const val SETTINGS_LICENSE_LABEL = "License"

/**
 * The Settings screen's leave-year maintenance entries (I10): Force Balance,
 * Change accrual, Correct starting balance and the carryover review. The
 * remaining settings arrive in I18. Issue #80 opens this screen from the
 * Calendar hamburger, so its top-bar arrow returns to the Calendar.
 */
@Composable
fun MaintenanceSettingsScreen(
    onBack: () -> Unit = {},
    onExpirations: () -> Unit = {},
    onParental: () -> Unit = {},
    onPreferences: () -> Unit = {},
    onSummaryCategories: () -> Unit = {},
    onForceBalance: () -> Unit,
    onAccrualChange: () -> Unit,
    onStartingBalance: () -> Unit,
    onCarryoverReview: () -> Unit,
    onRestoreBackup: () -> Unit = {},
    onDataCheck: () -> Unit = {},
    onRepair: () -> Unit = {},
    onDownloadHolidays: () -> Unit = {},
    onHelp: () -> Unit = {},
    onShareLeaveYear: () -> Unit = {},
    onLicense: () -> Unit = {},
) {
    val context = LocalContext.current
    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(56.dp)
                .padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            // Issue #80: with the bottom Settings tab gone, Settings is a
            // pushed screen; the arrow returns to the Calendar. It was a
            // placeholder no-op since I05-02.
            IconButton(
                onClick = onBack,
                modifier = Modifier.testTag("settings_back"),
            ) {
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
                // Issue #80 follow-up: the 24dp bottom clearance (the
                // DayList PaddingValues(bottom = 24.dp) pattern) keeps the
                // last row above the bottom bar with a visible gap; the
                // image agent flagged the flush edge on the scrolled
                // Settings screen.
                .padding(start = 16.dp, end = 16.dp, bottom = 24.dp),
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
            MaintenanceRow(stringResource(R.string.settings_summary_categories), onSummaryCategories, "settings_summary_categories")
            Text(
                text = stringResource(R.string.settings_data_heading),
                style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.padding(vertical = 4.dp),
            )
            MaintenanceRow(stringResource(R.string.share_year_title), onShareLeaveYear, "settings_share_leave_year")
            MaintenanceRow(stringResource(R.string.restore_pick), onRestoreBackup, "settings_restore_backup")
            MaintenanceRow(
                label = SETTINGS_DOWNLOAD_HOLIDAYS_ROW,
                onClick = onDownloadHolidays,
                tag = "settings_download_holidays",
            )
            MaintenanceRow(stringResource(R.string.data_check_title), onDataCheck, "settings_data_check")
            MaintenanceRow(stringResource(R.string.repair_title), onRepair, "settings_repair")
            MaintenanceRow(stringResource(R.string.help_title), onHelp, "settings_help")
            MaintenanceRow(SETTINGS_LICENSE_LABEL, onLicense, "settings_license")
        }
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
