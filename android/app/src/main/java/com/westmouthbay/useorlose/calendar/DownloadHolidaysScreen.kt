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
import androidx.compose.material3.Text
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

/**
 * The Download Holidays setting (I102): one tap downloads the official
 * federal holidays from OPM and publishes them into the holiday cache the
 * calendar reads. The shared bridge performs the download; this screen only
 * shows progress and the outcome.
 *
 * Strings below are placeholders until the coordinator lands them in
 * strings.xml:
 *   download_holidays_title   "Download holidays"
 *   download_holidays_body    "Downloads the official federal holidays from OPM for every calendar year your leave years cover and stores them in the holiday cache."
 *   download_holidays_action  "Download from OPM"
 *   download_holidays_done    "Downloaded %1$d holidays for %2$s."
 */
private const val TEXT_DOWNLOAD_HOLIDAYS_TITLE = "Download holidays"
private const val TEXT_DOWNLOAD_HOLIDAYS_BODY =
    "Downloads the official federal holidays from OPM for every calendar year your leave years cover " +
        "and stores them in the holiday cache."
private const val TEXT_DOWNLOAD_HOLIDAYS_ACTION = "Download from OPM"
private const val TEXT_DOWNLOAD_HOLIDAYS_DONE = "Downloaded %1\$d holidays for %2\$s."

@Composable
fun DownloadHolidaysScreen(
    viewModel: HolidayDownloadViewModel,
    onBack: () -> Unit,
) {
    val state by viewModel.state.collectAsState()

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(56.dp)
                .padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack, modifier = Modifier.testTag("download_holidays_back")) {
                Icon(
                    Icons.AutoMirrored.Filled.ArrowBack,
                    contentDescription = stringResource(R.string.back),
                )
            }
            Text(
                text = TEXT_DOWNLOAD_HOLIDAYS_TITLE,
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
            Text(
                text = TEXT_DOWNLOAD_HOLIDAYS_BODY,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(vertical = 8.dp),
            )
            if (state.loading) {
                CircularProgressIndicator(modifier = Modifier.padding(vertical = 12.dp).height(20.dp))
            }
            state.error?.let { error ->
                Text(
                    text = error.message.orEmpty(),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(vertical = 8.dp),
                )
            }
            if (state.completed) {
                Text(
                    text = String.format(
                        TEXT_DOWNLOAD_HOLIDAYS_DONE,
                        state.totalHolidays,
                        state.years.joinToString(", "),
                    ),
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.padding(vertical = 8.dp).testTag("download_holidays_done"),
                )
            } else {
                Button(
                    onClick = viewModel::download,
                    enabled = !state.loading,
                    modifier = Modifier.padding(vertical = 8.dp).testTag("download_holidays_action"),
                ) {
                    Text(TEXT_DOWNLOAD_HOLIDAYS_ACTION)
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}
