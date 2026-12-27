package com.westmouthbay.useorlose.calendar

import com.westmouthbay.useorlose.core.CoreError
import com.westmouthbay.useorlose.core.DayEditorRow
import com.westmouthbay.useorlose.core.ParentalQuestion
import java.time.LocalDate

/** The editor modes: replace one existing group or add a single entry. */
enum class EditMode {
    EDIT,
    ADD,
}

enum class DayEditStep {
    FORM,
    REVIEW,
}

/** The originating edit context preserved across a setup handoff. */
data class EditorDraft(
    val date: LocalDate,
    val mode: EditMode,
    val category: String,
    val direction: String,
    val hoursText: String,
    val comment: String,
)

/** One selectable group on the tapped date (category + direction). */
data class EditGroup(
    val category: String,
    val direction: String,
    val totalHours: Double,
    val entryCount: Int,
)

/** One current-group row shown by "View the N current entries" (issue #100). */
data class EntryDetail(
    val hours: Double,
    val status: String,
    val description: String,
)

data class DayEditUiState(
    val date: LocalDate? = null,
    /** The containing year resolved from the store, or null when uncovered. */
    val year: Int? = null,
    val mode: EditMode = EditMode.EDIT,
    val step: DayEditStep = DayEditStep.FORM,
    val groups: List<EditGroup> = emptyList(),
    val addDirections: Map<String, List<String>> = emptyMap(),
    val dayRows: List<DayEditorRow> = emptyList(),
    val selectedCategory: String? = null,
    val selectedDirection: String? = null,
    val hoursText: String = "",
    val comment: String = "",
    /** The current group's rows shown by "View the N current entries". */
    val entryDetails: List<EntryDetail> = emptyList(),
    /**
     * The shared-core time increment for the hour hint, or null until the
     * day options load. A missing-year or error state presents no invented
     * hint.
     */
    val incrementHours: Double? = null,
    val defaultStatus: String = "planned",
    val preview: com.westmouthbay.useorlose.core.EditPreview? = null,
    val previewedFiles: Map<String, String>? = null,
    /** The store generation at preview time; saves must match it. */
    val previewedBase: String? = null,
    /** The reviewed edit identity and pending questions from the shared check (6A). */
    val reviewId: String? = null,
    val writeTimestamp: String? = null,
    val questions: List<ParentalQuestion> = emptyList(),
    val loading: Boolean = false,
    val error: CoreError? = null,
    val published: Boolean = false,
    val stale: Boolean = false,
    /** True when a returned mixed review was invalidated by a store change. */
    val reviewChanged: Boolean = false,
) {
    /** Other groups and protected rows stay visible in the edit review. */
    val untouchedRows: List<DayEditorRow>
        get() = dayRows.filterNot {
            mode == EditMode.EDIT && it.editable && it.category == selectedCategory && it.direction == selectedDirection
        }

    /** True when the tapped date lies outside every stored leave year. */
    val yearMissing: Boolean
        get() = year == null
}
