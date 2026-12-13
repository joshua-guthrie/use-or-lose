package com.westmouthbay.useorlose.ui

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
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.calendar.PrimaryAction

/**
 * The title lives in strings.xml (license_title, issue #106). The issue
 * #113 OK-button label lives in values/strings_license.xml (license_ok),
 * kept out of the coordinator-owned strings.xml per the working rules.
 */

/**
 * Issue #106: the License screen. It shows the repository's MIT license text
 * verbatim from res/raw/license.txt (the source of truth is the repository
 * LICENSE file) in a scrollable body, with the standard back arrow returning
 * to Settings.
 *
 * Issue #113: when [onOk] is non-null the screen gains the splash-flow
 * variant — an OK button pinned below the scrollable body. The splash flow
 * uses it to dismiss into the app; the Settings route keeps passing only
 * [onBack] and shows no OK button.
 */
@Composable
fun LicenseScreen(
    onBack: () -> Unit,
    onOk: (() -> Unit)? = null,
) {
    val context = LocalContext.current
    val licenseText = remember {
        context.resources.openRawResource(R.raw.license).bufferedReader().use { it.readText() }
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(56.dp)
                .padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack, modifier = Modifier.testTag("license_back")) {
                Icon(
                    Icons.AutoMirrored.Filled.ArrowBack,
                    contentDescription = stringResource(R.string.back_to_calendar),
                )
            }
            Text(
                text = stringResource(R.string.license_title),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.weight(1f),
            )
        }
        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp)
                .testTag("license_screen"),
        ) {
            Text(
                text = licenseText,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurface,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 12.dp),
            )
            Spacer(Modifier.height(24.dp))
        }
        if (onOk != null) {
            PrimaryAction(
                text = stringResource(R.string.license_ok),
                onClick = onOk,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp)
                    .testTag("license_ok"),
            )
            Spacer(Modifier.height(16.dp))
        }
    }
}
