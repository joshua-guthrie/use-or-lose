package com.westmouthbay.useorlose.ui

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
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R

/**
 * Help and about (I18 T-HELP-01): the offline abbreviations list, the
 * four calendar marker glyphs with meanings, and the About block with the
 * external project website action.
 */
@Composable
fun HelpScreen(
    onBack: () -> Unit,
    onOpenWebsite: () -> Unit,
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
            IconButton(onClick = onBack, modifier = Modifier.testTag("help_back")) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = stringResource(R.string.back))
            }
            Text(
                text = stringResource(R.string.help_title),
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
            HelpCard(R.string.help_abbreviations_title, listOf(
                context.getString(R.string.cat_annual_full) to "AL",
                context.getString(R.string.cat_sick_full) to "SL",
                context.getString(R.string.cat_comp_full) to "CT",
                context.getString(R.string.cat_credit_full) to "CH",
            ))
            HelpCard(R.string.help_markers_title, listOf(
                stringResource(R.string.help_markers_body) to "",
            ), tag = "help_markers")
            HelpCard(R.string.help_about_title, listOf(
                stringResource(R.string.help_about_body) to "",
            ), tag = "help_about")
            TextButton(
                onClick = onOpenWebsite,
                modifier = Modifier.testTag("help_website"),
            ) {
                Text(stringResource(R.string.help_website))
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun HelpCard(titleRes: Int, rows: List<Pair<String, String>>, tag: String? = null) {
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 8.dp)
            .then(if (tag != null) Modifier.testTag(tag) else Modifier),
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = stringResource(titleRes),
                style = MaterialTheme.typography.titleMedium,
            )
            rows.forEach { (label, value) ->
                if (label.isNotBlank()) {
                    Text(
                        text = label,
                        style = MaterialTheme.typography.bodyMedium,
                        modifier = Modifier.padding(vertical = 2.dp),
                    )
                }
                if (value.isNotBlank()) {
                    Text(
                        text = value,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 2.dp),
                    )
                }
            }
        }
    }
}
