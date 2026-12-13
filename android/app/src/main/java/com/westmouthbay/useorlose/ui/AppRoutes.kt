package com.westmouthbay.useorlose.ui

import java.time.LocalDate

/**
 * Navigation routes for the Use or Lose app. I05-02 delivers the Calendar,
 * month picker, read-only day route and the placeholder Reports/Settings
 * destinations; I05-03 adds the balance and date-picker routes.
 */
object AppRoutes {

    const val CALENDAR = "calendar"
    const val DAY = "day/{date}"
    const val MONTH_PICKER = "month_picker"
    const val BALANCES = "balances"
    const val BALANCE_DATE_PICKER = "balance_date_picker"
    const val WELCOME = "welcome"
    const val SETUP = "setup/{for_date}"
    const val HISTORY = "history"
    const val HISTORY_ENTRY = "history/entry/{year}/{date}/{transaction_id}"
    const val MAINTENANCE = "maintenance/{kind}/{year}"
    const val EXPIRATIONS = "expirations/{year}"
    const val PARENTAL = "parental/{year}"
    const val PREFERENCES = "preferences"
    const val MONTH_REPORT = "reports/month/{year}/{month}"
    const val YEAR_OVER_YEAR = "reports/year-over-year"
    const val REPORT_SUMMARY = "reports/summary/{year}"
    const val REPORT_SEASONALITY = "reports/seasonality/{year}"
    const val REPORT_HEATMAP = "reports/heatmap/{year}"
    const val REPORT_CUMULATIVE = "reports/cumulative/{year}"
    const val REPORT_BALANCE = "reports/balance/{year}"
    const val REPORT_PAY_PERIOD = "reports/pay-period/{year}"
    const val REPORT_EXPAND = "reports/expand/{family}/{year}"
    const val RESTORE_REVIEW = "restore/review"
    const val DATA_CHECK = "settings/data-check"
    const val HELP = "settings/help"
    const val REPAIR = "settings/repair"
    const val DOWNLOAD_HOLIDAYS = "settings/download-holidays"
    const val SHARE_LEAVE_YEAR = "settings/share-leave-year"
    const val SUMMARY_CATEGORIES = "settings/summary-categories"
    const val LICENSE = "settings/license"
    const val DAY_EDIT = "day_edit/{date}"
    const val DAY_ADD = "day_add/{date}"
    const val REPORTS = "reports"
    const val SETTINGS = "settings"
    const val ABBREVIATIONS_KEY = "abbreviations_key"

    const val DAY_ARG = "date"
    const val SETUP_ARG = "for_date"

    fun day(date: LocalDate): String = "day/${date}"

    fun setup(forDate: String): String = "setup/$forDate"

    fun dayEdit(date: LocalDate): String = "day_edit/${date}"

    fun dayAdd(date: LocalDate): String = "day_add/${date}"

    fun maintenance(kind: String, year: Int): String = "maintenance/$kind/$year"

    fun expirations(year: Int): String = "expirations/$year"

    fun parental(year: Int): String = "parental/$year"

    fun monthReport(year: Int, month: Int): String = "reports/month/$year/$month"

    fun reportSummary(year: Int): String = "reports/summary/$year"

    fun reportSeasonality(year: Int): String = "reports/seasonality/$year"

    fun reportHeatmap(year: Int): String = "reports/heatmap/$year"

    fun reportCumulative(year: Int): String = "reports/cumulative/$year"

    fun reportBalance(year: Int): String = "reports/balance/$year"

    fun reportPayPeriod(year: Int): String = "reports/pay-period/$year"

    fun reportExpand(family: String, year: Int): String = "reports/expand/$family/$year"

    /** The day editor's direct correction route; not a public deep link. */
    fun historyEntry(year: Int, date: LocalDate, transactionId: String): String =
        "history/entry/$year/$date/$transactionId"

    const val SETUP_FOR_WELCOME = "welcome"
}
