package com.westmouthbay.useorlose.calendar

import android.content.Context
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.DayEntry
import com.westmouthbay.useorlose.core.ParentalSummary

/**
 * Pure presentation helpers for balance values, category labels, the card
 * preview and the full list. I05-03 owns the hidden-count hint, the
 * capacity-based preview and the PPL/FMLA rows; the label maps landed with
 * I05-02.
 */
object BalancePresentation {

    /** Desktop category order for the balance panel (annual and sick first). */
    val CATEGORY_ORDER = listOf(
        "annual", "sick", "comp", "credit", "travel_comp", "time_off_award",
        "restored_annual", "religious_comp", "ppl", "fmla",
    )

    sealed interface BalanceValue {
        data class Hours(val value: Double) : BalanceValue
        data object Unavailable : BalanceValue
    }

    /**
     * The leave categories the Calendar page never shows (issue #61).
     * Holiday and admin leave stay tracked everywhere else — the day
     * route, the Balances screen, history and reports — but they are not
     * part of the use-or-lose summary on the calendar page.
     */
    // Issue #61 kept holiday and admin off the Calendar page. Issue #143
    // corrects that for holiday: the grid shows holiday leave like any
    // other entry; only admin stays hidden. The summaries (balance card,
    // balances list) have their own logic and are not part of this set.
    val CALENDAR_HIDDEN_CATEGORIES = setOf("admin")

    /** True when a category stays off the Calendar page grid (issue #61/#143). */
    fun isHiddenOnCalendarPage(category: String): Boolean =
        category in CALENDAR_HIDDEN_CATEGORIES

    data class BalanceRow(val category: String, val value: BalanceValue)

    /**
     * Issue #75: the Calendar card's four-slot value for one configured
     * category. Balance-tracked keys read the dated balances; `ppl` and
     * `fmla` read the parental summary; every other key (the
     * usage-tracking categories) has no balance data and always shows
     * zero. The card never renders [BalanceValue.Unavailable] — a
     * configured category with no reported value shows 0.00 h.
     */
    fun summaryValue(
        key: String,
        balances: Map<String, Double>,
        parental: ParentalSummary?,
    ): BalanceValue = when (key) {
        in SUMMARY_BALANCE_KEYS -> BalanceValue.Hours(balances[key] ?: 0.0)
        "ppl" -> BalanceValue.Hours(parental?.pplAvailableHours ?: 0.0)
        "fmla" -> BalanceValue.Hours(parental?.fmlaRemainingHours ?: 0.0)
        else -> BalanceValue.Hours(0.0)
    }

    /** The balance-tracked categories that the summary card reads directly. */
    private val SUMMARY_BALANCE_KEYS = setOf(
        "annual", "sick", "credit", "comp", "travel_comp",
        "restored_annual", "time_off_award", "religious_comp",
    )

    /**
     * The rows shown for a dated result: annual and sick are always reported
     * (even at zero); other supported categories appear when nonzero; PPL and
     * FMLA remaining come from the parental summary and stay when reported
     * (an exhausted grant keeps its zero, a missing value is Unavailable);
     * remaining nonzero categories follow in stable key order.
     */
    fun visibleBalances(
        balances: Map<String, Double>,
        parental: ParentalSummary?,
    ): List<BalanceRow> {
        val rows = mutableListOf<BalanceRow>()
        for (key in CATEGORY_ORDER) {
            if (key == "ppl" || key == "fmla") {
                continue
            }
            val value = balances[key] ?: continue
            if (key != "annual" && key != "sick" && value == 0.0) {
                continue
            }
            rows += BalanceRow(key, BalanceValue.Hours(value))
        }
        if (parental != null) {
            rows += BalanceRow(
                "ppl",
                parental.pplAvailableHours?.let { BalanceValue.Hours(it) }
                    ?: BalanceValue.Unavailable,
            )
            rows += BalanceRow(
                "fmla",
                parental.fmlaRemainingHours?.let { BalanceValue.Hours(it) }
                    ?: BalanceValue.Unavailable,
            )
        }
        for (key in balances.keys.filter { it !in CATEGORY_ORDER }.sorted()) {
            val value = balances[key] ?: continue
            if (value != 0.0) {
                rows += BalanceRow(key, BalanceValue.Hours(value))
            }
        }
        return rows
    }

    /**
     * The preview columns for the balance card: four columns at the
     * reference width and text scale (two rows of four), two columns on
     * narrow screens or large text, matching the mockup boards.
     */
    fun previewColumns(maxWidth: Dp, fontScale: Float): Int =
        if (maxWidth >= 320.dp && fontScale < 1.3f) 4 else 2

    /** The card preview rows and how many reported balances stay hidden. */
    fun preview(rows: List<BalanceRow>, columns: Int): Pair<List<BalanceRow>, Int> {
        val visibleCount = columns * 2
        val preview = rows.take(visibleCount)
        return preview to (rows.size - preview.size).coerceAtLeast(0)
    }

    fun valueText(context: Context, value: BalanceValue): String = when (value) {
        is BalanceValue.Hours -> context.getString(R.string.hours_value, formatHours(value.value))
        BalanceValue.Unavailable -> context.getString(R.string.unavailable)
    }

    fun shortLabel(context: Context, category: String): String {
        val res = when (category) {
            "annual" -> R.string.cat_annual_short
            "sick" -> R.string.cat_sick_short
            "comp" -> R.string.cat_comp_short
            "credit" -> R.string.cat_credit_short
            "travel_comp" -> R.string.cat_travel_comp_short
            "time_off_award" -> R.string.cat_time_off_award_short
            "restored_annual" -> R.string.cat_restored_annual_short
            "religious_comp" -> R.string.cat_religious_comp_short
            "ppl" -> R.string.cat_ppl_short
            "fmla" -> R.string.cat_fmla_short
            // Issue #75: pinned short labels for the usage-tracking
            // categories so the card never falls back to title-cased keys
            // ("lwop" would render "Lwop").
            "overtime" -> R.string.cat_overtime_short
            "admin" -> R.string.cat_admin_short
            "lwop" -> R.string.cat_lwop_short
            "military" -> R.string.cat_military_short
            "court" -> R.string.cat_court_short
            "excused" -> R.string.cat_excused_short
            "holiday" -> R.string.cat_holiday_short
            "flex" -> R.string.cat_flex_short
            "other" -> R.string.cat_other_short
            else -> 0
        }
        if (res != 0) return context.getString(res)
        return fallbackLabel(category)
    }

    fun fullLabel(context: Context, category: String): String {
        val res = when (category) {
            "annual" -> R.string.cat_annual_full
            "sick" -> R.string.cat_sick_full
            "comp" -> R.string.cat_comp_full
            "credit" -> R.string.cat_credit_full
            "travel_comp" -> R.string.cat_travel_comp_full
            "time_off_award" -> R.string.cat_time_off_award_full
            "restored_annual" -> R.string.cat_restored_annual_full
            "religious_comp" -> R.string.cat_religious_comp_full
            "ppl" -> R.string.cat_ppl_full
            "fmla" -> R.string.cat_fmla_full
            "overtime" -> R.string.cat_overtime_full
            "admin" -> R.string.cat_admin_full
            "lwop" -> R.string.cat_lwop_full
            "military" -> R.string.cat_military_full
            "court" -> R.string.cat_court_full
            "excused" -> R.string.cat_excused_full
            "holiday" -> R.string.cat_holiday_full
            "flex" -> R.string.cat_flex_full
            "other" -> R.string.cat_other_full
            else -> 0
        }
        return if (res != 0) context.getString(res) else fallbackLabel(category)
    }

    private fun fallbackLabel(category: String): String =
        category.split('_').joinToString(" ") { part ->
            part.replaceFirstChar { it.uppercase() }
        }

    /**
     * Issue #75: the nine short labels the brief pins, pending their
     * strings.xml entries (see [shortLabel]). Kept as a plain map so the
     * card and day surfaces never fall back to title-cased keys.
     */
    /** The full direction label for the editor ("Use", "Earn", "Worked"). */
    fun directionLabel(context: Context, direction: String): String = when (direction) {
        "used" -> context.getString(R.string.direction_use)
        "earned" -> context.getString(R.string.direction_earn)
        "worked" -> context.getString(R.string.direction_worked)
        "paid_out" -> context.getString(R.string.direction_paid_out)
        "adjusted" -> context.getString(R.string.direction_adjusted)
        "starting_balance" -> context.getString(R.string.direction_starting_balance)
        "expired" -> context.getString(R.string.direction_expired)
        "forfeited" -> context.getString(R.string.direction_forfeited)
        else -> direction
    }

    /** The human-readable status label ("approved" → "Approved"). */
    fun statusLabel(context: Context, status: String): String = when (status) {
        "approved" -> context.getString(R.string.status_approved)
        "planned" -> context.getString(R.string.status_planned)
        "reconciled" -> context.getString(R.string.status_reconciled)
        "voided" -> context.getString(R.string.status_voided)
        "denied" -> context.getString(R.string.status_denied)
        "cancelled" -> context.getString(R.string.status_cancelled)
        else -> status
    }

    /** Two decimal places on every surface (owner directive, issue #26). */
    fun formatHours(hours: Double): String {
        // Non-finite doubles have no decimal quantity to round; keep the
        // historical %f shape for them (JSON payloads never carry them).
        if (hours.isNaN() || hours.isInfinite()) {
            return String.format(java.util.Locale.US, "%.2f", hours)
        }
        // D4 (#183): round to the nearest hundredth with ties away from
        // zero. BigDecimal.valueOf goes through the shortest decimal
        // string of the Double, so 1.005 (which the binary Double stores
        // slightly below) still rounds to "1.01" like the Python surfaces.
        // A value that rounds to zero is displayed as positive zero.
        val rounded = java.math.BigDecimal.valueOf(hours)
            .setScale(2, java.math.RoundingMode.HALF_UP)
        val normalized = if (rounded.signum() == 0) rounded.abs() else rounded
        return normalized.toPlainString()
    }

    /** "A -2.00" → "A −2.00", matching the two-decimal grid lines. */
    fun formatDisplayLine(line: String): String =
        line.replace("-", "\u2212")

    /** The trailing "label +/−hours" shape of a core grid line. */
    private val DAY_TILE_LINE = Regex("""^(.+?)[ ]*([+−])(\d+(?:\.\d+)?)$""")

    /**
     * The calendar day-tile form of a grid line. The core sends two
     * decimal places ("Cr +1.50"); the day tile trims insignificant
     * trailing zeros so the longer two- and three-letter abbreviations and
     * their hours fit in one cell line instead of being clipped
     * ("Cr +1.5", "A \u22128"). The value is first rounded to hundredths
     * with ties away from zero (D4, issue #183) - the tile never rounds to
     * tenths, so "Cr +1.25" stays "Cr +1.25" and "Cr +1.125" becomes
     * "Cr +1.13". Negative values keep the typographic minus from
     * [formatDisplayLine]; every other surface keeps the two-decimal form.
     * Lines that are not in the signed-hours shape pass through unchanged.
     */
    fun formatDayTileLine(line: String): String {
        val normalized = formatDisplayLine(line)
        val match = DAY_TILE_LINE.matchEntire(normalized) ?: return normalized
        val (label, sign, digits) = match.destructured
        val hours = try {
            // The core string is the exact original decimal representation,
            // so parse it as a BigDecimal instead of a binary Double.
            java.math.BigDecimal(digits)
                .setScale(2, java.math.RoundingMode.HALF_UP)
                .stripTrailingZeros()
        } catch (_: NumberFormatException) {
            return normalized
        }
        val zero = if (hours.signum() == 0) hours.abs() else hours
        val text = zero.toPlainString()
        // A magnitude that rounds to zero is positive zero, matching the
        // shared signed formatter: the tile never displays "-0".
        val displaySign = if (text == "0") "+" else sign
        return "$label $displaySign$text"
    }

    /** The day-route value for one entry: "2 h used", "6 h earned". */
    fun entryValueText(context: Context, entry: DayEntry): String = when (entry.direction) {
        "earned" -> context.getString(R.string.hours_earned, formatHours(entry.hours))
        "used" -> context.getString(R.string.hours_used, formatHours(entry.hours))
        else -> context.getString(
            R.string.hours_direction,
            formatHours(entry.hours),
            entry.direction ?: "",
        )
    }
}
