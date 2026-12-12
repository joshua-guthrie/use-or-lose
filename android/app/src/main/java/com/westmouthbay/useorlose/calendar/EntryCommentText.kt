package com.westmouthbay.useorlose.calendar

/**
 * The stored comment/description shown under a leave instance (issue #100).
 *
 * Coordinator-owned string - do NOT edit strings.xml from this branch.
 * The coordinator adds the entry below and then replaces the constant:
 *   <string name="day_entry_comment">Comment: %1$s</string>
 * (name = day_entry_comment, English text = "Comment: %1$s").
 */
private const val DAY_ENTRY_COMMENT_EN = "Comment: %s"

/** The user-visible comment line for one stored leave description. */
internal fun entryCommentText(comment: String): String = DAY_ENTRY_COMMENT_EN.format(comment)
