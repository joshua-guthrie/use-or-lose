package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.gestures.detectDragGesturesAfterLongPress
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.listSaver
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInRoot
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.zIndex
import com.westmouthbay.useorlose.R
import kotlin.math.abs

// Issue #75: pinned UI copy. strings.xml is out of scope for this brief; the
// coordinator adds these resources and swaps the usages:
//   <string name="settings_summary_categories">Calendar summary categories</string>
//   <string name="summary_categories_helper">Drag to reorder. The first four show on the Calendar card, left to right.</string>
//   <string name="summary_categories_shown">Shown on the Calendar card</string>
//   <string name="summary_categories_not_shown">Not shown on the card — these still appear in Balances &amp; date.</string>
//   <string name="summary_categories_move_up">Move up</string>
//   <string name="summary_categories_move_down">Move down</string>
//   <string name="summary_categories_reorder">Reorder</string>
internal const val SUMMARY_CATEGORIES_TITLE = "Calendar summary categories"
internal const val SUMMARY_CATEGORIES_HELPER =
    "Drag to reorder. The first four show on the Calendar card, left to right."
internal const val SUMMARY_CATEGORIES_SHOWN = "Shown on the Calendar card"
internal const val SUMMARY_CATEGORIES_NOT_SHOWN =
    "Not shown on the card — these still appear in Balances & date."
internal const val SUMMARY_CATEGORIES_MOVE_UP = "Move up"
internal const val SUMMARY_CATEGORIES_MOVE_DOWN = "Move down"
internal const val SUMMARY_CATEGORIES_REORDER = "Reorder"

/** One reorder row's content height. */
private val ROW_HEIGHT = 60.dp

/** The fixed height of the divider + caption block after item 4. */
private val DIVIDER_BLOCK_HEIGHT = 44.dp

/** The first four slots are the Calendar card, left to right. */
private const val TOP_ROW_COUNT = 4

/**
 * Mutable drag state shared between the pointer-input block and the rows.
 * The 19 slot positions are measured from the live layout (the divider block
 * after item 4 means the slots are not evenly pitched, so the target slot is
 * computed against measured positions instead of a fixed pitch).
 */
private class ReorderDragState {
    var active = false
    var index = 0
    /** The dragged row's desired top in content coordinates. */
    var itemTopPx = 0f
    /** The grab point's offset inside the row (constant during the drag). */
    var grabOffsetPx = 0f
    /** The order at drag start, restored when the drag is cancelled. */
    var snapshot: List<String> = emptyList()
    /** Slot index -> measured content-coordinate top of that slot. */
    val slotTopsPx = HashMap<Int, Float>()
}

private fun <T> List<T>.move(from: Int, to: Int): List<T> {
    val moved = toMutableList()
    moved.add(to, moved.removeAt(from))
    return moved
}

/**
 * Issue #75: the drag-only "Calendar summary categories" reorder screen.
 * All 19 categories render in the configured order; the top four carry the
 * card slots, the rest sit below a divider. Rows reorder by long-press drag
 * on the handle (no third-party dependency, no up/down buttons) or through
 * the TalkBack "Move up" / "Move down" actions. Every completed change saves
 * immediately — there is no Save button.
 */
@Composable
fun SummaryCategoriesScreen(
    displayPrefs: DisplayPrefsStore?,
    onDisplaySettingsChanged: (CalendarDisplaySettings) -> Unit,
    onBack: () -> Unit,
) {
    val context = LocalContext.current
    var categories by rememberSaveable(
        stateSaver = listSaver<List<String>, String>(
            save = { it },
            restore = { it },
        ),
    ) {
        mutableStateOf(
            displayPrefs?.load()?.summaryCategories
                ?: CalendarDisplaySettings().summaryCategories,
        )
    }
    val density = LocalDensity.current
    val rowHeightPx = with(density) { ROW_HEIGHT.toPx() }
    val edgeTopPx = with(density) { 72.dp.toPx() }
    val edgeBottomPx = with(density) { 16.dp.toPx() }
    val scrollState = rememberScrollState()
    val drag = remember { ReorderDragState() }
    var contentTopPx by remember { mutableFloatStateOf(0f) }
    var contentBottomPx by remember { mutableFloatStateOf(0f) }

    fun persist() {
        val settings = (displayPrefs?.load() ?: CalendarDisplaySettings()).copy(
            summaryCategories = categories,
        )
        displayPrefs?.save(settings)
        onDisplaySettingsChanged(settings)
    }

    fun move(from: Int, to: Int) {
        if (to < 0 || to > categories.lastIndex || from == to) return
        categories = categories.move(from, to)
        persist()
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .testTag("summary_categories_screen"),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(56.dp)
                .padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack) {
                Icon(
                    Icons.AutoMirrored.Filled.ArrowBack,
                    contentDescription = context.getString(R.string.back_to_calendar),
                )
            }
            Text(
                text = stringResource(R.string.app_name),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.padding(start = 4.dp),
            )
        }
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(scrollState)
                .onGloballyPositioned { coordinates ->
                    contentTopPx = coordinates.positionInRoot().y
                    contentBottomPx = contentTopPx + coordinates.size.height.toFloat()
                }
                .padding(horizontal = 16.dp),
        ) {
            Text(
                text = SUMMARY_CATEGORIES_TITLE,
                style = MaterialTheme.typography.headlineMedium,
                modifier = Modifier.padding(vertical = 12.dp),
            )
            Text(
                text = SUMMARY_CATEGORIES_HELPER,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(bottom = 8.dp),
            )
            categories.forEachIndexed { index, category ->
                key(category) {
                    val currentIndex by rememberUpdatedState(index)
                    val dragHandleModifier = Modifier.pointerInput(Unit) {
                        detectDragGesturesAfterLongPress(
                            onDragStart = { offset ->
                                if (drag.active) return@detectDragGesturesAfterLongPress
                                drag.active = true
                                drag.index = currentIndex
                                drag.itemTopPx = drag.slotTopsPx[currentIndex] ?: 0f
                                drag.grabOffsetPx = offset.y
                                drag.snapshot = categories
                            },
                            onDrag = { change, amount ->
                                change.consume()
                                drag.itemTopPx += amount.y
                                // Auto-scroll near the viewport edges so a
                                // long drag can reach slots off screen.
                                val fingerScreenY = contentTopPx +
                                    (drag.itemTopPx + drag.grabOffsetPx) - scrollState.value
                                if (fingerScreenY < edgeTopPx) {
                                    val step = ((edgeTopPx - fingerScreenY) * 0.3f)
                                        .coerceAtMost(
                                            (scrollState.maxValue - scrollState.value).toFloat(),
                                        )
                                    if (step > 0f) {
                                        scrollState.dispatchRawDelta(step)
                                        drag.itemTopPx += step
                                    }
                                } else if (fingerScreenY > contentBottomPx - edgeBottomPx) {
                                    val step = ((fingerScreenY -
                                        (contentBottomPx - edgeBottomPx)) * 0.3f)
                                        .coerceAtMost(scrollState.value.toFloat())
                                    if (step > 0f) {
                                        scrollState.dispatchRawDelta(-step)
                                        drag.itemTopPx -= step
                                    }
                                }
                                // The dragged row's center is nearest the
                                // target slot's measured center.
                                val itemCenter = drag.itemTopPx + rowHeightPx / 2f
                                var target = drag.index
                                var bestDistance = Float.MAX_VALUE
                                for (slot in 0..categories.lastIndex) {
                                    val top = drag.slotTopsPx[slot] ?: continue
                                    val distance = abs(top + rowHeightPx / 2f - itemCenter)
                                    if (distance < bestDistance) {
                                        bestDistance = distance
                                        target = slot
                                    }
                                }
                                if (target != drag.index) {
                                    categories = categories.move(drag.index, target)
                                    drag.index = target
                                }
                            },
                            onDragEnd = {
                                drag.active = false
                                persist()
                            },
                            onDragCancel = {
                                categories = drag.snapshot
                                drag.active = false
                            },
                        )
                    }
                    ReorderRow(
                        category = category,
                        index = index,
                        dragging = drag.active && drag.index == index,
                        handleModifier = dragHandleModifier,
                        onMoveUp = { move(index, index - 1) },
                        onMoveDown = { move(index, index + 1) },
                        onSlotPositioned = { rootY ->
                            drag.slotTopsPx[index] = rootY - contentTopPx + scrollState.value
                        },
                    )
                }
                if (index == TOP_ROW_COUNT - 1) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(DIVIDER_BLOCK_HEIGHT)
                            .testTag("summary_categories_divider"),
                    ) {
                        HorizontalDivider(
                            modifier = Modifier.padding(top = 6.dp),
                            thickness = 1.dp,
                            color = MaterialTheme.colorScheme.outlineVariant,
                        )
                        Text(
                            text = SUMMARY_CATEGORIES_NOT_SHOWN,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.padding(top = 2.dp),
                        )
                    }
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun ReorderRow(
    category: String,
    index: Int,
    dragging: Boolean,
    handleModifier: Modifier,
    onMoveUp: () -> Unit,
    onMoveDown: () -> Unit,
    onSlotPositioned: (Float) -> Unit,
) {
    val context = LocalContext.current
    val highlighted = index < TOP_ROW_COUNT
    Surface(
        color = if (highlighted) {
            MaterialTheme.colorScheme.primaryContainer
        } else {
            MaterialTheme.colorScheme.surfaceVariant
        },
        shape = RoundedCornerShape(8.dp),
        tonalElevation = if (dragging) 6.dp else 0.dp,
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 3.dp)
            .zIndex(if (dragging) 1f else 0f)
            .semantics {
                customActions = listOf(
                    CustomAccessibilityAction(SUMMARY_CATEGORIES_MOVE_UP) {
                        onMoveUp()
                        true
                    },
                    CustomAccessibilityAction(SUMMARY_CATEGORIES_MOVE_DOWN) {
                        onMoveDown()
                        true
                    },
                )
                stateDescription = if (highlighted) {
                    SUMMARY_CATEGORIES_SHOWN
                } else {
                    SUMMARY_CATEGORIES_NOT_SHOWN
                }
            }
            .testTag("summary_category_row_$category"),
    ) {
        Row(
            modifier = Modifier
                .height(ROW_HEIGHT)
                .onGloballyPositioned { coordinates ->
                    // The slot's top in root coordinates; the screen turns
                    // it into content coordinates for the drag math.
                    onSlotPositioned(coordinates.positionInRoot().y)
                },
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier
                    .size(48.dp, ROW_HEIGHT)
                    .then(handleModifier)
                    .testTag("summary_drag_handle_$category"),
            ) {
                Icon(
                    Icons.Filled.Menu,
                    contentDescription = SUMMARY_CATEGORIES_REORDER,
                    tint = if (highlighted) {
                        MaterialTheme.colorScheme.onPrimaryContainer
                    } else {
                        MaterialTheme.colorScheme.onSurfaceVariant
                    },
                )
            }
            Text(
                text = BalancePresentation.fullLabel(context, category),
                style = MaterialTheme.typography.bodyLarge,
                color = if (highlighted) {
                    MaterialTheme.colorScheme.onPrimaryContainer
                } else {
                    MaterialTheme.colorScheme.onSurface
                },
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(end = 16.dp),
            )
        }
    }
}
