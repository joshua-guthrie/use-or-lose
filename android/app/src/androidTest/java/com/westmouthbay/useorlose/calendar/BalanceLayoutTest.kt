package com.westmouthbay.useorlose.calendar

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.Density
import com.westmouthbay.useorlose.core.AppDependencies
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.CoreRead
import com.westmouthbay.useorlose.core.DatedBalanceRequest
import com.westmouthbay.useorlose.core.DatedBalanceResult
import com.westmouthbay.useorlose.core.DateRequest
import com.westmouthbay.useorlose.core.DayActivityResult
import com.westmouthbay.useorlose.core.DayEntry
import com.westmouthbay.useorlose.core.MonthViewRequest
import com.westmouthbay.useorlose.core.MonthViewResult
import com.westmouthbay.useorlose.core.ParentalSummary
import com.westmouthbay.useorlose.core.PayPeriodDetailResult
import com.westmouthbay.useorlose.storage.StorageSnapshot
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import com.westmouthbay.useorlose.ui.UseOrLoseApp
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

/**
 * Layout and failure states with a fake bridge: the ten-balance card
 * preview and hint (T-CAL-BAL-08), the exactly-eight and unavailable-value
 * cases, the unavailable state with Retry, the grid's three tile lines
 * (issue #56), and its "+N" overflow line for a day with four entries.
 */
open class BalanceLayoutTest : CalendarUiTestBase() {

    open class LayoutBridge : CoreRead {

        override suspend fun reportResult(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            request: org.json.JSONObject,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ReportResultEnvelope = error("unused")

        override suspend fun renderArtifact(request: org.json.JSONObject): com.westmouthbay.useorlose.core.RenderedArtifact =
            error("unused")

        override suspend fun renderHitRegions(request: org.json.JSONObject): com.westmouthbay.useorlose.core.RenderedHitRegions =
            error("unused")

        override suspend fun categoryLabels(): List<com.westmouthbay.useorlose.core.CategoryLabel>? = null

        override suspend fun expirations(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            year: Int,
            asOf: LocalDate,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ExpirationsResult =
            com.westmouthbay.useorlose.core.ExpirationsResult(year, emptyList())




        override suspend fun balanceSeries(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            year: Int,
            category: String,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.BalanceSeriesResult =
            com.westmouthbay.useorlose.core.BalanceSeriesResult(year, category, emptyList())

        override suspend fun cumulativeUsage(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            year: Int,
            categories: List<String>,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.CumulativeUsageResult =
            com.westmouthbay.useorlose.core.CumulativeUsageResult(year, categories, emptyList())


        override suspend fun monthReport(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            year: Int,
            month: Int,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.MonthReportResult =
            com.westmouthbay.useorlose.core.MonthReportResult(year, month, emptyList(), emptyMap())

        override suspend fun yearOverYear(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            month: Int,
            day: Int,
            category: String,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.YearOverYearResult =
            com.westmouthbay.useorlose.core.YearOverYearResult(month, day, category, emptyList())


        override suspend fun exportBackup(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            exportedAt: String,
            sourceLabel: String,
            localDate: LocalDate,
        ): String = "{}"


        override suspend fun validate(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
        ): com.westmouthbay.useorlose.core.ValidationResult =
            com.westmouthbay.useorlose.core.ValidationResult(emptyList())

        override suspend fun reports(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            year: Int,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ReportsResult =
            com.westmouthbay.useorlose.core.ReportsResult(
                year, LocalDate.now(), LocalDate.now().plusDays(1),
                emptyMap(), emptyMap(), emptyMap(),
                com.westmouthbay.useorlose.core.ReportTotals(0.0, 0.0, 0.0, 0.0),
                emptyList(),
                emptyList(),
            )

        override suspend fun parental(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            year: Int,
            asOf: LocalDate,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ParentalResult =
            com.westmouthbay.useorlose.core.ParentalResult(year, null, null, emptyList(), null, null, null, null, null, null, null, null, emptyList(), emptyList(), emptyList())

        override suspend fun yearEndBalance(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            asOf: LocalDate,
            year: Int,
            localDate: LocalDate,
        ): com.westmouthbay.useorlose.core.ScheduledYearEndResult =
            com.westmouthbay.useorlose.core.ScheduledYearEndResult(
                scenario = "scheduled_year_end",
                projectTo = LocalDate.of(2027, 1, 9),
                balances = datedBalance(
                    snapshot,
                    com.westmouthbay.useorlose.core.DatedBalanceRequest(asOf),
                    localDate,
                ).balances,
                useOrLose = com.westmouthbay.useorlose.core.UseOrLoseData(240.0, 240.0, 6.0, "projected_risk"),
                parental = null,
                warnings = emptyList(),
            )

        override suspend fun history(
            snapshot: com.westmouthbay.useorlose.storage.StorageSnapshot,
            start: java.time.LocalDate,
            end: java.time.LocalDate,
            localDate: java.time.LocalDate,
        ): com.westmouthbay.useorlose.core.HistoryResult =
            com.westmouthbay.useorlose.core.HistoryResult(start, end, emptyList())

        var failBalances = false
        var failCount = 0
        val balanceByDate = mutableMapOf<LocalDate, DatedBalanceResult>()
        var compEntry = false
        var fourthEntry = false
        // Issue #75 overrides: a smaller balance set for the no-hint case.
        var balancesOverride: Map<String, Double>? = null
        var parentalOverride: ParentalSummary? = null
        var hasParentalOverride = false

        private fun dated(asOf: LocalDate): DatedBalanceResult {
            if (failBalances) {
                failCount++
                throw CoreError.Read(
                    CoreError.LEAVE_YEAR_NOT_FOUND,
                    "as_of",
                    "No leave year covers ${asOf}.",
                )
            }
            val balances = balancesOverride ?: mutableMapOf(
                "annual" to 90.0, "sick" to 20.0, "comp" to 8.0, "credit" to 4.0,
                "travel_comp" to 6.0, "time_off_award" to 12.0,
                "restored_annual" to 10.0, "religious_comp" to 2.0,
            )
            val parental = if (hasParentalOverride) {
                parentalOverride
            } else {
                ParentalSummary(pplAvailableHours = 60.0, fmlaRemainingHours = 120.0)
            }
            return DatedBalanceResult(
                year = 2026,
                asOf = asOf,
                projected = false,
                projectTo = null,
                balances = balances,
                parental = parental,
                warnings = emptyList(),
                useOrLose = null,
            )
        }

        override suspend fun datedBalance(
            snapshot: StorageSnapshot,
            request: DatedBalanceRequest,
            localDate: LocalDate,
        ): DatedBalanceResult = dated(request.asOf)

        override suspend fun monthView(
            snapshot: StorageSnapshot,
            request: MonthViewRequest,
            localDate: LocalDate,
        ): MonthViewResult {
            val start = LocalDate.of(request.calendarYear, request.month, 1)
            val days = (1..start.lengthOfMonth()).map { dayNumber ->
                val date = start.withDayOfMonth(dayNumber)
                val entries = if (compEntry && date == LocalDate.parse("2026-01-24")) {
                    buildList {
                        add(DayEntry("x1", "annual", "earned", 6.0, "reconciled", "auto_accrual", ""))
                        add(DayEntry("x2", "sick", "earned", 4.0, "reconciled", "auto_accrual", ""))
                        add(DayEntry("x3", "comp", "earned", 1.0, "reconciled", "manual", ""))
                        if (fourthEntry) {
                            add(DayEntry("x4", "comp", "used", 1.0, "reconciled", "manual", ""))
                        }
                    }
                } else {
                    emptyList()
                }
                com.westmouthbay.useorlose.core.MonthDay(
                    date = date,
                    inDisplayMonth = true,
                    holidayName = null,
                    isToday = date == localDate,
                    isPayday = false,
                    isPayPeriodEnd = false,
                    entries = entries,
                    displayLines = entries.map {
                        val signed = if (it.direction == "earned") "+" else "-"
                        String.format(java.util.Locale.US, "A %s%.2f", signed, it.hours)
                    },
                )
            }
            return MonthViewResult(
                year = request.calendarYear,
                month = request.month,
                today = localDate,
                monthStart = start,
                monthEnd = start.withDayOfMonth(start.lengthOfMonth()),
                calendarStart = start,
                calendarEnd = start.withDayOfMonth(start.lengthOfMonth()),
                days = days,
                payPeriods = emptyList(),
                payDates = emptySet(),
                payPeriodEndDates = emptySet(),
                warnings = emptyList(),
            )
        }

        override suspend fun payPeriod(
            snapshot: StorageSnapshot,
            request: DateRequest,
            localDate: LocalDate,
        ): PayPeriodDetailResult = error("not used")

        override suspend fun dayActivity(
            snapshot: StorageSnapshot,
            request: DateRequest,
            localDate: LocalDate,
        ): DayActivityResult = error("not used")
    }

    protected lateinit var bridge: LayoutBridge

    override fun createDependencies(context: android.content.Context): AppDependencies {
        bridge = LayoutBridge()
        return AppDependencies(
            bridge = bridge,
            store = StoreCoordinator(StorePaths.forContext(context)),
            timeSource = CalendarDeveloperConfig.fixtureTimeSource,
            displaySettings = displaySettings(),
            appContext = context,
        )
    }

    @Test
    fun tenBalancesPreviewWithHintAndFullList() {
        setAppContent()
        waitForBalanceCard()
        // Issue #75: the card shows the configured top 4 (Annual, Sick,
        // Credit, Comp) in one row, always four slots, plus the hidden hint.
        composeRule.onNodeWithText("View all 10 balances \u00b7 6 more").assertIsDisplayed()
        composeRule.onNodeWithText("Annual").assertIsDisplayed()
        composeRule.onNodeWithText("90.00 h").assertIsDisplayed()
        composeRule.onNodeWithText("Sick").assertIsDisplayed()
        composeRule.onNodeWithText("20.00 h").assertIsDisplayed()
        composeRule.onNodeWithText("Credit").assertIsDisplayed()
        composeRule.onNodeWithText("4.00 h").assertIsDisplayed()
        composeRule.onNodeWithText("Comp").assertIsDisplayed()
        composeRule.onNodeWithText("8.00 h").assertIsDisplayed()

        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        composeRule.onNodeWithText("10 balances").assertIsDisplayed()
        composeRule.onNodeWithText("Paid parental leave").assertIsDisplayed()
        composeRule.onNodeWithText("60.00 h").assertIsDisplayed()
        composeRule.onNodeWithText("FMLA remaining").assertIsDisplayed()
        composeRule.onNodeWithText("120.00 h").assertIsDisplayed()
    }

    @Test
    fun cardShowsTheConfiguredTopFourInOneRowAtReferenceSize() {
        setAppContent()
        waitForBalanceCard()
        // The four cells share one row: same vertical center, increasing x.
        val annual = cardTextBounds("Annual")
        val sick = cardTextBounds("Sick")
        val credit = cardTextBounds("Credit")
        val comp = cardTextBounds("Comp")
        val centers = listOf(annual, sick, credit, comp).map { it.center.y }
        assertTrue(
            "the four labels must share one row: $centers",
            centers.max() - centers.min() <= 1f,
        )
        assertTrue(annual.left < sick.left && sick.left < credit.left && credit.left < comp.left)
    }

    @Test
    fun cardFallsBackToTwoByTwoAtLargeFontScale() {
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
        val annual = cardTextBounds("Annual")
        val sick = cardTextBounds("Sick")
        val credit = cardTextBounds("Credit")
        val comp = cardTextBounds("Comp")
        assertTrue(
            "first row: Annual and Sick share a row at large text",
            kotlin.math.abs(annual.center.y - sick.center.y) <= 1f,
        )
        assertTrue(
            "second row: Credit and Comp share a row at large text",
            kotlin.math.abs(credit.center.y - comp.center.y) <= 1f,
        )
        assertTrue("Credit must sit below Annual", credit.center.y > annual.center.y)
        assertTrue(annual.left < sick.left)
        assertTrue(credit.left < comp.left)
    }

    @Test
    fun configuredUsageTrackingCategoriesShowZeroOnTheCard() {
        val context = androidx.test.platform.app.InstrumentationRegistry
            .getInstrumentation().targetContext
        dependencies = AppDependencies(
            bridge = bridge,
            store = StoreCoordinator(StorePaths.forContext(context)),
            timeSource = CalendarDeveloperConfig.fixtureTimeSource,
            displaySettings = CalendarDisplaySettings(
                summaryCategories = listOf("holiday", "overtime", "annual", "sick"),
            ),
            appContext = context,
            displayPrefs = DisplayPrefsStore(context),
        )
        setAppContent()
        waitForBalanceCard()
        // Usage-tracking categories have no balance data: 0.00 h each,
        // then the reported annual/sick values.
        composeRule.onNodeWithText("Holiday").assertIsDisplayed()
        composeRule.onNodeWithText("Overtime").assertIsDisplayed()
        composeRule.onAllNodesWithText("0.00 h", useUnmergedTree = true).assertCountEquals(2)
        composeRule.onNodeWithText("Annual").assertIsDisplayed()
        composeRule.onNodeWithText("90.00 h").assertIsDisplayed()
        composeRule.onNodeWithText("Sick").assertIsDisplayed()
        composeRule.onNodeWithText("20.00 h").assertIsDisplayed()
    }

    @Test
    fun noHintWhenFourOrFewerBalancesReport() {
        bridge.balancesOverride = mapOf("annual" to 90.0, "sick" to 20.0)
        bridge.hasParentalOverride = true
        bridge.parentalOverride = null
        setAppContent()
        waitForBalanceCard()
        // Two reportable balances: all four slots still render (Credit and
        // Comp at 0.00 h) and the "View all" hint stays hidden.
        composeRule.onNodeWithText("Credit").assertIsDisplayed()
        composeRule.onNodeWithText("Comp").assertIsDisplayed()
        composeRule.onNodeWithText("0.00 h").assertIsDisplayed()
        assertTrue(
            "no hidden-balance hint with two reportable balances",
            composeRule.onAllNodesWithText("View all", substring = true)
                .fetchSemanticsNodes().isEmpty(),
        )
    }

    /** The unmerged Text node bounds for one card label/value. */
    private fun cardTextBounds(text: String) =
        composeRule.onNodeWithText(text, useUnmergedTree = true)
            .fetchSemanticsNode().boundsInRoot

    @Test
    fun unavailableBalanceShowsRetryAndRecovers() {
        setAppContent()
        waitForBalanceCard()
        composeRule.onNodeWithTag("calendar_balance_card").performClick()
        bridge.failBalances = true
        composeRule.onNodeWithText("Choose date").performClick()
        waitForPickerGrid()
        // Pick a day and confirm; the read fails and the panel shows the
        // unavailable state for the requested date.
        composeRule.onNodeWithTag("balance_picker_day_2026-01-22").performClick()
        composeRule.onNodeWithText("Show January 22").performClick()
        composeRule.onNodeWithText("Balance unavailable").assertIsDisplayed()
        composeRule.onNodeWithText(
            "Use or Lose could not read this date's leave year.",
        ).assertIsDisplayed()

        bridge.failBalances = false
        composeRule.onNodeWithText("Retry").performClick()
        composeRule.waitUntil(timeoutMillis = 20_000) {
            composeRule.onAllNodesWithText("Annual leave").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("90.00 h").assertIsDisplayed()
    }

    @Test
    fun gridShowsThreeTileLinesForThreeEntriesWithoutOverflow() {
        bridge.compEntry = true
        setAppContent()
        waitForBalanceCard()
        // Issue #56: all three entries sit on their own tile lines and the
        // "+N" overflow line is gone at exactly three. With the 88 dp rows
        // the fake's tall balance card can push January 24 near the scroll
        // fold; scroll the cell into view when the grid scrolls.
        scrollJanuary24IntoView()
        assertTileLineDisplayed("A +6")
        assertTileLineDisplayed("A +4")
        assertTileLineDisplayed("A +1")
        assertTrue(composeRule.onAllNodesWithText("+1").fetchSemanticsNodes().isEmpty())
        composeRule.onNodeWithTag("calendar_day_2026-01-24").performClick()
        composeRule.onNodeWithText("Edit day").assertIsDisplayed()
        composeRule.onNodeWithText("6.00 h earned").assertIsDisplayed()
        composeRule.onNodeWithText("4.00 h earned").assertIsDisplayed()
        composeRule.onNodeWithText("1.00 h earned").assertIsDisplayed()
    }

    @Test
    fun gridShowsOverflowCountForFourEntriesAndDayRouteRevealsThem() {
        bridge.compEntry = true
        bridge.fourthEntry = true
        setAppContent()
        waitForBalanceCard()
        scrollJanuary24IntoView()
        // Three lines plus "+1" for the fourth entry; the fourth line
        // itself stays hidden on the tile and tapping still opens the day
        // route with every entry.
        assertTileLineDisplayed("A +6")
        assertTileLineDisplayed("A +4")
        assertTileLineDisplayed("A +1")
        assertTileLineDisplayed("+1")
        composeRule.onNodeWithTag("calendar_day_2026-01-24").performClick()
        composeRule.onNodeWithText("Edit day").assertIsDisplayed()
        composeRule.onNodeWithText("6.00 h earned").assertIsDisplayed()
        composeRule.onNodeWithText("4.00 h earned").assertIsDisplayed()
        composeRule.onNodeWithText("1.00 h earned").assertIsDisplayed()
        composeRule.onNodeWithText("1.00 h used").assertIsDisplayed()
    }

    /** Bring the January 24 cell into view when the grid scrolls; a no-op
     * when the grid still fills the space (the fill branch has no
     * scrollable parent). */
    private fun scrollJanuary24IntoView() {
        runCatching {
            composeRule.onNodeWithTag("calendar_day_2026-01-24").performScrollTo()
        }
    }
}
