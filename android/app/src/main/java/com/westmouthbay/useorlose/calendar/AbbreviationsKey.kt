package com.westmouthbay.useorlose.calendar

import android.content.Context
import com.westmouthbay.useorlose.R

/**
 * Issue #135: the Abbreviations Key content. Every row is derived from the
 * same code surfaces the Calendar screen renders from, so the key cannot
 * drift from the screen:
 *
 *  * the category pool is [CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES]
 *    — the same 19-key list that fills the balance card's summary slots;
 *  * the card column and the meaning column come from
 *    [BalancePresentation.shortLabel] / [BalancePresentation.fullLabel]
 *    (the `cat_*_short` / `cat_*_full` resources);
 *  * the day-tile codes come from the bridge's `category_labels` operation,
 *    which returns the exact `report_labels.CATEGORY_LABELS` table the core
 *    uses to write the tile lines;
 *  * the day-tile column is null for the categories the Calendar page
 *    hides (issue #61, [BalancePresentation.isHiddenOnCalendarPage]) —
 *    the same predicate that filters the tiles themselves;
 *  * the marker rows reuse the four glyph composables from
 *    [CalendarDateMarkers] and the `day_event_*` spoken labels.
 *
 * The row builders are pure functions over label callbacks so JVM tests can
 * pin them without a Context or the bridge.
 */
object AbbreviationsKey {

    /** One leave-entry row: the grid tile code, the card label and the meaning. */
    data class EntryRow(
        val category: String,
        /** The tile code, or null when the Calendar page never shows it. */
        val tileCode: String?,
        val cardLabel: String,
        val meaning: String,
    )

    /** One day-marker row: the glyph kind the grid draws plus its meaning. */
    data class MarkerRow(
        val kind: MarkerKind,
        val meaning: String,
    )

    /** One extra short form shown on the Calendar page ("+N", "h"). */
    data class ShortFormRow(
        val code: String,
        val meaning: String,
    )

    /** The tile overflow line the grid draws for days with 4+ entries. */
    const val OVERFLOW_CODE = "+N"

    /** The hours abbreviation the full-width day list shows ("2.00 h used"). */
    const val HOURS_CODE = "h"

    fun entryRows(
        categoryPool: List<String>,
        tileCodes: Map<String, String>?,
        shortLabel: (String) -> String,
        fullLabel: (String) -> String,
    ): List<EntryRow> = categoryPool.map { category ->
        EntryRow(
            category = category,
            tileCode = tileCodes?.get(category)
                ?.takeUnless { BalancePresentation.isHiddenOnCalendarPage(category) },
            cardLabel = shortLabel(category),
            meaning = fullLabel(category),
        )
    }

    fun markerRows(context: Context): List<MarkerRow> = listOf(
        MarkerRow(MarkerKind.HOLIDAY, context.getString(R.string.day_event_holiday)),
        MarkerRow(MarkerKind.PAYDAY, context.getString(R.string.day_event_payday)),
        MarkerRow(MarkerKind.PERIOD_END, context.getString(R.string.day_event_period_end)),
        MarkerRow(MarkerKind.YEAR_END, context.getString(R.string.day_event_year_end)),
    )

    fun shortFormRows(context: Context): List<ShortFormRow> = listOf(
        ShortFormRow(OVERFLOW_CODE, context.getString(R.string.abbreviations_key_overflow_meaning)),
        ShortFormRow(HOURS_CODE, context.getString(R.string.abbreviations_key_hours_meaning)),
    )
}
