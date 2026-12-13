package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.DpOffset
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R

/**
 * The Calendar top-bar hamburger menu (issue #72): Today, Transactions,
 * Force Balance and — since issue #80 — Settings, which moved here from
 * the bottom bar. Issue #135 appends the Abbreviations Key as the last
 * item. The expanded state is hoisted so the screen host owns the wiring.
 */
@Composable
internal fun CalendarMenu(
    expanded: Boolean,
    onExpandedChange: (Boolean) -> Unit,
    onMenuToday: () -> Unit,
    onOpenHistory: () -> Unit,
    onOpenForceBalance: () -> Unit,
    onOpenSettings: () -> Unit,
    onOpenAbbreviationsKey: () -> Unit,
) {
    Box {
        IconButton(
            onClick = { onExpandedChange(true) },
            modifier = Modifier.testTag("calendar_menu_button"),
        ) {
            Icon(
                Icons.Filled.Menu,
                contentDescription = stringResource(R.string.menu_open),
            )
        }
        DropdownMenu(
            expanded = expanded,
            onDismissRequest = { onExpandedChange(false) },
            modifier = Modifier.width(248.dp),
            shape = RoundedCornerShape(8.dp),
            offset = DpOffset(x = 0.dp, y = 4.dp),
        ) {
            DropdownMenuItem(
                text = { Text(stringResource(R.string.menu_today)) },
                onClick = {
                    onExpandedChange(false)
                    onMenuToday()
                },
            )
            DropdownMenuItem(
                text = { Text(stringResource(R.string.menu_transactions)) },
                onClick = {
                    onExpandedChange(false)
                    onOpenHistory()
                },
            )
            DropdownMenuItem(
                text = { Text(stringResource(R.string.menu_force_balance)) },
                onClick = {
                    onExpandedChange(false)
                    onOpenForceBalance()
                },
            )
            // Issue #80: Settings moved here from the bottom bar.
            DropdownMenuItem(
                text = { Text(stringResource(R.string.menu_settings)) },
                modifier = Modifier.testTag("calendar_menu_settings"),
                onClick = {
                    onExpandedChange(false)
                    onOpenSettings()
                },
            )
            // Issue #135: the Abbreviations Key is the last item, after
            // Settings (same pattern as Settings following Force Balance).
            DropdownMenuItem(
                text = { Text(stringResource(R.string.menu_abbreviations_key)) },
                modifier = Modifier.testTag("calendar_menu_abbreviations_key"),
                onClick = {
                    onExpandedChange(false)
                    onOpenAbbreviationsKey()
                },
            )
        }
    }
}
