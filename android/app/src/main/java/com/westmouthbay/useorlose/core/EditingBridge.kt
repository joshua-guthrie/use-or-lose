package com.westmouthbay.useorlose.core

import com.chaquo.python.Python
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.time.LocalDate

/**
 * The typed write-side day-editing surface over the bridge module
 * `useorlose_editing`, which mirrors the CLI writes (set-day group
 * replacement and add) over the shared pure core. Returns candidate files for
 * the I04 store publisher plus a preview. All calls run off the main thread
 * and map failures to [CoreError].
 */

data class EditDayRequest(
    val year: Int,
    val date: LocalDate,
    val category: String,
    val direction: String,
    val hours: Double,
    val comment: String?,
    val files: Map<String, String>,
    /** A pair: only supplied when answering a parental question from a review. */
    val reviewId: String? = null,
    val writeTimestamp: String? = null,
)

data class AddEntryRequest(
    val year: Int,
    val date: LocalDate,
    val category: String,
    val direction: String,
    val hours: Double,
    val comment: String,
    val status: String,
    val files: Map<String, String>,
    /** A pair: only supplied when answering a parental question from a review. */
    val reviewId: String? = null,
    val writeTimestamp: String? = null,
)

/** One shared save-time question the user must answer before a write (6A). */
data class ParentalQuestion(
    val code: String,
    val field: String,
    val message: String,
    val date: LocalDate,
    val transactionIds: List<String>,
)

data class EditDayPreview(
    val year: Int,
    val date: LocalDate,
    val category: String,
    val direction: String,
    val beforeHours: Double,
    val afterHours: Double,
    val removedTransactionIds: List<String>,
    val createdTransactionIds: List<String>,
    val comment: String,
    val protectedRows: List<String>,
)

data class AddEntryPreview(
    val year: Int,
    val date: LocalDate,
    val category: String,
    val direction: String,
    val hours: Double,
    val comment: String,
    val status: String,
    val createdTransactionIds: List<String>,
)

/** Individual rows that cannot be consolidated (routes to I09 correction). */
data class MixedMetadataRow(
    val id: String?,
    val category: String,
    val direction: String?,
    val hours: Double,
    val status: String?,
    val source: String?,
    val description: String,
    /** True when the row is generated carryover provenance. */
    val carryoverGenerated: Boolean = false,
)

data class MixedMetadataPreview(
    val year: Int,
    val date: LocalDate,
    val category: String,
    val direction: String,
    val rows: List<MixedMetadataRow>,
    /** The blocked group's non-editable rows and same-date generated activity. */
    val protectedRows: List<MixedMetadataRow> = emptyList(),
)

data class CorrectEntryRequest(
    val year: Int,
    val transactionId: String,
    val hours: Double,
    val reason: String,
    val date: String?,
    val category: String?,
    val direction: String?,
    val ledgerJson: String,
)

data class DeleteEntryRequest(
    val year: Int,
    val transactionId: String,
    val ledgerJson: String,
    /** The verified snapshot's files, used for the reviewed balance preview. */
    val files: Map<String, String> = emptyMap(),
)

data class CorrectEntryPreview(
    val year: Int,
    val transactionId: String,
    val hours: Double,
    val reason: String,
)

data class DeleteEntryPreview(
    val year: Int,
    val transactionId: String,
    val category: String?,
    val entryDate: LocalDate?,
    val entryDateBalanceHours: Double?,
    val leaveYearEnd: LocalDate?,
    val yearEndBalanceHours: Double?,
)

sealed interface EditPreview {
    data class Day(val value: EditDayPreview) : EditPreview
    data class Add(val value: AddEntryPreview) : EditPreview
    data class Mixed(val value: MixedMetadataPreview) : EditPreview
    data class Correct(val value: CorrectEntryPreview) : EditPreview
    data class Delete(val value: DeleteEntryPreview) : EditPreview
}

data class EditResult(
    val files: Map<String, String>,
    val preview: EditPreview,
    /** Populated on Add/Edit previews (6A); null/empty on other result kinds. */
    val reviewId: String? = null,
    val writeTimestamp: String? = null,
    val questions: List<ParentalQuestion> = emptyList(),
)

data class DayEditorRow(
    val category: String,
    val direction: String,
    val hours: Double,
    val status: String,
    val effective: Boolean,
    val editable: Boolean,
    /** The stored comment/description (issue #100); empty when none. */
    val description: String = "",
)

data class DayEditorOptions(
    val choices: Map<String, List<String>>,
    val rows: List<DayEditorRow>,
    /** The shared-core time increment for the hour hint, from the saved defaults. */
    val timeIncrementHours: Double,
)

/** The editing surface the day editor consumes (fakes in tests). */
interface EditingRead {
    suspend fun dayOptions(
        year: Int,
        date: LocalDate,
        ledgerJson: String,
        /** The saved config.json text; the shared defaults resolve the hour hint. */
        configJson: String?,
    ): DayEditorOptions
    suspend fun previewEditDay(request: EditDayRequest): EditResult
    suspend fun previewAddEntry(request: AddEntryRequest): EditResult
    suspend fun correctOptions(year: Int, transactionId: String, ledgerJson: String): List<String>
    suspend fun previewCorrectEntry(request: CorrectEntryRequest): EditResult
    suspend fun previewDeleteEntry(request: DeleteEntryRequest): EditResult
}

class EditingBridge(
    /** Test-only JSON transport; production uses the Chaquopy call. */
    private val wireCall: ((String) -> String)? = null,
) : EditingRead {

    override suspend fun dayOptions(
        year: Int,
        date: LocalDate,
        ledgerJson: String,
        configJson: String?,
    ): DayEditorOptions = withContext(Dispatchers.IO) {
        val body = JSONObject()
            .put("operation", "day_options")
            .put("year", year)
            .put("date", date.toString())
            .put("ledger", ledgerJson)
        configJson?.let { body.put("config", it) }
        val envelope = invoke(body)
        val preview = envelope.getJSONObject("result").getJSONObject("preview")
        val choices = preview.getJSONObject("choices")
        DayEditorOptions(
            choices = choices.keys().asSequence().associateWith { category -> choices.stringList(category) },
            rows = preview.objectList("rows") { row ->
                DayEditorRow(
                    category = row.getString("category"),
                    direction = row.getString("direction"),
                    hours = row.getDouble("hours"),
                    status = row.getString("status"),
                    effective = row.getBoolean("effective"),
                    editable = row.getBoolean("editable"),
                    description = row.optString("description", ""),
                )
            },
            timeIncrementHours = preview.getDouble("time_increment_hours"),
        )
    }

    override suspend fun previewEditDay(request: EditDayRequest): EditResult =
        withContext(Dispatchers.IO) {
            val filesPayload = filesObject(request.files)
            val body = JSONObject()
                .put("operation", "edit_day")
                .put("year", request.year)
                .put("date", request.date.toString())
                .put("category", request.category)
                .put("direction", request.direction)
                .put("hours", request.hours)
                .put("comment", request.comment ?: JSONObject.NULL)
                .put("files", filesPayload)
            request.reviewId?.let { body.put("review_id", it).put("write_timestamp", request.writeTimestamp ?: "") }
            parseResult(invoke(body))
        }

    override suspend fun previewCorrectEntry(request: CorrectEntryRequest): EditResult =
        withContext(Dispatchers.IO) {
            val envelope = invoke(
                JSONObject()
                    .put("operation", "correct_entry")
                    .put("year", request.year)
                    .put("transaction_id", request.transactionId)
                    .put("hours", request.hours)
                    .put("reason", request.reason)
                    .put("date", request.date ?: JSONObject.NULL)
                    .put("category", request.category ?: JSONObject.NULL)
                    .put("direction", request.direction ?: JSONObject.NULL)
                    .put("ledger", request.ledgerJson),
            )
            val result = envelope.optJSONObject("result")
                ?: throw CoreError.Unexpected("Editing bridge returned ok=true without a result.")
            val preview = result.optJSONObject("preview")
            EditResult(
                files = filesOf(result),
                preview = EditPreview.Correct(
                    CorrectEntryPreview(
                        year = preview.getInt("year"),
                        transactionId = preview.getString("transaction_id"),
                        hours = preview.getDouble("hours"),
                        reason = preview.optString("reason", ""),
                    ),
                ),
            )
        }

    override suspend fun correctOptions(year: Int, transactionId: String, ledgerJson: String): List<String> =
        withContext(Dispatchers.IO) {
            val envelope = invoke(
                JSONObject()
                    .put("operation", "correct_options")
                    .put("year", year)
                    .put("transaction_id", transactionId)
                    .put("ledger", ledgerJson),
            )
            val preview = envelope.optJSONObject("result")?.optJSONObject("preview")
                ?: throw CoreError.Unexpected("Editing bridge returned ok=true without a result.")
            preview.optJSONArray("directions")?.let { array ->
                (0 until array.length()).map { array.getString(it) }
            } ?: emptyList()
        }

    override suspend fun previewDeleteEntry(request: DeleteEntryRequest): EditResult =
        withContext(Dispatchers.IO) {
            val filesPayload = JSONObject()
            for ((name, text) in request.files) {
                filesPayload.put(name, text)
            }
            val envelope = invoke(
                JSONObject()
                    .put("operation", "delete_entry")
                    .put("year", request.year)
                    .put("transaction_id", request.transactionId)
                    .put("ledger", request.ledgerJson)
                    .put("files", filesPayload),
            )
            val result = envelope.optJSONObject("result")
                ?: throw CoreError.Unexpected("Editing bridge returned ok=true without a result.")
            val preview = result.optJSONObject("preview")
            EditResult(
                files = filesOf(result),
                preview = EditPreview.Delete(
                    DeleteEntryPreview(
                        year = preview.getInt("year"),
                        transactionId = preview.getString("transaction_id"),
                        category = preview.optString("category").takeIf { it.isNotEmpty() },
                        entryDate = preview.optString("entry_date").takeIf { it.isNotEmpty() }?.let(LocalDate::parse),
                        entryDateBalanceHours = preview.optDoubleOrNull("entry_date_balance"),
                        leaveYearEnd = preview.optString("leave_year_end").takeIf { it.isNotEmpty() }?.let(LocalDate::parse),
                        yearEndBalanceHours = preview.optDoubleOrNull("year_end_balance"),
                    ),
                ),
            )
        }

    override suspend fun previewAddEntry(request: AddEntryRequest): EditResult =
        withContext(Dispatchers.IO) {
            val body = JSONObject()
                .put("operation", "add_entry")
                .put("year", request.year)
                .put("date", request.date.toString())
                .put("category", request.category)
                .put("direction", request.direction)
                .put("hours", request.hours)
                .put("comment", request.comment)
                .put("status", request.status)
                .put("files", filesObject(request.files))
            request.reviewId?.let { body.put("review_id", it).put("write_timestamp", request.writeTimestamp ?: "") }
            parseResult(invoke(body))
        }

    private suspend fun invoke(request: JSONObject): JSONObject = withContext(Dispatchers.IO) {
        val payload = JSONObject(request.toString()).put("schema_version", 1)
        val raw = try {
            wireCall?.invoke(payload.toString())
                ?: Python.getInstance().getModule("useorlose_editing").callAttr("edit", payload.toString()).toString()
        } catch (error: Throwable) {
            throw CoreError.Unexpected("Editing call failed: ${error.message}", error)
        }
        val envelope = try {
            JSONObject(raw)
        } catch (error: Exception) {
            throw CoreError.Unexpected("Editing bridge returned non-JSON text.", error)
        }
        if (!envelope.optBoolean("ok")) {
            throw CoreError.fromErrorObject(envelope.optJSONObject("error") ?: JSONObject())
        }
        envelope
    }

    private fun filesObject(files: Map<String, String>): JSONObject =
        JSONObject().apply { for ((name, text) in files) put(name, text) }

    private fun filesOf(result: JSONObject): Map<String, String> {
        val files = mutableMapOf<String, String>()
        val filesObject = result.optJSONObject("files") ?: JSONObject()
        for (key in filesObject.keys()) {
            files[key] = filesObject.getString(key)
        }
        return files
    }

    private fun JSONObject.mixedRows(key: String): List<MixedMetadataRow> =
        optJSONArray(key)?.let { array ->
            (0 until array.length()).map { index ->
                val row = array.getJSONObject(index)
                MixedMetadataRow(
                    id = row.nullableString("id"),
                    category = row.getString("category"),
                    direction = row.nullableString("direction"),
                    hours = row.getDouble("hours"),
                    status = row.nullableString("status"),
                    source = row.nullableString("source"),
                    description = row.optString("description", ""),
                    carryoverGenerated = row.optBoolean("carryover_generated", false),
                )
            }
        } ?: emptyList()

    private fun parseResult(envelope: JSONObject): EditResult {
        val result = envelope.optJSONObject("result")
            ?: throw CoreError.Unexpected("Editing bridge returned ok=true without a result.")
        val files = filesOf(result)
        val previewObject = result.optJSONObject("preview")
        val preview = when (previewObject?.optString("kind")) {
            "edit_day" -> EditPreview.Day(
                EditDayPreview(
                    year = previewObject.getInt("year"),
                    date = LocalDate.parse(previewObject.getString("date")),
                    category = previewObject.getString("category"),
                    direction = previewObject.getString("direction"),
                    beforeHours = previewObject.getDouble("before_hours"),
                    afterHours = previewObject.getDouble("after_hours"),
                    removedTransactionIds = previewObject.optJSONArray("removed_transaction_ids")
                        ?.let { array -> (0 until array.length()).map { array.getString(it) } } ?: emptyList(),
                    createdTransactionIds = previewObject.optJSONArray("created_transaction_ids")
                        ?.let { array -> (0 until array.length()).map { array.getString(it) } } ?: emptyList(),
                    comment = previewObject.optString("comment", ""),
                    protectedRows = previewObject.optJSONArray("protected_rows")
                        ?.let { array -> (0 until array.length()).map { array.getJSONObject(it).getString("id") } }
                        ?: emptyList(),
                ),
            )
            "add_entry" -> EditPreview.Add(
                AddEntryPreview(
                    year = previewObject.getInt("year"),
                    date = LocalDate.parse(previewObject.getString("date")),
                    category = previewObject.getString("category"),
                    direction = previewObject.getString("direction"),
                    hours = previewObject.getDouble("hours"),
                    comment = previewObject.optString("comment", ""),
                    status = previewObject.optString("status", "planned"),
                    createdTransactionIds = previewObject.optJSONArray("created_transaction_ids")
                        ?.let { array -> (0 until array.length()).map { array.getString(it) } } ?: emptyList(),
                ),
            )
            "mixed_metadata" -> EditPreview.Mixed(
                MixedMetadataPreview(
                    year = previewObject.getInt("year"),
                    date = LocalDate.parse(previewObject.getString("date")),
                    category = previewObject.getString("category"),
                    direction = previewObject.getString("direction"),
                    rows = previewObject.mixedRows("rows"),
                    protectedRows = previewObject.mixedRows("protected_rows"),
                ),
            )
            else -> throw CoreError.Unexpected("Editing bridge returned an unknown preview kind.")
        }
        val isReviewedDayEdit = preview is EditPreview.Day || preview is EditPreview.Add
        return EditResult(
            files = files,
            preview = preview,
            reviewId = if (isReviewedDayEdit) previewObject.requireNonNullString("review_id") else null,
            writeTimestamp = if (isReviewedDayEdit) previewObject.requireNonNullString("write_timestamp") else null,
            questions = if (isReviewedDayEdit) previewObject.questions() else emptyList(),
        )
    }

    private fun JSONObject.questions(): List<ParentalQuestion> =
        optJSONArray("questions")?.let { array ->
            (0 until array.length()).map { index ->
                val question = array.getJSONObject(index)
                ParentalQuestion(
                    code = question.getString("code"),
                    field = question.getString("field"),
                    message = question.getString("message"),
                    date = LocalDate.parse(question.getString("date")),
                    transactionIds = question.optJSONArray("transaction_ids")
                        ?.let { ids -> (0 until ids.length()).map { ids.getString(it) } } ?: emptyList(),
                )
            }
        } ?: emptyList()

    private fun JSONObject.requireNonNullString(key: String): String =
        if (isNull(key)) throw CoreError.Unexpected("Editing bridge omitted required review member $key.")
        else getString(key)
}

private fun JSONObject.nullableString(key: String): String? =
    if (isNull(key)) null else optString(key).takeIf { it.isNotEmpty() }

private fun JSONObject.optDoubleOrNull(key: String): Double? = when {
    !has(key) || isNull(key) -> null
    else -> optDouble(key).takeIf { it.isFinite() }
}
