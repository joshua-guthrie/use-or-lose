package com.westmouthbay.useorlose.calendar

import androidx.annotation.StringRes
import com.westmouthbay.useorlose.R

/**
 * One row of the Reports tab's seven-row list (8B). Declaration order is the
 * display order, so [entries] is the single source of truth for the list.
 *
 * Issue #59: **Balance charts** is the first option. The remaining rows keep
 * the 8B admission order: Summary, Seasonality, Calendar heatmap, Cumulative
 * usage, Yearly comparison, Month report.
 */
enum class ReportListRow(
    val tag: String,
    @param:StringRes val labelRes: Int,
) {
    BALANCE("reports_balance", R.string.report_balance_open),
    SUMMARY("reports_summary", R.string.report_summary_open),
    SEASONALITY("reports_seasonality", R.string.report_seasonality_open),
    HEATMAP("reports_heatmap", R.string.report_heatmap_open),
    CUMULATIVE("reports_cumulative", R.string.report_cumulative_open),
    YEARLY_COMPARISON("reports_yoy", R.string.report_yoy_open),
    MONTH_REPORT("reports_month_report", R.string.report_month_report_open),
    // Issue #83: the landscape pay-period report. The label is hardcoded
    // pending a string resource the coordinator adds at wrap-up:
    //   report_pay_period_open = "Pay period report"
    PAY_PERIOD("reports_pay_period", 0),
}
