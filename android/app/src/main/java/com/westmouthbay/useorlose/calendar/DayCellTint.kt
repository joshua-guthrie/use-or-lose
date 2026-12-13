package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.graphics.Color

/**
 * The day-grid background tints (issue #126B): today's cell and holiday
 * cells keep their existing theme fills but get a very dark gold or very
 * dark red hue blended over them at a low alpha. The blend runs against
 * the cell's theme-derived base fill (`surface` when highlighted,
 * `surfaceVariant` otherwise), so the result stays coordinated with the
 * light and dark palettes, and `onSurface` text keeps its contrast on
 * both. The hues and the fraction are pinned here so the unit tests and
 * the on-device pixel tests assert exact colors.
 */

/** The very dark gold hue blended over today's cell fill. */
internal val DAY_TODAY_TINT = Color(0xFF7A5E00)

/** The very dark red hue blended over holiday cell fills. */
internal val DAY_HOLIDAY_TINT = Color(0xFF6B0D0D)

/**
 * The blend fraction for both tints. Low enough that the tint reads as a
 * subtle background shift instead of a new surface, high enough to stay
 * visible on the dark palette.
 */
internal const val DAY_TINT_ALPHA = 0.30f

/**
 * The day-cell background for [base] (the theme fill the cell would have
 * without a tint). Today wins when a day is both today and a holiday: the
 * gold tint takes precedence and the holiday star marker still shows, so
 * nothing else in the cell changes.
 */
internal fun dayCellTintFill(
    base: Color,
    isToday: Boolean,
    isHoliday: Boolean,
): Color = when {
    isToday -> blendTint(base, DAY_TODAY_TINT)
    isHoliday -> blendTint(base, DAY_HOLIDAY_TINT)
    else -> base
}

/** Linear blend of [tint] over [base] at [DAY_TINT_ALPHA], opaque. */
private fun blendTint(base: Color, tint: Color): Color = Color(
    red = tint.red * DAY_TINT_ALPHA + base.red * (1f - DAY_TINT_ALPHA),
    green = tint.green * DAY_TINT_ALPHA + base.green * (1f - DAY_TINT_ALPHA),
    blue = tint.blue * DAY_TINT_ALPHA + base.blue * (1f - DAY_TINT_ALPHA),
    alpha = 1f,
)
