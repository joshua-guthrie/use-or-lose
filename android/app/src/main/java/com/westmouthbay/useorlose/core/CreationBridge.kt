package com.westmouthbay.useorlose.core

import com.chaquo.python.Python
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.time.LocalDate

/**
 * The typed write-side creation surface over the bridge module
 * `useorlose_creation`, which reuses the approved desktop builders
 * (`manual_ledger`, dated accrual changes, forced-balance rows) without
 * importing the CLI stack. Returns candidate files for the I04
 * store publisher plus a preview summary. All calls run off the main
 * thread and map failures to [CoreError].
 */

data class ManualCreateRequest(
    val year: Int,
    val leaveYearStart: LocalDate,
    val payPeriods: Int?,
    val annualAccrual: Double,
    val sickAccrual: Double,
    val balances: Map<String, Double>,
    val configJson: String?,
    val timezone: String,
    /**
     * The explicit schedule-profile choice: a fresh store's standard profile
     * records the first covered leave year and credits 10 h in the six-hour
     * tier's final period. An existing store's saved config governs; the
     * bridge never silently edits it.
     */
    val standardSchedule: Boolean = true,
)

data class TodayCreateRequest(
    val year: Int,
    val leaveYearStart: LocalDate,
    val payPeriods: Int?,
    val annualAccrual: Double,
    val sickAccrual: Double,
    val today: LocalDate,
    val targets: Map<String, Double>,
    val configJson: String?,
    val timezone: String,
    val standardSchedule: Boolean = true,
)

data class NextAccrual(
    val date: LocalDate,
    val annual: Double,
    val sick: Double,
)

data class CreationPreview(
    val year: Int,
    val start: LocalDate,
    val end: LocalDate,
    val payPeriodCount: Int,
    val firstPayPeriod: LocalDate,
    val annualAccrual: Double,
    val sickAccrual: Double,
    val openings: Map<String, Double>,
    val nextAccrual: NextAccrual?,
    /** True when the created year is covered by the standard-schedule profile. */
    val standardSchedule: Boolean = false,
)

data class CreationResult(
    val files: Map<String, String>,
    val preview: CreationPreview,
)

data class CarryoverCreateRequest(
    val year: Int,
    val sourceYear: Int,
    val store: StoreFiles,
    val payPeriods: Int?,
)

data class CarryoverReduction(
    val category: String,
    val hours: Double,
    val reason: String,
)

data class CarryoverLot(
    val category: String,
    val hours: Double,
    val originLeaveYear: Int?,
    val originTransactionId: String?,
    val expirationDate: String?,
)

data class CarryoverPreview(
    val year: Int,
    val sourceYear: Int,
    val sourceStart: LocalDate,
    val sourceEnd: LocalDate,
    val start: LocalDate,
    val end: LocalDate,
    val payPeriodCount: Int,
    val firstPayPeriod: LocalDate,
    val openings: Map<String, Double>,
    val reductions: List<CarryoverReduction>,
    val lots: List<CarryoverLot>,
    val warnings: List<String>,
    val sourceFingerprint: String,
    val previewFingerprint: String,
)

data class CarryoverCreationResult(
    val files: Map<String, String>,
    val preview: CarryoverPreview,
)

/**
 * The network-free setup-defaults request over the creation bridge
 * (`mode=setup_defaults`): the calendar year or the adjacent successor of
 * the latest stored year, plus the saved config's raw JSON when present.
 * The shared core resolves the standard grid and the accrual defaults.
 */
data class SetupDefaultsRequest(
    val year: Int,
    /** The successor start (latest stored year end + 1 day), or null on a fresh store. */
    val successorStart: LocalDate? = null,
    /** The saved config.json text, or null on a fresh store. */
    val configJson: String? = null,
)

/** The resolved setup defaults: schedule fields and the saved accrual rates. */
data class SetupDefaultsResult(
    val leaveYearStart: LocalDate,
    val payPeriodCount: Int,
    val annualAccrual: Double,
    val sickAccrual: Double,
)

/** The creation surface the setup flow consumes (fakes in tests). */
interface CreationRead {
    suspend fun previewManual(request: ManualCreateRequest): CreationResult
    suspend fun previewToday(request: TodayCreateRequest): CreationResult
    suspend fun previewCarryover(request: CarryoverCreateRequest): CarryoverCreationResult

    /** The OPM-published leave-year beginning date, or null (fails silently). */
    suspend fun opmLeaveYearStart(year: Int): LocalDate? = null

    /**
     * The network-free setup defaults (standard grid or explicit successor
     * plus the shared accrual projection), or null when the bridge cannot
     * answer. A null result leaves the setup form unfilled instead of
     * substituting phone-side defaults.
     */
    suspend fun setupDefaults(request: SetupDefaultsRequest): SetupDefaultsResult? = null

    /**
     * The live OPM-published schedule and its Python-computed period count,
     * or null on any lookup failure (the local standard defaults stand).
     */
    suspend fun publishedSchedule(year: Int): PublishedLeaveYearSchedule? = null
}

class CreationBridge() : CreationRead {

    override suspend fun previewManual(request: ManualCreateRequest): CreationResult = call(
        JSONObject()
            .put("operation", "manual_create")
            .put("year", request.year)
            .put("leave_year_start", request.leaveYearStart.toString())
            .put("pay_periods", request.payPeriods ?: JSONObject.NULL)
            .put("annual_accrual", request.annualAccrual)
            .put("sick_accrual", request.sickAccrual)
            .put("balances", JSONObject(request.balances))
            .put("timezone", request.timezone)
            .put("standard_schedule", request.standardSchedule)
            .apply { request.configJson?.let { put("config", it) } },
    )

    override suspend fun previewToday(request: TodayCreateRequest): CreationResult = call(
        JSONObject()
            .put("operation", "today_create")
            .put("year", request.year)
            .put("leave_year_start", request.leaveYearStart.toString())
            .put("pay_periods", request.payPeriods ?: JSONObject.NULL)
            .put("annual_accrual", request.annualAccrual)
            .put("sick_accrual", request.sickAccrual)
            .put("today", request.today.toString())
            .put("balances", JSONObject(request.targets))
            .put("timezone", request.timezone)
            .put("standard_schedule", request.standardSchedule)
            .apply { request.configJson?.let { put("config", it) } },
    )

    override suspend fun previewCarryover(request: CarryoverCreateRequest): CarryoverCreationResult =
        withContext(Dispatchers.IO) {
            val envelope = invoke(
                JSONObject()
                    .put("operation", "carryover_create")
                    .put("year", request.year)
                    .put("source_year", request.sourceYear)
                    .put("files", request.store.toJson())
                    .put("pay_periods", request.payPeriods ?: JSONObject.NULL),
            )
            val result = envelope.optJSONObject("result")
                ?: throw CoreError.Unexpected("Creation bridge returned ok=true without a result.")
            val previewObject = result.getJSONObject("preview")
            CarryoverCreationResult(
                files = parseFiles(result),
                preview = CarryoverPreview(
                    year = previewObject.getInt("year"),
                    sourceYear = previewObject.getInt("source_year"),
                    sourceStart = LocalDate.parse(previewObject.getString("source_start")),
                    sourceEnd = LocalDate.parse(previewObject.getString("source_end")),
                    start = LocalDate.parse(previewObject.getString("start")),
                    end = LocalDate.parse(previewObject.getString("end")),
                    payPeriodCount = previewObject.getInt("pay_period_count"),
                    firstPayPeriod = LocalDate.parse(previewObject.getString("first_pay_period")),
                    openings = previewObject.optJSONObject("openings")?.let { openings ->
                        val map = mutableMapOf<String, Double>()
                        for (key in openings.keys()) {
                            map[key] = openings.getDouble(key)
                        }
                        map
                    } ?: emptyMap(),
                    reductions = previewObject.optJSONArray("reductions")?.let { reductions ->
                        buildList {
                            for (index in 0 until reductions.length()) {
                                val row = reductions.getJSONObject(index)
                                add(
                                    CarryoverReduction(
                                        category = row.getString("category"),
                                        hours = row.getDouble("hours"),
                                        reason = row.optString("reason", ""),
                                    ),
                                )
                            }
                        }
                    } ?: emptyList(),
                    lots = previewObject.optJSONArray("lots")?.let { lots ->
                        buildList {
                            for (index in 0 until lots.length()) {
                                val row = lots.getJSONObject(index)
                                add(
                                    CarryoverLot(
                                        category = row.getString("category"),
                                        hours = row.getDouble("hours"),
                                        originLeaveYear = row.optInt("origin_leave_year", -1).takeIf { it != -1 },
                                        originTransactionId = row.optString("origin_transaction_id")
                                            .takeIf { it.isNotEmpty() },
                                        expirationDate = row.optString("expiration_date")
                                            .takeIf { it.isNotEmpty() && it != "null" },
                                    ),
                                )
                            }
                        }
                    } ?: emptyList(),
                    warnings = previewObject.optJSONArray("warnings")?.let { warnings ->
                        buildList {
                            for (index in 0 until warnings.length()) {
                                add(warnings.getString(index))
                            }
                        }
                    } ?: emptyList(),
                    sourceFingerprint = previewObject.getString("source_fingerprint"),
                    previewFingerprint = previewObject.getString("preview_fingerprint"),
                ),
            )
        }

    /**
     * The OPM-published leave-year beginning date via the shared core's
     * fact-sheet lookup. Any failure — network, page changes, bridge errors —
     * is silent and returns null so the setup flow keeps its local defaults.
     */
    override suspend fun opmLeaveYearStart(year: Int): LocalDate? = withContext(Dispatchers.IO) {
        val result = lookupResult(
            JSONObject()
                .put("schema_version", 1)
                .put("year", year),
        ) ?: return@withContext null
        result.optString("leave_year_start", "")
            .takeIf { it.isNotEmpty() && it != "null" }
            ?.let { runCatching { LocalDate.parse(it) }.getOrNull() }
    }

    /**
     * The network-free setup defaults: the standard grid (or the explicit
     * successor) and the saved-config accrual projection, computed by the
     * shared core. A bridge or envelope failure is silent and returns null,
     * leaving the setup form unfilled for manual entry.
     */
    override suspend fun setupDefaults(request: SetupDefaultsRequest): SetupDefaultsResult? =
        withContext(Dispatchers.IO) {
            val body = JSONObject()
                .put("mode", "setup_defaults")
                .put("year", request.year)
                .apply {
                    request.successorStart?.let { put("successor_start", it.toString()) }
                    request.configJson?.let { put("config", it) }
                }
            val result = lookupResult(body) ?: return@withContext null
            val start = result.optString("leave_year_start", "")
                .takeIf { it.isNotEmpty() && it != "null" }
                ?.let { runCatching { LocalDate.parse(it) }.getOrNull() }
                ?: return@withContext null
            val count = result.optInt("pay_period_count", -1)
            if (count <= 0) return@withContext null
            val annual = result.optDouble("annual_accrual", Double.NaN).takeIf { it.isFinite() }
                ?: return@withContext null
            val sick = result.optDouble("sick_accrual", Double.NaN).takeIf { it.isFinite() }
                ?: return@withContext null
            SetupDefaultsResult(
                leaveYearStart = start,
                payPeriodCount = count,
                annualAccrual = annual,
                sickAccrual = sick,
            )
        }

    /**
     * The live published schedule and its Python-computed count. Any
     * failure is silent and returns null; the local standard defaults stand.
     */
    override suspend fun publishedSchedule(year: Int): PublishedLeaveYearSchedule? =
        withContext(Dispatchers.IO) {
            val result = lookupResult(
                JSONObject()
                    .put("mode", "published_schedule")
                    .put("year", year),
            ) ?: return@withContext null
            val start = result.optString("leave_year_start", "")
                .takeIf { it.isNotEmpty() && it != "null" }
                ?.let { runCatching { LocalDate.parse(it) }.getOrNull() }
                ?: return@withContext null
            val count = result.optInt("pay_period_count", -1)
            if (count <= 0) return@withContext null
            PublishedLeaveYearSchedule(leaveYearStart = start, payPeriodCount = count)
        }

    /**
     * Run one lookup-mode call on the creation module and return the
     * ok-verified result object, or null on any failure. Lookup failures
     * are normal null results, never errors.
     */
    private fun lookupResult(request: JSONObject): JSONObject? {
        val raw = try {
            Python.getInstance().getModule("useorlose_creation")
                .callAttr("opm_leave_year_start", request.toString()).toString()
        } catch (_: Throwable) {
            return null
        }
        val envelope = runCatching { JSONObject(raw) }.getOrNull() ?: return null
        if (!envelope.optBoolean("ok")) return null
        return envelope.optJSONObject("result")
    }

    /** Send one envelope to the bridge module and return the ok-verified response. */
    private suspend fun invoke(request: JSONObject): JSONObject = withContext(Dispatchers.IO) {
        val payload = JSONObject(request.toString()).put("schema_version", 1)
        val raw = try {
            Python.getInstance().getModule("useorlose_creation").callAttr("create", payload.toString()).toString()
        } catch (error: Throwable) {
            throw CoreError.Unexpected("Creation call failed: ${error.message}", error)
        }
        val envelope = try {
            JSONObject(raw)
        } catch (error: Exception) {
            throw CoreError.Unexpected("Creation bridge returned non-JSON text.", error)
        }
        if (!envelope.optBoolean("ok")) {
            throw CoreError.fromErrorObject(envelope.optJSONObject("error") ?: JSONObject())
        }
        envelope
    }

    private fun parseFiles(result: JSONObject): Map<String, String> {
        val files = mutableMapOf<String, String>()
        val filesObject = result.optJSONObject("files") ?: JSONObject()
        for (key in filesObject.keys()) {
            files[key] = filesObject.getString(key)
        }
        return files
    }

    private suspend fun call(request: JSONObject): CreationResult =
        withContext(Dispatchers.IO) {
            // The creation module reads the envelope fields at the top level
            // (operation, year, ...) alongside schema_version.
            val envelope = invoke(request)
            val result = envelope.optJSONObject("result")
                ?: throw CoreError.Unexpected("Creation bridge returned ok=true without a result.")
            val files = parseFiles(result)
            val previewObject = result.getJSONObject("preview")
            CreationResult(
                files = files,
                preview = CreationPreview(
                    year = previewObject.getInt("year"),
                    start = LocalDate.parse(previewObject.getString("start")),
                    end = LocalDate.parse(previewObject.getString("end")),
                    payPeriodCount = previewObject.getInt("pay_period_count"),
                    firstPayPeriod = LocalDate.parse(previewObject.getString("first_pay_period")),
                    annualAccrual = previewObject.getDouble("annual_accrual"),
                    sickAccrual = previewObject.getDouble("sick_accrual"),
                    openings = previewObject.optJSONObject("openings")?.let { openings ->
                        val map = mutableMapOf<String, Double>()
                        for (key in openings.keys()) {
                            map[key] = openings.getDouble(key)
                        }
                        map
                    } ?: emptyMap(),
                    nextAccrual = previewObject.optJSONObject("next_accrual")?.let { next ->
                        NextAccrual(
                            date = LocalDate.parse(next.getString("date")),
                            annual = next.getDouble("annual"),
                            sick = next.getDouble("sick"),
                        )
                    },
                    standardSchedule = previewObject.optBoolean("standard_schedule", false),
                ),
            )
        }
}
