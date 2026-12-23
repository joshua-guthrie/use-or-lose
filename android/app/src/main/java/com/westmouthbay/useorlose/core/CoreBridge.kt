package com.westmouthbay.useorlose.core

import com.chaquo.python.Python
import com.westmouthbay.useorlose.storage.StorageSnapshot
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.time.LocalDate

/**
 * One typed in-process interface to the Python read facade, served by the
 * Chaquopy module `useorlose_probe`. All calls run off the main thread and are
 * pure reads: they build the schema-1 envelope, dispatch `call`, and map the
 * JSON response onto [CoreModels]. Failures surface as [CoreError].
 */
interface CoreRead {
    suspend fun datedBalance(
        snapshot: StorageSnapshot,
        request: DatedBalanceRequest,
        localDate: LocalDate,
    ): DatedBalanceResult

    suspend fun monthView(
        snapshot: StorageSnapshot,
        request: MonthViewRequest,
        localDate: LocalDate,
    ): MonthViewResult

    suspend fun payPeriod(
        snapshot: StorageSnapshot,
        request: DateRequest,
        localDate: LocalDate,
    ): PayPeriodDetailResult

    suspend fun dayActivity(
        snapshot: StorageSnapshot,
        request: DateRequest,
        localDate: LocalDate,
    ): DayActivityResult

    suspend fun history(
        snapshot: StorageSnapshot,
        start: LocalDate,
        end: LocalDate,
        localDate: LocalDate,
    ): HistoryResult

    suspend fun expirations(
        snapshot: StorageSnapshot,
        year: Int,
        asOf: LocalDate,
        localDate: LocalDate,
    ): ExpirationsResult

    suspend fun balanceSeries(
        snapshot: StorageSnapshot,
        year: Int,
        category: String,
        localDate: LocalDate,
    ): BalanceSeriesResult

    /** The read-only Data check (T-DATA-VALIDATE-01). */
    suspend fun validate(snapshot: StorageSnapshot): ValidationResult

    /** The portable schema-v1 archive text (I16 D1-D3). */
    suspend fun exportBackup(
        snapshot: StorageSnapshot,
        exportedAt: String,
        sourceLabel: String,
        localDate: LocalDate,
    ): String

    suspend fun monthReport(
        snapshot: StorageSnapshot,
        year: Int,
        month: Int,
        localDate: LocalDate,
    ): MonthReportResult

    suspend fun yearOverYear(
        snapshot: StorageSnapshot,
        month: Int,
        day: Int,
        category: String,
        localDate: LocalDate,
    ): YearOverYearResult

    suspend fun cumulativeUsage(
        snapshot: StorageSnapshot,
        year: Int,
        categories: List<String>,
        localDate: LocalDate,
    ): CumulativeUsageResult

    suspend fun reports(
        snapshot: StorageSnapshot,
        year: Int,
        localDate: LocalDate,
    ): ReportsResult

    suspend fun parental(
        snapshot: StorageSnapshot,
        year: Int,
        asOf: LocalDate,
        localDate: LocalDate,
    ): ParentalResult

    /**
     * The scheduled year-end forecast (D4/ACCT-005): the shared scenario the
     * month payload's `scheduled_year_end` block and the CLI `use-or-lose`
     * command expose. The core resolves the real leave-year end from the
     * snapshot; the requested [asOf] only chooses the cutoff.
     */
    suspend fun yearEndBalance(
        snapshot: StorageSnapshot,
        asOf: LocalDate,
        year: Int,
        localDate: LocalDate,
    ): ScheduledYearEndResult

    /** Row 8 8B: one typed report result per family (report_data.build_report). */
    suspend fun reportResult(
        snapshot: StorageSnapshot,
        request: JSONObject,
        localDate: LocalDate,
    ): ReportResultEnvelope

    /** Row 8 8C: render one PNG or calendar PDF artifact to shared bytes. */
    suspend fun renderArtifact(request: JSONObject): RenderedArtifact

    /** Row 8 hit-region seam: `render_artifact` "png_hit_regions" (image-space taps). */
    suspend fun renderHitRegions(request: JSONObject): RenderedHitRegions

    /**
     * Issue #135: the frozen category short-code/full-name table the
     * Calendar day-tile lines use, or null when the bridge cannot serve it
     * (the Abbreviations Key then falls back to card labels only).
     */
    suspend fun categoryLabels(): List<CategoryLabel>?
}

class CoreBridge(private val python: Python = Python.getInstance()) : CoreRead {

    override suspend fun expirations(
        snapshot: StorageSnapshot,
        year: Int,
        asOf: LocalDate,
        localDate: LocalDate,
    ): ExpirationsResult = ExpirationsResult.fromJson(
        call(
            snapshot,
            JSONObject()
                .put("operation", "expirations")
                .put("year", year)
                .put("as_of", asOf.toString()),
            localDate,
        ),
    )

    override suspend fun balanceSeries(
        snapshot: StorageSnapshot,
        year: Int,
        category: String,
        localDate: LocalDate,
    ): BalanceSeriesResult = BalanceSeriesResult.fromJson(
        call(
            snapshot,
            JSONObject()
                .put("operation", "balance_series")
                .put("year", year)
                .put("category", category),
            localDate,
        ),
    )

    override suspend fun validate(snapshot: StorageSnapshot): ValidationResult {
        val files = JSONObject()
        for ((name, text) in snapshot.files) {
            files.put(name, text)
        }
        val payload = JSONObject().put("schema_version", 1).put("files", files)
        val raw = withContext(Dispatchers.IO) {
            try {
                python.getModule("useorlose_probe").callAttr("validate", payload.toString()).toString()
            } catch (error: Throwable) {
                throw CoreError.Unexpected("Validate call failed: ${error.message}", error)
            }
        }
        val envelope = JSONObject(raw)
        if (!envelope.optBoolean("ok")) {
            throw CoreError.fromErrorObject(envelope.optJSONObject("error") ?: JSONObject())
        }
        return ValidationResult.fromJson(envelope.optJSONObject("result") ?: JSONObject())
    }

    override suspend fun exportBackup(
        snapshot: StorageSnapshot,
        exportedAt: String,
        sourceLabel: String,
        localDate: LocalDate,
    ): String = rawCall(
        snapshot,
        JSONObject()
            .put("operation", "export_backup")
            .put("exported_at", exportedAt)
            .put("source_label", sourceLabel),
        localDate,
    )

    override suspend fun monthReport(
        snapshot: StorageSnapshot,
        year: Int,
        month: Int,
        localDate: LocalDate,
    ): MonthReportResult = MonthReportResult.fromJson(
        call(
            snapshot,
            JSONObject()
                .put("operation", "month_report")
                .put("year", year)
                .put("month", month),
            localDate,
        ),
    )

    override suspend fun yearOverYear(
        snapshot: StorageSnapshot,
        month: Int,
        day: Int,
        category: String,
        localDate: LocalDate,
    ): YearOverYearResult = YearOverYearResult.fromJson(
        call(
            snapshot,
            JSONObject()
                .put("operation", "year_over_year")
                .put("month", month)
                .put("day", day)
                .put("category", category),
            localDate,
        ),
    )

    override suspend fun cumulativeUsage(
        snapshot: StorageSnapshot,
        year: Int,
        categories: List<String>,
        localDate: LocalDate,
    ): CumulativeUsageResult = CumulativeUsageResult.fromJson(
        call(
            snapshot,
            JSONObject()
                .put("operation", "cumulative_usage")
                .put("year", year)
                .put("categories", org.json.JSONArray(categories)),
            localDate,
        ),
    )

    override suspend fun reports(
        snapshot: StorageSnapshot,
        year: Int,
        localDate: LocalDate,
    ): ReportsResult = ReportsResult.fromJson(
        call(
            snapshot,
            JSONObject()
                .put("operation", "reports")
                .put("year", year),
            localDate,
        ),
    )

    override suspend fun parental(
        snapshot: StorageSnapshot,
        year: Int,
        asOf: LocalDate,
        localDate: LocalDate,
    ): ParentalResult = ParentalResult.fromJson(
        call(
            snapshot,
            JSONObject()
                .put("operation", "parental")
                .put("year", year)
                .put("as_of", asOf.toString()),
            localDate,
        ),
    )

    override suspend fun yearEndBalance(
        snapshot: StorageSnapshot,
        asOf: LocalDate,
        year: Int,
        localDate: LocalDate,
    ): ScheduledYearEndResult = ScheduledYearEndResult.fromJson(
        call(
            snapshot,
            JSONObject()
                .put("operation", "scheduled_year_end")
                .put("as_of", asOf.toString())
                .put("year", year),
            localDate,
        ),
    )

    override suspend fun history(
        snapshot: StorageSnapshot,
        start: LocalDate,
        end: LocalDate,
        localDate: LocalDate,
    ): HistoryResult = HistoryResult.fromJson(
        call(
            snapshot,
            JSONObject()
                .put("operation", "history")
                .put("start", start.toString())
                .put("end", end.toString()),
            localDate,
        ),
    )

    override suspend fun datedBalance(
        snapshot: StorageSnapshot,
        request: DatedBalanceRequest,
        localDate: LocalDate,
    ): DatedBalanceResult = DatedBalanceResult.fromJson(
        call(snapshot, requestJson("dated_balance", request.asOf, request.year), localDate),
    )

    override suspend fun monthView(
        snapshot: StorageSnapshot,
        request: MonthViewRequest,
        localDate: LocalDate,
    ): MonthViewResult = MonthViewResult.fromJson(
        call(
            snapshot,
            JSONObject()
                .put("operation", "month_view")
                .put("year", request.year)
                .put("month", request.month)
                .put("calendar_year", request.calendarYear),
            localDate,
        ),
    )

    override suspend fun payPeriod(
        snapshot: StorageSnapshot,
        request: DateRequest,
        localDate: LocalDate,
    ): PayPeriodDetailResult = PayPeriodDetailResult.fromJson(
        call(snapshot, requestJson("pay_period", request.date, request.year), localDate),
    )

    override suspend fun dayActivity(
        snapshot: StorageSnapshot,
        request: DateRequest,
        localDate: LocalDate,
    ): DayActivityResult = DayActivityResult.fromJson(
        call(snapshot, requestJson("day_activity", request.date, request.year), localDate),
    )

    private fun requestJson(operation: String, date: LocalDate, year: Int?): JSONObject {
        val request = JSONObject()
            .put("operation", operation)
            .put(if (operation == "dated_balance") "as_of" else "date", date.toString())
        if (year != null) {
            request.put("year", year)
        }
        return request
    }

    private suspend fun rawCall(
        snapshot: StorageSnapshot,
        request: JSONObject,
        localDate: LocalDate,
    ): String = withContext(Dispatchers.IO) {
        val files = JSONObject()
        for ((name, text) in snapshot.files) {
            files.put(name, text)
        }
        val payload = JSONObject()
            .put("schema_version", 1)
            .put("local_date", localDate.toString())
            .put("files", files)
            .put("request", request)
        val raw = try {
            python.getModule("useorlose_probe").callAttr("call", payload.toString()).toString()
        } catch (error: Throwable) {
            throw CoreError.Unexpected("Bridge call failed: ${error.message}", error)
        }
        val envelope = try {
            JSONObject(raw)
        } catch (error: Exception) {
            throw CoreError.Unexpected("Bridge returned non-JSON text.", error)
        }
        if (envelope.optBoolean("ok")) {
            envelope.optJSONObject("result")?.toString()
                ?: throw CoreError.Unexpected("Bridge returned ok=true without a result object.")
        } else {
            throw CoreError.fromErrorObject(envelope.optJSONObject("error") ?: JSONObject())
        }
    }

    override suspend fun reportResult(
        snapshot: StorageSnapshot,
        request: JSONObject,
        localDate: LocalDate,
    ): ReportResultEnvelope = ReportResultEnvelope.fromJson(
        call(
            snapshot,
            request.put("operation", "report_result"),
            localDate,
        ),
    )

    override suspend fun renderArtifact(request: JSONObject): RenderedArtifact =
        RenderedArtifact.fromJson(artifactCall(request.put("operation", "render_artifact")))

    override suspend fun renderHitRegions(request: JSONObject): RenderedHitRegions =
        RenderedHitRegions.fromJson(
            artifactCall(request.put("operation", "render_artifact").put("format", "png_hit_regions")),
        )

    override suspend fun categoryLabels(): List<CategoryLabel>? = withContext(Dispatchers.IO) {
        val raw = try {
            python.getModule("useorlose_probe").callAttr("category_labels").toString()
        } catch (_: Throwable) {
            return@withContext null
        }
        val envelope = try {
            JSONObject(raw)
        } catch (_: Exception) {
            return@withContext null
        }
        if (!envelope.optBoolean("ok")) return@withContext null
        val result = envelope.optJSONObject("result") ?: return@withContext null
        val rows = result.optJSONArray("categories") ?: return@withContext null
        buildList {
            for (index in 0 until rows.length()) {
                val row = rows.optJSONObject(index) ?: continue
                add(
                    CategoryLabel(
                        key = row.optString("key", ""),
                        short = row.optString("short", ""),
                        full = row.optString("full", ""),
                    ),
                )
            }
        }
    }

    private suspend fun artifactCall(request: JSONObject): JSONObject = withContext(Dispatchers.IO) {
        val payload = JSONObject()
            .put("schema_version", 1)
            .put("request", request)
        val raw = try {
            python.getModule("useorlose_probe").callAttr("call", payload.toString()).toString()
        } catch (error: Throwable) {
            throw CoreError.Unexpected("Bridge call failed: ${error.message}", error)
        }
        val envelope = try {
            JSONObject(raw)
        } catch (error: Exception) {
            throw CoreError.Unexpected("Bridge returned non-JSON text.", error)
        }
        if (envelope.optBoolean("ok")) {
            envelope.optJSONObject("result")
                ?: throw CoreError.Unexpected("Bridge returned ok=true without a result object.")
        } else {
            throw CoreError.fromErrorObject(envelope.optJSONObject("error") ?: JSONObject())
        }
    }

    private suspend fun call(
        snapshot: StorageSnapshot,
        request: JSONObject,
        localDate: LocalDate,
    ): JSONObject = withContext(Dispatchers.IO) {
        val files = JSONObject()
        for ((name, text) in snapshot.files) {
            files.put(name, text)
        }
        val payload = JSONObject()
            .put("schema_version", 1)
            .put("local_date", localDate.toString())
            .put("files", files)
            .put("request", request)
        val raw = try {
            python.getModule("useorlose_probe").callAttr("call", payload.toString()).toString()
        } catch (error: Throwable) {
            throw CoreError.Unexpected("Bridge call failed: ${error.message}", error)
        }
        val envelope = try {
            JSONObject(raw)
        } catch (error: Exception) {
            throw CoreError.Unexpected("Bridge returned non-JSON text.", error)
        }
        if (envelope.optBoolean("ok")) {
            envelope.optJSONObject("result")
                ?: throw CoreError.Unexpected("Bridge returned ok=true without a result object.")
        } else {
            throw CoreError.fromErrorObject(envelope.optJSONObject("error") ?: JSONObject())
        }
    }
}
