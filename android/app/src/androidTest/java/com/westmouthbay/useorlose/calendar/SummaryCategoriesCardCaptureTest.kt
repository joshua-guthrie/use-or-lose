package com.westmouthbay.useorlose.calendar

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.unit.Density
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import org.junit.Test

/**
 * Issue #75 evidence captures for the visual loop: the one-row four-slot
 * card (ten-balance fake, hint visible) at the reference size and the 2x2
 * fallback at a large font scale. Captures land under `qa/I75/` on the
 * device for the coordinator's image-agent comparison.
 */
class SummaryCategoriesCardCaptureTest : BalanceLayoutTest() {

    override fun captureDirectory(): String = "qa/I75"

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureCardOneRowFourSlots() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithText("View all 10 balances \u00b7 6 more").assertIsDisplayed()
        capture("calendar-card-one-row-ten-balances")
    }

    @OptIn(ExperimentalTestApi::class)
    @Test
    fun captureCardTwoByTwoLargeText() {
        composeRule.setContent {
            val current = LocalDensity.current
            CompositionLocalProvider(
                LocalDensity provides Density(current.density, fontScale = 2f),
            ) {
                UseOrLoseTheme {
                    UseOrLoseApp(dependencies)
                }
            }
        }
        waitForBalanceCard()
        capture("calendar-card-2x2-large-text")
    }
}
