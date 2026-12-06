package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneOffset

/**
 * A date field that opens the Android calendar date picker instead of
 * requiring a typed date. The selected date is written back as ISO text;
 * the picker opens at [initialMonth] when the value is empty. All picker
 * millis are UTC midnight and are converted back in UTC so the selected
 * date never shifts a day across device time zones.
 *
 * The field shows [displayText] of the value (the raw ISO text by default);
 * the picker callback always receives the ISO form. An [isError] field
 * renders the Material error state without re-enabling typing.
 */
@OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)
@Composable
internal fun DatePickerField(
    value: String,
    initialMonth: LocalDate?,
    label: String?,
    tag: String,
    onDateSelected: (String) -> Unit,
    modifier: Modifier = Modifier,
    isError: Boolean = false,
    displayText: (String) -> String = { it },
) {
    var open by remember { mutableStateOf(false) }
    Box(modifier = modifier.fillMaxWidth()) {
        OutlinedTextField(
            value = displayText(value),
            onValueChange = {},
            readOnly = true,
            label = label?.let { { Text(it) } },
            singleLine = true,
            isError = isError,
            trailingIcon = { Icon(Icons.Filled.DateRange, contentDescription = null) },
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 4.dp),
        )
        // The read-only field swallows taps for focus; the overlay opens the picker.
        Box(
            modifier = Modifier
                .matchParentSize()
                .clickable { open = true }
                .testTag(tag),
        )
    }
    if (open) {
        val dateState = rememberDatePickerState(
            initialSelectedDateMillis = (runCatching { LocalDate.parse(value) }.getOrNull() ?: initialMonth)
                ?.atStartOfDay(ZoneOffset.UTC)
                ?.toInstant()
                ?.toEpochMilli(),
        )
        DatePickerDialog(
            onDismissRequest = { open = false },
            confirmButton = {
                TextButton(
                    onClick = {
                        dateState.selectedDateMillis?.let { millis ->
                            val date = Instant.ofEpochMilli(millis).atZone(ZoneOffset.UTC).toLocalDate()
                            onDateSelected(date.toString())
                        }
                        open = false
                    },
                    modifier = Modifier.testTag("${tag}_confirm"),
                ) {
                    Text(stringResource(R.string.ok))
                }
            },
            dismissButton = {
                TextButton(onClick = { open = false }, modifier = Modifier.testTag("${tag}_cancel")) {
                    Text(stringResource(R.string.cancel))
                }
            },
        ) {
            DatePicker(state = dateState)
        }
    }
}
