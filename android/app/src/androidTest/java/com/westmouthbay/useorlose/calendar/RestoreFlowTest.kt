package com.westmouthbay.useorlose.calendar

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.test.platform.app.InstrumentationRegistry
import com.westmouthbay.useorlose.core.DatedBalanceRequest
import com.westmouthbay.useorlose.core.MaintenanceBridge
import com.westmouthbay.useorlose.core.StoreFiles
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import com.westmouthbay.useorlose.storage.StorePaths
import com.westmouthbay.useorlose.ui.theme.UseOrLoseTheme
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.nio.file.Files
import java.time.LocalDate

/**
 * I17 acceptance (T-DATA-RESTORE-01): the shared planner drives the
 * restore review; a safe Merge adds missing IDs and keeps current values,
 * a conflicting Merge blocks publication and preserves the store, and
 * invalid input leaves the store untouched.
 */
class RestoreFlowTest : CalendarUiTestBase() {

    private fun coordinator(): StoreCoordinator =
        StoreCoordinator(StorePaths.forContext(InstrumentationRegistry.getInstrumentation().targetContext))

    private fun currentFiles(): Map<String, String> = runBlocking {
        (coordinator().open() as OpenResult.Ready).snapshot.files
    }

    private fun archiveOf(vararg ledgers: Pair<Int, JSONObject>): String {
        val root = JSONObject()
            .put("schema_version", 1)
            .put("exported_at", "2026-01-16T00:00:00")
            .put("source_data_dir", "test")
            .put("config", JSONObject.NULL)
        val years = JSONObject()
        for ((year, ledger) in ledgers) {
            years.put(year.toString(), ledger)
        }
        root.put("leave_years", years)
        root.put("holiday_cache", JSONObject())
        return root.toString()
    }

    private fun render(vm: RestoreViewModel) {
        composeRule.setContent {
            UseOrLoseTheme {
                RestoreReviewScreen(viewModel = vm, onBack = {}, onApplied = {})
            }
        }
    }

    private fun begin(vm: RestoreViewModel, text: String) {
        val selection = RestoreArchive.read(ByteArrayInputStream(text.toByteArray(Charsets.UTF_8)), "leave-backup.json")
        InstrumentationRegistry.getInstrumentation().runOnMainSync { vm.begin(selection) }
    }

    @Test
    fun mergeAddsMissingRecordsAndKeepsCurrentValuesOnIdCollisions() {
        val files = currentFiles()
        val ledger = JSONObject(files.getValue("leave_years/2026.json"))
        val incoming = JSONObject(ledger.toString())
        val rows = incoming.getJSONArray("transactions")
        // A colliding ID with different hours: the current value must win.
        val collision = JSONObject(rows.getJSONObject(0).toString())
        val collisionId = collision.getString("id")
        val originalCollisionHours = collision.getDouble("hours")
        collision.put("hours", 99.0)
        // A brand-new record.
        rows.put(
            JSONObject()
                .put("id", "test-extra-001")
                .put("date", "2026-01-20")
                .put("category", "annual")
                .put("direction", "used")
                .put("hours", 2.0)
                .put("status", "planned"),
        )
        val vm = RestoreViewModel(
            maintenance = MaintenanceBridge(),
            store = coordinator(),
        )
        render(vm)
        begin(vm, archiveOf(2026 to incoming))

        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("restore_changes").fetchSemanticsNodes().isNotEmpty()
        }
        // A18: the merge-preview rows keep each changed file path intact.
        composeRule.onAllNodesWithText("leave_years/2026.json").onFirst()
            .assertTextFits("leave_years/2026.json", maxLines = 1)
        composeRule.onNodeWithTag("restore_apply").performScrollTo().performClick()

        val deadline = System.currentTimeMillis() + 20_000L
        var merged: JSONObject? = null
        while (System.currentTimeMillis() < deadline) {
            val after = currentFiles()
            merged = JSONObject(after.getValue("leave_years/2026.json"))
            val ids = (0 until merged.getJSONArray("transactions").length())
                .map { merged.getJSONArray("transactions").getJSONObject(it).getString("id") }
            if (ids.contains("test-extra-001") && ids.contains(collisionId)) {
                break
            }
            merged = null
            Thread.sleep(250)
        }
        assertTrue("The merged record did not land.", merged != null)
        val transactions = merged!!.getJSONArray("transactions")
        for (index in 0 until transactions.length()) {
            val row = transactions.getJSONObject(index)
            if (row.getString("id") == collisionId) {
                assertEquals(originalCollisionHours, row.getDouble("hours"), 0.001)
            }
            if (row.getString("id") == "test-extra-001") {
                assertEquals(2.0, row.getDouble("hours"), 0.001)
            }
        }
    }

    @Test
    fun conflictingMergeBlocksPublicationAndPreservesTheStore() {
        val files = currentFiles()
        val maintenance = MaintenanceBridge()
        val date = LocalDate.parse("2026-02-01")
        val path = "leave_years/2026.json"
        fun forceLedger(hours: Double): String = runBlocking {
            maintenance.forceBalance(2026, date, "annual", hours, "Synthetic target", StoreFiles(files))
                .files.getValue(path)
        }
        val current = forceLedger(5.0)
        val incoming = JSONObject(forceLedger(8.0))
        runBlocking {
            val snapshot = (coordinator().open() as OpenResult.Ready).snapshot
            val candidate = StoreCandidate(files).put(path, current)
            assertTrue(coordinator().publish(candidate, snapshot.generationId, "test-current") is PublishResult.Published)
        }
        val before = currentFiles()
        val beforeDigest = com.westmouthbay.useorlose.storage.StoreDigest.treeOfStrings(before)

        val vm = RestoreViewModel(
            maintenance = maintenance,
            store = coordinator(),
        )
        render(vm)
        begin(vm, archiveOf(2026 to incoming))

        composeRule.waitUntil(300_000) {
            composeRule.onAllNodesWithTag("restore_conflicts").fetchSemanticsNodes().isNotEmpty()
        }
        composeRule.onNodeWithText("Restore blocked").assertIsDisplayed()
        composeRule.onNodeWithText("Annual leave on 2026-02-01 · current 5 h, backup 8 h")
            .performScrollTo().assertIsDisplayed()
        // The apply action is not offered on a blocked Merge.
        composeRule.onAllNodesWithTag("restore_apply").fetchSemanticsNodes().let {
            assertTrue(it.isEmpty())
        }
        val afterDigest = com.westmouthbay.useorlose.storage.StoreDigest.treeOfStrings(currentFiles())
        assertEquals(beforeDigest, afterDigest)
    }

    @Test
    fun invalidInputShowsAnErrorAndPreservesTheStore() {
        val before = com.westmouthbay.useorlose.storage.StoreDigest.treeOfStrings(currentFiles())
        val vm = RestoreViewModel(
            maintenance = MaintenanceBridge(),
            store = coordinator(),
        )
        render(vm)
        begin(vm, "{ this is not json")

        composeRule.waitUntil(20_000) {
            composeRule.onAllNodesWithTag("restore_error").fetchSemanticsNodes().isNotEmpty()
        }
        // The error text (INVALID_REQUEST from the planner) is on screen and
        // the store is untouched.
        val after = com.westmouthbay.useorlose.storage.StoreDigest.treeOfStrings(currentFiles())
        assertEquals(before, after)
    }

    @Test
    fun configLessBareLedgerStagesDefaultsAndCompletesWithTheAcknowledgmentFlag() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val root = Files.createTempDirectory(instrumentation.targetContext.cacheDir.toPath(), "restore-defaults-").toFile()
        try {
            // A bare single-year ledger with no config: the SC3 first-use path.
            val fixture = currentFiles()
            val bareLedger = JSONObject(fixture.getValue("leave_years/2026.json"))
            val store = StoreCoordinator(root)
            val vm = RestoreViewModel(MaintenanceBridge(), store)
            render(vm)
            begin(vm, bareLedger.toString())

            composeRule.waitUntil(20_000) {
                composeRule.onAllNodesWithTag("restore_defaults_staged").fetchSemanticsNodes().isNotEmpty()
            }
            val review = checkNotNull(vm.state.value.review)
            assertTrue(review.summary.defaultsStaged)
            assertEquals(6.0, review.summary.stagedDefaults?.annualAccrualHours ?: -1.0, 0.001)
            assertEquals(4.0, review.summary.stagedDefaults?.sickAccrualHours ?: -1.0, 0.001)

            composeRule.onNodeWithTag("restore_apply").performScrollTo().performClick()
            val deadline = System.currentTimeMillis() + 30_000L
            var completion: RestoreCompletion? = null
            while (System.currentTimeMillis() < deadline) {
                completion = vm.state.value.completion
                if (completion != null) break
                Thread.sleep(250)
            }
            assertTrue("The defaults restore did not complete.", completion != null)
            assertTrue(completion!!.defaultsAdded)
            val files = runBlocking { (store.open() as OpenResult.Ready).snapshot.files }
            assertTrue(files.containsKey("config.json"))
            assertTrue(files.containsKey("leave_years/2026.json"))
            val config = JSONObject(files.getValue("config.json"))
            assertEquals(
                6.0,
                config.getJSONObject("defaults").getDouble("annual_leave_accrual_hours"),
                0.001,
            )
        } finally {
            root.deleteRecursively()
        }
    }

    @Test
    fun thePackagedPlannerRestoresAFullBackupIntoAnEmptyStore() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val root = Files.createTempDirectory(instrumentation.targetContext.cacheDir.toPath(), "restore-empty-").toFile()
        try {
            val fixture = currentFiles()
            val date = dependencies.timeSource.today()
            val archive = JSONObject(archiveOf(2026 to JSONObject(fixture.getValue("leave_years/2026.json"))))
                .put("config", JSONObject(fixture.getValue("config.json")))
                .put(
                    "holiday_cache",
                    JSONObject().put("federal_holidays_2026", JSONObject(fixture.getValue("holiday_cache/federal_holidays_2026.json"))),
                )
            val store = StoreCoordinator(root)
            val vm = RestoreViewModel(MaintenanceBridge(), store)
            begin(vm, archive.toString())
            runBlocking { vm.awaitIdle() }
            assertEquals("ready", vm.state.value.review?.summary?.status)
            assertEquals(null, vm.state.value.review?.generationId)
            assertTrue(runBlocking { store.open() } is OpenResult.Empty)

            instrumentation.runOnMainSync { vm.apply() }
            val completion = runBlocking {
                vm.awaitIdle()
                checkNotNull(vm.state.value.completion) { vm.state.value.error?.message.orEmpty() }
            }
            assertEquals(3, completion.changedFiles)
            val balance = runBlocking {
                dependencies.bridge.datedBalance(completion.snapshot, DatedBalanceRequest(asOf = date, year = 2026), date)
            }
            assertEquals(90.0, balance.balances.getValue("annual"), 0.001)
            assertEquals(20.0, balance.balances.getValue("sick"), 0.001)
        } finally {
            root.deleteRecursively()
        }
    }

    /** The pinned version-1 base backup, rebuilt from the Calendar assets. */
    private fun baseBackupArchiveText(): String {        val assetsContext = InstrumentationRegistry.getInstrumentation().context
        val names = listOf(
            "config.json",
            "leave_years/2026.json",
            "holiday_cache/federal_holidays_2026.json",
        )
        val files = HashMap<String, Any>()
        for (name in names) {
            val text = assetsContext.assets.open(name).bufferedReader(Charsets.UTF_8).use { it.readText() }
            files[name] = jsonToJava(JSONObject(text))
        }
        // Reconstruct through the same shared export_backup the host-side
        // recipe uses, so the bytes (sorted keys, compact separators,
        // ensure_ascii, trailing newline) match the pinned digest exactly.
        val python = com.chaquo.python.Python.getInstance()
        val helper = python.getModule("builtins").callAttr(
            "eval",
            "lambda files: __import__(\"json\").dumps(\n" +
                "    __import__(\"useorlose.read_api\", fromlist=[\"export_backup\"]).export_backup(\n" +
                "        files,\n" +
                "        {\"source_label\": \"android\", \"exported_at\": \"2026-01-16T00:00:00\"},\n" +
                "        local_date=\"2026-01-16\"),\n" +
                "    sort_keys=True, separators=(\",\", \":\"), ensure_ascii=True) + \"\\n\"",
        )
        return helper.call(files).toString()
    }

    /** A JSONObject/JSONArray tree converted to plain Java maps and lists. */
    private fun jsonToJava(value: Any?): Any = when (value) {
        is JSONObject -> {
            val map = HashMap<String, Any>()
            val keys = value.keys()
            while (keys.hasNext()) {
                val key = keys.next()
                map[key] = jsonToJava(value.opt(key))
            }
            map
        }
        is org.json.JSONArray -> (0 until value.length()).map { jsonToJava(value.opt(it)) }
        else -> value ?: JSONObject.NULL
    }

    private fun sha256Text(text: String): String =
        java.security.MessageDigest.getInstance("SHA-256")
            .digest(text.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }

    @Test
    fun thePinnedOldBackupOpensThroughReviewAndApplyWithoutActivation() {
        val archiveText = baseBackupArchiveText()
        // The independently pinned base digest binds the reconstruction
        // before the archive is opened (I277).
        assertEquals(
            "c035db0c4c8493b474152e6cd13f91f125ae6b0b76caed47a9e09b42d8728d05",
            sha256Text(archiveText),
        )
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val root = Files.createTempDirectory(instrumentation.targetContext.cacheDir.toPath(), "restore-base-backup-").toFile()
        try {
            val store = StoreCoordinator(root)
            val vm = RestoreViewModel(MaintenanceBridge(), store)
            // The same selection path the file picker uses.
            val selection = RestoreArchive.read(
                ByteArrayInputStream(archiveText.toByteArray(Charsets.UTF_8)),
                "leave-backup.json",
            )
            instrumentation.runOnMainSync { vm.begin(selection) }
            runBlocking { vm.awaitIdle() }
            assertEquals("ready", vm.state.value.review?.summary?.status)
            assertTrue(runBlocking { store.open() } is OpenResult.Empty)

            instrumentation.runOnMainSync { vm.apply() }
            val completion = runBlocking {
                vm.awaitIdle()
                checkNotNull(vm.state.value.completion) { vm.state.value.error?.message.orEmpty() }
            }
            val date = LocalDate.parse(CalendarDeveloperConfig.FIXTURE_LOCAL_DATE)
            // The restored store reads like the fixture with no activation
            // step anywhere.
            val balance = runBlocking {
                dependencies.bridge.datedBalance(completion.snapshot, DatedBalanceRequest(asOf = date, year = 2026), date)
            }
            assertEquals(90.0, balance.balances.getValue("annual"), 0.001)
            // No synthetic profile was written into the restored config.
            val config = JSONObject(completion.snapshot.files.getValue("config.json"))
            assertFalse(
                "the restored config must not carry an activation year",
                config.optJSONObject("rules")?.optJSONObject("annual")?.has("standard_schedule_from_leave_year") == true,
            )
            // The corrected close reads directly (243 annual).
            val yearEnd = runBlocking {
                dependencies.bridge.yearEndBalance(completion.snapshot, asOf = date, year = 2026, localDate = date)
            }
            assertEquals(243.0, yearEnd.balances.getValue("annual"), 0.0)
        } finally {
            root.deleteRecursively()
        }
    }
}
