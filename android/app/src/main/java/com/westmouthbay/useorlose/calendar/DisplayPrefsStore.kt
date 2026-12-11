package com.westmouthbay.useorlose.calendar

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.DayOfWeek

/**
 * The local presentation preferences (I18 D3): the calendar display
 * choices, the expiration-reminder thresholds and (issue #75) the calendar
 * summary categories, persisted in app-private storage OUTSIDE the canonical
 * store. The [File]-based constructor exists so the JVM unit tests can run
 * against a temporary file.
 */
class DisplayPrefsStore(private val file: File) {

    constructor(context: Context) : this(File(context.filesDir, "useorlose_prefs.json"))

    fun load(): CalendarDisplaySettings {
        val settings = CalendarDisplaySettings()
        val text = runCatching { file.readText(Charsets.UTF_8) }.getOrNull()
        val root = text?.let { runCatching { JSONObject(it) }.getOrNull() }
        val base = if (root == null) {
            settings
        } else {
            settings.copy(
                showHolidays = root.optBoolean("show_holidays", settings.showHolidays),
                showPaydays = root.optBoolean("show_paydays", settings.showPaydays),
                showPayPeriodEnds = root.optBoolean("show_pay_period_ends", settings.showPayPeriodEnds),
                showAccruals = root.optBoolean("show_accruals", settings.showAccruals),
                weekStart = root.optString("week_start").let { raw ->
                    runCatching { DayOfWeek.valueOf(raw) }.getOrDefault(settings.weekStart)
                },
            )
        }
        return base.copy(summaryCategories = loadSummaryCategories(root))
    }

    /**
     * Issue #75: reads and reconciles `calendar_summary_categories`.
     * A missing key writes the default order (first-launch init). Every load
     * reconciles (idempotent): saved keys keep their saved order, unknown
     * keys are dropped, repeats are de-duplicated, and any default-order key
     * that is missing is appended in default order. The reconciled list is
     * persisted so a future update that adds or removes a category settles
     * cleanly behind the user's existing order.
     */
    private fun loadSummaryCategories(root: JSONObject?): List<String> {
        val defaults = CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES
        val saved = root?.optJSONArray(KEY_SUMMARY_CATEGORIES)
        val reconciled = if (saved == null) {
            defaults
        } else {
            val kept = mutableListOf<String>()
            val seen = mutableSetOf<String>()
            for (index in 0 until saved.length()) {
                val key = saved.optString(index)
                if (!seen.add(key)) continue
                if (key in defaults) kept += key
            }
            defaults.filterTo(kept) { it !in seen }
            kept
        }
        write { it.put(KEY_SUMMARY_CATEGORIES, JSONArray(reconciled)) }
        return reconciled
    }

    fun loadReminderThresholds(): List<Int> {
        val text = runCatching { file.readText(Charsets.UTF_8) }.getOrNull() ?: return defaultThresholds
        val root = runCatching { JSONObject(text) }.getOrNull() ?: return defaultThresholds
        val array = root.optJSONArray("reminder_thresholds") ?: return defaultThresholds
        val values = (0 until array.length()).map { array.getInt(it) }
        return if (values.isEmpty()) defaultThresholds else values
    }

    /** The last date the urgent-lot reminder was shown (once per day). */
    fun lastReminderShown(): String? {
        val text = runCatching { file.readText(Charsets.UTF_8) }.getOrNull() ?: return null
        val root = runCatching { JSONObject(text) }.getOrNull() ?: return null
        return root.optString("reminder_shown_on", "").takeIf { it.isNotBlank() }
    }

    fun markReminderShown(date: String) {
        write { root -> root.put("reminder_shown_on", date) }
    }

    fun save(settings: CalendarDisplaySettings) {
        write { root ->
            root.put("show_holidays", settings.showHolidays)
            root.put("show_paydays", settings.showPaydays)
            root.put("show_pay_period_ends", settings.showPayPeriodEnds)
            root.put("show_accruals", settings.showAccruals)
            root.put("week_start", settings.weekStart.name)
            root.put(KEY_SUMMARY_CATEGORIES, JSONArray(settings.summaryCategories))
        }
    }

    fun saveReminderThresholds(thresholds: List<Int>) {
        write { root ->
            val array = org.json.JSONArray()
            thresholds.forEach { array.put(it) }
            root.put("reminder_thresholds", array)
        }
    }

    private fun write(block: (JSONObject) -> Unit) {
        val root = runCatching { JSONObject(file.readText(Charsets.UTF_8)) }
            .getOrDefault(JSONObject())
        block(root)
        file.writeText(root.toString(), Charsets.UTF_8)
    }

    companion object {
        val defaultThresholds: List<Int> = listOf(1, 3)

        /** Issue #75: the display-preference JSON key for the summary order. */
        const val KEY_SUMMARY_CATEGORIES = "calendar_summary_categories"
    }
}