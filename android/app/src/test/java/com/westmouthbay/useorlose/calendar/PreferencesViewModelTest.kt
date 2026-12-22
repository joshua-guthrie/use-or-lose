package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.AccountingSettingsRead
import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.MaintenanceResult
import com.westmouthbay.useorlose.core.StoreFiles
import com.westmouthbay.useorlose.core.TimeSource
import com.westmouthbay.useorlose.storage.OpenResult
import com.westmouthbay.useorlose.storage.PublishResult
import com.westmouthbay.useorlose.storage.StoreCandidate
import com.westmouthbay.useorlose.storage.StoreCoordinator
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.time.LocalDate

/**
 * The 6B preferences state machine: view loading, explicit intents, preview
 * through the shared planner contract, one config-only publish, and the
 * stale/cancel guarantees, against a disposable I04 store.
 */
class PreferencesViewModelTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private val today = LocalDate.parse("2026-10-01")

    private fun baseConfig(): JSONObject = JSONObject(
        """
        {"schema_version":1,
         "rules":{"annual":{"carryover_limit_hours":300},"sick":{},"credit":{},
                  "comp":{"expires":true,"allow_extension":true},
                  "travel_comp":{"expires":true,"allow_extension":true},
                  "restored_annual":{"expires":true,"allow_extension":true},
                  "time_off_award":{"expires":false,"allow_extension":true},
                  "fmla":{}},
         "defaults":{"normal_workdays":["mon","tue","wed","thu","fri"],
                     "workday_start":"07:00","workday_end":"15:30",
                     "lunch_start":"11:30","lunch_end":"12:00",
                     "time_increment_hours":0.25,
                     "annual_leave_accrual_hours":6.0,"sick_leave_accrual_hours":4.0}}
        """
    )

    private fun viewJson(config: JSONObject): JSONObject {
        val rules = config.getJSONObject("rules")
        val defaults = config.getJSONObject("defaults")
        fun entry(value: Any?, origin: String) = JSONObject().put("value", value).put("origin", origin)
        val annual = rules.getJSONObject("annual")
        val fields = JSONObject()
        fields.put(
            "rules.annual.carryover_limit_hours",
            if (annual.has("carryover_limit_hours")) entry(annual.getDouble("carryover_limit_hours"), "override")
            else entry(240.0, "default"),
        )
        fields.put(
            "rules.sick.carryover_limit_hours",
            if (rules.getJSONObject("sick").has("carryover_limit_hours"))
                entry(rules.getJSONObject("sick").get("carryover_limit_hours"), "override") else entry(JSONObject.NULL, "default"),
        )
        fields.put("rules.credit.max_carryover_hours", entry(24, "default"))
        fields.put("rules.comp.expires", entry(rules.getJSONObject("comp").optBoolean("expires", true), "default"))
        fields.put("rules.travel_comp.expires", entry(true, "default"))
        fields.put("rules.restored_annual.expires", entry(true, "default"))
        fields.put("rules.time_off_award.expires", entry(false, "default"))
        fields.put("rules.comp.allow_extension", entry(true, "default"))
        fields.put("rules.travel_comp.allow_extension", entry(true, "default"))
        fields.put("rules.restored_annual.allow_extension", entry(true, "default"))
        fields.put("rules.time_off_award.allow_extension", entry(true, "default"))
        fields.put("defaults.normal_workdays", entry(defaults.getJSONArray("normal_workdays"), "default"))
        fields.put("defaults.workday_start", entry(defaults.getString("workday_start"), "default"))
        fields.put("defaults.workday_end", entry(defaults.getString("workday_end"), "default"))
        fields.put("defaults.lunch_start", entry(defaults.getString("lunch_start"), "default"))
        fields.put("defaults.lunch_end", entry(defaults.getString("lunch_end"), "default"))
        fields.put("defaults.time_increment_hours", entry(defaults.getDouble("time_increment_hours"), "default"))
        fields.put("defaults.annual_leave_accrual_hours", entry(defaults.getDouble("annual_leave_accrual_hours"), "default"))
        fields.put("defaults.sick_leave_accrual_hours", entry(defaults.getDouble("sick_leave_accrual_hours"), "default"))
        fields.put(
            "rules.fmla.history_complete_from",
            if (rules.getJSONObject("fmla").has("history_complete_from"))
                entry(rules.getJSONObject("fmla").getString("history_complete_from"), "override")
            else entry(JSONObject.NULL, "default"),
        )
        fields.put(
            "rules.annual.standard_schedule_from_leave_year",
            if (annual.has("standard_schedule_from_leave_year"))
                entry(annual.getInt("standard_schedule_from_leave_year"), "override")
            else entry(JSONObject.NULL, "default"),
        )
        val readOnly = JSONObject()
            .put(
                "rules",
                JSONObject()
                    .put(
                        "comp",
                        JSONObject()
                            .put("expiration_pay_periods_after_earned", 26)
                            .put("expiration_action", "warn"),
                    )
                    .put("fmla", JSONObject().put("weekly_hours", 20)),
            )
            .put("defaults", JSONObject())
        return JSONObject().put("kind", "settings_view").put("fields", fields).put("read_only", readOnly)
    }

    private inner class FakeSettings : AccountingSettingsRead {
        var config: JSONObject = baseConfig()
        var latestChanges: JSONObject? = null
        var failOnPreview: CoreError? = null
        var gate: kotlinx.coroutines.CompletableDeferred<Unit>? = null
        var previewCalls = 0
        @Volatile var viewCalls = 0
        var viewGate: kotlinx.coroutines.CompletableDeferred<Unit>? = null

        override suspend fun settingsView(store: StoreFiles): MaintenanceResult {
            viewCalls += 1
            if (viewCalls > 1) viewGate?.await()
            return MaintenanceResult(emptyMap(), viewJson(config))
        }

        override suspend fun previewSettings(
            store: StoreFiles,
            changes: JSONObject,
            today: LocalDate,
        ): MaintenanceResult {
            previewCalls += 1
            gate?.await()
            failOnPreview?.let { throw it }
            latestChanges = changes
            val updated = JSONObject(config.toString())
            val review = JSONArray()
            for (path in changes.keys()) {
                val op = changes.getJSONObject(path).getString("op")
                val before = JSONObject().put("value", 300).put("origin", "override")
                val after = JSONObject()
                when (path) {
                    "rules.annual.carryover_limit_hours" -> when (op) {
                        "set" -> {
                            updated.getJSONObject("rules").getJSONObject("annual")
                                .put("carryover_limit_hours", changes.getJSONObject(path).getDouble("value"))
                            after.put("value", changes.getJSONObject(path).getDouble("value")).put("origin", "override")
                        }
                        "use_default" -> {
                            updated.getJSONObject("rules").getJSONObject("annual").remove("carryover_limit_hours")
                            after.put("value", 240).put("origin", "default")
                        }
                        "no_cap" -> {
                            updated.getJSONObject("rules").getJSONObject("annual").put("carryover_limit_hours", JSONObject.NULL)
                            after.put("value", JSONObject.NULL).put("origin", "override")
                        }
                    }
                    "defaults.workday_end" -> {
                        updated.getJSONObject("defaults").put("workday_end", changes.getJSONObject(path).getString("value"))
                        after.put("value", changes.getJSONObject(path).getString("value")).put("origin", "override")
                    }
                    "rules.fmla.history_complete_from" -> {
                        updated.getJSONObject("rules").getJSONObject("fmla")
                            .put("history_complete_from", changes.getJSONObject(path).getString("value"))
                        after.put("value", changes.getJSONObject(path).getString("value")).put("origin", "override")
                    }
                    "rules.annual.standard_schedule_from_leave_year" -> when (op) {
                        "set" -> {
                            updated.getJSONObject("rules").getJSONObject("annual")
                                .put("standard_schedule_from_leave_year", changes.getJSONObject(path).getInt("value"))
                            after.put("value", changes.getJSONObject(path).getInt("value")).put("origin", "override")
                        }
                        "use_default" -> {
                            updated.getJSONObject("rules").getJSONObject("annual")
                                .remove("standard_schedule_from_leave_year")
                            after.put("value", JSONObject.NULL).put("origin", "default")
                        }
                    }
                }
                review.put(JSONObject().put("field", path).put("op", op).put("before", before).put("after", after))
            }
            config = updated
            val files = if (updated.toString() == store.files["config.json"]) emptyMap()
            else mapOf("config.json" to updated.toString())
            val preview = viewJson(updated).put("kind", "settings_preview").put("review", review)
            return MaintenanceResult(files, preview)
        }
    }

    private fun seededStore(root: File): StoreCoordinator {
        val coordinator = StoreCoordinator(root)
        val fixture = listOf(File("qa/fixtures/calendar-2026"), File("../qa/fixtures/calendar-2026"))
            .firstOrNull { it.isDirectory } ?: error("Calendar fixture not found")
        val existing = StoreCandidate()
        existing.put("config.json", baseConfig().toString())
        existing.put("leave_years/2026.json", File(fixture, "leave_years/2026.json").readText(Charsets.UTF_8))
        assertTrue(runBlocking { coordinator.publish(existing, null, "base") } is PublishResult.Published)
        return coordinator
    }

    private fun viewModel(coordinator: StoreCoordinator, settings: FakeSettings): PreferencesViewModel =
        PreferencesViewModel(
            maintenance = settings,
            store = coordinator,
            timeSource = TimeSource.fixed("2026-10-01"),
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
        )

    @Test
    fun clearShowsDefaultInReviewAndAfterSave() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val settings = FakeSettings()
        val vm = viewModel(coordinator, settings)
        vm.begin()
        vm.awaitIdle()

        val loaded = vm.state.value.fields.getValue("rules.annual.carryover_limit_hours")
        assertEquals(300.0, loaded.value)
        assertEquals("override", loaded.origin)

        vm.onUseDefault("rules.annual.carryover_limit_hours")
        vm.onPreview()
        vm.awaitIdle()

        val review = vm.state.value
        assertEquals(PreferencesStep.REVIEW, review.step)
        assertEquals(1, review.review.size)
        assertEquals("use_default", review.review[0].op)
        assertEquals("default", review.review[0].afterOrigin)

        vm.onConfirm()
        vm.awaitIdle()

        assertTrue(vm.state.value.published)
        val saved = JSONObject((coordinator.open() as OpenResult.Ready).snapshot.files.getValue("config.json"))
        assertFalse(saved.getJSONObject("rules").getJSONObject("annual").has("carryover_limit_hours"))
        // The form reloads with the effective default and its origin.
        val reloaded = vm.state.value.fields.getValue("rules.annual.carryover_limit_hours")
        assertEquals(240.0, reloaded.value)
        assertEquals("default", reloaded.origin)
    }

    @Test
    fun untouchedNoOpAndBlankDoNotPublish() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val before = (coordinator.open() as OpenResult.Ready).snapshot.files.getValue("config.json")
        val settings = FakeSettings()
        val vm = viewModel(coordinator, settings)
        vm.begin()
        vm.awaitIdle()

        // Empty draft is refused with the shared action error.
        vm.onPreview()
        vm.awaitIdle()
        assertEquals("SETTINGS_INVALID_ACTION", vm.state.value.error?.code)
        assertEquals(PreferencesStep.FORM, vm.state.value.step)

        // Blank edited input is invalid, not a reset or a no-op.
        vm.onSetText("rules.annual.carryover_limit_hours", "   ")
        vm.onPreview()
        vm.awaitIdle()
        assertEquals("SETTINGS_INVALID_HOURS", vm.state.value.error?.code)
        assertEquals(PreferencesStep.FORM, vm.state.value.step)
        assertFalse(vm.state.value.published)
        assertEquals(
            before,
            (coordinator.open() as OpenResult.Ready).snapshot.files.getValue("config.json"),
        )
    }

    @Test
    fun tourAndHistoryRequireConfirmation() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val settings = FakeSettings()
        val vm = viewModel(coordinator, settings)
        vm.begin()
        vm.awaitIdle()

        vm.onSetText("defaults.workday_end", "15:00")
        vm.onSetText("rules.fmla.history_complete_from", "2026-06-01")
        vm.onPreview()
        vm.awaitIdle()

        assertEquals(PreferencesStep.REVIEW, vm.state.value.step)
        assertEquals(2, vm.state.value.review.size)

        // Back keeps the draft and publishes nothing.
        vm.onBackToDraft()
        assertEquals(PreferencesStep.FORM, vm.state.value.step)
        assertEquals(2, vm.state.value.draft.size)
        assertNull(vm.state.value.previewedConfig)

        vm.onPreview()
        vm.awaitIdle()
        vm.onConfirm()
        vm.awaitIdle()

        assertTrue(vm.state.value.published)
        val saved = JSONObject((coordinator.open() as OpenResult.Ready).snapshot.files.getValue("config.json"))
        assertEquals("15:00", saved.getJSONObject("defaults").getString("workday_end"))
        assertEquals("2026-06-01", saved.getJSONObject("rules").getJSONObject("fmla").getString("history_complete_from"))
    }

    @Test
    fun backAndStaleKeepDraftAndDoNotPublish() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val settings = FakeSettings()
        val vm = viewModel(coordinator, settings)
        vm.begin()
        vm.awaitIdle()

        vm.onSetText("rules.annual.carryover_limit_hours", "360")
        vm.onPreview()
        vm.awaitIdle()
        assertEquals(PreferencesStep.REVIEW, vm.state.value.step)

        // The store generation changes between preview and confirm.
        val base = (coordinator.open() as OpenResult.Ready).snapshot
        val changedLedger = JSONObject(base.files.getValue("leave_years/2026.json")).put("marker", true)
        val candidate = StoreCandidate(base.files).put(
            "leave_years/2026.json",
            changedLedger.toString(),
        )
        assertTrue(coordinator.publish(candidate, base.generationId, "other-write") is PublishResult.Published)

        vm.onConfirm()
        vm.awaitIdle()

        assertTrue(vm.state.value.stale)
        assertFalse(vm.state.value.published)
        assertEquals(PreferencesStep.FORM, vm.state.value.step)
        // The draft survives the stale outcome for a fresh review.
        assertTrue(vm.state.value.draft.containsKey("rules.annual.carryover_limit_hours"))
        val saved = JSONObject((coordinator.open() as OpenResult.Ready).snapshot.files.getValue("config.json"))
        assertTrue(saved.getJSONObject("rules").getJSONObject("annual").has("carryover_limit_hours"))
        assertEquals(300, saved.getJSONObject("rules").getJSONObject("annual").getInt("carryover_limit_hours"))
    }
    @Test
    fun readOnlyPolicyIsExposed() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val settings = FakeSettings()
        val vm = viewModel(coordinator, settings)
        vm.begin()
        vm.awaitIdle()

        val policy = vm.state.value.readOnlyPolicy
        assertEquals("26 pay periods · warn", policy.durationLines["comp"])
        assertEquals("20 h per week", policy.fmlaWeeklyHours)
    }

    @Test
    fun storeChangeBetweenLoadAndReviewRequiresFreshReview() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val settings = FakeSettings()
        val vm = viewModel(coordinator, settings)
        vm.begin()
        vm.awaitIdle()

        vm.onSetText("rules.annual.carryover_limit_hours", "360")
        val viewedBase = vm.state.value.viewedBase

        // The store changes between the form load and the review.
        val base = (coordinator.open() as OpenResult.Ready).snapshot
        val changedLedger = JSONObject(base.files.getValue("leave_years/2026.json")).put("marker", true)
        val candidate = StoreCandidate(base.files).put("leave_years/2026.json", changedLedger.toString())
        assertTrue(coordinator.publish(candidate, base.generationId, "other-write") is PublishResult.Published)

        vm.onPreview()
        vm.awaitIdle()

        val state = vm.state.value
        assertTrue(state.stale)
        assertEquals(PreferencesStep.FORM, state.step)
        assertNull(state.previewedConfig)
        // The dirty intent survives for a fresh review against reloaded fields.
        assertTrue(state.draft.containsKey("rules.annual.carryover_limit_hours"))
        assertTrue(state.viewedBase != viewedBase)
    }
    @Test
    fun draftEditDuringPreviewInvalidatesTheResponse() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val settings = FakeSettings().apply {
            gate = kotlinx.coroutines.CompletableDeferred()
        }
        val vm = viewModel(coordinator, settings)
        vm.begin()
        vm.awaitIdle()

        vm.onSetText("rules.annual.carryover_limit_hours", "360")
        vm.onPreview()
        // The preview is suspended on the gate; editing the draft must
        // invalidate the in-flight response (CR-R3).
        vm.onSetText("rules.annual.carryover_limit_hours", "400")
        assertFalse(vm.state.value.loading)
        settings.gate?.complete(Unit)
        vm.awaitIdle()

        val state = vm.state.value
        assertEquals(PreferencesStep.FORM, state.step)
        assertNull(state.previewedConfig)
        val intent = state.draft.getValue("rules.annual.carryover_limit_hours")
        assertEquals("set", intent.getString("op"))
        assertEquals("400", intent.getString("text"))
    }
    @Test
    fun draftEditDuringSaveDoesNotClearTheBusyState() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val gate = kotlinx.coroutines.CompletableDeferred<Unit>()
        val settings = FakeSettings()
        val vm = PreferencesViewModel(
            maintenance = settings,
            store = coordinator,
            timeSource = TimeSource.fixed("2026-10-01"),
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
            saveGate = gate,
        )
        vm.begin()
        vm.awaitIdle()
        vm.onSetText("rules.annual.carryover_limit_hours", "360")
        vm.onPreview()
        vm.awaitIdle()
        assertEquals(PreferencesStep.REVIEW, vm.state.value.step)

        vm.onConfirm()
        // The save is parked on the gate; the busy state belongs to the save.
        assertTrue(vm.state.value.loading)
        vm.onBackToDraft()
        vm.onSetText("rules.annual.carryover_limit_hours", "400")
        // Edits and Back during the save are ignored: no second review can
        // start and the reviewed draft stays intact (CR-S1).
        assertTrue(vm.state.value.loading)
        val intent = vm.state.value.draft.getValue("rules.annual.carryover_limit_hours")
        assertEquals("360", intent.getString("text"))
        assertEquals(PreferencesStep.REVIEW, vm.state.value.step)

        gate.complete(Unit)
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
    }

    @Test
    fun standardScheduleYearSetClearAndValidation() = runBlocking {
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val settings = FakeSettings()
        val vm = viewModel(coordinator, settings)
        vm.begin()
        vm.awaitIdle()

        val path = "rules.annual.standard_schedule_from_leave_year"
        assertEquals(JSONObject.NULL, vm.state.value.fields.getValue(path).value)
        assertEquals("default", vm.state.value.fields.getValue(path).origin)

        // Invalid year text refuses with the shared year error and no preview.
        vm.onSetText(path, "abc")
        vm.onPreview()
        vm.awaitIdle()
        assertEquals("SETTINGS_INVALID_YEAR", vm.state.value.error?.code)
        assertEquals(PreferencesStep.FORM, vm.state.value.step)
        assertEquals(0, settings.previewCalls)

        vm.onSetText(path, "2026")
        vm.onPreview()
        vm.awaitIdle()
        assertEquals(PreferencesStep.REVIEW, vm.state.value.step)
        assertEquals("set", vm.state.value.review[0].op)
        assertEquals(2026, vm.state.value.review[0].after)

        vm.onConfirm()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
        val saved = JSONObject((coordinator.open() as OpenResult.Ready).snapshot.files.getValue("config.json"))
        assertEquals(2026, saved.getJSONObject("rules").getJSONObject("annual").getInt("standard_schedule_from_leave_year"))
        assertEquals(2026, vm.state.value.fields.getValue(path).value)

        // "Use default" removes the covered start through the same review
        // (a fresh editor entry clears the published latch).
        vm.begin()
        vm.awaitIdle()
        vm.onUseDefault(path)
        vm.onPreview()
        vm.awaitIdle()
        vm.onConfirm()
        vm.awaitIdle()
        assertTrue(vm.state.value.published)
        val cleared = JSONObject((coordinator.open() as OpenResult.Ready).snapshot.files.getValue("config.json"))
        assertFalse(cleared.getJSONObject("rules").getJSONObject("annual").has("standard_schedule_from_leave_year"))
        assertEquals(JSONObject.NULL, vm.state.value.fields.getValue(path).value)
    }

    @Test
    fun duplicateReviewAndConfirmDuringSaveSendNothingAndBusySurvivesUntilReload() = runBlocking {
        // TEST-134 (CR-S1): the review and confirm entry barriers hold while a
        // confirmed save is in flight. The existing edit-during-preview
        // (draftEditDuringPreviewInvalidatesTheResponse) and save-busy
        // (draftEditDuringSaveDoesNotClearTheBusyState) tests cover the
        // invalidate/edit halves; this one pins the duplicate Review/Confirm
        // half with deterministic entry/release gates.
        val root = tmp.newFolder("store")
        val coordinator = seededStore(root)
        val saveGate = kotlinx.coroutines.CompletableDeferred<Unit>()
        val settings = FakeSettings().apply {
            viewGate = kotlinx.coroutines.CompletableDeferred()
        }
        val vm = PreferencesViewModel(
            maintenance = settings,
            store = coordinator,
            timeSource = TimeSource.fixed("2026-10-01"),
            providedScope = CoroutineScope(Dispatchers.Unconfined + SupervisorJob()),
            saveGate = saveGate,
        )
        vm.begin()
        vm.awaitIdle()
        vm.onSetText("rules.annual.carryover_limit_hours", "360")
        vm.onPreview()
        vm.awaitIdle()
        assertEquals(PreferencesStep.REVIEW, vm.state.value.step)
        assertEquals(1, settings.previewCalls)

        // Park the save on its gate, then try a duplicate review and a
        // duplicate confirm while the save is still in flight.
        vm.onConfirm()
        assertTrue(vm.state.value.loading)
        val generationsBefore = File(root, "generations").listFiles()!!.size
        vm.onPreview()
        vm.onConfirm()
        // Neither duplicate sent anything: one preview total, one review row,
        // the busy state untouched and no publication happened yet.
        assertEquals(1, settings.previewCalls)
        assertEquals(1, vm.state.value.review.size)
        assertEquals(PreferencesStep.REVIEW, vm.state.value.step)
        assertTrue(vm.state.value.loading)
        assertFalse(vm.state.value.published)

        // Release the save. The publish runs and the form reload is then
        // parked on the settings-view gate: busy must stay set the whole time.
        saveGate.complete(Unit)
        while (settings.viewCalls < 2) delay(1)
        assertTrue(vm.state.value.published)
        assertTrue(vm.state.value.loading)

        // Release the reload; only then does busy clear and the fields show
        // the current saved settings.
        settings.viewGate?.complete(Unit)
        vm.awaitIdle()

        assertFalse(vm.state.value.loading)
        assertEquals(1, settings.previewCalls)
        assertEquals(generationsBefore + 1, File(root, "generations").listFiles()!!.size)
        val saved = JSONObject((coordinator.open() as OpenResult.Ready).snapshot.files.getValue("config.json"))
        assertEquals(360, saved.getJSONObject("rules").getJSONObject("annual").getInt("carryover_limit_hours"))
        val reloaded = vm.state.value.fields.getValue("rules.annual.carryover_limit_hours")
        assertEquals(360.0, reloaded.value)
        assertEquals("override", reloaded.origin)
    }
}
