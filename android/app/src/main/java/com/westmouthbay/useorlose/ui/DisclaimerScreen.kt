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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.calendar.PrimaryAction

/**
 * Issue #139: the "Additional Terms of Use" disclaimer screen, modeled on
 * [LicenseScreen]: a 56 dp top bar (back arrow + title), a scrollable body
 * holding the owner-approved copy, and — in the splash-flow variant
 * ([onOk] non-null) — an OK button pinned below the body.
 *
 * The title and body live in values/strings_disclaimer.xml
 * (disclaimer_title, disclaimer_body, disclaimer_ok), kept out of the
 * coordinator-owned strings.xml per the working rules. There is no Settings
 * call site: only the splash flow opens this screen, passing [onBack] and
 * [onOk] exactly as it does for the license overlay.
 */
@Composable
fun DisclaimerScreen(
    onBack: () -> Unit,
    onOk: (() -> Unit)? = null,
) {
    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(56.dp)
                .padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack, modifier = Modifier.testTag("disclaimer_back")) {
                Icon(
                    Icons.AutoMirrored.Filled.ArrowBack,
                    contentDescription = stringResource(R.string.back_to_calendar),
                )
            }
            Text(
                text = stringResource(R.string.disclaimer_title),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.weight(1f),
            )
        }
        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp)
                .testTag("disclaimer_screen"),
        ) {
            Text(
                text = stringResource(R.string.disclaimer_body),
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
                text = stringResource(R.string.disclaimer_ok),
                onClick = onOk,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp)
                    .testTag("disclaimer_ok"),
            )
            Spacer(Modifier.height(16.dp))
        }
    }
}
