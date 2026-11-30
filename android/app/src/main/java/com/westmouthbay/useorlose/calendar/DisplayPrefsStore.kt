package com.westmouthbay.useorlose.calendar

import android.content.Context
import org.json.JSONObject
import java.io.File
import java.time.DayOfWeek

/**
 * The local presentation preferences (I18 D3): the calendar display
 * choices and the expiration-reminder thresholds, persisted in
 * app-private storage OUTSIDE the canonical store.
 */
class DisplayPrefsStore(private val context: Context) {

    private val file: File
        get() = File(context.filesDir, "useorlose_prefs.json")

    fun load(): CalendarDisplaySettings {
        val settings = CalendarDisplaySettings()
        val text = runCatching { file.readText(Charsets.UTF_8) }.getOrNull() ?: return settings
        val root = runCatching { JSONObject(text) }.getOrNull() ?: return settings
        return settings.copy(
            showHolidays = root.optBoolean("show_holidays", settings.showHolidays),
            showPaydays = root.optBoolean("show_paydays", settings.showPaydays),
            showPayPeriodEnds = root.optBoolean("show_pay_period_ends", settings.showPayPeriodEnds),
            showAccruals = root.optBoolean("show_accruals", settings.showAccruals),
            weekStart = root.optString("week_start").let { raw ->
                runCatching { DayOfWeek.valueOf(raw) }.getOrDefault(settings.weekStart)
            },
        )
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
    }
}
