package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.graphics.Color
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Issue #126B: the day-grid tint palette and blend. The hues and fraction
 * are pinned, the blend runs per channel over the theme base fill, and
 * today wins over holiday. The expected channel values are the exact
 * linear blends of the pinned colors, so a change to any of the constants
 * fails these assertions.
 */
class DayCellTintTest {

    // The theme base fills the cells use (Theme.kt LightColors/DarkColors).
    private val lightSurface = Color(0xFFFFFFFF)
    private val lightSurfaceVariant = Color(0xFFF4F7FC)
    private val darkSurface = Color(0xFF0E1524)
    private val darkSurfaceVariant = Color(0xFF1A2436)

    @Test
    fun paletteIsPinned() {
        assertEquals(Color(0xFF7A5E00), DAY_TODAY_TINT)
        assertEquals(Color(0xFF6B0D0D), DAY_HOLIDAY_TINT)
        assertEquals(0.30f, DAY_TINT_ALPHA, 0f)
    }

    @Test
    fun neutralCellsKeepTheBaseFillExactly() {
        assertEquals(
            lightSurface,
            dayCellTintFill(lightSurface, isToday = false, isHoliday = false),
        )
        assertEquals(
            darkSurfaceVariant,
            dayCellTintFill(darkSurfaceVariant, isToday = false, isHoliday = false),
        )
    }

    @Test
    fun todayGetsTheVeryDarkGoldTintOnTheLightTheme() {
        // surface #FFFFFF blended with #7A5E00 at 0.30:
        // r = 0.3*(122/255) + 0.7, g = 0.3*(94/255) + 0.7, b = 0.7.
        assertTint(
            expected = Color(0.8435294f, 0.8105882f, 0.7f),
            actual = dayCellTintFill(lightSurface, isToday = true, isHoliday = false),
        )
    }

    @Test
    fun todayGetsTheVeryDarkGoldTintOnTheDarkTheme() {
        // surface #0E1524 blended with #7A5E00 at 0.30:
        // r = 0.3*(122/255) + 0.7*(14/255), g = 0.3*(94/255) + 0.7*(21/255),
        // b = 0.7*(36/255).
        assertTint(
            expected = Color(0.1819608f, 0.1682353f, 0.0988235f),
            actual = dayCellTintFill(darkSurface, isToday = true, isHoliday = false),
        )
    }

    @Test
    fun holidaysGetTheVeryDarkRedTintOnTheLightTheme() {
        // surfaceVariant #F4F7FC blended with #6B0D0D at 0.30:
        // r = 0.3*(107/255) + 0.7*(244/255), g = 0.3*(13/255) + 0.7*(247/255),
        // b = 0.3*(13/255) + 0.7*(252/255).
        assertTint(
            expected = Color(0.7956863f, 0.6933333f, 0.7070588f),
            actual = dayCellTintFill(lightSurfaceVariant, isToday = false, isHoliday = true),
        )
    }

    @Test
    fun holidaysGetTheVeryDarkRedTintOnTheDarkTheme() {
        // surfaceVariant #1A2436 blended with #6B0D0D at 0.30:
        // r = 0.3*(107/255) + 0.7*(26/255), g = 0.3*(13/255) + 0.7*(36/255),
        // b = 0.3*(13/255) + 0.7*(54/255).
        assertTint(
            expected = Color(0.1972549f, 0.1141176f, 0.1635294f),
            actual = dayCellTintFill(darkSurfaceVariant, isToday = false, isHoliday = true),
        )
    }

    @Test
    fun aHolidayThatIsAlsoTodayTakesTheGoldTint() {
        val gold = dayCellTintFill(lightSurface, isToday = true, isHoliday = false)
        assertEquals(
            gold,
            dayCellTintFill(lightSurface, isToday = true, isHoliday = true),
        )
    }

    @Test
    fun aSelectedHolidayKeepsItsRedTintOverTheHighlightFill() {
        // Selected non-today cells use the highlighted `surface` base; the
        // holiday tint must still blend over it. surface #FFFFFF blended
        // with #6B0D0D at 0.30: r = 0.3*(107/255) + 0.7, g = b = 0.3*(13/255) + 0.7.
        assertTint(
            expected = Color(0.8258824f, 0.7152941f, 0.7152941f),
            actual = dayCellTintFill(lightSurface, isToday = false, isHoliday = true),
        )
    }

    @Test
    fun tintsAreDistinctFromTheirBases() {
        val todayLight = dayCellTintFill(lightSurface, isToday = true, isHoliday = false)
        val holidayLight = dayCellTintFill(lightSurfaceVariant, isToday = false, isHoliday = true)
        assertTrue(
            "the today tint must differ from the base fill",
            todayLight != lightSurface,
        )
        assertTrue(
            "the holiday tint must differ from the base fill",
            holidayLight != lightSurfaceVariant,
        )
        assertFalse(
            "the two tints must stay distinct from each other",
            todayLight == holidayLight,
        )
    }

    private fun assertTint(expected: Color, actual: Color) {
        assertEquals("red", expected.red, actual.red, 0.001f)
        assertEquals("green", expected.green, actual.green, 0.001f)
        assertEquals("blue", expected.blue, actual.blue, 0.001f)
        assertEquals("alpha", 1f, actual.alpha, 0f)
    }
}
