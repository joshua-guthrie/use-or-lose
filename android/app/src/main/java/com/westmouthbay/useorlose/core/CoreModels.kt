package com.westmouthbay.useorlose.core

import org.json.JSONObject
import java.time.LocalDate
import java.util.Base64

/**
 * Typed results of the versioned read facade (`useorlose.read_api`, schema 1)
 * as returned through the Chaquopy bridge module `useorlose_probe`.
 *
 * Every parsing function takes the JSON `result` object from a successful
 * envelope and never mutates it. Shapes mirror the pinned goldens under
 * `android/qa/golden/calendar-2026/`.
 */

data class DatedBalanceRequest(
    val asOf: LocalDate,
    val year: Int? = null,
)

/**
 * One row of the frozen category label table (`report_labels.CATEGORY_LABELS`,
 * issue #135): [key] is the registry category key, [short] the code the
 * Calendar day-tile lines show and [full] the core's display name. The
 * Abbreviations Key screen reads this through [CoreRead.categoryLabels].
 */
data class CategoryLabel(
    val key: String,
    val short: String,
    val full: String,
)

data class MonthViewRequest(
    val year: Int,
    val month: Int,
    val calendarYear: Int = year,
)

data class DateRequest(
    val date: LocalDate,
    val year: Int? = null,
)

data class ParentalSummary(
    val pplAvailableHours: Double?,
    val fmlaRemainingHours: Double?,
)

data class UseOrLoseData(
    val carryoverLimit: Double,
    val annualCarryover: Double,
    val useOrLose: Double,
    /**
     * The scheduled year-end state of the excess (D4/ACCT-005):
     * `projected_risk` before the inclusive close, `recorded_loss` from the
     * first day after it. Null means the value came from an older response
     * that did not distinguish the two — never a guessed default.
     */
    val lossState: String? = null,
) {
    companion object {
        fun fromJson(json: JSONObject): UseOrLoseData = UseOrLoseData(
            carryoverLimit = json.getDouble("carryover_limit"),
            annualCarryover = json.getDouble("annual_carryover"),
            useOrLose = json.getDouble("use_or_lose"),
            lossState = json.nullableString("loss_state"),
        )
    }
}

/** One structured read warning: a machine code and a plain-language message. */
data class CoreWarning(
    val code: String,
    val message: String,
)

data class DatedBalanceResult(
    val year: Int,
    val asOf: LocalDate,
    val projected: Boolean,
    val projectTo: String?,
    val balances: Map<String, Double>,
    val parental: ParentalSummary?,
    val warnings: List<CoreWarning>,
    val useOrLose: UseOrLoseData?,
    /**
     * The projected scenario (D4/ACCT-005): `scheduled_year_end` for the
     * year-end forecast and `accrual_only` for the accrual projection. Absent
     * in unprojected results and in older responses; null means the scenario
     * is unknown and the result must never be shown as the scheduled tile.
     */
    val scenario: String? = null,
) {
    companion object {
        fun fromJson(json: JSONObject): DatedBalanceResult {
            val balances = mutableMapOf<String, Double>()
            val balancesObject = json.getJSONObject("balances")
            for (key in balancesObject.keys()) {
                balances[key] = balancesObject.getDouble(key)
            }
            return DatedBalanceResult(
                year = json.getInt("year"),
                asOf = LocalDate.parse(json.getString("as_of")),
                projected = json.optBoolean("projected"),
                projectTo = json.nullableString("project_to"),
                balances = balances,
                useOrLose = json.nullableObject("use_or_lose")?.let { UseOrLoseData.fromJson(it) },
                parental = json.nullableObject("parental")?.let { parental ->
                    val fmla = parental.nullableObject("fmla")
                    ParentalSummary(
                        pplAvailableHours = parental.nullableDouble("ppl_available_hours"),
                        fmlaRemainingHours = fmla?.nullableDouble("remaining_hours"),
                    )
                },
                warnings = json.warningList("warnings"),
                scenario = json.nullableString("scenario"),
            )
        }
    }
}

/**
 * The scheduled year-end forecast (D4/ACCT-005): one resolved year, one named
 * leave-year-end horizon and one injected local day. The phone
 * [CoreRead.yearEndBalance] operation and the month payload's
 * `scheduled_year_end` block both carry this exact shape. [scenario] is null
 * when an older response carried no scenario marker — unknown, never a
 * guessed scheduled value.
 */
data class ScheduledYearEndResult(
    val scenario: String?,
    val projectTo: LocalDate?,
    val balances: Map<String, Double>,
    val useOrLose: UseOrLoseData?,
    val parental: ParentalSummary?,
    val warnings: List<CoreWarning>,
) {
    companion object {
        fun fromJson(json: JSONObject): ScheduledYearEndResult = ScheduledYearEndResult(
            scenario = json.nullableString("scenario"),
            projectTo = json.nullableDate("project_to"),
            balances = json.doubleMap("balances"),
            useOrLose = json.nullableObject("use_or_lose")?.let { UseOrLoseData.fromJson(it) },
            parental = json.nullableObject("parental")?.let { parental ->
                val fmla = parental.nullableObject("fmla")
                ParentalSummary(
                    pplAvailableHours = parental.nullableDouble("ppl_available_hours"),
                    fmlaRemainingHours = fmla?.nullableDouble("remaining_hours"),
                )
            },
            warnings = json.warningList("warnings"),
        )
    }
}

data class DayEntry(
    val id: String?,
    val category: String,
    val direction: String?,
    val hours: Double,
    val status: String?,
    val source: String?,
    val description: String,
) {
    companion object {
        fun fromJson(json: JSONObject): DayEntry = DayEntry(
            id = json.nullableString("id"),
            category = json.getString("category"),
            direction = json.nullableString("direction"),
            hours = json.getDouble("hours"),
            status = json.nullableString("status"),
            source = json.nullableString("source"),
            description = json.optString("description", ""),
        )
    }
}

data class HistoryRow(
    val year: Int?,
    val date: LocalDate,
    val category: String,
    val direction: String?,
    val hours: Double,
    val status: String?,
    val source: String?,
    val description: String,
    val kind: String,
    /** The internal identity, never shown to the user. */
    val id: String = "",
    /** Shared transaction-effect rule: whether the row affects calculations. */
    val effective: Boolean = true,
    /** Whether correction/deletion accepts this row (see read_api.history). */
    val editable: Boolean = true,
) {
    companion object {
        fun fromJson(json: JSONObject): HistoryRow = HistoryRow(
            year = json.nullableInt("year"),
            date = LocalDate.parse(json.getString("date")),
            category = json.getString("category"),
            direction = json.nullableString("direction"),
            hours = json.getDouble("hours"),
            status = json.nullableString("status"),
            source = json.nullableString("source"),
            description = json.optString("description", ""),
            kind = json.optString("kind", "ordinary"),
            id = json.nullableString("id") ?: "",
            effective = json.optBoolean("effective", true),
            editable = json.optBoolean("editable", true),
        )
    }
}

data class HistoryResult(
    val start: LocalDate,
    val end: LocalDate,
    val rows: List<HistoryRow>,
) {
    companion object {
        fun fromJson(json: JSONObject): HistoryResult = HistoryResult(
            start = LocalDate.parse(json.getString("start")),
            end = LocalDate.parse(json.getString("end")),
            rows = json.optJSONArray("rows")?.let { array ->
                (0 until array.length()).map { index -> HistoryRow.fromJson(array.getJSONObject(index)) }
            } ?: emptyList(),
        )
    }
}

data class ExpiringLot(
    val year: Int,
    val category: String,
    val earnedDate: String?,
    val earnedHours: Double?,
    val remainingHours: Double,
    val expirationDate: String?,
    val payPeriodsRemaining: Int?,
    val allowExtension: Boolean,
    /** The internal identity, never shown to the user. */
    val id: String = "",
    /** H-8/ACCT-006: the disposition status/action, the first ineligible
     *  day, the availability figure and the original lot provenance. Absent
     *  values in older responses mean unknown, never a guessed zero. */
    val status: String? = null,
    val action: String? = null,
    val firstIneligibleDay: String? = null,
    val availableHours: Double? = null,
    val originLeaveYear: Int? = null,
    val originalLotId: String? = null,
    /** H-8 round 5: hours already paid out of this lot (absent on old
     *  responses). */
    val paidOutHours: Double? = null,
) {
    companion object {
        fun fromJson(json: JSONObject): ExpiringLot = ExpiringLot(
            year = json.getInt("year"),
            category = json.getString("category"),
            earnedDate = json.nullableString("earned_date"),
            earnedHours = json.nullableDouble("earned_hours"),
            remainingHours = json.optDouble("remaining_hours", 0.0),
            expirationDate = json.nullableString("expiration_date"),
            payPeriodsRemaining = json.nullableInt("pay_periods_remaining"),
            allowExtension = json.optBoolean("allow_extension", false),
            id = json.nullableString("id") ?: "",
            status = json.nullableString("status"),
            action = json.nullableString("action"),
            firstIneligibleDay = json.nullableString("first_ineligible_day"),
            availableHours = json.nullableDouble("available_hours"),
            originLeaveYear = json.nullableInt("origin_leave_year"),
            originalLotId = json.nullableString("original_lot_id"),
            paidOutHours = json.nullableDouble("paid_out_hours"),
        )
    }
}

/** H-8/ACCT-006: the expiration report's totals (absent on old responses). */
data class ExpirationsTotals(
    val hoursExpiringWithinPayPeriods: Map<String, Double>?,
    val expiredOrForfeitedThisLeaveYear: Double?,
    val earliestExpirationDate: String?,
    /** The full disposition split: payouts and the warn-only availability
     *  residue are never hidden (round 4). */
    val paidOutThisLeaveYear: Double? = null,
    val unavailableResidueHours: Double? = null,
) {
    companion object {
        fun fromJson(json: JSONObject?): ExpirationsTotals? = json?.let {
            ExpirationsTotals(
                hoursExpiringWithinPayPeriods = it.nullableDoubleMap("hours_expiring_within_pay_periods"),
                expiredOrForfeitedThisLeaveYear = it.nullableDouble("expired_or_forfeited_this_leave_year"),
                earliestExpirationDate = it.nullableString("earliest_expiration_date"),
                paidOutThisLeaveYear = it.nullableDouble("paid_out_this_leave_year"),
                unavailableResidueHours = it.nullableDouble("unavailable_residue_hours"),
            )
        }
    }
}

data class ExpirationsResult(
    val year: Int,
    val rows: List<ExpiringLot>,
    /** Read-side warnings (legacy disabled travel, unusual stored dates). */
    val warnings: List<CoreWarning> = emptyList(),
    /** H-8/ACCT-006: the report totals (null in older responses). */
    val totals: ExpirationsTotals? = null,
) {
    companion object {
        fun fromJson(json: JSONObject): ExpirationsResult = ExpirationsResult(
            year = json.getInt("year"),
            rows = json.optJSONArray("rows")?.let { array ->
                (0 until array.length()).map { index -> ExpiringLot.fromJson(array.getJSONObject(index)) }
            } ?: emptyList(),
            warnings = json.warningList("warnings"),
            totals = ExpirationsTotals.fromJson(json.optJSONObject("totals")),
        )
    }
}

data class ParentalWindow(
    val sourceLeaveYear: Int?,
    /** The original grant's transaction id in its source year (never rendered). */
    val sourceTransactionId: String?,
    val earnedDate: String?,
    val earnedHours: Double?,
    val scheduledUsedHours: Double?,
    val remainingHours: Double?,
    val availableHours: Double?,
    val recordedUsedHours: Double?,
    val lastEligibleUsageDate: String?,
    val expirationEffectiveDate: String?,
    val expiredUnusedHours: Double?,
) {
    companion object {
        fun fromJson(json: JSONObject): ParentalWindow = ParentalWindow(
            sourceLeaveYear = json.nullableInt("source_leave_year"),
            sourceTransactionId = json.nullableString("source_transaction_id"),
            earnedDate = json.nullableString("earned_date"),
            earnedHours = json.nullableDouble("earned_hours"),
            scheduledUsedHours = json.nullableDouble("scheduled_used_hours"),
            remainingHours = json.nullableDouble("remaining_hours"),
            availableHours = json.nullableDouble("available_hours"),
            recordedUsedHours = json.nullableDouble("recorded_used_hours"),
            lastEligibleUsageDate = json.nullableString("last_eligible_usage_date"),
            expirationEffectiveDate = json.nullableString("expiration_effective_date"),
            expiredUnusedHours = json.nullableDouble("expired_unused_hours"),
        )
    }
}

/**
 * One FMLA contribution row from the core's report: a dated use event with
 * its window membership and confirmed-versus-planned status. Absent values
 * mean unknown evidence, never a verified zero.
 */
data class ParentalContribution(
    val transactionId: String?,
    val sourceLeaveYear: Int?,
    val date: String?,
    val hours: Double?,
    val category: String?,
    val physicalAbsence: Boolean?,
    val periodStart: String?,
    val derived: Boolean?,
    val status: String?,
    val confirmed: Boolean?,
) {
    companion object {
        fun fromJson(json: JSONObject): ParentalContribution = ParentalContribution(
            transactionId = json.nullableString("transaction_id"),
            sourceLeaveYear = json.nullableInt("source_leave_year"),
            date = json.nullableString("date"),
            hours = json.nullableDouble("hours"),
            category = json.nullableString("category"),
            physicalAbsence = json.nullableBoolean("physical_absence"),
            periodStart = json.nullableString("period_start"),
            derived = json.nullableBoolean("derived"),
            status = json.nullableString("status"),
            confirmed = json.nullableBoolean("confirmed"),
        )
    }
}

/**
 * One FMLA first-use period as the core reports it (confirmed or
 * provisional). Absent fields mean unknown evidence.
 */
data class ParentalPeriod(
    val startDate: String?,
    val lastEligibleUsageDate: String?,
    val expirationEffectiveDate: String?,
    val usedHours: Double?,
    val usedWeeks: Double?,
    val explicitUsedHours: Double?,
    val pplDerivedHours: Double?,
    val provisional: Boolean?,
    val historyVerified: Boolean?,
    val limitVerified: Boolean?,
) {
    companion object {
        fun fromJson(json: JSONObject): ParentalPeriod = ParentalPeriod(
            startDate = json.nullableString("start_date"),
            lastEligibleUsageDate = json.nullableString("last_eligible_usage_date"),
            expirationEffectiveDate = json.nullableString("expiration_effective_date"),
            usedHours = json.nullableDouble("used_hours"),
            usedWeeks = json.nullableDouble("used_weeks"),
            explicitUsedHours = json.nullableDouble("explicit_used_hours"),
            pplDerivedHours = json.nullableDouble("ppl_derived_hours"),
            provisional = json.nullableBoolean("provisional"),
            historyVerified = json.nullableBoolean("history_verified"),
            limitVerified = json.nullableBoolean("limit_verified"),
        )
    }
}

/**
 * One warning from the core's parental report (I43). [code] drives the
 * plain-language mapping on the parental details screen; [message] is the
 * core's own text, kept as the fallback for codes the app does not know.
 */
data class ParentalWarning(
    val code: String,
    val message: String,
)

data class ParentalResult(
    val year: Int,
    val pplAvailableHours: Double?,
    val pplUsableHours: Double?,
    val windows: List<ParentalWindow>,
    val fmlaRemainingHours: Double?,
    val physicalAbsenceHours: Double?,
    val derivedHours: Double?,
    /** The verified history status, exactly as the core reports it. */
    val coverage: String?,
    val historyStatus: String?,
    val historyCompleteFrom: String?,
    val scheduleStatus: String?,
    val confirmedPeriod: ParentalPeriod?,
    val contributions: List<ParentalContribution>,
    val scheduledContributions: List<ParentalContribution>,
    val warnings: List<ParentalWarning>,
) {
    companion object {
        fun fromJson(json: JSONObject): ParentalResult {
            val fmla = json.optJSONObject("fmla") ?: JSONObject()
            return ParentalResult(
                year = json.getInt("year"),
                pplAvailableHours = json.nullableDouble("ppl_available_hours"),
                pplUsableHours = json.nullableDouble("ppl_usable_hours"),
                windows = json.optJSONArray("windows")?.let { array ->
                    (0 until array.length()).map { index -> ParentalWindow.fromJson(array.getJSONObject(index)) }
                } ?: emptyList(),
                fmlaRemainingHours = fmla.nullableDouble("remaining_hours"),
                physicalAbsenceHours = fmla.nullableDouble("physical_absence_hours"),
                derivedHours = fmla.nullableDouble("derived_hours"),
                coverage = fmla.nullableString("coverage"),
                historyStatus = fmla.nullableString("history_status"),
                historyCompleteFrom = fmla.nullableString("history_complete_from"),
                scheduleStatus = fmla.nullableString("schedule_status"),
                confirmedPeriod = fmla.nullableObject("confirmed_period")?.let { ParentalPeriod.fromJson(it) },
                contributions = fmla.optJSONArray("contributions")?.let { array ->
                    (0 until array.length()).map { index ->
                        ParentalContribution.fromJson(array.getJSONObject(index))
                    }
                } ?: emptyList(),
                scheduledContributions = fmla.optJSONArray("scheduled_contributions")?.let { array ->
                    (0 until array.length()).map { index ->
                        ParentalContribution.fromJson(array.getJSONObject(index))
                    }
                } ?: emptyList(),
                warnings = json.optJSONArray("warnings")?.let { array ->
                    (0 until array.length()).map { index ->
                        val row = array.getJSONObject(index)
                        ParentalWarning(
                            code = row.optString("code", ""),
                            message = row.optString("message", ""),
                        )
                    }
                } ?: emptyList(),
            )
        }
    }
}

data class ReportsResult(
    val year: Int,
    val start: LocalDate,
    val end: LocalDate,
    val categories: Map<String, CategoryTotals>,
    val months: Map<String, MonthUsage>,
    val days: Map<String, DayUsage>,
    val totals: ReportTotals,
    val warnings: List<String>,
    /**
     * CORE-001: the one labeled Summary calculation shared with the desktop.
     * Empty when an older response carries no Summary rows: the Summary
     * screen then shows Unavailable, never a derived fallback with
     * different semantics.
     */
    val summaryRows: List<SummaryRow>,
) {
    companion object {
        fun fromJson(json: JSONObject): ReportsResult {
            val categories = mutableMapOf<String, CategoryTotals>()
            json.optJSONObject("categories")?.let { objectValue ->
                for (key in objectValue.keys()) {
                    categories[key] = CategoryTotals.fromJson(objectValue.getJSONObject(key))
                }
            }
            val months = mutableMapOf<String, MonthUsage>()
            json.optJSONObject("months")?.let { objectValue ->
                for (key in objectValue.keys()) {
                    months[key] = MonthUsage.fromJson(objectValue.getJSONObject(key))
                }
            }
            val days = mutableMapOf<String, DayUsage>()
            json.optJSONObject("days")?.let { objectValue ->
                for (key in objectValue.keys()) {
                    days[key] = DayUsage.fromJson(objectValue.getJSONObject(key))
                }
            }
            return ReportsResult(
                year = json.getInt("year"),
                start = LocalDate.parse(json.getString("start")),
                end = LocalDate.parse(json.getString("end")),
                categories = categories,
                months = months,
                days = days,
                totals = ReportTotals.fromJson(json.getJSONObject("totals")),
                summaryRows = json.optJSONArray("summary_rows")?.let { array ->
                    (0 until array.length()).map { index ->
                        SummaryRow.fromJson(array.getJSONObject(index))
                    }
                } ?: emptyList(),
                warnings = json.optJSONArray("warnings")?.let { array ->
                    (0 until array.length()).map { array.getString(it) }
                } ?: emptyList(),
            )
        }
    }
}

/**
 * CORE-001: one labeled Summary row (see `P/read_api.py::summary_rows`).
 * Hours stay raw from the shared core; D4 rounding happens only at
 * display. The inclusive basis dates are null when the counting window is
 * empty (a future selected year has no taken window; a closed year has no
 * scheduled window).
 */
data class SummaryRow(
    val key: String,
    val label: String,
    val hours: Double,
    val startDate: LocalDate?,
    val endDate: LocalDate?,
    val basis: String,
) {
    companion object {
        fun fromJson(json: JSONObject): SummaryRow = SummaryRow(
            key = json.optString("key", ""),
            label = json.optString("label", ""),
            hours = json.optDouble("hours", 0.0),
            // P01: nullableDate, never optString().takeIf. On Android's
            // org.json, optString coerces an explicit JSON null to the
            // string "null", so LocalDate.parse would throw on the valid
            // empty windows (a future year's taken row, a closed year's
            // scheduled row). null stays the wire representation.
            startDate = json.nullableDate("start_date"),
            endDate = json.nullableDate("end_date"),
            basis = json.optString("basis", ""),
        )
    }
}

data class MonthUsage(
    val used: Double,
) {
    companion object {
        fun fromJson(json: JSONObject): MonthUsage = MonthUsage(json.optDouble("used", 0.0))
    }
}

data class DayUsage(
    val used: Double,
) {
    companion object {
        fun fromJson(json: JSONObject): DayUsage = DayUsage(json.optDouble("used", 0.0))
    }
}

data class ReportTotals(
    val physicalAbsenceHours: Double,
    val overtimeHours: Double,
    val compHours: Double,
    val creditHours: Double,
) {
    companion object {
        fun fromJson(json: JSONObject): ReportTotals = ReportTotals(
            physicalAbsenceHours = json.optDouble("physical_absence_hours", 0.0),
            overtimeHours = json.optDouble("overtime_hours", 0.0),
            compHours = json.optDouble("comp_hours", 0.0),
            creditHours = json.optDouble("credit_hours", 0.0),
        )
    }
}

data class SeriesPoint(
    val date: LocalDate,
    val hours: Double,
) {
    companion object {
        fun fromJson(json: JSONObject): SeriesPoint = SeriesPoint(
            date = LocalDate.parse(json.getString("date")),
            hours = json.getDouble("hours"),
        )
    }
}

data class BalanceSeriesResult(
    val year: Int,
    val category: String,
    val points: List<SeriesPoint>,
) {
    companion object {
        fun fromJson(json: JSONObject): BalanceSeriesResult = BalanceSeriesResult(
            year = json.getInt("year"),
            category = json.getString("category"),
            points = json.optJSONArray("points")?.let { array ->
                (0 until array.length()).map { index -> SeriesPoint.fromJson(array.getJSONObject(index)) }
            } ?: emptyList(),
        )
    }
}

data class CumulativePoint(
    val date: LocalDate,
    val hours: Double,
    val category: String,
) {
    companion object {
        fun fromJson(json: JSONObject): CumulativePoint = CumulativePoint(
            date = LocalDate.parse(json.getString("date")),
            hours = json.getDouble("hours"),
            category = json.optString("category", ""),
        )
    }
}

data class CumulativeUsageResult(
    val year: Int,
    val categories: List<String>,
    val points: List<CumulativePoint>,
) {
    companion object {
        fun fromJson(json: JSONObject): CumulativeUsageResult = CumulativeUsageResult(
            year = json.getInt("year"),
            categories = json.optJSONArray("categories")?.let { array ->
                (0 until array.length()).map { array.getString(it) }
            } ?: emptyList(),
            points = json.optJSONArray("points")?.let { array ->
                (0 until array.length()).map { index -> CumulativePoint.fromJson(array.getJSONObject(index)) }
            } ?: emptyList(),
        )
    }
}

data class MonthPeriod(
    /** The pay period of the year number (1-26), absent in stores without it. */
    val number: Int?,
    val start: LocalDate,
    val end: LocalDate,
    val payday: LocalDate?,
    val earned: Map<String, Double>,
    val used: Map<String, Double>,
    val close: Map<String, Double>,
) {
    companion object {
        fun fromJson(json: JSONObject): MonthPeriod = MonthPeriod(
            number = json.nullableInt("number"),
            start = LocalDate.parse(json.getString("start")),
            end = LocalDate.parse(json.getString("end")),
            payday = json.optString("payday", "").takeIf { it.isNotBlank() }?.let(LocalDate::parse),
            earned = json.optJSONObject("earned")?.toDoubleMap() ?: emptyMap(),
            used = json.optJSONObject("used")?.toDoubleMap() ?: emptyMap(),
            close = json.optJSONObject("close")?.toDoubleMap() ?: emptyMap(),
        )
    }
}

data class MonthReportResult(
    val year: Int,
    val month: Int,
    val periods: List<MonthPeriod>,
    val today: Map<String, Double>,
) {
    companion object {
        fun fromJson(json: JSONObject): MonthReportResult = MonthReportResult(
            year = json.getInt("year"),
            month = json.getInt("month"),
            periods = json.optJSONArray("periods")?.let { array ->
                (0 until array.length()).map { index -> MonthPeriod.fromJson(array.getJSONObject(index)) }
            } ?: emptyList(),
            today = json.optJSONObject("today")?.toDoubleMap() ?: emptyMap(),
        )
    }
}

data class YearOverYearRow(
    val year: Int,
    val date: LocalDate,
    val hours: Double,
) {
    companion object {
        fun fromJson(json: JSONObject): YearOverYearRow = YearOverYearRow(
            year = json.getInt("year"),
            date = LocalDate.parse(json.getString("date")),
            hours = json.getDouble("hours"),
        )
    }
}

data class YearOverYearResult(
    val month: Int,
    val day: Int,
    val category: String,
    val rows: List<YearOverYearRow>,
) {
    companion object {
        fun fromJson(json: JSONObject): YearOverYearResult = YearOverYearResult(
            month = json.getInt("month"),
            day = json.getInt("day"),
            category = json.getString("category"),
            rows = json.optJSONArray("rows")?.let { array ->
                (0 until array.length()).map { index -> YearOverYearRow.fromJson(array.getJSONObject(index)) }
            } ?: emptyList(),
        )
    }
}

data class ValidationIssue(
    val code: String,
    val path: String,
    val message: String,
)

data class YearValidation(
    val year: Int,
    val ok: Boolean,
    val issues: List<ValidationIssue>,
)

data class ValidationResult(
    val years: List<YearValidation>,
) {
    companion object {
        fun fromJson(json: JSONObject): ValidationResult = ValidationResult(
            years = json.optJSONArray("years")?.let { array ->
                (0 until array.length()).map { index ->
                    val row = array.getJSONObject(index)
                    YearValidation(
                        year = row.getInt("year"),
                        ok = row.optBoolean("ok"),
                        issues = row.optJSONArray("issues")?.let { issueArray ->
                            (0 until issueArray.length()).map { issueIndex ->
                                val issue = issueArray.getJSONObject(issueIndex)
                                ValidationIssue(
                                    code = issue.optString("code"),
                                    path = issue.optString("path"),
                                    message = issue.optString("message"),
                                )
                            }
                        } ?: emptyList(),
                    )
                }
            } ?: emptyList(),
        )
    }
}

data class CategoryTotals(
    val earned: Double,
    val used: Double,
    val worked: Double,
    val net: Double,
) {
    companion object {
        fun fromJson(json: JSONObject): CategoryTotals = CategoryTotals(
            earned = json.optDouble("earned", 0.0),
            used = json.optDouble("used", 0.0),
            worked = json.optDouble("worked", 0.0),
            net = json.optDouble("net", 0.0),
        )

        /**
         * Build per-category totals from an activity object shaped
         * `{"earned": {…}, "used": {…}, "worked": {…}, "net": {…}}`.
         */
        fun fromActivityObject(json: JSONObject): Map<String, CategoryTotals> {
            val earned = json.optJSONObject("earned") ?: JSONObject()
            val used = json.optJSONObject("used") ?: JSONObject()
            val worked = json.optJSONObject("worked") ?: JSONObject()
            val net = json.optJSONObject("net") ?: JSONObject()
            val keys = (
                earned.keys().asSequence() +
                    used.keys().asSequence() +
                    worked.keys().asSequence() +
                    net.keys().asSequence()
                ).toSet()
            return keys.associateWith { category ->
                CategoryTotals(
                    earned = earned.optDouble(category, 0.0),
                    used = used.optDouble(category, 0.0),
                    worked = worked.optDouble(category, 0.0),
                    net = net.optDouble(category, 0.0),
                )
            }
        }
    }
}

data class MonthDay(
    val date: LocalDate,
    val inDisplayMonth: Boolean,
    val holidayName: String?,
    val isToday: Boolean,
    val isPayday: Boolean,
    val isPayPeriodEnd: Boolean,
    val entries: List<DayEntry>,
    val displayLines: List<String>,
) {
    companion object {
        fun fromJson(json: JSONObject): MonthDay = MonthDay(
            date = LocalDate.parse(json.getString("date")),
            inDisplayMonth = json.optBoolean("in_display_month"),
            holidayName = json.nullableString("holiday_name"),
            isToday = json.optBoolean("is_today"),
            isPayday = json.optBoolean("is_payday"),
            isPayPeriodEnd = json.optBoolean("is_pay_period_end"),
            entries = json.objectList("entries") { DayEntry.fromJson(it) },
            displayLines = json.stringList("display_lines"),
        )
    }
}

data class PeriodRow(
    val number: Int?,
    val start: LocalDate,
    val end: LocalDate,
    val payDate: LocalDate?,
    val touchesDisplayMonth: Boolean,
    val totals: Map<String, CategoryTotals>,
    /** An unknown capacity (e.g. conflicted PPL) parses as null, never a
     *  crash and never a guessed zero (H-8 round 5). */
    val endingBalances: Map<String, Double?>,
) {
    companion object {
        fun fromJson(json: JSONObject): PeriodRow = PeriodRow(
            number = json.nullableInt("number"),
            start = LocalDate.parse(json.getString("start")),
            end = LocalDate.parse(json.getString("end")),
            payDate = json.nullableDate("pay_date"),
            touchesDisplayMonth = json.optBoolean("touches_display_month"),
            totals = json.getJSONObject("totals").keys().asSequence()
                .map { key -> key to CategoryTotals.fromJson(json.getJSONObject("totals").getJSONObject(key)) }
                .toMap(),
            endingBalances = json.nullableDoubleValues("ending_balances") ?: emptyMap(),
        )
    }
}

data class MonthViewResult(
    val year: Int,
    val month: Int,
    val today: LocalDate,
    val monthStart: LocalDate,
    val monthEnd: LocalDate,
    val calendarStart: LocalDate,
    val calendarEnd: LocalDate,
    val days: List<MonthDay>,
    val payPeriods: List<PeriodRow>,
    val payDates: Set<LocalDate>,
    val payPeriodEndDates: Set<LocalDate>,
    val warnings: List<CoreWarning>,
    /**
     * The scheduled year-end forecast block (D4/ACCT-005), beside the
     * accrual-only `projected_balance` alias. Null in older responses means
     * unknown — never display the alias as the scheduled tile.
     */
    val scheduledYearEnd: ScheduledYearEndResult? = null,
) {
    companion object {
        fun fromJson(json: JSONObject): MonthViewResult = MonthViewResult(
            year = json.getInt("year"),
            month = json.getInt("month"),
            today = LocalDate.parse(json.getString("today")),
            monthStart = LocalDate.parse(json.getString("month_start")),
            monthEnd = LocalDate.parse(json.getString("month_end")),
            calendarStart = LocalDate.parse(json.getString("calendar_start")),
            calendarEnd = LocalDate.parse(json.getString("calendar_end")),
            days = json.objectList("days") { MonthDay.fromJson(it) },
            payPeriods = json.objectList("pay_periods") { PeriodRow.fromJson(it) },
            payDates = json.localDateSet("pay_dates"),
            payPeriodEndDates = json.localDateSet("pay_period_end_dates"),
            warnings = json.warningList("warnings"),
            scheduledYearEnd = json.nullableObject("scheduled_year_end")?.let {
                ScheduledYearEndResult.fromJson(it)
            },
        )
    }
}

data class PeriodInfo(
    val number: Int?,
    val startDate: LocalDate,
    val endDate: LocalDate,
    val payDate: LocalDate?,
    val accrualDate: LocalDate?,
) {
    companion object {
        fun fromJson(json: JSONObject): PeriodInfo = PeriodInfo(
            number = json.nullableInt("pay_period_number"),
            startDate = LocalDate.parse(json.getString("start_date")),
            endDate = LocalDate.parse(json.getString("end_date")),
            payDate = json.nullableDate("pay_date"),
            accrualDate = json.nullableDate("accrual_date"),
        )
    }
}

data class PayPeriodDetailResult(
    val year: Int,
    val date: LocalDate,
    val period: PeriodInfo?,
    val activity: Map<String, CategoryTotals>,
    /** An unknown capacity (e.g. conflicted PPL) parses as null, never a
     *  crash and never a guessed zero (H-8 round 5). */
    val endingBalances: Map<String, Double?>,
    val warnings: List<CoreWarning>,
    /**
     * H-8/ACCT-006: the per-category movement breakdown from the one replay.
     * Null in older responses means unknown - never guess `used` from it.
     * An explicitly present empty map means a verified no-movement period.
     */
    val movements: Map<String, CategoryMovements>? = null,
    /** The period opening balances from the same replay (additive; an
     *  unknown capacity parses as null, never a guessed zero). */
    val openingBalances: Map<String, Double?>? = null,
) {
    companion object {
        fun fromJson(json: JSONObject): PayPeriodDetailResult = PayPeriodDetailResult(
            year = json.getInt("year"),
            date = LocalDate.parse(json.getString("date")),
            period = json.nullableObject("pay_period")?.let { PeriodInfo.fromJson(it) },
            activity = CategoryTotals.fromActivityObject(json.optJSONObject("activity") ?: JSONObject()),
            endingBalances = json.nullableDoubleValues("ending_balances") ?: emptyMap(),
            warnings = json.warningList("warnings"),
            movements = json.nullableObject("activity")?.optJSONObject("movements")?.let {
                CategoryMovements.fromMap(it)
            },
            openingBalances = json.nullableDoubleValues("opening_balances"),
        )
    }
}

/**
 * H-8/ACCT-006: one category's movement breakdown for a day or period.
 * [earned], [used], [expired], [forfeited], [paidOut] and [availabilityOnly]
 * are magnitudes; [adjustment] is signed. [closing] is the ledger closing
 * (opening + earned + adjustment - used - expired - forfeited - paid out);
 * [availableClosing] subtracts the availability-only loss.
 */
data class CategoryMovements(
    val opening: Double?,
    val earned: Double?,
    val used: Double?,
    val expired: Double?,
    val forfeited: Double?,
    val paidOut: Double?,
    val adjustment: Double?,
    val availabilityOnly: Double?,
    val closing: Double?,
    val availableClosing: Double?,
    val tracking: Boolean = false,
    val rows: List<MovementRow> = emptyList(),
    val windows: List<PplWindowMovement> = emptyList(),
) {
    companion object {
        fun fromMap(json: JSONObject): Map<String, CategoryMovements> {
            val result = mutableMapOf<String, CategoryMovements>()
            for (key in json.keys()) {
                val value = json.optJSONObject(key) ?: continue
                result[key] = fromJson(value)
            }
            return result
        }

        fun fromJson(json: JSONObject): CategoryMovements = CategoryMovements(
            opening = json.nullableDouble("opening"),
            earned = json.nullableDouble("earned"),
            used = json.nullableDouble("used"),
            expired = json.nullableDouble("expired"),
            forfeited = json.nullableDouble("forfeited"),
            paidOut = json.nullableDouble("paid_out"),
            adjustment = json.nullableDouble("adjustment"),
            availabilityOnly = json.nullableDouble("availability_only"),
            closing = json.nullableDouble("closing"),
            availableClosing = json.nullableDouble("available_closing"),
            tracking = json.optBoolean("tracking", false),
            rows = json.objectList("rows") { MovementRow.fromJson(it) },
            windows = json.objectList("windows") { PplWindowMovement.fromJson(it) },
        )
    }
}

/**
 * One dated movement with its provenance. [hours] is signed; the origin
 * tells a recorded row apart from an accrual, a generated disposition, a
 * derived credit-cap reduction or an availability transition. A future row
 * carries the declared [basis] (`scheduled` or `forecast`), never settled
 * payroll.
 */
data class MovementRow(
    val date: String?,
    val kind: String?,
    val hours: Double?,
    val origin: String?,
    val transactionId: String?,
    val sourceLeaveYear: Int?,
    val status: String?,
    val scheduled: Boolean?,
    val basis: String?,
) {
    companion object {
        fun fromJson(json: JSONObject): MovementRow = MovementRow(
            date = json.nullableString("date"),
            kind = json.nullableString("kind"),
            hours = json.nullableDouble("hours"),
            origin = json.nullableString("origin"),
            transactionId = json.nullableString("transaction_id"),
            sourceLeaveYear = json.nullableInt("source_leave_year"),
            status = json.nullableString("status"),
            scheduled = json.nullableBoolean("scheduled"),
            basis = json.nullableString("basis"),
        )
    }
}

/** One PPL window's movements (H-8): overlapping windows are never summed. */
data class PplWindowMovement(
    val sourceLeaveYear: Int?,
    val transactionId: String?,
    val earnedDate: String?,
    val earned: Double?,
    val used: Double?,
    val expired: Double?,
    val remainingHours: Double?,
    val availableHours: Double?,
    val lastEligibleUsageDate: String?,
) {
    companion object {
        fun fromJson(json: JSONObject): PplWindowMovement = PplWindowMovement(
            sourceLeaveYear = json.nullableInt("source_leave_year"),
            transactionId = json.nullableString("transaction_id"),
            earnedDate = json.nullableString("earned_date"),
            earned = json.nullableDouble("earned"),
            used = json.nullableDouble("used"),
            expired = json.nullableDouble("expired"),
            remainingHours = json.nullableDouble("remaining_hours"),
            availableHours = json.nullableDouble("available_hours"),
            lastEligibleUsageDate = json.nullableString("last_eligible_usage_date"),
        )
    }
}

data class DayActivityResult(
    val year: Int,
    val date: LocalDate,
    val hasActivity: Boolean,
    val activity: Map<String, CategoryTotals>,
    /** H-8/ACCT-006: the dated movement breakdown (null = old response). */
    val movements: Map<String, CategoryMovements>? = null,
) {
    companion object {
        fun fromJson(json: JSONObject): DayActivityResult = DayActivityResult(
            year = json.getInt("year"),
            date = LocalDate.parse(json.getString("date")),
            hasActivity = json.optBoolean("has_activity"),
            activity = CategoryTotals.fromActivityObject(json.optJSONObject("activity") ?: JSONObject()),
            movements = json.optJSONObject("activity")?.optJSONObject("movements")?.let {
                CategoryMovements.fromMap(it)
            },
        )
    }
}

/**
 * A structured failure from the read path. [Read] carries the facade's own
 * machine-readable code (`INVALID_REQUEST`, `LEAVE_YEAR_NOT_FOUND`, …);
 * [Unexpected] is a local failure that the facade never reported (bad
 * envelope, bridge crash, unusable store).
 */
sealed class CoreError : Exception() {
    abstract val code: String
    abstract val field: String?

    class Read(
        override val code: String,
        override val field: String?,
        message: String,
    ) : CoreError() {
        override val message: String = message
    }

    class Unexpected(
        message: String,
        cause: Throwable? = null,
    ) : CoreError() {
        override val code: String = "UNEXPECTED"
        override val field: String? = null
        override val message: String = message
        init {
            if (cause != null) {
                initCause(cause)
            }
        }
    }

    companion object {
        const val LEAVE_YEAR_NOT_FOUND = "LEAVE_YEAR_NOT_FOUND"

        /** Parse the `error` object of a failed envelope (`ok: false`). */
        fun fromErrorObject(error: JSONObject): CoreError = Read(
            code = error.optString("code", "UNKNOWN"),
            field = error.nullableString("field"),
            message = error.optString("message", ""),
        )
    }
}

// Small org.json helpers shared by the parsing functions above.

private fun JSONObject.nullableString(key: String): String? = when {
    !has(key) || isNull(key) -> null
    else -> getString(key)
}

private fun JSONObject.nullableObject(key: String): JSONObject? = when {
    !has(key) || isNull(key) -> null
    else -> optJSONObject(key)
}

private fun JSONObject.nullableDouble(key: String): Double? = when {
    !has(key) || isNull(key) -> null
    else -> getDouble(key)
}

private fun JSONObject.nullableInt(key: String): Int? = when {
    !has(key) || isNull(key) -> null
    else -> getInt(key)
}

private fun JSONObject.nullableBoolean(key: String): Boolean? = when {
    !has(key) || isNull(key) -> null
    else -> getBoolean(key)
}

private fun JSONObject.nullableDate(key: String): LocalDate? = when {
    !has(key) || isNull(key) -> null
    else -> LocalDate.parse(getString(key))
}

internal fun JSONObject.stringList(key: String): List<String> {
    val array = optJSONArray(key) ?: return emptyList()
    return (0 until array.length()).map { array.getString(it) }
}

internal fun JSONObject.warningList(key: String): List<CoreWarning> {
    val array = optJSONArray(key) ?: return emptyList()
    return (0 until array.length()).map { index ->
        val element = array.opt(index)
        if (element is JSONObject) {
            CoreWarning(
                code = element.optString("code", ""),
                message = element.optString("message", ""),
            )
        } else {
            // Older responses may carry plain strings; keep them readable.
            CoreWarning(code = "", message = element?.toString() ?: "")
        }
    }
}

private fun JSONObject.localDateSet(key: String): Set<LocalDate> {
    val array = optJSONArray(key) ?: return emptySet()
    return (0 until array.length()).map { LocalDate.parse(array.getString(it)) }.toSet()
}

internal fun JSONObject.doubleMap(key: String): Map<String, Double> {
    val objectValue = optJSONObject(key) ?: return emptyMap()
    val result = mutableMapOf<String, Double>()
    for (entryKey in objectValue.keys()) {
        result[entryKey] = objectValue.getDouble(entryKey)
    }
    return result
}

/** Absent key means unknown (null); a present empty object is an empty map. */
private fun JSONObject.nullableDoubleMap(key: String): Map<String, Double>? = when {
    !has(key) || isNull(key) -> null
    else -> doubleMap(key)
}

/** A balances map whose entries may be JSON null (an unknown capacity):
 *  nulls are preserved as null, never a crash and never a guessed zero. */
private fun JSONObject.nullableDoubleValues(key: String): Map<String, Double?>? = when {
    !has(key) || isNull(key) -> null
    else -> {
        val objectValue = getJSONObject(key)
        val result = mutableMapOf<String, Double?>()
        for (entryKey in objectValue.keys()) {
            result[entryKey] = when {
                objectValue.isNull(entryKey) -> null
                else -> objectValue.getDouble(entryKey)
            }
        }
        result
    }
}

private fun JSONObject.toDoubleMap(): Map<String, Double> {
    val result = mutableMapOf<String, Double>()
    for (key in keys()) {
        result[key] = getDouble(key)
    }
    return result
}

internal inline fun <T> JSONObject.objectList(key: String, transform: (JSONObject) -> T): List<T> {
    val array = optJSONArray(key) ?: return emptyList()
    return (0 until array.length()).map { transform(array.getJSONObject(it)) }
}

/**
 * Row 8 8B: the `report_result` bridge envelope. [result] stays a raw
 * [JSONObject] so the field language of the typed results is single-sourced
 * in `report_data`; the UI reads it field-by-field.
 */
data class ReportResultEnvelope(
    val family: String,
    val profile: String,
    val rendererVersion: String,
    val assetsVersion: String,
    val result: JSONObject,
    val request: JSONObject,
) {
    companion object {
        fun fromJson(json: JSONObject): ReportResultEnvelope = ReportResultEnvelope(
            family = json.getString("family"),
            profile = json.getString("profile"),
            rendererVersion = json.getString("renderer_version"),
            assetsVersion = json.getString("assets_version"),
            result = json.getJSONObject("result"),
            request = json.getJSONObject("request"),
        )
    }
}

/**
 * Row 8 8C: the `render_artifact` bridge envelope - the shared renderer's
 * exact bytes plus their SHA-256 and length. [name], when present, is the
 * artifact's standard attachment name from the shared library (issue #16:
 * the Calendar PDF's dated `[YYYY-MM-DD] Use or Lose Monthly Leave
 * Calendar.pdf`); absent for formats without a named standard.
 *
 * [regions] is the issue #221 combined seam: the image-space hit regions of
 * the exact draw that produced [bytes] (`png_with_hit_regions`). Null means
 * the response carried no regions key (an older payload), never an implicit
 * empty list; a present empty array parses as an empty list, and a present
 * but malformed array fails decoding instead of silently becoming empty.
 */
data class RenderedArtifact(
    val bytes: ByteArray,
    val sha256: String,
    val size: Long,
    val name: String? = null,
    val regions: List<HitRegion>? = null,
) {
    companion object {
        fun fromJson(json: JSONObject): RenderedArtifact = RenderedArtifact(
            bytes = Base64.getDecoder().decode(json.getString("bytes")),
            sha256 = json.getString("sha256"),
            size = json.getLong("size"),
            name = json.optString("name").takeIf { json.has("name") && !json.isNull("name") },
            regions = when {
                !json.has("regions") || json.isNull("regions") -> null
                else -> json.getJSONArray("regions").let { array ->
                    (0 until array.length()).map { index -> HitRegion.fromJson(array.getJSONObject(index)) }
                }
            },
        )
    }

    override fun equals(other: Any?): Boolean =
        other is RenderedArtifact && sha256 == other.sha256 && size == other.size &&
            bytes.contentEquals(other.bytes) && regions == other.regions

    override fun hashCode(): Int = sha256.hashCode()
}

/**
 * One image-space hit region (Row 8 hit-region seam). [key] is the row/date/
 * point identity from the typed result (e.g. `date=2026-01-13`,
 * `period_end=2026-01-24`, `year=2024`). The rectangle is in the PNG's own
 * coordinate space (top-left origin, y increasing downward) — identical to the
 * space the `render_artifact` "png" bytes use — so the consumer inverts only
 * its display transform and never recomputes hit geometry or report values.
 */
data class HitRegion(
    val key: String,
    val x0: Int,
    val y0: Int,
    val x1: Int,
    val y1: Int,
) {
    companion object {
        fun fromJson(json: JSONObject): HitRegion = HitRegion(
            key = json.getString("key"),
            x0 = json.getInt("x0"),
            y0 = json.getInt("y0"),
            x1 = json.getInt("x1"),
            y1 = json.getInt("y1"),
        )
    }
}

/**
 * Row 8 hit-region seam: the `render_artifact` "png_hit_regions" envelope.
 * [regions] is the full, ordered list of interactive elements for the rendered
 * image; non-interactive families (month) return an empty list.
 */
data class RenderedHitRegions(
    val regions: List<HitRegion>,
) {
    companion object {
        fun fromJson(json: JSONObject): RenderedHitRegions = RenderedHitRegions(
            regions = json.optJSONArray("regions")?.let { array ->
                (0 until array.length()).map { index -> HitRegion.fromJson(array.getJSONObject(index)) }
            } ?: emptyList(),
        )
    }
}
