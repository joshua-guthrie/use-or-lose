package com.westmouthbay.useorlose.calendar

import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File

/**
 * Issue #75: the `calendar_summary_categories` persistence contract —
 * first-launch init, reconcile-on-load (drop unknown keys, de-duplicate,
 * append missing defaults in default order), round-trips and idempotence.
 * Runs on the host JVM against a temporary file, outside any store.
 */
class DisplayPrefsStoreTest {

    private lateinit var dir: File

    @Before
    fun setUp() {
        dir = File.createTempFile("useorlose-prefs", ".d").apply {
            delete()
            mkdirs()
        }
    }

    @After
    fun tearDown() {
        dir.deleteRecursively()
    }

    private fun store(): DisplayPrefsStore = DisplayPrefsStore(File(dir, "useorlose_prefs.json"))

    @Test
    fun missingFileWritesTheDefaultOrderOnFirstLoad() {
        val store = store()
        val settings = store.load()
        assertEquals(
            CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES,
            settings.summaryCategories,
        )
        val file = File(dir, "useorlose_prefs.json")
        assertTrue("first load must persist the default order", file.exists())
        val root = JSONObject(file.readText(Charsets.UTF_8))
        val stored = checkNotNull(root.optJSONArray(DisplayPrefsStore.KEY_SUMMARY_CATEGORIES))
        assertEquals(19, stored.length())
        assertEquals("annual", stored.getString(0))
    }

    @Test
    fun saveRoundTripsTheOrderWithTheOtherFields() {
        val store = store()
        val order = listOf("holiday", "annual", "sick", "comp", "credit") +
            CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES
                .filter { it !in setOf("holiday", "annual", "sick", "comp", "credit") }
        val settings = CalendarDisplaySettings(
            showHolidays = false,
            showPaydays = false,
            weekStart = java.time.DayOfWeek.MONDAY,
            summaryCategories = order,
        )
        store.save(settings)
        val loaded = store.load()
        assertEquals(order, loaded.summaryCategories)
        assertFalse(loaded.showHolidays)
        assertFalse(loaded.showPaydays)
        assertEquals(java.time.DayOfWeek.MONDAY, loaded.weekStart)
    }

    @Test
    fun reconcileKeepsSavedOrderDropsUnknownAndDuplicates() {
        val store = store()
        val file = File(dir, "useorlose_prefs.json")
        file.writeText(
            JSONObject()
                .put(
                    DisplayPrefsStore.KEY_SUMMARY_CATEGORIES,
                    org.json.JSONArray(
                        listOf("holiday", "bogus_key", "annual", "holiday", "removed_category"),
                    ),
                )
                .toString(),
            Charsets.UTF_8,
        )
        val loaded = store.load()
        assertEquals("holiday", loaded.summaryCategories[0])
        assertEquals("annual", loaded.summaryCategories[1])
        assertFalse("unknown keys must be dropped", "bogus_key" in loaded.summaryCategories)
        assertFalse("removed keys must be dropped", "removed_category" in loaded.summaryCategories)
        assertEquals(1, loaded.summaryCategories.count { it == "holiday" })
    }

    @Test
    fun reconcileAppendsMissingDefaultsInDefaultOrder() {
        val store = store()
        val file = File(dir, "useorlose_prefs.json")
        file.writeText(
            JSONObject()
                .put(
                    DisplayPrefsStore.KEY_SUMMARY_CATEGORIES,
                    org.json.JSONArray(listOf("travel_comp", "sick")),
                )
                .toString(),
            Charsets.UTF_8,
        )
        val loaded = store.load()
        val defaults = CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES
        assertEquals(defaults.size, loaded.summaryCategories.size)
        assertEquals(listOf("travel_comp", "sick"), loaded.summaryCategories.take(2))
        assertEquals(
            defaults.filter { it !in setOf("travel_comp", "sick") },
            loaded.summaryCategories.drop(2),
        )
    }

    @Test
    fun reconcileIsIdempotentOnTheSecondLoad() {
        val store = store()
        val file = File(dir, "useorlose_prefs.json")
        file.writeText(
            JSONObject()
                .put(
                    DisplayPrefsStore.KEY_SUMMARY_CATEGORIES,
                    org.json.JSONArray(listOf("court", "annual", "court")),
                )
                .toString(),
            Charsets.UTF_8,
        )
        val first = store.load()
        val bytesAfterFirst = file.readBytes()
        val second = store.load()
        assertEquals(first.summaryCategories, second.summaryCategories)
        assertTrue(
            "a second load of an already-reconciled file must not rewrite it",
            file.readBytes().contentEquals(bytesAfterFirst),
        )
    }

    @Test
    fun reconcileKeepsUnrelatedPreferenceKeys() {
        val store = store()
        val file = File(dir, "useorlose_prefs.json")
        file.writeText(
            JSONObject()
                .put("show_holidays", false)
                .put(
                    DisplayPrefsStore.KEY_SUMMARY_CATEGORIES,
                    org.json.JSONArray(listOf("sick")),
                )
                .toString(),
            Charsets.UTF_8,
        )
        val loaded = store.load()
        assertFalse(loaded.showHolidays)
        assertEquals(CalendarDisplaySettings.DEFAULT_SUMMARY_CATEGORIES.size, loaded.summaryCategories.size)
    }
}
