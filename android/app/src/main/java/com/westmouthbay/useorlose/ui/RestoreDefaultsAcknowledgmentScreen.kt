package com.westmouthbay.useorlose.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.calendar.PrimaryAction

/**
 * SC3: the one-time "Default settings applied" acknowledgment shown only
 * after a verified restore that actually staged defaults. A dedicated full
 * screen with a single OK action; no Back, no dismissal, no replay on a
 * fresh process.
 */
@Composable
fun RestoreDefaultsAcknowledgmentScreen(onOk: () -> Unit) {
    // Only OK dismisses this screen: system Back is consumed (SC3-D2-04).
    androidx.activity.compose.BackHandler(onBack = {})
    Column(
        modifier = Modifier
            .fillMaxSize()
            .safeDrawingPadding()
            .padding(24.dp)
            .verticalScroll(rememberScrollState())
            .testTag("restore_defaults_ack")
            .semantics { liveRegion = LiveRegionMode.Assertive },
    ) {
        Text(
            text = stringResource(R.string.restore_ack_title),
            style = MaterialTheme.typography.headlineMedium,
            modifier = Modifier
                .padding(top = 24.dp)
                .semantics { heading() },
        )
        Spacer(Modifier.height(16.dp))
        Text(
            text = stringResource(R.string.restore_ack_body),
            style = MaterialTheme.typography.bodyLarge,
        )
        Spacer(Modifier.height(24.dp))
        PrimaryAction(
            text = stringResource(R.string.restore_ack_ok),
            onClick = onOk,
            modifier = Modifier
                .fillMaxWidth()
                .testTag("restore_defaults_ok"),
        )
    }
}
