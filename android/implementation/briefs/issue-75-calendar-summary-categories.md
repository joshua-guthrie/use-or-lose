# Issue #75 · Calendar summary categories

Planner-owned R2 admission brief. The coder implements the single-row
four-category Calendar balance card and the drag-to-reorder Settings
sub-screen against the pinned contracts below. No code is changed by this
brief; it unlocks coder admission for issue #75 only.

- **Binds to** tree `350f6ba` (master, December 10).
- **Governed by** issue #75 and the four owner decisions recorded there
  (December 11, 2026). This brief supersedes neither; it is the slice-level
  contract for issue #75 only.
- **Risk classes:**

  | Slice | Class | Who |
  | --- | --- | --- |
  | `DisplayPrefsStore` + `CalendarDisplaySettings` (presentation prefs) | R2 | coder |
  | Calendar card one-row-of-four rendering | R2 | coder |
  | Settings sub-screen + drag reorder | R2 | coder |
  | Canonical ledger store, accounting rules, restore, packaging | **not touched** | planner-owned; coder must not touch |

---

## 0. Owner decisions (December 11, 2026) — do not re-derive

1. **Picker pool = all 19 categories**, including `holiday` and `admin`.
2. **Credit before Comp** in the default order (confirmed intentional).
3. **Always show the configured top 4, even at zero.** No skip-and-pull-next.
   A configured category with no reported value shows `0.00 h`. Usage-tracking
   categories have no balance data and show `0.00 h` on the card.
4. **Drag handles only**, no up/down arrow buttons.

Interaction with **issue #61** (recorded, do not re-litigate): #61 hides
`holiday` and `admin` from the *default* Calendar summary tiles/list/card.
#75 makes the card user-configurable, so the owner's choice is that a user who
drags `holiday`/`admin` into the top 4 **does** see them on the card. The #61
day-square and full-day-list hiding is a separate surface and is **not**
changed by #75. The card and `visibleBalances` are decoupled by this brief
(see §4), so there is no conflict.

---

## 1. Category registry and default order (single source of truth)

The canonical registry is `src/useorlose/categories.py` (`CATEGORY_POLICIES`),
19 categories. The Kotlin side already maps full labels for all 19 in
`BalancePresentation.fullLabel`. Add one Kotlin constant that lists the 19 keys
in the **default configured order** (Annual, Sick, Credit, Comp, then the
remaining 15 sorted A–Z by key):

```text
annual, sick, credit, comp,
admin, court, excused, flex, fmla, holiday, lwop, military, other, overtime,
ppl, religious_comp, restored_annual, time_off_award, travel_comp
```

Place it in `CalendarDisplaySettings`'s companion as
`DEFAULT_SUMMARY_CATEGORIES: List<String>` (19 entries, exact order above).
This is the single source of truth for the first-launch default, the
reconcile-on-load step, and the Settings sub-screen's initial list.

Card **short labels** (the `BalancePresentation.shortLabel` strings) must
resolve for all 19. Ten already exist (`cat_annual_short` … `cat_fmla_short`).
Add the nine missing short strings so the card never falls back to title-cased
keys (which would render `lwop` as "Lwop"):

| key | short label | new string |
| --- | --- | --- |
| overtime | Overtime | `cat_overtime_short` |
| admin | Admin | `cat_admin_short` |
| lwop | LWOP | `cat_lwop_short` |
| military | Military | `cat_military_short` |
| court | Court | `cat_court_short` |
| excused | Excused | `cat_excused_short` |
| holiday | Holiday | `cat_holiday_short` |
| flex | Flex | `cat_flex_short` |
| other | Other | `cat_other_short` |

The Settings sub-screen list uses the existing **full** labels
(`cat_*_full`), which already cover all 19.

---

## 2. Persistence (`DisplayPrefsStore`) — presentation prefs, outside the store

`DisplayPrefsStore` persists to `context.filesDir/useorlose_prefs.json`
(app-private, **outside** the canonical ledger store). This is a display
preference and must never enter the accounting review or the canonical store.

- `CalendarDisplaySettings` gains `summaryCategories: List<String> =
  DEFAULT_SUMMARY_CATEGORIES`.
- Persist it as a JSON string array under key `calendar_summary_categories`.

Contract for `DisplayPrefsStore`:

1. `load()` reads `calendar_summary_categories`. If the key is missing, it
   **writes the default order** (first-launch init) and returns it.
2. Reconcile on every load (idempotent):
   - keep the saved keys in saved order, **dropping** any key not in
     `DEFAULT_SUMMARY_CATEGORIES` and **de-duplicating** repeats;
   - **append** any default-order key that is missing, in default order;
   - persist the reconciled list and return it.
3. `save(settings)` writes the array back under the same key (round-trips).

This is how a future app update that adds a category appends it cleanly
behind the user's existing order, and how a removed category is dropped
without error.

---

## 3. State and wiring (minimal — reuses existing plumbing)

No new ViewModel plumbing is needed for the card:

- `AppDependencies.create` already calls `prefs.load()` and passes the result
  as `displaySettings`; `CalendarUiState` already carries `displaySettings`.
  `summaryCategories` rides along as a field of `CalendarDisplaySettings`.
- `CalendarViewModel.onDisplaySettingsChanged(settings)` already updates
  `_state.displaySettings`. The Settings sub-screen calls it after each save.

---

## 4. Calendar card — one row of four, always

In `CalendarScreen.kt`, replace `BalanceCard`'s value area (the
`visibleBalances`/`previewColumns`/`preview` path) with a direct four-slot
render. **Do not change `visibleBalances`, `previewColumns`, or `preview`** —
they are still used by the full **Balances & date** list, which is unchanged.

Pinned card contract:

1. Read `state.displaySettings.summaryCategories`, take the first **4** keys.
2. Resolve a display value for each key:

   - balance-tracked keys (`annual`, `sick`, `credit`, `comp`, `travel_comp`,
     `restored_annual`, `time_off_award`, `religious_comp`):
     `state.balance?.balances[key]` → `Hours(value)`, else `Hours(0.0)`.
   - `ppl`: `state.balance?.parental?.pplAvailableHours` → `Hours(value)`,
     else `Hours(0.0)`.
   - `fmla`: `state.balance?.parental?.fmlaRemainingHours` → `Hours(value)`,
     else `Hours(0.0)`.
   - all other keys (`overtime`, `admin`, `lwop`, `military`, `court`,
     `excused`, `holiday`, `flex`, `other`): `Hours(0.0)` always.

   No `Unavailable` value on the card (the full list keeps its own
   `Unavailable` semantics unchanged). Format with the existing
   `BalancePresentation.valueText` / `formatHours` (`"0.00 h"` for zero).

3. Render one `Row` of four equal-width cells (`weight(1f)` each), left to
   right, each cell = short label (labelSmall) over the value (titleMedium).
   Reuse the existing `BalanceValueCell` visual.
4. Loading/unavailable behavior is unchanged: when `state.balanceLoading`
   with no matching result, show the spinner; when `state.balance == null`,
   show the existing "Unavailable" text. The four slots render only when
   `state.balance != null`.
5. Keep the whole card a single tappable target → `onOpenBalances` (unchanged
   click behavior), the same `testTag("calendar_balance_card")`, and the
   `contentDescription` spoken string (now the four configured labels/values).
6. Keep the hint **only when more than 4 reportable balances exist**:
   `total = BalancePresentation.visibleBalances(balances, parental).size`
   (unchanged), `hidden = max(0, total - 4)`. When `hidden > 0`, render
   `calendar_view_all_balances` with `(total, hidden)` — e.g. the ten-value
   fixture becomes "View all 10 balances · 6 more". No hint when `hidden == 0`.
7. **Responsive:** at the reference width (≥ 320 dp) and default text scale
   (font scale < 1.3), render four across in one row. At narrower width or
   large text (font scale ≥ 1.3), render **2 × 2** (two rows of two) so
   amounts are never clipped — the same threshold `previewColumns` uses today.
   The default/target experience is one row of four.

---

## 5. Settings sub-screen — drag-only reorder

- Add route `AppRoutes.SUMMARY_CATEGORIES = "settings/summary-categories"` and
  a `composable(...)` in `UseOrLoseApp.kt` that hosts the new screen.
- Add one row to `MaintenanceSettingsScreen`, label
  **"Calendar summary categories"** (`settings_summary_categories`), tag
  `"settings_summary_categories"`, which navigates to the new route. Place it
  with the Calendar preferences rows.
- New `SummaryCategoriesScreen(displayPrefs, onDisplaySettingsChanged,
  onBack)` (same callback shape as `PreferencesScreen`). It:
  1. loads the list from `displayPrefs.load().summaryCategories` into local
     `rememberSaveable` state;
  2. renders all 19 categories in order, each row = a **drag handle** (left)
     + full label;
  3. visually distinguishes the top 4 (highlighted background) from rows 5+
     (plain), with a thin divider after item 4 and a muted caption under it:
     "Not shown on the card — these still appear in Balances & date.";
  4. reorders by **drag handle only** (long-press drag via Compose foundation
     pointer input; no third-party dependency, no up/down arrows);
  5. **saves on each drop**: write the new list to `displayPrefs.save(...)`
     and call `onDisplaySettingsChanged(...)` immediately (no separate Save
     button);
  6. exposes TalkBack **"Move up" / "Move down"** custom accessibility actions
     on each row (via `Modifier.semantics { customActions = ... }`) so
     screen-reader users can reorder without dragging; the drag handle itself
     gets a `contentDescription` such as "Reorder".

- Wording pinned: headline "Calendar summary categories"; helper line
  "Drag to reorder. The first four show on the Calendar card, left to right."

- There is no checkbox, no number entry, and no error state. Position is the
  selector: slots 1–4 are the card (left to right); dragging an item into the
  top 4 pushes the old 4th item down to slot 5 automatically.

---

## 6. Files and symbols

Read in order, then change:

1. `android/app/src/main/java/com/westmouthbay/useorlose/calendar/CalendarDisplaySettings.kt`
   — add the field + `DEFAULT_SUMMARY_CATEGORIES`.
2. `android/app/src/main/java/com/westmouthbay/useorlose/calendar/DisplayPrefsStore.kt`
   — load/save/reconcile the array.
3. `android/app/src/main/java/com/westmouthbay/useorlose/calendar/BalancePresentation.kt`
   — read `shortLabel`/`fullLabel`/`valueText`/`formatHours`/`visibleBalances`
   (the card uses them; `visibleBalances` itself is **not** changed).
4. `android/app/src/main/java/com/westmouthbay/useorlose/calendar/CalendarScreen.kt`
   — rewrite `BalanceCard`'s value area (§4).
5. `android/app/src/main/java/com/westmouthbay/useorlose/calendar/SummaryCategoriesScreen.kt`
   — new composable (§5).
6. `android/app/src/main/java/com/westmouthbay/useorlose/ui/AppRoutes.kt` and
   `android/app/src/main/java/com/westmouthbay/useorlose/ui/UseOrLoseApp.kt`
   — route + host.
7. `android/app/src/main/java/com/westmouthbay/useorlose/ui/MaintenanceSettingsScreen.kt`
   — the Settings entry row.
8. `android/app/src/main/res/values/strings.xml` — new strings (§1, §5).

**Preserve:** the canonical ledger store and its generation/recovery contract,
the accounting rules, `visibleBalances`/`previewColumns`/`preview` (still used
by the full list), the card's tap-to-open behavior, and every other screen.
Do **not** change the full **Balances & date** list order or its
`Unavailable` semantics.

---

## 7. Test matrix

Add or extend:

- **Unit (JVM):** `DisplayPrefsStore` round-trip + first-launch default +
  reconcile (missing key writes default; unknown keys dropped; missing
  canonical keys appended in default order; idempotent on second load).
  Extend `CalendarDisplaySettings` default assertion if one exists, otherwise
  add a small unit test for `DEFAULT_SUMMARY_CATEGORIES` (19 entries, first 4
  = annual/sick/credit/comp, remainder A–Z).
- **UI (androidTest):** card renders the configured top 4 in order at the
  reference size (four cells, no second row), and `2 × 2` at large font scale;
  a configured usage-tracking category shows `0.00 h`; the hint reads
  "View all 10 balances · 6 more" with the ten-value fixture and is absent
  with ≤ 4 reportable balances; tap still opens **Balances & date**.
- **UI (androidTest):** the Settings entry navigates to the sub-screen; the
  list shows all 19 in configured order with the top 4 highlighted and the
  divider after item 4; dragging an item into the top 4 reorders and pushes
  the old 4th to slot 5; the change persists and is reflected on the card
  after Back; TalkBack "Move up"/"Move down" reorder works.

Run the full Calendar balance regressions
(`T-CAL-BAL-01/02/03/05/06/08`) because `T-CAL-BAL-08`'s expectation changes
from "eight in two rows / · 2 more" to "four in one row / · 6 more".

---

## 8. Commands and expected evidence

- `./gradlew :app:testDebugUnitTest` (host JVM) — new prefs/reconcile and
  default-order tests pass.
- `./gradlew :app:connectedDebugAndroidTest` (emulator) — card, sub-screen,
  and TalkBack reorder tests pass; existing Calendar balance tests updated and
  green.
- `./gradlew :app:lintDebug` — clean.
- Record screenshots (card one-row, card 2×2 fallback, Settings entry,
  sub-screen default order, sub-screen after a drag) alongside the QA report.

---

## 9. Handoff

Deliverables: the code, updated/new tests, and a QA report under
`android/qa/reports/`. A separate linked code review approves the candidate.
Do **not** update `passdown.md`, `android/README.md`, or any spec chapter in
this brief — the planner owns the spec updates (CAL-BAL-08, T-CAL-BAL-08,
feature-parity, menu structure) as a follow-up once the owner approves this
plan. Conditions to mark complete: all acceptance cases in §7 pass on the
pinned tree and the review is linked.
