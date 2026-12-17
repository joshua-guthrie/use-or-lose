package com.westmouthbay.useorlose.calendar

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.westmouthbay.useorlose.R
import com.westmouthbay.useorlose.core.DayEntry
import com.westmouthbay.useorlose.core.MonthDay
import com.westmouthbay.useorlose.core.MonthViewResult
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.YearMonth
import java.time.format.DateTimeFormatter
import java.time.format.TextStyle
import java.util.Locale

// ---- grid and list -------------------------------------------------------

@Composable
internal fun CalendarGridOrList(
    month: MonthViewResult,
    displayMonth: YearMonth?,
    selectedDay: LocalDate?,
    today: LocalDate?,
    settings: CalendarDisplaySettings,
    fullListMode: Boolean,
    periodNumberFor: (LocalDate) -> Int?,
    yearEndFor: (LocalDate) -> LocalDate?,
    yearNumberFor: (LocalDate) -> Int?,
    context: android.content.Context,
    onOpenDay: (LocalDate) -> Unit,
) {
    BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
        // The full-width day list appears in manual mode or when seven
        // readable 48 dp targets physically cannot fit the screen width.
        if (fullListMode || maxWidth < 7.dp * 48) {
            DayList(
                month = month,
                settings = settings,
                periodNumberFor = periodNumberFor,
                yearEndFor = yearEndFor,
                yearNumberFor = yearNumberFor,
                context = context,
                onOpenDay = onOpenDay,
            )
        } else {
            MonthGrid(
                month = month,
                displayMonth = displayMonth,
                selectedDay = selectedDay,
                today = today,
                settings = settings,
                maxHeight = maxHeight,
                periodNumberFor = periodNumberFor,
                yearEndFor = yearEndFor,
                yearNumberFor = yearNumberFor,
                context = context,
                onOpenDay = onOpenDay,
            )
        }
    }
}

@Composable
private fun MonthGrid(
    month: MonthViewResult,
    displayMonth: YearMonth?,
    selectedDay: LocalDate?,
    today: LocalDate?,
    settings: CalendarDisplaySettings,
    maxHeight: Dp,
    periodNumberFor: (LocalDate) -> Int?,
    yearEndFor: (LocalDate) -> LocalDate?,
    yearNumberFor: (LocalDate) -> Int?,
    context: android.content.Context,
    onOpenDay: (LocalDate) -> Unit,
) {
    // The grid restores its scroll position when the screen returns from the
    // day route or the month picker.
    var savedScroll by rememberSaveable { mutableIntStateOf(0) }
    val gridScrollState = rememberScrollState(initial = savedScroll)
    DisposableEffect(Unit) {
        onDispose { savedScroll = gridScrollState.value }
    }
    // The grid keeps its base font size regardless of the system font-scale
    // setting: the at-a-glance calendar must not clip or reflow at large
    // text. Everything else in the app keeps scaling.
    val density = LocalDensity.current
    CompositionLocalProvider(
        LocalDensity provides Density(density.density, fontScale = 1f),
    ) {
        // The mockups render only the days of the displayed month, with
        // blank cells for the leading and trailing adjacent dates.
        val inMonth = month.days.filter { it.inDisplayMonth }
        val leading = inMonth.firstOrNull()?.date?.dayOfWeek?.let { firstDay ->
            (firstDay.value - settings.weekStart.value + 7) % 7
        } ?: 0
        val slots: List<MonthDay?> =
            List(leading) { null } + inMonth
        val paddedSlots = slots + List((7 - slots.size % 7) % 7) { null }
        val rows = paddedSlots.chunked(7)

        val headerHeight = 20.dp
        val fitsWithoutScroll =
            rows.isNotEmpty() && maxHeight > headerHeight + MIN_ROW_HEIGHT * rows.size
        if (fitsWithoutScroll) {
            // The grid fills the space between the month selector and the
            // bottom bar: every row — and every day cell — is exactly the
            // same height, computed per device. Content is top-anchored.
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(horizontal = 12.dp),
            ) {
                WeekdayHeader(settings.weekStart)
                rows.forEach { week ->
                    GridWeekRow(
                        week = week,
                        settings = settings,
                        selectedDay = selectedDay,
                        today = today,
                        periodNumberFor = periodNumberFor,
                        yearEndFor = yearEndFor,
                        yearNumberFor = yearNumberFor,
                        context = context,
                        onOpenDay = onOpenDay,
                        modifier = Modifier
                            .fillMaxWidth()
                            .weight(1f)
                            // Issue #34: the weighted share sets only the
                            // maximum; without the fill the row still sizes
                            // to its own content, which made a row with
                            // activity lines taller than an empty row.
                            .fillMaxHeight(),
                    )
                }
            }
        } else {
            // Short screens or a very tall month: the rows keep their
            // minimum height and the grid scrolls instead of clipping.
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .verticalScroll(gridScrollState)
                    .padding(horizontal = 12.dp),
            ) {
                WeekdayHeader(settings.weekStart)
                rows.forEach { week ->
                    GridWeekRow(
                        week = week,
                        settings = settings,
                        selectedDay = selectedDay,
                        today = today,
                        periodNumberFor = periodNumberFor,
                        yearEndFor = yearEndFor,
                        yearNumberFor = yearNumberFor,
                        context = context,
                        onOpenDay = onOpenDay,
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(MIN_ROW_HEIGHT),
                    )
                }
            }
        }
    }
}

/**
 * The leave entries the Calendar page shows (issue #61, corrected by
 * issue #143). Admin leave stays off the calendar page — its tiles, the
 * full list and the balance card — but remains fully visible on the day
 * route, the Balances screen, history and reports. Holiday leave IS shown
 * on the tiles and list like any other entry. The tiles and the list go
 * through this filter so a day that only carries admin leave reads as an
 * empty day on this page.
 */
private fun calendarEntries(day: MonthDay): List<DayEntry> =
    day.entries.filter { entry -> !BalancePresentation.isHiddenOnCalendarPage(entry.category) }

/**
 * The core sends one display line per entry in the same order; keep the
 * lines whose entries survive [calendarEntries] (issue #61). The guard
 * `index >= entries.size` keeps every line if the payloads ever diverge
 * in size, so a mismatch degrades to the old behavior instead of hiding
 * an unknown line.
 */
private fun calendarDisplayLines(day: MonthDay): List<String> =
    day.displayLines.filterIndexed { index, _ ->
        index >= day.entries.size || !BalancePresentation.isHiddenOnCalendarPage(day.entries[index].category)
    }

/** One grid week: seven equal-width cells, content top-anchored. */
@Composable
private fun GridWeekRow(
    week: List<MonthDay?>,
    settings: CalendarDisplaySettings,
    selectedDay: LocalDate?,
    today: LocalDate?,
    periodNumberFor: (LocalDate) -> Int?,
    yearEndFor: (LocalDate) -> LocalDate?,
    yearNumberFor: (LocalDate) -> Int?,
    context: android.content.Context,
    onOpenDay: (LocalDate) -> Unit,
    modifier: Modifier = Modifier,
) {
    Row(modifier = modifier) {
        week.forEach { day ->
            if (day == null) {
                Spacer(Modifier.weight(1f))
            } else {
                val yearEndNumber = if (yearEndFor(day.date) == day.date) {
                    yearNumberFor(day.date)
                } else {
                    null
                }
                DayCell(
                    day = day,
                    isSelected = day.date == selectedDay,
                    isToday = day.date == today,
                    markers = markersFor(
                        day,
                        settings,
                        periodNumberFor(day.date),
                        yearEndNumber,
                        context,
                    ),
                    context = context,
                    onClick = { onOpenDay(day.date) },
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxHeight(),
                )
            }
        }
    }
}

/**
 * The uniform height of every grid row in the scroll branch (issue #34).
 * It must fit the bounded worst-case cell: the day-number row, the extra
 * marker row (only when a day carries more than two markers), three tile
 * lines, and the "+N" overflow line (issue #56 raised the tile from two
 * lines to three). The day-number row is 20 sp tall with 1 dp of vertical
 * padding, the marker row is 9 dp, the tile and overflow lines are 13 sp
 * tall each, and the cell content keeps 4 dp of bottom clearance under
 * the last line: 22 + 9 + 3 x 13 + 13 + 4 = 87 dp, rounded up. The fill
 * branch derives its row height from the available space and is uniform
 * by construction; this constant also sets the fill-vs-scroll threshold.
 */
private val MIN_ROW_HEIGHT = 88.dp

@Composable
private fun WeekdayHeader(weekStart: DayOfWeek) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .testTag("calendar_weekday_header"),
    ) {
        repeat(7) { index ->
            val day = weekStart.plus(index.toLong())
            Text(
                text = day.getDisplayName(TextStyle.SHORT, Locale.getDefault()),
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
                modifier = Modifier.weight(1f),
            )
        }
    }
}

@Composable
private fun DayCell(
    day: MonthDay,
    isSelected: Boolean,
    isToday: Boolean,
    markers: List<DayMarker>,
    context: android.content.Context,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val highlighted = isSelected || isToday
    val borderColor = if (highlighted) {
        MaterialTheme.colorScheme.primary
    } else {
        MaterialTheme.colorScheme.surfaceVariant
    }
    val baseFill = if (highlighted) {
        MaterialTheme.colorScheme.surface
    } else {
        MaterialTheme.colorScheme.surfaceVariant
    }
    // Issue #126B: the day-grid tints. The holiday tint follows the same
    // display flag as the holiday marker (markersFor skips the star when
    // showHolidays is off), so hiding holidays hides the red tint too.
    // Today wins over holiday when a day is both; the gold tint sits under
    // the existing selected-day/today border and never replaces the ring.
    val fill = dayCellTintFill(
        base = baseFill,
        isToday = isToday,
        isHoliday = markers.any { it.kind == MarkerKind.HOLIDAY },
    )
    val glyphColor = if (highlighted) {
        MaterialTheme.colorScheme.primary
    } else {
        MaterialTheme.colorScheme.onSurface
    }
    val lines = calendarDisplayLines(day).map { BalancePresentation.formatDayTileLine(it) }
    val spoken = buildList {
        add(day.date.format(DateTimeFormatter.ofPattern("EEEE, MMMM d, yyyy", Locale.getDefault())))
        markers.forEach { add(it.spoken) }
        calendarEntries(day).forEach { entry ->
            val direction = entry.direction ?: ""
            add(
                "${BalancePresentation.formatHours(entry.hours)} hours " +
                    "${BalancePresentation.fullLabel(context, entry.category).lowercase()} $direction",
            )
        }
    }.joinToString(". ")

    Column(
        modifier = modifier
            .background(fill, RoundedCornerShape(8.dp))
            .border(if (highlighted) 2.dp else 1.dp, borderColor, RoundedCornerShape(8.dp))
            .clickable(onClick = onClick)
            .semantics(mergeDescendants = true) {
                contentDescription = spoken
                // Issue #126B: today's tint is visual, so the cell also
                // announces the today state to screen readers (the border
                // and tint alone are invisible to TalkBack).
                if (isToday) {
                    stateDescription = context.getString(R.string.menu_today)
                }
            }
            .testTag("calendar_day_${day.date}")
            // Issue #56 polish: bottom clearance so the last line (the
            // "+N" overflow on a four-entry day) never sits flush against
            // the tile's bottom edge.
            .padding(bottom = DAY_CELL_BOTTOM_PADDING),
        horizontalAlignment = Alignment.Start,
        verticalArrangement = Arrangement.Top,
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 4.dp, vertical = 1.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = day.date.dayOfMonth.toString(),
                style = MaterialTheme.typography.labelLarge,
                fontWeight = if (highlighted) FontWeight.Bold else FontWeight.Normal,
                color = if (highlighted) {
                    MaterialTheme.colorScheme.primary
                } else {
                    MaterialTheme.colorScheme.onSurface
                },
            )
            markers.take(2).forEach { marker ->
                Spacer(Modifier.width(2.dp))
                MarkerGlyph(marker.kind, glyphColor)
            }
        }
        if (markers.size > 2) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                markers.drop(2).forEachIndexed { index, marker ->
                    if (index > 0) {
                        Spacer(Modifier.width(2.dp))
                    }
                    MarkerGlyph(marker.kind, glyphColor)
                }
            }
        }
        lines.take(3).forEach { line ->
            DayTileLine(
                text = line,
                modifier = Modifier.padding(horizontal = 2.dp),
            )
        }
        if (lines.size > 3) {
            Text(
                text = "+${lines.size - 3}",
                style = MaterialTheme.typography.labelSmall.copy(lineHeight = DAY_TILE_LINE_HEIGHT),
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 4.dp),
            )
        }
    }
}

/**
 * The day-tile entry font: one notch below the small label size so a
 * two- or three-letter abbreviation and its rounded hours ("Cr +1.5")
 * fit the cell. [DAY_TILE_LINE_MIN_FONT_SIZE] is the readability floor.
 */
private val DAY_TILE_LINE_FONT_SIZE = 10.sp
private val DAY_TILE_LINE_MIN_FONT_SIZE = 8.sp

/**
 * The line height shared by the tile lines and the "+N" overflow line.
 * Issue #56: the default small-label line height (16 sp) put roughly a
 * third of a line of empty space between entries; 13 sp keeps the same
 * 10 sp font with tight, legible spacing so three entries fit the tile.
 */
private val DAY_TILE_LINE_HEIGHT = 13.sp

/**
 * The bottom padding of the day-cell content column (issue #56 polish):
 * keeps the last line — the "+N" overflow on a four-entry day — clear of
 * the tile's bottom edge. [MIN_ROW_HEIGHT] accounts for it.
 */
private val DAY_CELL_BOTTOM_PADDING = 4.dp

/**
 * One leave-entry line inside a day tile. The line is measured before it
 * draws: it starts at [DAY_TILE_LINE_FONT_SIZE] and steps down half a
 * point until it fits the cell width, so the abbreviation and the hours
 * stay on one line instead of wrapping or being clipped. The tile lines
 * use 2 dp of horizontal padding (the day-number row keeps 4 dp) so long
 * codes like "Admin −1.0" have the full cell width to work with. Never
 * shrinks below [DAY_TILE_LINE_MIN_FONT_SIZE].
 */
@Composable
private fun DayTileLine(
    text: String,
    modifier: Modifier = Modifier,
) {
    val baseStyle = MaterialTheme.typography.labelSmall
        .copy(lineHeight = DAY_TILE_LINE_HEIGHT)
    val textMeasurer = rememberTextMeasurer()
    BoxWithConstraints(modifier = modifier) {
        val maxWidth = constraints.maxWidth
        val fontSize = remember(text, maxWidth) {
            var size = DAY_TILE_LINE_FONT_SIZE.value
            var fitted = DAY_TILE_LINE_MIN_FONT_SIZE.value
            while (size >= DAY_TILE_LINE_MIN_FONT_SIZE.value) {
                val measured = textMeasurer.measure(
                    text = text,
                    style = baseStyle.copy(fontSize = size.sp),
                    overflow = TextOverflow.Clip,
                    softWrap = false,
                    maxLines = 1,
                    constraints = Constraints(maxWidth = maxWidth),
                )
                if (!measured.hasVisualOverflow) {
                    fitted = size
                    break
                }
                size -= 0.5f
            }
            fitted
        }
        Text(
            text = text,
            style = baseStyle.copy(fontSize = fontSize.sp),
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            maxLines = 1,
            softWrap = false,
            overflow = TextOverflow.Clip,
        )
    }
}

@Composable
private fun MarkerGlyph(kind: MarkerKind, color: Color) {
    when (kind) {
        MarkerKind.HOLIDAY -> HolidayStarGlyph(color = color)
        MarkerKind.PAYDAY -> PaydayCoinGlyph(color = color)
        MarkerKind.PERIOD_END -> PayPeriodEndFlagGlyph(color = color)
        MarkerKind.YEAR_END -> LeaveYearEndGlyph(color = color)
    }
}

@Composable
private fun DayList(
    month: MonthViewResult,
    settings: CalendarDisplaySettings,
    periodNumberFor: (LocalDate) -> Int?,
    yearEndFor: (LocalDate) -> LocalDate?,
    yearNumberFor: (LocalDate) -> Int?,
    context: android.content.Context,
    onOpenDay: (LocalDate) -> Unit,
) {
    val days = month.days.filter { it.inDisplayMonth }
    // The day list restores its position when the screen returns from the
    // day route.
    var savedIndex by rememberSaveable { mutableIntStateOf(0) }
    var savedOffset by rememberSaveable { mutableIntStateOf(0) }
    val listState = rememberLazyListState(
        initialFirstVisibleItemIndex = savedIndex,
        initialFirstVisibleItemScrollOffset = savedOffset,
    )
    DisposableEffect(Unit) {
        onDispose {
            savedIndex = listState.firstVisibleItemIndex
            savedOffset = listState.firstVisibleItemScrollOffset
        }
    }
    LazyColumn(
        state = listState,
        modifier = Modifier
            .fillMaxSize()
            .testTag("calendar_day_list"),
        contentPadding = PaddingValues(bottom = 24.dp),
    ) {
        items(days, key = { it.date.toString() }) { day ->
            val markers = markersFor(
                day,
                settings,
                periodNumberFor(day.date),
                if (yearEndFor(day.date) == day.date) yearNumberFor(day.date) else null,
                context,
            )
            val spoken = buildList {
                add(day.date.format(DateTimeFormatter.ofPattern("EEEE, MMMM d, yyyy", Locale.getDefault())))
                markers.forEach { add(it.spoken) }
                calendarEntries(day).forEach { entry ->
                    add(
                        "${BalancePresentation.entryValueText(context, entry)} " +
                            BalancePresentation.fullLabel(context, entry.category),
                    )
                }
                if (calendarEntries(day).isEmpty()) {
                    add(context.getString(R.string.day_no_entries))
                }
            }.joinToString(". ")

            val bodyParts = buildList {
                // Each row spells out its schedule events and day activity,
                // as the CALENDAR-DAY-LIST board requires. The activity
                // lines are the same filtered entries the tiles show
                // (issue #61; holiday stays visible per issue #143).
                markers.forEach { add(it.spoken) }
                calendarEntries(day).forEach { entry ->
                    val direction = entry.direction ?: ""
                    add(
                        "${BalancePresentation.shortLabel(context, entry.category)} " +
                            "${BalancePresentation.formatHours(entry.hours)} h $direction",
                    )
                }
            }
            val body = if (bodyParts.isEmpty()) {
                context.getString(R.string.day_no_entries)
            } else {
                bodyParts.joinToString(". ")
            }
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable { onOpenDay(day.date) }
                    .semantics(mergeDescendants = true) { contentDescription = spoken }
                    .testTag("calendar_day_${day.date}")
                    .padding(vertical = 6.dp, horizontal = 12.dp),
            ) {
                Surface(
                    color = MaterialTheme.colorScheme.surfaceVariant,
                    shape = RoundedCornerShape(8.dp),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = day.date.format(
                                    DateTimeFormatter.ofPattern("EEEE, MMMM d", Locale.getDefault()),
                                ),
                                style = MaterialTheme.typography.bodyLarge,
                                color = MaterialTheme.colorScheme.onSurface,
                            )
                            Text(
                                text = body,
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        Text(
                            text = "\u203A",
                            style = MaterialTheme.typography.titleLarge,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        }
    }
}
