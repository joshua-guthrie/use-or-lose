package com.westmouthbay.useorlose.calendar

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.stringResource
import com.westmouthbay.useorlose.R

/**
 * The stored comment/description shown under a leave instance (issue #100).
 * The label lives in strings.xml (day_entry_comment).
 */

/** The user-visible comment line for one stored leave description. */
@Composable
internal fun entryCommentText(comment: String): String =
    stringResource(R.string.day_entry_comment, comment)
