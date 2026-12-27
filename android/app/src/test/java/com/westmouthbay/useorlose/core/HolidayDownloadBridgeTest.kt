package com.westmouthbay.useorlose.core

import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.BufferedReader
import java.io.File
import java.io.InputStreamReader
import java.io.OutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.atomic.AtomicBoolean

/**
 * The I102/I116 bridge wire against the real packaged-source Python bridge:
 * the download-holidays operation runs through the isolated host transport
 * while a tiny local HTTP server (plain sockets, no extra modules) stands
 * in for the OPM feed, so the shared sanitize/bounded download path and
 * the cache payloads are exercised end to end without the public network.
 * I116 pins the current-leave-year contract: only the leave year containing
 * the request's today date is downloaded.
 * I220 pins the canonical shared parser (useorlose.opm_ics): the bundle
 * must decode the same rows the desktop cache writes, with no icalendar or
 * desktop holidays package on the host path.
 */
class HolidayDownloadBridgeTest {

    private var serverSocket: ServerSocket? = null
    private var thread: Thread? = null
    private var servedText: String = ""
    private var port: Int = 0

    private val icsFixture: String = listOf(
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//test//",
        "BEGIN:VEVENT",
        "DTSTART;VALUE=DATE:20260101",
        "SUMMARY:New Year's Day",
        "DESCRIPTION:Notes:\\nA folded description that continues on the ",
        " next line to exercise unfolding\\, escapes and the summary.",
        "END:VEVENT",
        "BEGIN:VEVENT",
        "DTSTART;VALUE=DATE:20260119",
        "SUMMARY:Birthday of Martin Luther King\\, Jr.",
        "END:VEVENT",
        "BEGIN:VEVENT",
        "DTSTART;VALUE=DATE:20270101",
        "SUMMARY:New Year's Day",
        "END:VEVENT",
        "END:VCALENDAR",
    ).joinToString("\r\n") + "\r\n"

    @Before
    fun setUp() {
        servedText = icsFixture
        serverSocket = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
        port = serverSocket!!.localPort
        val running = AtomicBoolean(true)
        thread = Thread {
            while (running.get()) {
                val socket = try {
                    serverSocket?.accept()
                } catch (_: Exception) {
                    null
                } ?: continue
                try {
                    serve(socket)
                } catch (_: Exception) {
                    // One bad request never stops the fixture server.
                }
            }
        }.apply { isDaemon = true; start() }
    }

    @After
    fun tearDown() {
        runCatching { serverSocket?.close() }
        thread?.interrupt()
    }

    private fun serve(socket: Socket) {
        socket.use { connection ->
            val reader = BufferedReader(InputStreamReader(connection.getInputStream(), Charsets.ISO_8859_1))
            while (reader.readLine()?.isNotEmpty() == true) {
                // Read the request head; only one request per connection.
            }
            val bytes = servedText.toByteArray(Charsets.UTF_8)
            val output: OutputStream = connection.getOutputStream()
            output.write(
                ("HTTP/1.1 200 OK\r\n" +
                    "Content-Type: text/calendar\r\n" +
                    "Content-Length: ${bytes.size}\r\n" +
                    "Connection: close\r\n" +
                    "\r\n").toByteArray(Charsets.ISO_8859_1),
            )
            output.write(bytes)
            output.flush()
        }
    }

    private fun fixtureRoot(): File =
        listOf(File("qa/fixtures/calendar-2026"), File("../qa/fixtures/calendar-2026"))
            .firstOrNull { it.isDirectory } ?: error("Calendar fixture not found")

    private fun files(icsUrl: String, withLeaveYear: Boolean = true, withFutureYear: Boolean = false): Map<String, String> {
        val config = JSONObject(File(fixtureRoot(), "config.json").readText(Charsets.UTF_8))
            .put("holidays", JSONObject().put("ics_url", icsUrl))
        val files = mutableMapOf("config.json" to config.toString())
        if (withLeaveYear) {
            files["leave_years/2026.json"] = File(fixtureRoot(), "leave_years/2026.json").readText(Charsets.UTF_8)
        }
        if (withFutureYear) {
            // A stored future leave year that must NOT be downloaded (I116):
            // only the leave year containing today is.
            files["leave_years/2028.json"] = JSONObject()
                .put("leave_year_start", "2028-01-10")
                .put("leave_year_end", "2029-01-08")
                .toString()
        }
        return files
    }

    private fun bridge(): MaintenanceBridge = MaintenanceBridge { payload ->
        Row06HostBridge.call("maintenance", JSONObject(payload)).toString()
    }

    @Test
    fun downloadsOpmHolidaysForTheCurrentLeaveYearsCalendarYears() = runBlocking {
        // Today sits inside the stored 2026 leave year (2026-01-11..2027-01-09),
        // which spans two calendar years, so both its calendar-year files are
        // staged.
        val snapshot = com.westmouthbay.useorlose.storage.StorageSnapshot("gen", files("http://127.0.0.1:$port/x.ics"))
        val result = bridge().downloadHolidays(snapshot, java.time.LocalDate.parse("2026-06-15"))

        assertEquals(setOf("holiday_cache/federal_holidays_2026.json", "holiday_cache/federal_holidays_2027.json"), result.files.keys)
        val twentySix = JSONObject(result.files.getValue("holiday_cache/federal_holidays_2026.json"))
        assertEquals(2026, twentySix.getInt("year"))
        assertEquals("opm_ics", twentySix.getString("source"))
        assertEquals(1, twentySix.getInt("schema_version"))
        val rows = twentySix.getJSONArray("holidays")
        assertEquals(2, rows.length())
        val first = rows.getJSONObject(0)
        assertEquals("New Year's Day", first.getString("name"))
        assertEquals("2026-01-01", first.getString("observed_date"))
        assertEquals("2026-01-01", first.getString("actual_date"))
        assertEquals("2026-01-01", first.getString("display_date"))
        assertEquals("H", first.getString("code"))
        assertEquals("opm_ics", first.getString("source"))
        assertTrue(first.isNull("short_name"))
        assertFalse(first.getBoolean("manual_override"))
        assertEquals(
            "Notes:\nA folded description that continues on the next line " +
                "to exercise unfolding, escapes and the summary.",
            first.getString("description"),
        )
        val second = rows.getJSONObject(1)
        assertEquals("Birthday of Martin Luther King, Jr.", second.getString("name"))
        assertTrue(second.isNull("description"))

        val twentySeven = JSONObject(result.files.getValue("holiday_cache/federal_holidays_2027.json"))
        assertEquals(2027, twentySeven.getInt("year"))
        assertEquals(1, twentySeven.getJSONArray("holidays").length())

        val preview = result.preview
        assertEquals("download_holidays", preview.getString("kind"))
        assertEquals(2026, preview.getInt("leave_year"))
        val years = (0 until preview.getJSONArray("years").length()).map { preview.getJSONArray("years").getInt(it) }
        assertEquals(listOf(2026, 2027), years)
        assertEquals(2, preview.getJSONObject("counts").getInt("2026"))
        assertEquals(1, preview.getJSONObject("counts").getInt("2027"))
    }

    @Test
    fun utcDateTimeEventIsIncludedLikeTheDesktopParser() = runBlocking {
        // DTSTART with a trailing Z is the one form the old Android-only
        // parser skipped; the shared canonical parser keeps it (I220).
        servedText = listOf(
            "BEGIN:VCALENDAR",
            "BEGIN:VEVENT",
            "DTSTART:20260119T010000Z",
            "SUMMARY:Birthday of Martin Luther King\\, Jr.",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "DTSTART;VALUE=DATE:20270101",
            "SUMMARY:New Year's Day",
            "END:VEVENT",
            "END:VCALENDAR",
        ).joinToString("\r\n")
        val snapshot = com.westmouthbay.useorlose.storage.StorageSnapshot("gen", files("http://127.0.0.1:$port/x.ics"))
        val result = bridge().downloadHolidays(snapshot, java.time.LocalDate.parse("2026-06-15"))

        val twentySix = JSONObject(result.files.getValue("holiday_cache/federal_holidays_2026.json"))
        val rows = twentySix.getJSONArray("holidays")
        assertEquals(1, rows.length())
        val row = rows.getJSONObject(0)
        assertEquals("Birthday of Martin Luther King, Jr.", row.getString("name"))
        assertEquals("2026-01-19", row.getString("observed_date"))
        assertEquals("2026-01-19", row.getString("actual_date"))
        assertEquals("2026-01-19", row.getString("display_date"))
        assertEquals("H", row.getString("code"))
        assertTrue(row.isNull("short_name"))
    }

    @Test
    fun skipsStoredLeaveYearsThatDoNotContainToday() = runBlocking {
        // The store also holds a 2028 leave year and the feed has a 2028
        // holiday, but today is inside 2026, so only 2026's calendar years
        // are staged (I116).
        servedText = servedText.replace(
            "END:VCALENDAR",
            "BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20280704\r\nSUMMARY:Independence Day\r\nEND:VEVENT\r\nEND:VCALENDAR",
        )
        val snapshot = com.westmouthbay.useorlose.storage.StorageSnapshot(
            "gen",
            files("http://127.0.0.1:$port/x.ics", withFutureYear = true),
        )
        val result = bridge().downloadHolidays(snapshot, java.time.LocalDate.parse("2026-06-15"))

        assertEquals(setOf("holiday_cache/federal_holidays_2026.json", "holiday_cache/federal_holidays_2027.json"), result.files.keys)
        val preview = result.preview
        assertEquals(2026, preview.getInt("leave_year"))
        assertFalse(preview.getJSONObject("counts").has("2028"))
    }

    @Test
    fun todayOutsideEveryStoredLeaveYearIsRefused() = runBlocking {
        val snapshot = com.westmouthbay.useorlose.storage.StorageSnapshot(
            "gen",
            files("http://127.0.0.1:$port/x.ics", withFutureYear = true),
        )
        val error = runCatching { bridge().downloadHolidays(snapshot, java.time.LocalDate.parse("2025-06-15")) }
            .exceptionOrNull()
        assertTrue(error is CoreError.Read)
        assertEquals("NO_CURRENT_LEAVE_YEAR", (error as CoreError.Read).code)
    }

    @Test
    fun missingTodayIsRefused() = runBlocking {
        val snapshot = com.westmouthbay.useorlose.storage.StorageSnapshot("gen", files("http://127.0.0.1:$port/x.ics"))
        val payload = JSONObject()
            .put("operation", "download_holidays")
            .put("files", com.westmouthbay.useorlose.core.StoreFiles(snapshot.files).toJson())
        val envelope = Row06HostBridge.call("maintenance", payload)
        assertFalse(envelope.getBoolean("ok"))
        assertEquals("INVALID_REQUEST", envelope.getJSONObject("error").getString("code"))
    }

    @Test
    fun downloadFailureKeepsTheCliErrorCode() = runBlocking {
        // Port 1 is never bound on the test host.
        val snapshot = com.westmouthbay.useorlose.storage.StorageSnapshot("gen", files("http://127.0.0.1:1/x.ics"))
        val error = runCatching { bridge().downloadHolidays(snapshot, java.time.LocalDate.parse("2026-06-15")) }
            .exceptionOrNull()
        assertTrue(error is CoreError.Read)
        assertEquals("HOLIDAY_DOWNLOAD_FAILED", (error as CoreError.Read).code)
    }

    @Test
    fun missingFeedYearIsRefused() = runBlocking {
        servedText = listOf(
            "BEGIN:VCALENDAR",
            "BEGIN:VEVENT",
            "DTSTART;VALUE=DATE:20260101",
            "SUMMARY:New Year's Day",
            "END:VEVENT",
            "END:VCALENDAR",
        ).joinToString("\r\n")
        val snapshot = com.westmouthbay.useorlose.storage.StorageSnapshot("gen", files("http://127.0.0.1:$port/x.ics"))
        val error = runCatching { bridge().downloadHolidays(snapshot, java.time.LocalDate.parse("2026-06-15")) }
            .exceptionOrNull()
        assertTrue(error is CoreError.Read)
        assertEquals("NO_HOLIDAYS", (error as CoreError.Read).code)
    }

    @Test
    fun storeWithoutLeaveYearsIsRefused() = runBlocking {
        val snapshot = com.westmouthbay.useorlose.storage.StorageSnapshot(
            "gen",
            files("http://127.0.0.1:$port/x.ics", withLeaveYear = false),
        )
        val error = runCatching { bridge().downloadHolidays(snapshot, java.time.LocalDate.parse("2026-06-15")) }
            .exceptionOrNull()
        assertTrue(error is CoreError.Read)
        assertEquals("NO_LEAVE_YEARS", (error as CoreError.Read).code)
    }
}
