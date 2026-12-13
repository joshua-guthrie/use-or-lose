package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toPixelMap
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Issue #126B: the day-grid tints render on the device. The fixture freezes
 * today at 2026-01-16 and January 2026 carries the Jan 1 and Jan 19
 * holidays. Each case samples the interior of a sparse cell (these fixture
 * days carry at most one tile line, so everything below the top-anchored
 * content is pure background fill) and pins the blended fill against the
 * exact palette math from [DayCellTintTest]. Every test forces its theme
 * explicitly: the AVD's system dark mode must not leak into the light
 * expectations.
 */
@OptIn(ExperimentalTestApi::class)
class CalendarDayTintTest : CalendarUiTestBase() {

    override fun captureDirectory(): String = "qa/I126B"

    private fun setLightContent() {
        composeRule.setContent {
            UseOrLoseTheme(darkTheme = false) {
                UseOrLoseApp(dependencies)
            }
        }
    }

    private fun cellFillPixel(day: String): Color {
        val node = composeRule.onNodeWithTag("calendar_day_$day")
        val bitmap = node.captureToImage()
        val pixels = bitmap.toPixelMap()
        // The cell content is top-anchored and short on these fixture
        // days, so three quarters down the cell is always background
        // fill. A fixed edge offset instead hit the 2 dp highlighted
        // border at this density; the relative point keeps clear of the
        // border, the rounded corners, the glyph row and the tile lines
        // whatever the capture scale.
        val x = pixels.width / 2
        val y = pixels.height * 3 / 4
        return pixels[x, y]
    }

    private fun assertFill(expected: Color, actual: Color, label: String) {
        assertEquals("$label red", expected.red, actual.red, 0.02f)
        assertEquals("$label green", expected.green, actual.green, 0.02f)
        assertEquals("$label blue", expected.blue, actual.blue, 0.02f)
    }

    @Test
    fun todayCellAnnouncesTheTodayState() {
        setAppContent()
        waitForBalanceCard()
        val states = composeRule.onNodeWithTag("calendar_day_2026-01-16")
            .fetchSemanticsNode().config.getOrNull(SemanticsProperties.StateDescription)
            .orEmpty()
        assertTrue(
            "the today cell must announce its state, got $states",
            states.contains("Today"),
        )
    }

    @Test
    fun todayAndHolidayCellsCarryTheTintsInTheLightTheme() {
        setLightContent()
        waitForBalanceCard()
        // The evidence capture goes first: UiAutomation screenshots taken
        // after compose's captureToImage() come back empty on this
        // emulator, so the pixel sampling always follows the capture.
        capture("I126B-grid-light")
        // Today: highlighted surface #FFFFFF + very dark gold #7A5E00 @ 0.30.
        assertFill(
            expected = Color(0.8435294f, 0.8105882f, 0.7f),
            actual = cellFillPixel("2026-01-16"),
            label = "today",
        )
        // Jan 1: plain surfaceVariant #F4F7FC + very dark red #6B0D0D @ 0.30.
        assertFill(
            expected = Color(0.7956863f, 0.6933333f, 0.7070588f),
            actual = cellFillPixel("2026-01-01"),
            label = "holiday",
        )
        // The second January holiday (Jan 19) is tinted too, and an
        // ordinary day keeps the plain surfaceVariant base fill.
        assertFill(
            expected = Color(0.7956863f, 0.6933333f, 0.7070588f),
            actual = cellFillPixel("2026-01-19"),
            label = "holiday",
        )
        assertFill(
            expected = Color(0.9568627f, 0.9686275f, 0.9882353f),
            actual = cellFillPixel("2026-01-21"),
            label = "ordinary",
        )
    }

    @Test
    fun todayAndHolidayCellsCarryTheTintsInTheDarkTheme() {
        composeRule.setContent {
            UseOrLoseTheme(darkTheme = true) {
                UseOrLoseApp(dependencies)
            }
        }
        waitForBalanceCard()
        capture("I126B-grid-dark")
        // Today: highlighted surface #0E1524 + very dark gold #7A5E00 @ 0.30.
        assertFill(
            expected = Color(0.1819608f, 0.1682353f, 0.0988235f),
            actual = cellFillPixel("2026-01-16"),
            label = "today",
        )
        // Jan 1: plain surfaceVariant #1A2436 + very dark red #6B0D0D @ 0.30.
        assertFill(
            expected = Color(0.1972549f, 0.1141176f, 0.1635294f),
            actual = cellFillPixel("2026-01-01"),
            label = "holiday",
        )
        // An ordinary day keeps the dark base fill.
        assertFill(
            expected = Color(0.1019608f, 0.1411765f, 0.2117647f),
            actual = cellFillPixel("2026-01-21"),
            label = "ordinary",
        )
    }

    @Test
    fun theSelectedDayRingStaysVisibleAboveTheTint() {
        // Tap January 5 (which navigates to the day route and selects the
        // date), then come back: the selection ring must win over the
        // tinted fills, and today's tint must keep its own cell. The
        // capture is the visual evidence for the owner.
        setLightContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_day_2026-01-05").performClick()
        composeRule.onNodeWithText("Edit day").assertIsDisplayed()
        pressBack()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithTag("calendar_day_2026-01-05")
                .fetchSemanticsNodes().isNotEmpty()
        }
        capture("I126B-selected-ring")
        // A selected ordinary day keeps the untinted highlighted surface.
        assertFill(
            expected = Color(1f, 1f, 1f),
            actual = cellFillPixel("2026-01-05"),
            label = "selected",
        )
        // Today keeps its gold tint under the ring.
        assertFill(
            expected = Color(0.8435294f, 0.8105882f, 0.7f),
            actual = cellFillPixel("2026-01-16"),
            label = "today",
        )
    }
}

/**
 * Hiding holidays in the display settings removes the holiday markers; the
 * red tint follows the same flag so a hidden-holiday day keeps its plain
 * base fill.
 */
@OptIn(ExperimentalTestApi::class)
class CalendarDayTintFlagsTest : CalendarUiTestBase() {

    override fun displaySettings(): CalendarDisplaySettings =
        CalendarDisplaySettings(showHolidays = false)

    @Test
    fun hiddenHolidaysAlsoHideTheRedTint() {
        composeRule.setContent {
            UseOrLoseTheme(darkTheme = false) {
                UseOrLoseApp(dependencies)
            }
        }
        waitForBalanceCard()
        val node = composeRule.onNodeWithTag("calendar_day_2026-01-01")
        val bitmap = node.captureToImage()
        val pixels = bitmap.toPixelMap()
        val pixel = pixels[pixels.width / 2, pixels.height * 3 / 4]
        // Plain light surfaceVariant #F4F7FC: no red blend.
        assertEquals("red", 0.9568627f, pixel.red, 0.02f)
        assertEquals("green", 0.9686275f, pixel.green, 0.02f)
        assertEquals("blue", 0.9882353f, pixel.blue, 0.02f)
    }
}
