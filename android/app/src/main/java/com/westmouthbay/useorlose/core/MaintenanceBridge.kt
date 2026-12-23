package com.westmouthbay.useorlose.core

import com.chaquo.python.Python
import com.westmouthbay.useorlose.storage.StorageSnapshot
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONException
import org.json.JSONObject
import org.json.JSONTokener
import java.time.LocalDate

/**
 * The typed maintenance surface over the bridge module
 * `useorlose_maintenance`, which composes the same pure core functions the
 * CLI uses for carryover status/acknowledgment, reconciliation previews,
 * force balance, accrual changes and starting-balance corrections. It also
 * encodes one stored leave year for export. All calls run off the main
 * thread and map failures to [CoreError].
 */

data class StoreFiles(val files: Map<String, String>) {
    fun toJson(): JSONObject = JSONObject().apply {
        for ((name, text) in files) {
            put(name, text)
        }
    }
}

data class CarryoverStatusRow(
    val year: Int,
    val sourceYear: Int?,
    val state: String,
    val recomputedOpenings: Map<String, Double>,
    val reductions: List<Pair<String, Double>>,
)

data class CarryoverStatusResult(
    val rows: List<CarryoverStatusRow>,
)

data class ReconcilePreview(
    val affectedYears: List<Int>,
    val years: List<ReconcileYear>,
    val previewFingerprint: String,
    val files: Map<String, String>,
)

data class ReconcileYear(
    val year: Int,
    val oldOpenings: Map<String, Double>,
    val newOpenings: Map<String, Double>,
    val oldLots: List<ReconcileLot>,
    val newLots: List<ReconcileLot>,
    val removedLotIds: Set<String>,
    val warnings: List<String>,
)

data class ReconcileLot(
    val id: String,
    val category: String,
    val hours: Double,
    val earnedDate: String?,
    val expirationDate: String?,
) {
    companion object {
        fun fromJson(row: JSONObject) = ReconcileLot(
            id = row.getString("id"),
            category = row.getString("category"),
            hours = row.getDouble("hours"),
            earnedDate = row.takeUnless { it.isNull("original_earned_date") }?.getString("original_earned_date"),
            expirationDate = row.takeUnless { it.isNull("expiration_date") }?.getString("expiration_date"),
        )
    }
}

data class ForceBalancePreview(
    val year: Int,
    val date: LocalDate,
    val category: String,
    val targetHours: Double,
    val previousBalance: Double,
    val adjustment: Double,
    val replacedTransactionIds: List<String>,
)

data class AccrualChangePreview(
    val year: Int,
    val category: String,
    val effectiveDate: LocalDate,
    val hours: Double,
    val automaticAccrualsPosted: Int,
)

data class StartingBalancePreview(
    val year: Int,
    val category: String,
    val oldHours: Double,
    val newHours: Double,
)

data class MaintenanceResult(
    val files: Map<String, String>,
    val preview: JSONObject,
)

/**
 * The D15 unusual-date guard for one extension proposal. The bridge reports
 * whether the requested travel-comp deadline is beyond the standard limit;
 * the dialog that asks for confirmation lives in the UI and no flag is ever
 * persisted.
 */
data class ExpirationExtendProposal(
    val unusual: Boolean,
    val proposedExpirationDate: String?,
    val standardDeadline: String?,
    val maximumExpirationDate: String?,
) {
    companion object {
        fun from(preview: JSONObject): ExpirationExtendProposal = ExpirationExtendProposal(
            unusual = preview.optBoolean("unusual", false),
            proposedExpirationDate = previewString(preview, "new_expiration_date"),
            standardDeadline = previewString(preview, "standard_deadline"),
            maximumExpirationDate = previewString(preview, "maximum_expiration_date"),
        )
    }
}

/** A nullable string field, or null when absent or JSON null. */
private fun previewString(preview: JSONObject, key: String): String? = when {
    !preview.has(key) || preview.isNull(key) -> null
    else -> preview.getString(key)
}

/** The restore-review conflict row (T-DATA-RESTORE-01). */
data class RestoreConflict(
    val code: String,
    val message: String,
    val date: String?,
    val category: String?,
    val currentHours: Double?,
    val incomingHours: Double?,
)

/** One user-actionable basis mismatch (T-DATA-RESTORE-01 decision flow). */
data class RestoreDecision(
    val leaveYear: Int,
    val fields: List<String>,
    val options: List<String>,
    val message: String,
)

/** One planned restore change. */
data class RestoreChange(
    val file: String,
    val action: String,
    val year: Int?,
    val addedRecords: Int?,
    val removedRecords: Int?,
)

/** Where the reviewed config came from (SC3 defaults staging). */
enum class RestoreConfigProvenance(val wire: String) {
    KEPT("kept"),
    ARCHIVE("archive"),
    DEFAULTS_STAGED("defaults_staged"),
}

/** How each planned file was produced (SC3 representation contract). */
enum class RestoreWriteOrigin(val wire: String) {
    ARCHIVE_VERBATIM("archive_verbatim"),
    ARCHIVE_NORMALIZED("archive_normalized"),
    MERGED("merged"),
    DEFAULTS_STAGED("defaults_staged"),
}

/** The blank-setup defaults staged for a config-less first-use restore. */
data class RestoreStagedDefaults(
    val annualAccrualHours: Double,
    val sickAccrualHours: Double,
    val zoneId: String,
)

/** The planner summary for the restore review. */
data class RestoreSummary(
    val status: String,
    val mode: String,
    val token: String,
    val writesFingerprint: String,
    val affectedYears: List<Int>,
    val changes: List<RestoreChange>,
    val warnings: List<String>,
    val conflicts: List<RestoreConflict>,
    val decisions: List<RestoreDecision> = emptyList(),
    val files: Map<String, String>,
    val archiveIdentity: String,
    val currentIdentity: String,
    val defaultZoneId: String?,
    val defaultsSha256: String?,
    val configProvenance: RestoreConfigProvenance?,
    val defaultsStaged: Boolean,
    val stagedDefaults: RestoreStagedDefaults?,
    val writeHashes: Map<String, String>,
    val writeOrigins: Map<String, RestoreWriteOrigin>,
) {
    val blocked: Boolean get() = status == "blocked"
    val needsDecision: Boolean get() = status == "needs_decision"
}

/** The maintenance surface (fakes in tests). */
interface MaintenanceRead {
    suspend fun leaveYearExport(snapshot: StorageSnapshot, year: Int): String

    suspend fun restorePreview(
        snapshot: StorageSnapshot?,
        archiveText: String,
        mode: String,
        archiveIdentity: String,
        defaultZoneId: String?,
        basisResolutions: Map<Int, String> = emptyMap(),
    ): RestoreSummary

    suspend fun restoreApply(
        snapshot: StorageSnapshot?,
        archiveText: String,
        mode: String,
        archiveIdentity: String,
        defaultZoneId: String?,
        basisResolutions: Map<Int, String> = emptyMap(),
    ): RestoreSummary

    suspend fun repairPreview(snapshot: StorageSnapshot): MaintenanceResult

    suspend fun repairApply(snapshot: StorageSnapshot): MaintenanceResult

    suspend fun carryoverStatus(year: Int?, store: StoreFiles, configJson: String?): CarryoverStatusResult
    suspend fun acknowledgeCarryover(year: Int, store: StoreFiles, configJson: String?): MaintenanceResult
    suspend fun reconcilePreview(year: Int, store: StoreFiles): ReconcilePreview
    suspend fun forceBalance(
        year: Int,
        date: LocalDate,
        category: String,
        hours: Double,
        comment: String,
        store: StoreFiles,
    ): MaintenanceResult

    suspend fun accrualChange(
        year: Int,
        category: String,
        effectiveDate: LocalDate,
        hours: Double,
        reason: String,
        store: StoreFiles,
    ): MaintenanceResult

    suspend fun expirationExtend(
        year: Int,
        transactionId: String,
        newDate: LocalDate,
        reason: String,
        store: StoreFiles,
        configJson: String?,
    ): MaintenanceResult

    suspend fun startingBalance(
        year: Int,
        category: String,
        hours: Double,
        reason: String,
        store: StoreFiles,
    ): MaintenanceResult

    /**
     * Download the official OPM federal holidays into the holiday cache for
     * the current leave year only — the leave year containing [today] (I116;
     * I102 introduced the download for every covered year).
     */
    suspend fun downloadHolidays(snapshot: StorageSnapshot, today: LocalDate): MaintenanceResult
}

/**
 * The accounting-settings surface the preferences editor consumes (6B). The
 * shared validator decides; the UI only renders the returned fields and
 * review. [store] is the verified store files from one snapshot.
 */
interface AccountingSettingsRead {
    suspend fun settingsView(store: StoreFiles): MaintenanceResult

    suspend fun previewSettings(store: StoreFiles, changes: JSONObject, today: LocalDate): MaintenanceResult
}

class MaintenanceBridge(
    /** Test-only JSON transport; production uses the Chaquopy call. */
    private val wireCall: ((String) -> String)? = null,
) : MaintenanceRead, AccountingSettingsRead {

    override suspend fun settingsView(store: StoreFiles): MaintenanceResult =
        invoke(JSONObject().put("operation", "settings_view").put("files", store.toJson()))

    override suspend fun previewSettings(store: StoreFiles, changes: JSONObject, today: LocalDate): MaintenanceResult =
        invoke(
            JSONObject()
                .put("operation", "settings_preview")
                .put("files", store.toJson())
                .put("changes", changes)
                .put("today", today.toString()),
        )

    private fun callEnvelope(request: JSONObject): JSONObject {
        val payload = request.put("schema_version", 1).toString()
        val raw = try {
            wireCall?.invoke(payload)
                ?: Python.getInstance().getModule("useorlose_maintenance").callAttr("maintain", payload).toString()
        } catch (error: Throwable) {
            throw CoreError.Unexpected("Maintenance call failed: ${error.message}", error)
        }
        return try {
            val tokens = JSONTokener(raw)
            JSONObject(tokens).also {
                if (tokens.nextClean() != '\u0000') throw JSONException("Trailing text after the envelope.")
            }
        } catch (error: JSONException) {
            throw CoreError.Unexpected("Maintenance bridge returned non-JSON text.", error)
        }
    }

    private suspend fun invoke(request: JSONObject): MaintenanceResult = withContext(Dispatchers.IO) {
        val envelope = callEnvelope(request)
        if (!envelope.optBoolean("ok")) {
            throw CoreError.fromErrorObject(envelope.optJSONObject("error") ?: JSONObject())
        }
        val result = envelope.optJSONObject("result")
            ?: throw CoreError.Unexpected("Maintenance bridge returned ok=true without a result.")
        val files = mutableMapOf<String, String>()
        val filesObject = result.optJSONObject("files") ?: JSONObject()
        for (key in filesObject.keys()) {
            files[key] = filesObject.getString(key)
        }
        MaintenanceResult(files = files, preview = result.optJSONObject("preview") ?: JSONObject())
    }

    override suspend fun leaveYearExport(snapshot: StorageSnapshot, year: Int): String = withContext(Dispatchers.IO) {
        val envelope = callEnvelope(
            JSONObject()
                .put("operation", "leave_year_export")
                .put("year", year)
                .put("files", StoreFiles(snapshot.files).toJson()),
        )
        val invalid = "Maintenance bridge returned an invalid leave-year export response."
        if (envelope.opt("schema_version") != 1) throw CoreError.Unexpected(invalid)
        when (envelope.opt("ok")) {
            true -> envelope.optJSONObject("result")
                ?.takeIf { !envelope.has("error") && it.length() == 1 }
                ?.opt("text") as? String ?: throw CoreError.Unexpected(invalid)
            false -> {
                val error = envelope.optJSONObject("error")
                if (envelope.has("result") || error == null ||
                    listOf("code", "field", "message").any { error.opt(it) !is String }
                ) throw CoreError.Unexpected(invalid)
                throw CoreError.fromErrorObject(error)
            }
            else -> throw CoreError.Unexpected(invalid)
        }
    }

    private suspend fun restore(
        snapshot: StorageSnapshot?,
        archiveText: String,
        mode: String,
        archiveIdentity: String,
        defaultZoneId: String?,
        apply: Boolean,
        basisResolutions: Map<Int, String>,
    ): RestoreSummary = withContext(Dispatchers.IO) {
        val request = JSONObject()
            .put("operation", if (apply) "restore_apply" else "restore_preview")
            .put("files", StoreFiles(snapshot?.files.orEmpty()).toJson())
            .put("archive", archiveText)
            .put("mode", mode)
            .put("current_identity", snapshot?.generationId ?: "empty")
            .put("archive_identity", archiveIdentity)
            .put("default_zone_id", defaultZoneId ?: JSONObject.NULL)
            .put("basis_resolutions", JSONObject().apply {
                for ((year, action) in basisResolutions) put(year.toString(), action)
            })
        val result = invoke(request)
        parseSummary(result)
    }

    private fun parseSummary(result: MaintenanceResult): RestoreSummary {
        val preview = result.preview
        val conflicts = mutableListOf<RestoreConflict>()
        preview.optJSONArray("conflicts")?.let { array ->
            for (index in 0 until array.length()) {
                val row = array.getJSONObject(index)
                conflicts += RestoreConflict(
                    code = row.optString("code"),
                    message = row.optString("message"),
                    date = row.optString("date", "").takeIf { it.isNotBlank() },
                    category = row.optString("category", "").takeIf { it.isNotBlank() },
                    currentHours = row.optJSONObject("current")?.optDouble("balance")?.takeIf { it.isFinite() },
                    incomingHours = row.optJSONObject("incoming")?.optDouble("balance")?.takeIf { it.isFinite() },
                )
            }
        }
        val changes = mutableListOf<RestoreChange>()
        preview.optJSONArray("changes")?.let { array ->
            for (index in 0 until array.length()) {
                val row = array.getJSONObject(index)
                changes += RestoreChange(
                    file = row.optString("file"),
                    action = row.optString("action"),
                    year = if (row.has("year")) row.optInt("year") else null,
                    addedRecords = if (row.has("added_records")) row.optInt("added_records") else null,
                    removedRecords = if (row.has("removed_records")) row.optInt("removed_records") else null,
                )
            }
        }
        val warnings = mutableListOf<String>()
        preview.optJSONArray("warnings")?.let { array ->
            for (index in 0 until array.length()) {
                val row = array.getJSONObject(index)
                warnings += row.optString("code") + ": " + row.optString("message")
            }
        }
        val years = mutableListOf<Int>()
        preview.optJSONArray("affected_years")?.let { array ->
            for (index in 0 until array.length()) {
                years += array.getInt(index)
            }
        }
        val blocked = preview.optString("status") == "blocked"
        val needsDecision = preview.optString("status") == "needs_decision"
        val decisions = mutableListOf<RestoreDecision>()
        preview.optJSONArray("decisions")?.let { array ->
            for (index in 0 until array.length()) {
                val row = array.getJSONObject(index)
                decisions += RestoreDecision(
                    leaveYear = row.getInt("leave_year"),
                    fields = row.stringList("fields"),
                    options = row.stringList("options"),
                    message = row.optString("message"),
                )
            }
        }
        val provenanceWire = preview.optString("config_provenance", "").takeIf { it.isNotBlank() }
        val provenance = provenanceWire?.let { wire ->
            RestoreConfigProvenance.entries.firstOrNull { it.wire == wire }
                ?: throw CoreError.Unexpected("Restore bridge returned an unknown config provenance: $wire")
        }
        val writeHashes = mutableMapOf<String, String>()
        preview.optJSONObject("write_hashes")?.let { hashes ->
            for (key in hashes.keys()) writeHashes[key] = hashes.getString(key)
        }
        val writeOrigins = mutableMapOf<String, RestoreWriteOrigin>()
        preview.optJSONObject("write_origins")?.let { origins ->
            for (key in origins.keys()) {
                val wire = origins.getString(key)
                writeOrigins[key] = RestoreWriteOrigin.entries.firstOrNull { it.wire == wire }
                    ?: throw CoreError.Unexpected("Restore bridge returned an unknown write origin: $wire")
            }
        }
        val defaultsStaged = preview.optBoolean("defaults_staged", false)
        val defaultsSha256 = preview.optString("defaults_sha256", "").takeIf { it.isNotBlank() }
        val stagedDefaults = preview.optJSONObject("staged_defaults")?.let { staged ->
            RestoreStagedDefaults(
                annualAccrualHours = staged.getDouble("annual_accrual_hours"),
                sickAccrualHours = staged.getDouble("sick_accrual_hours"),
                zoneId = staged.getString("zone_id"),
            )
        }
        if ((blocked || needsDecision) && (writeHashes.isNotEmpty() || writeOrigins.isNotEmpty() || defaultsStaged)) {
            throw CoreError.Unexpected("Restore bridge returned an uncommittable plan with staged writes.")
        }
        if (!blocked && !needsDecision && writeHashes.keys != writeOrigins.keys) {
            throw CoreError.Unexpected("Restore bridge returned mismatched write hash and origin sets.")
        }
        if (defaultsStaged &&
            (provenance != RestoreConfigProvenance.DEFAULTS_STAGED || stagedDefaults == null || defaultsSha256 == null)
        ) {
            throw CoreError.Unexpected("Restore bridge returned inconsistent staged defaults metadata.")
        }
        return RestoreSummary(
            status = preview.optString("status"),
            mode = preview.optString("mode"),
            token = preview.optString("token"),
            writesFingerprint = preview.getString("writes_fingerprint"),
            affectedYears = years,
            changes = changes,
            warnings = warnings,
            conflicts = conflicts,
            decisions = decisions,
            files = result.files,
            archiveIdentity = preview.getString("archive_identity"),
            currentIdentity = preview.getString("current_identity"),
            defaultZoneId = preview.optString("default_zone_id", "").takeIf { it.isNotBlank() },
            defaultsSha256 = defaultsSha256,
            configProvenance = provenance,
            defaultsStaged = defaultsStaged,
            stagedDefaults = stagedDefaults,
            writeHashes = writeHashes,
            writeOrigins = writeOrigins,
        )
    }

    override suspend fun repairPreview(snapshot: StorageSnapshot): MaintenanceResult = withContext(Dispatchers.IO) {
        val request = JSONObject()
            .put("operation", "repair_preview")
            .put("files", StoreFiles(snapshot.files).toJson())
        invoke(request)
    }

    override suspend fun repairApply(snapshot: StorageSnapshot): MaintenanceResult = withContext(Dispatchers.IO) {
        val request = JSONObject()
            .put("operation", "repair_apply")
            .put("files", StoreFiles(snapshot.files).toJson())
        invoke(request)
    }

    override suspend fun restorePreview(
        snapshot: StorageSnapshot?,
        archiveText: String,
        mode: String,
        archiveIdentity: String,
        defaultZoneId: String?,
        basisResolutions: Map<Int, String>,
    ): RestoreSummary = restore(snapshot, archiveText, mode, archiveIdentity, defaultZoneId, apply = false, basisResolutions)

    override suspend fun restoreApply(
        snapshot: StorageSnapshot?,
        archiveText: String,
        mode: String,
        archiveIdentity: String,
        defaultZoneId: String?,
        basisResolutions: Map<Int, String>,
    ): RestoreSummary = restore(snapshot, archiveText, mode, archiveIdentity, defaultZoneId, apply = true, basisResolutions)

    override suspend fun carryoverStatus(year: Int?, store: StoreFiles, configJson: String?): CarryoverStatusResult =
        withContext(Dispatchers.IO) {
            val envelope = invoke(
                JSONObject()
                    .put("operation", "carryover_status")
                    .put("year", year ?: JSONObject.NULL)
                    .put("files", store.toJson())
                    .apply { configJson?.let { put("config", it) } },
            )
            val rowsObject = envelope.preview.getJSONArray("rows")
            val rows = (0 until rowsObject.length()).map { index ->
                val row = rowsObject.getJSONObject(index)
                val openings = row.optJSONObject("recomputed_opening_balances")?.let { openings ->
                    val map = mutableMapOf<String, Double>()
                    for (key in openings.keys()) {
                        map[key] = openings.getDouble(key)
                    }
                    map
                } ?: emptyMap()
                val reductions = row.optJSONArray("reductions")?.let { reductions ->
                    (0 until reductions.length()).map { i ->
                        val reduction = reductions.getJSONObject(i)
                        reduction.getString("category") to reduction.getDouble("hours")
                    }
                } ?: emptyList()
                CarryoverStatusRow(
                    year = row.getInt("year"),
                    sourceYear = if (row.isNull("source_year")) null else row.getInt("source_year"),
                    state = row.getString("state"),
                    recomputedOpenings = openings,
                    reductions = reductions,
                )
            }
            CarryoverStatusResult(rows)
        }

    override suspend fun acknowledgeCarryover(year: Int, store: StoreFiles, configJson: String?): MaintenanceResult =
        invoke(
            JSONObject()
                .put("operation", "acknowledge_carryover")
                .put("year", year)
                .put("files", store.toJson())
                .apply { configJson?.let { put("config", it) } },
        )

    override suspend fun reconcilePreview(year: Int, store: StoreFiles): ReconcilePreview =
        withContext(Dispatchers.IO) {
            val envelope = invoke(
                JSONObject()
                    .put("operation", "reconcile_preview")
                    .put("year", year)
                    .put("files", store.toJson()),
            )
            val affected = envelope.preview.getJSONArray("affected_years")
            ReconcilePreview(
                affectedYears = (0 until affected.length()).map { index -> affected.getInt(index) },
                years = envelope.preview.objectList("years") { row ->
                    ReconcileYear(
                        year = row.getInt("leave_year"),
                        oldOpenings = row.doubleMap("old_openings"),
                        newOpenings = row.doubleMap("new_openings"),
                        oldLots = row.objectList("old_lots", ReconcileLot::fromJson),
                        newLots = row.objectList("new_lots", ReconcileLot::fromJson),
                        removedLotIds = row.stringList("removed_lot_ids").toSet(),
                        warnings = row.objectList("warnings") { warning ->
                            warning.optString("message", warning.getString("code"))
                        },
                    )
                },
                previewFingerprint = envelope.preview.getString("preview_fingerprint"),
                files = envelope.files,
            )
        }

    override suspend fun forceBalance(
        year: Int,
        date: LocalDate,
        category: String,
        hours: Double,
        comment: String,
        store: StoreFiles,
    ): MaintenanceResult = invoke(
        JSONObject()
            .put("operation", "force_balance")
            .put("year", year)
            .put("date", date.toString())
            .put("category", category)
            .put("hours", hours)
            .put("comment", comment)
            .put("files", store.toJson()),
    )

    override suspend fun accrualChange(
        year: Int,
        category: String,
        effectiveDate: LocalDate,
        hours: Double,
        reason: String,
        store: StoreFiles,
    ): MaintenanceResult = invoke(
        JSONObject()
            .put("operation", "accrual_change")
            .put("year", year)
            .put("category", category)
            .put("effective_date", effectiveDate.toString())
            .put("hours", hours)
            .put("reason", reason)
            .put("files", store.toJson()),
    )

    override suspend fun expirationExtend(
        year: Int,
        transactionId: String,
        newDate: LocalDate,
        reason: String,
        store: StoreFiles,
        configJson: String?,
    ): MaintenanceResult = invoke(
        JSONObject()
            .put("operation", "expiration_extend")
            .put("year", year)
            .put("transaction_id", transactionId)
            .put("new_date", newDate.toString())
            .put("reason", reason)
            .put("files", store.toJson())
            .apply { configJson?.let { put("config", it) } },
    )

    override suspend fun startingBalance(
        year: Int,
        category: String,
        hours: Double,
        reason: String,
        store: StoreFiles,
    ): MaintenanceResult = invoke(
        JSONObject()
            .put("operation", "starting_balance")
            .put("year", year)
            .put("category", category)
            .put("hours", hours)
            .put("reason", reason)
            .put("files", store.toJson()),
    )

    override suspend fun downloadHolidays(snapshot: StorageSnapshot, today: LocalDate): MaintenanceResult = invoke(
        JSONObject()
            .put("operation", "download_holidays")
            .put("today", today.toString())
            .put("files", StoreFiles(snapshot.files).toJson()),
    )
}
