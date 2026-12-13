package com.westmouthbay.useorlose.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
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
            LeaveYearMaintenanceRows(
                onForceBalance = onForceBalance,
                onAccrualChange = onAccrualChange,
                onStartingBalance = onStartingBalance,
                onCarryoverReview = onCarryoverReview,
                onExpirations = onExpirations,
                onParental = onParental,
                onPreferences = onPreferences,
                onSummaryCategories = onSummaryCategories,
            )
            Text(
                text = stringResource(R.string.settings_data_heading),
                style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.padding(vertical = 4.dp),
            )
            DataGroupRows(
                onShareLeaveYear = onShareLeaveYear,
                onRestoreBackup = onRestoreBackup,
                onDownloadHolidays = onDownloadHolidays,
                onDataCheck = onDataCheck,
                onRepair = onRepair,
                onHelp = onHelp,
                onLicense = onLicense,
            )
        }
    }
}
