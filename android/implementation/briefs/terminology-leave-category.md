# Terminology · Leave Category

## Admission · December 5, 2026

**Admitted (R0):** cross-app display copy, exact documentation substitutions, mockup rendering and copy regressions. No separate design and no A1-style functional acceptance. Source pin: `834d87a74679b5f7abcc3c76cec6222b78ffa74b` (row-6 admission HEAD). Line references are at that pin unless noted; identify by the old string and its enclosing control, not by line alone. This is a source survey, not a tested candidate or a release approval.

**Sequencing:** Independent of row 6; this can start now, before or after it. Do not concurrently edit the same checkout/hunks. 6A-W adds day-review resources in `strings.xml` and touches `DayEditScreen.kt`, `DayEditFlowTest.kt` and the desktop day editor/review in `main_window.py`; the 6A seam also touches `useorlose_editing.py`, `backend.py`, `commands/transactions.py`, `test_android_history_bridge.py` and day-editor tests. 6B-W adds settings resources and touches `MaintenanceFlowTest.kt`. Land overlapping hunks serially or use separate worktrees and reconcile on integration. Keep both sets of resource entries and tests, retain 6A-W’s parental review/acknowledgment and 6B-W's settings rules; recheck the listed anchors and scan any newly added visible/spoken copy before candidate checks. Use the standardized wording for new copy authored by row 6; if a frozen row-6 message or a listed anchor has actually changed, ask Sol to resolve that string, not to reopen the accounting contract. 6C is neither a dependency nor closed here.

## Frozen owner rule (December 5, 2026)

- Use **Leave Category** for labels, headings, headers and spoken labels; **Leave Categories** for a plural heading; **leave category/categories** in ordinary prose (capitalize at sentence start). The category picker prompt is **Choose a leave category**. Edit day edits a category-and-direction total: its one control is **Leave Category and Direction**, with **Choose a leave category and direction** as the empty prompt. Add entry keeps separate category and direction controls. Use **Add Leave Category** and **Replacement Leave Category** for those existing meanings.
- No **leave group**, **choose group** (including **Choose a group**), **edit group**, or **leave type(s)** for the classification, regardless of case. The only short form is **Category** in the legacy fixed-width **desktop Month report graphic** pay-period tables, balances and abbreviations legend (SVG and PNG, including the shared desktop print/PDF layout). No Android, desktop screen, board, or later report gets this exception. Keep unrelated **Event Type**, chart/report/file types, statistical time grouping, category display names and **Direction**.

## Exact writable production files and values

These tables are the complete production allowlist; only listed copy sites and the two resource call substitutions are writable. A table row with multiple locations applies separately to each location. In long prose, quoted fragments identify exact substitutions; adjacent text, punctuation, placeholders, markup and indentation stay unless shown. Report extra sites to Sol; no global replace.

### Android · six replacements, two new resources, two bindings, one bridge message

File: `android/app/src/main/res/values/strings.xml`. This is the complete inventory of leave-classification wording in resource **values** (not XML names/comments). Neither `cat_*_full` nor `cat_*_short` is a classification heading; both name individual options and stay. `day_edit_group_value` remains `%1$s \u00b7 %2$s` (e.g. `Annual leave · Use`); `day_add_direction_label` remains `Direction`.

| Resource (line) | Current value | Candidate value |
| --- | --- | --- |
| `expirations_extension_disabled` (200) | `Extensions are disabled for this leave type.` | `Extensions are disabled for this leave category.` |
| `category` (252) | `Category` | `Leave Category` |
| `maintenance_category` (324) | `Category` | `Leave Category` |
| `day_edit_group_label` (338) | `Edit group` | `Leave Category and Direction` |
| `day_edit_group_choose` (339) | `Choose a group` | `Choose a leave category and direction` |
| `day_add_group_label` (356) | `Leave type` | `Leave Category` |
| `day_add_category_choose` (new, by Add entry strings) | — | `Choose a leave category` |
| `day_add_direction_choose` (new, by Add entry strings) | — | `Choose a direction` |

| File / anchor | Current | Candidate |
| --- | --- | --- |
| `android/app/src/main/java/com/westmouthbay/useorlose/calendar/DayEditScreen.kt:356`, `AddTypeDirectionRows`, `day_add_type` empty value | `R.string.day_edit_group_choose` | `R.string.day_add_category_choose` |
| Same file:385, `day_add_direction` empty value | `R.string.day_edit_group_choose` | `R.string.day_add_direction_choose` |
| `android/bridge/src/useorlose_editing.py:141`, `_edit_day`, `NO_EDITABLE_GROUP` | `This group has no editable entries.` | `There are no editable entries for this leave category and direction.` |

No hardcoded Kotlin UI or spoken literal with the banned classification wording was found. `GroupSelector` (`DayEditScreen.kt:207,222`) keeps the existing resource bindings. `YearOverYearScreen.kt:104`, `MaintenanceScreen.kt:373` (shared by Force Balance, Change accrual and Correct starting balance), and `ExpirationsScreen.kt:217` inherit the XML replacements and are **not writable**. `DayEditScreen.kt:185–186` displays the bridge message above; do not alter error handling. Android Help is the Compose `ui/HelpScreen.kt` and `help_*` resources, not a bundled desktop HTML page; no changes there. The `leave type` at `DayEditScreen.kt:412` is a source comment, not shown/spoken; leave it. Kotlin tags, route literals, MIME types, JSON field names and projections of actual category values are not copy sites.

### Desktop Calendar · 11 sites

| File / line (relative to `src/useorlose_gui/`) | Current | Candidate |
| --- | --- | --- |
| `main_window.py:341` · day edit instructions | `Choose Use or Earn for each leave type, then enter positive hours.` | `Choose Use or Earn for each leave category, then enter positive hours.` |
| `main_window.py:357` · day edit button | `Add Leave Type` | `Add Leave Category` |
| `main_window.py:458` · replace review paragraph | `This will replace the current values for each listed leave type.` | `This will replace the current values for each listed leave category.` |
| `main_window.py:464` · replace review header | `Leave Type` | `Leave Category` |
| `main_window.py:528` · abbreviations header | `Leave Type` | `Leave Category` |
| `main_window.py:1103` · Force Balance field | `Leave category` | `Leave Category` |
| `main_window.py:1169` · expiring lots header | `Leave Type` | `Leave Category` |
| `main_window.py:1283` · transactions/History header | `Type` | `Leave Category` |
| `main_window.py:1557` · main balance table header | `Category` | `Leave Category` |
| `main_window.py:1906` · pay-period detail table header | `Type` | `Leave Category` |
| `backend.py:313` · `UseOrLoseBackend.leave_years` error surfaced by Calendar | `useorlose returned unexpected visible-category metadata.` | `useorlose returned unexpected metadata for visible leave categories.` |

Keep the already-correct Force Balance prose at `main_window.py:1083`, `CATEGORY_LABELS`, all Qt model/data keys, and the `AbbreviationsDialog` docstring at line 520 (not shown). The desktop Calendar period detail is **not** the Month graphic.

### Desktop Analytics and Planner · 28 sites (27 display/prose descriptors + one smoke assertion)

| File / line (relative to `src/useorlose_analytics/`) | Current | Candidate |
| --- | --- | --- |
| `app.py:83` · Heatmap table | `Categories` | `Leave Categories` |
| `app.py:158` · supporting transactions | `Category` | `Leave Category` |
| `app.py:457` · Seasonality tooltip | `The first three analyses choose the time grouping; Leave Type chooses usage or new credits.` | `The first three analyses choose the time grouping; Leave Category chooses usage or new credits.` |
| `app.py:459` · Seasonality label | `Leave Type` | `Leave Category` |
| `app.py:886` · Cumulative Usage notice | `Cumulative Usage: effective used hours for the selected leave types across the whole leave year. Leave records are never modified.` | `Cumulative Usage: effective used hours for the selected leave categories across the whole leave year. Leave records are never modified.` |
| `app.py:1222` · installed Help smoke assertion, not UI copy | `Replacement Leave Type` | `Replacement Leave Category` |
| `planning_view.py:137` · selector tooltip | `Choose the category shown in charts and tables and used for new tentative entries. Categories keep separate balances.` | `Choose the leave category shown in charts and tables and used for new tentative entries. Leave categories keep separate balances.` |
| `planning_view.py:140` · reserve tooltip | `Optional warning threshold for this category. A lower projected balance is reported; this does not block draft entries.` | `Optional warning threshold for this leave category. A lower projected balance is reported; this does not block draft entries.` |
| `planning_view.py:147` · selector | `Category` | `Leave Category` |
| `planning_view.py:199` · Scenario rows | `Leave Type` | `Leave Category` |
| `planning_view.py:202` · Scenario rows | `Replacement Leave Type` | `Replacement Leave Category` |
| `planning_view.py:469` · required replacement | `Choose a replacement leave type.` | `Choose a replacement leave category.` |
| `planning_view.py:477` · same-category rejection | `Replacement leave type must differ from the scheduled leave type.` | `Replacement leave category must differ from the scheduled leave category.` |
| `planning_view.py:501` · required Add category | `Choose a leave type.` | `Choose a leave category.` |
| `planning_model.py:38,47,72,82` · Daily, Events, Lots, Warnings display descriptors (four sites) | `Category` | `Leave Category` |
| `planning_model.py:65` · Capacity display descriptor | `Tentative hours by category` | `Tentative hours by Leave Category` |
| `planning_model.py:142` · Summary | `Leave Type` | `Leave Category` |
| `comparison_view.py:57` · initial button | `Categories: Annual Leave` | `Leave Categories: Annual Leave` |
| `comparison_view.py:69` · tooltip | `Choose one category or an explicit sum. Sick and purpose-restricted leave are included only when selected.` | `Choose one leave category or an explicit sum. Sick and purpose-restricted leave are included only when selected.` |
| `comparison_view.py:71` · control label | `Absence categories` | `Leave Categories` |
| `comparison_view.py:78` · description fragment | `Cumulative Usage sums effective used hours for the selected leave types across the whole leave year.` | `Cumulative Usage sums effective used hours for the selected leave categories across the whole leave year.` |
| `comparison_view.py:96` · initial status | `Select a leave year and calculate the cumulative usage for a leave type.` | `Select a leave year and calculate the cumulative usage for a leave category.` |
| `comparison_view.py:120` · updated button prefix (with trailing space) | `Categories: ` | `Leave Categories: ` |
| `comparison_model.py:13` · table header | `Category` | `Leave Category` |
| `seasonality.py:364` · display metadata label (not a dict key) | `Category` | `Leave Category` |

Count by file: 6 + 8 + 6 + 6 + 1 + 1 = **28** sites, of which **27** are display/prose descriptors (some on dormant tables/metadata), one an assertion. Keep `Event Type` at `app.py:112`. Preserve category restrictions and descriptions of physical absence; `Leave Categories` does not expand the Cumulative Usage choices. No new columns, exports, tooltip machinery, or feature changes.

### Legacy Month graphic · two sites

| File / anchor | Current | Candidate |
| --- | --- | --- |
| `src/useorlose_month_report_graphic/report.py:632` · SVG pay-period table header | `Type` | `Category` |
| Same file:842 · PNG `text(1240, y, …)` pay-period header | `Type` | `Category` |

Keep `Category` in the existing SVG balance and legend (:701,721) and PNG balance and legend (:856,877). Preserve dimensions, positions, table order and other headings. Fit (including print preview) is evidence, not authorization for redesign.

### CLI · 31 help/output sites, human projection only

Paths below are relative to `src/useorlose/`. Typer reads option help and command docstrings; `cli_app.HELP_TEXT` feeds the detailed `help` command and root help. Text record/preview syntax is not a heading: keep `category=…`, positional records and displayed IDs/values unchanged. Keep the flags/metavars and literal value choices even when neighboring prose changes.

| File / line | Current | Candidate |
| --- | --- | --- |
| `cli_app.py:45` | `Add or update one reconciled transaction by date/category/direction` | `Add or update one reconciled transaction by date, leave category, and direction` |
| `cli_app.py:47` | `List backend-recognized leave years and visible categories` | `List backend-recognized leave years and visible leave categories` |
| `cli_app.py:56` | `Compare the balance for one category across every leave year` | `Compare the balance for one leave category across every leave year` |
| `cli_app.py:63` | `Preview or create an adjacent year with category-aware carryover` | `Preview or create an adjacent year with carryover by leave category` |
| `cli_app.py:100` | `the same date, category, and direction` | `the same date, leave category, and direction` |
| `cli_app.py:103` | `Valid categories:` | `Valid leave categories:` |
| `cli_app.py:118` | `the supplied categories on a date` | `the supplied leave categories on a date` |
| `cli_app.py:119` | `zero clears active values for that category.` | `zero clears active values for that leave category.` |
| `cli_app.py:130` | `so the selected category has exactly HOURS` | `so the selected leave category has exactly HOURS` |
| `cli_app.py:142` | `when the category's configurable rule permits extensions.` | `when the leave category's configurable rule permits extensions.` |
| `cli_app.py:145` | `for that date/category/direction to the requested hours.` | `for that date, leave category, and direction to the requested hours.` |
| `cli_app.py:156` | `for one category, retaining only the final value.` | `for one leave category, retaining only the final value.` |
| `cli_app.py:192` | `leaves other transaction categories untouched.` | `leaves other leave categories untouched.` |
| `cli_app.py:205` | `Same category-aware create-only service as init --from-year; preview never writes.` | `Uses the same create-only service as init --from-year, with carryover by leave category; preview never writes.` |
| `commands/transactions.py:157` · `add` | `Remove existing same-date/category/direction transactions before adding this one.` | `Remove existing transactions with the same date, leave category, and direction before adding this one.` |
| `commands/transactions.py:237–239` · error from `core_append_entry`, human rendering only | `category: Value error, Invalid category: {category}. Valid categories: {list}.` | `category: Value error, Invalid leave category: {category}. Valid leave categories: {list}.` |
| `commands/transactions.py:269` · `set_day` | `Replace active transactions for supplied categories on this date.` | `Replace active transactions for supplied leave categories on this date.` |
| `commands/transactions.py:475` · `reconcile` | `Invalid category: {category}. Valid categories: {', '.join(TRANSACTION_CATEGORIES)}.` | `Invalid leave category: {category}. Valid leave categories: {', '.join(TRANSACTION_CATEGORIES)}.` |
| `commands/transactions.py:589` · `correct` | `Optional corrected transaction category.` | `Optional corrected leave category.` |
| `commands/transactions.py:593` · `correct` | `Find transaction by this transaction category/type.` | `Find a transaction by this leave category.` |
| `commands/transactions.py:650` · `correct` lookup | `No matching transaction on {search_date} for category {search_type}` | `No matching transaction on {search_date} for leave category {search_type}` |
| `commands/transactions.py:768–770` · `FieldValidationError` from `core_correct_entry`, human rendering only | `Value error, Invalid category: {category}. Valid categories: {list}.` | `Value error, Invalid leave category: {category}. Valid leave categories: {list}.` |
| `commands/transactions.py:958` · `types` option | `Which types to show: 'categories', 'directions', or 'both'.` | `Which to show: 'categories', 'directions', or 'both'.` |
| `commands/transactions.py:967` · `types` heading | `Supported leave categories:` | `Supported Leave Categories:` |
| `commands/balances.py:540` | `Invalid category: {category}. Valid categories: {', '.join(COMPARISON_CATEGORY_LABELS)}` | `Invalid leave category: {category}. Valid leave categories: {', '.join(COMPARISON_CATEGORY_LABELS)}` |
| `commands/forced_balance.py:33` | `Invalid category: {category}.` | `Invalid leave category: {category}.` |
| `commands/starting_balance.py:31` | `Invalid category: {category}. Valid categories: {', '.join(TRANSACTION_CATEGORIES)}.` | `Invalid leave category: {category}. Valid leave categories: {', '.join(TRANSACTION_CATEGORIES)}.` |
| `commands/accruals.py:26` | `Automatic accrual category: annual or sick.` | `Leave category for automatic accrual: annual or sick.` |
| `commands/expirations.py:50` | `Expiration tracking is supported only for {', '.join(EXPIRING_CATEGORIES)}.` | `Expiration tracking is supported only for these leave categories: {', '.join(EXPIRING_CATEGORIES)}.` |
| `commands/expirations.py:149` | `{id} is not an earned lot in an expiring category.` | `{id} is not an earned lot in an expiring leave category.` |
| `commands/data.py:579` · `validate` human output (category issue only) | `Invalid category: {cat}` | `Invalid leave category: {cat}` |

For the three projected messages keep the prefix/issue path, Rich markup, values, list ordering, output stream and exit status; `{list}` is the current list rendered by core, not a new list. Match only the known category error/template at the existing presentation boundary (e.g. category issue type plus the known prefix on `validate`); do not rewrite free-form error/user data, mutate the issue, intercept different failures, or edit `transaction_model.py`, `editing.py` or `ledger.py`. Keep `validate --json` issues byte-for-byte on the same input. Unchanged examples: `Leave category.`, `Leave category to update.`, `Only include one expiring leave category.`, `At least one leave category value is required.`, `Invalid --which value: … Use categories|directions|both` (the choices are tokens), and `Extensions are disabled for {category}.` (substitutes the actual category ID). Structured import/restore conflicts, shared planner/accounting diagnostics, raw field paths and protocol error messages are not being redefined. `importing.py`'s `Unrecognized transaction category` is a shared import validation detail, not new CLI-authored copy. Help-derived descriptions may follow Typer automatically; no MCP source/catalog/schema edits.

## Exact live document and artwork companion

Only the files and substitutions below are writable. The wording in these tables is Sol-authored; coder may integrate it verbatim and render/recapture, not author new Help/manual copy. For surprises, stop and route back to Sol. No edits to routes, links, examples' command syntax, HTML anchors, or mockup IDs, names of controls that are not part of this ruling, or behavior specified by a board.

### Bundled Help · 33 substitutions

| File / line | Current | Candidate |
| --- | --- | --- |
| `help/useorlose-calendar-help.html:57,62` | `Type` (pay period header reference); `Leave Type` (abbreviations header) | `Leave Category` at both |
| Same:86 | `each leave type`; `newly added leave types` | `each leave category`; `newly added leave categories` |
| Same:91 | `scenario name, category, and optional reserve`; `Reserves are per category` | `scenario name, leave category, and optional reserve`; `Reserves are per leave category` |
| Same:93 | `Replacement Leave Type` | `Replacement Leave Category` |
| Same:95 | `each leave type's`; `never-positive leave types`; `selected category's`; `across categories`; `Purpose-restricted categories` | `each leave category's`; `never-positive leave categories`; `selected leave category's`; `across leave categories`; `Purpose-restricted leave categories` |
| Same:96 | `existing absences across categories` | `existing absences across leave categories` |
| Same:100 | `selected leave types`; `Choose one category or an explicit sum` | `selected leave categories`; `Choose one leave category or an explicit sum` |
| `src/useorlose_analytics/help.html:12` | `choose its leave type and grouping` | `choose its leave category and grouping` |
| Same:15 | `use Absence categories`; `choose one category or an explicit sum`; `purpose-restricted categories` | `use Leave Categories`; `choose one leave category or an explicit sum`; `purpose-restricted leave categories` |
| Same:23 | `Choose a category.`; `chart/results category`; `that category`; `Each category` | `Choose a leave category.`; `chart/results leave category`; `that leave category`; `Each leave category` |
| Same:31 | `Replacement Leave Type`; `Only the category changes.` | `Replacement Leave Category`; `Only the leave category changes.` |
| Same:32 | `Date, Leave Type, Hours and Note` | `Date, Leave Category, Hours and Note` |
| Same:38 | `date, leave type, hours and note`; `Replacement Leave Type`; `Date, Leave Type, Hours and Note` | `date, leave category, hours and note`; `Replacement Leave Category`; `Date, Leave Category, Hours and Note` |
| Same:40 | `each leave type's`; `leave types whose baseline` | `each leave category's`; `leave categories whose baseline` |
| Same:41 | `selected category's` | `selected leave category's` |
| Same:42 | `same-category replacement` | `replacement with the same leave category` |

### Active specifications and architecture · 30 substitutions in 12 files

For the exact listed anchors only, the rule `leave type(s)` → `leave category/categories` preserves prose case and `Leave type` → `Leave Category` applies to a named control. The table distinguishes those uses; do not reword surrounding workflow or fixtures. Paths in this table start at the repository root (with the specified prefix).

| File (line) | Exact substitutions |
| --- | --- |
| `docs/ARCHITECTURE.md:178` | `disable Leave Type` → `disable Leave Category`. |
| `android/specification/specification.md:56` | `date, leave type, direction and hours` → `date, leave category, direction and hours`. |
| `android/specification/chapters/01-calendar/01-01-main-screen.md:11` | `the leave types and amounts` → `the leave categories and amounts`. |
| `android/specification/chapters/01-calendar/01-03-navigation-and-screens.md:53,55` | `Choose one group of editable entries by leave type and direction.` → `Use **Leave Category and Direction** to select the editable entries for the total.`; `accepts leave type, direction, hours and comment` → `accepts leave category, direction, hours and comment`. |
| `android/specification/chapters/01-calendar/01-06-force-balance.md:3,5,10,16,24` | Five `leave type` occurrences → `leave category`, including alt text; at :10 also `the selected date and type` → `the selected date and leave category`. |
| `android/specification/chapters/01-calendar/01-07-menu-structure.md:25,38` | `select the leave type` → `select the leave category`; `**Leave type**` → `**Leave Category**`. |
| `android/specification/chapters/02-ledger/02-01-ledger-and-leave-years.md:25,42,48,52` | Table header `Category` → `Leave Category`; `Let the user choose one group of ordinary editable entries before entering a new total. Label the group by leave type and direction.` → `Use **Leave Category and Direction** to select one set of ordinary editable entries before entering a new total.`; `date, leave type, direction and hours` → `date, leave category, direction and hours`; `a leave type and a target` → `a leave category and a target`. |
| `android/specification/chapters/03-reports-data/03-01-reports-data-and-preferences.md:12` | `by category, including supported choices` → `by leave category, including supported choices`; `disable the leave type choice` → `disable the **Leave Category** choice`. |
| `android/specification/chapters/03-reports-data/03-02-report-screens.md:18,22,33` | Alt text `with analysis and leave type` → `with analysis and leave category`; :22 `Analysis and Leave type drive` → `**Analysis** and **Leave Category** drive`, `supported category and activity choices` → `supported leave category and activity choices`, `Disabled Leave type remains visible` → `The disabled **Leave Category** control remains visible`; :33 `multiple absence categories` → `multiple leave categories that count toward physical absence`. |
| `android/specification/chapters/03-reports-data/03-03-data-and-settings-screens.md:71–72` | Both `leave type` occurrences → `leave category`; the old Reconcile entry flow itself is **7A**, unchanged here. |
| `android/specification/verification/acceptance-tests.md:102,153` | Both `date, leave type` occurrences → `date, leave category`. |
| `android/specification/verification/feature-parity.md:60` | `category/activity choices` → `leave category and activity choices`; `Analysis and leave type controls` → `Analysis and Leave Category controls`. |

`README.md` (root) and `android/README.md` were read: neither has an offending classification label or prose; architecture references such as `editing.replace_day_group` and “group replacement” describe the implementation, not UI. **No README edit.** `help/about-useorlose-calendar.html` is also unchanged. Operator manuals/wiki recheck against the **released** bundle is deferred to Sol (see `docs/operator-manual-specification.md:264`; its quoted 1.1.1 label is historical, not instructions). Do not change wiki/website/release copy as part of this admission; no unrelated fixes to older links, menu structure or Help routing.

### Active mockups · 22 text sites in 8 JSON sources, 13 affected PNGs

Paths in both columns below are relative to `android/specification/artwork/mockups/`. The text fragments are JSON **values**, never keys; `FORCE-BALANCE-TYPES` is a board ID and stays. Existing category item names/values stay.

| JSON / line | Current → Candidate | Only these PNGs |
| --- | --- | --- |
| `calendar.json:397,407,477` | `Choose one group to edit or add an individual entry.` → `Choose a leave category and direction to edit, or add an individual entry.`; `Edit group` → `Leave Category and Direction`; `Leave type` → `Leave Category` | `calendar-edit.png` |
| `calendar-compact.json:437` | `Edit group` → `Leave Category and Direction` | `calendar-compact-day.png` |
| `calendar-markers.json:40` | `Add leave type` → `Add Leave Category` | `calendar-markers.png` |
| `calendar-force-balance.json:26,38,43` | `Leave type` → `Leave Category`; `Force Balance · Choose a leave type and review` → `Force Balance · Choose a leave category and review`; `Choose leave type` → `Choose a leave category` | `calendar-force-balance-form.png`, `calendar-force-balance-review.png` |
| `reports.json:60,130,142,155` | `Leave type` → `Leave Category` (three); `Absence categories` → `Leave Categories` (one) | `reports-breakdowns.png`, `reports-charts.png` |
| `reports-history.json:14,27,41,61,73,85` | `Leave type` → `Leave Category` (three); `Absence categories` → `Leave Categories` (three) | `reports-seasonality-history.png`, `reports-cumulative-history.png` |
| `reports-expanded.json:16,48` | `Leave type` → `Leave Category`; `The chart opens at the same month and leave type as the report.` → `The chart opens at the same month and leave category as the report.` | `reports-chart-expand-entry.png`, `reports-heatmap-fullscreen.png` |
| `settings.json:403,856` | `More than one entry has this date, leave type and direction.` → `More than one entry has this date, leave category and direction.`; `Leave type` → `Leave Category` | `settings-reconcile.png`, `settings-adjustments.png` |

Render from repo root via `.venv/bin/python android/specification/artwork/mockups/render.py <the eight changed JSON paths> --output <staging-dir>` (existing Pillow/Lato renderer). Compare before/after and copy back only the 13 named PNGs; no edits to `render.py`, renderer fonts/layout, other board assets, or report/flow wiring. If the combined label cannot fit without a layout change, show the comparison and stop for Sol; do not shorten it. Report boards not yet implemented are copy-only design references: do not claim parity to unimplemented screens.

**Live example captures, only these nine** (recapture from the candidate on synthetic data; not a pixel retouch): `examples/useorlose-calendar-main-screen.png` (balance and period headings), `examples/useorlose-calendar-edit-leave.png`, `examples/useorlose-calendar-expiring-leave.png`, `examples/useorlose-calendar-force-balance.png`, `examples/useorlose-calendar-transactions.png`, `examples/useorlose-analytics-seasonality.png`, `examples/useorlose-analytics-calendar-heatmap.png`, `examples/useorlose-analytics-supporting-transactions.png`, and `examples/month-report-sample.png`. The old captures show the nonstandard terms; leave unaffected examples and published historical assets alone. Branding-only recaptures and wiki/website screenshot replacement are not part of this task.

## Do not touch

- Keep all existing Android resource names (notably `category`, `maintenance_category`, `day_edit_group_label`, `day_edit_group_choose`, `day_edit_group_value`, `day_add_group_label`), formatting placeholders, `testTag`s (`day_edit_group`, `day_add_type`, `day_add_direction`, `maintenance_category`, `yoy_category`, etc.), Kotlin symbols (`onSelectGroup`, `GroupSelector`, `EditGroup`, `groups`, `AddTypeDirectionRows`, `selectedCategory`/`selectedDirection`), bridge operations (`edit_day`, `add_entry`), field names and route arguments. Only the two new resource names above are approved.
- Keep Python names, e.g. `replace_day_group`, `CATEGORY_LABELS`, `_category_display_text`, `category`, `categories`, `search_type`, `category_combo`, `visible_categories`; error/status/source codes including `NO_EDITABLE_GROUP` and `INVALID_CATEGORY`; CLI commands/aliases (`types`, `correct`, `set-day`, etc.), flags (`--category`, `--search-type`, `--which`, etc.), help example syntax/metavars (`CATEGORY`), option defaults/choices/semantics, exit codes and record formats. No recasing/renaming category IDs/labels, directions, data/model keys, serialized warnings, JSON/CSV/bridge schemas, or changes to existing ledger, configuration, scenario, cache or fixture bytes. Presentation strings are not model keys.
- No build scripts, Gradle files, dependencies, installers, release artifacts, accounting/storage or restore algorithms, fixture builders/manifests, `android/qa/fixtures/**`, or `android/qa/golden/**`. No production file or test outside the allowlist. `passdown.md` is explicitly read-only for this task, as are other passdowns, old briefs, `CHANGELOG.md`, `android/deliverables/**`, historical QA reports/screenshots under `android/qa/{reports,evidence}/`, and existing code reviews under `android/reviews/`. In particular do not replace old I08 day-edit/Add, I10 Force Balance, I15 report captures, or the associated reports/reviews, even if their text now fails the new vocabulary. Add only the named candidate records below.

## Test-file allowlist and candidate evidence

All commands and assertions below are candidate gates, **not yet run**. Work from disposable stores; check the [Editable day fixture](../../qa/fixtures/editable-fixture/editable-day-2026.manifest.json) tree `372b4c728e79a17da89ddf04e6faf8537407f8ab2132ee611251f804e857046e`, the [Calendar 2026 fixture](../../qa/fixtures/calendar-2026.manifest.json) tree `03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`, and use the existing History fixture for `MaintenanceFlowTest`. Keep the existing Jan 16, 2026 / `America/New_York` clock setup and all existing behavior assertions.

### Android and bridge

Only these device test files, relative to `android/app/src/androidTest/java/com/westmouthbay/useorlose/calendar/`, and the named host bridge test below may change. Assert literal English copy, not `getString` of the same production resources. For each affected displayed screen inspect merged and/or unmerged Compose `Text` and `ContentDescription` (as needed for the control) for banned classification copy; do not scan `TestTag`. Test TalkBack separately, not by assuming a tag or a source string is what it speaks.

| Test file / case | Required assertion |
| --- | --- |
| `DayEditFlowTest.kt::editDayReplacesOnlyTheReviewedGroupAndSaves` | Jan 16, open Edit activity. Before selecting, assert `Leave Category and Direction` and `Choose a leave category and direction` within `day_edit_group`; pick `Annual leave · Use` and verify the same pair is shown. Keep 3 → 3.5 h, 88.5 h after confirm, and existing mixed/protected-row regressions. |
| `DayEditFlowTest.kt::addEntryOffersSickLeaveOnAnEmptyDayAndAnAnnualOnlyDay`, `captureDayAddEntry`, `captureDayEditScreens` | Before selection assert `Leave Category`, `Direction`, `day_add_type` reads `Choose a leave category` and `day_add_direction` reads `Choose a direction` and is disabled. After selecting Sick leave, keep the existing default `Use`, save and verify `planned`, date and 1 h; don't change enablement/defaulting to expose the empty prompt. In the capture case use `day_add_type`, not `onAllNodesWithText("Choose a group").onFirst()`. Capture both forms before and after selection plus edit review. |
| `MaintenanceFlowTest.kt::forceBalanceRecordsTheExactAdjustment`; add `maintenanceFormsShowLeaveCategory` | Force Balance, Change accrual and Correct starting balance each show `Leave Category` on the existing `maintenance_category` field, not `Category`; keep the exact adjustment assertions. For the additional read-only check, open both maintenance forms via Settings and Back without saving. |
| `YearOverYearTest.kt::changingTheCategoryUpdatesTheValues` | `yoy_category` exposes `Leave Category`; select another category and keep existing value/label assertions, including the existing leap-day case in the same file. |
| New `ExpirationsTerminologyTest.kt::nonextendableLotExplainsLeaveCategory` | Use `CalendarUiTestBase` and overlay one effective PPL earned grant dated Jan 11, 2026 at 480 h and a 40-hour captured tour in the test's disposable store before rendering (no committed fixture changes). From Settings (`tab_settings`) → Expiring leave (`settings_expirations`) open `expiring_lot_ppl`; assert `Extensions are disabled for this leave category.` and no `expirations_save` action. |
| `tests/test_android_history_bridge.py::test_no_editable_group_uses_leave_category_and_direction_copy` (new case) | Call actual bridge `_edit` / `_call` with `edit_day` for an absent `annual`/`used` pair on an in-year date, using `_ledger_with()` with no rows and the request format at the integrated base (`ledger` at survey pin, `files` for this operation after 6A). Assert `ok:false`, unchanged `NO_EDITABLE_GROUP` and field `category`, exact new message and no `result`/files. |

### Desktop and CLI

Use Qt offscreen and actual widget text/headers, not renamed constants alone. The following are the only writable desktop/CLI test files; add assertions to the named cases (or add the explicitly new cases).

| File / case | Required assertion |
| --- | --- |
| `tests/test_gui_day_edit_dialog.py::test_new_leave_type_defaults_to_use_and_never_accepts_negative_hours` and `::test_save_day_preview_dialog_lists_existing_and_new_values_without_signs` | Assert the rendered instruction, find and exercise the actual `Add Leave Category` button, and assert the review explanation and `Leave Category` column with the same signed/use/earn behavior. Keep the old test name if referenced. |
| `tests/test_gui_abbreviations.py::test_abbreviations_dialog_uses_complete_noneditable_table`; `tests/test_gui_balance_table.py::test_balance_table_headers_follow_left_aligned_text`; `tests/test_gui_pay_periods.py::test_gui_renders_separate_table_for_each_visible_pay_period` | Update just the header expectations to `Leave Category`, preserve exact remaining columns and alignments. |
| `tests/test_gui_transactions_view.py::test_view_leave_transactions_uses_backend_and_filters_zero_rows`; `tests/test_gui_tools_menu.py::test_force_balance_dialog_calls_backend_and_refreshes`; `tests/test_parental_gui.py::test_expiration_dialog_shows_source_window_schedule_and_loss` | Assert real History/expiring lots headers and Force Balance field label (`Leave Category`). Instantiate the real dialogs or stub only `exec()` for the wording check; the first two baseline cases stub entire dialogs. Preserve backend and workflow assertions. |
| `tests/test_analytics_gui.py::test_seasonality_exactly_two_selectors_preserve_analysis_and_option_state`; add `::test_heatmap_and_supporting_transactions_leave_category_headers` | Assert Seasonality's QLabel and selector tooltip; retain disabled selector state on overtime/net, choices and amounts. In populated Heatmap and a supporting-transaction drilldown assert actual `Leave Categories` and `Leave Category` headers respectively. |
| `tests/test_planning_gui.py::test_planner_uses_starting_date_unified_rows_and_two_result_tabs`; `tests/test_planning_model.py::test_planner_summary_is_baseline_four_columns_with_latest_minimum_date_and_filters` | Assert real form/headers, including `Replacement Leave Category` and Summary/Daily `Leave Category`; update the display-side model assertion without modifying keys. In the existing GUI case open actual bundled Planner Help and assert it uses `Replacement Leave Category` and does not contain a banned leave classification phrase. |
| `tests/test_usage_comparison_gui.py::test_controls_reuse_cached_sources_and_keep_exact_result` | Assert `Leave Categories`, the initial `Leave Categories: Annual Leave` and the prefix after changing selection; assert `("category", "Leave Category")` in the model's `Source transactions` columns (not the cumulative daily chart table). Keep identical selection keys/results. |
| `tests/test_month_report_graphic.py::test_render_svg_applies_issue_28_cosmetic_layout`; add `::test_png_pay_period_uses_short_category_heading` | Assert SVG `Category` in the pay-period header alongside `Earned`, not just anywhere in the SVG (there are existing matching headings); reject `Type` and `Leave Category` as standalone graphic headings. In PNG record actual `ImageDraw.text` calls at the pay-period header coordinates and check the short heading, not just successful file generation. Keep the existing 800/1920/3840-width layout checks. |
| New `tests/test_leave_category_cli.py::test_help_and_types_use_leave_category` | Use `typer.testing.CliRunner` with the actual `useorlose.cli.app`. Assert `correct --help` includes both new option descriptions and the same flags; `types --which categories` has `Supported Leave Categories:` and the same category tokens/order, no directions header. Assert detailed `help`, `add --help`, `set-day --help`, `accrual-change --help` use listed prose and preserve example flags/values. Normalize ANSI, rich box/wrapping only for assertions. |
| Same new file `::test_category_diagnostics_and_structured_output_remain_compatible` | On disposable initialized 2026 store with one real annual use, invoke invalid-category `add`, `correct` (non-preview; valid ID), and `compare-leave-balances`, plus wrong `--search-type` lookup. Expect exit 2 for invalid category, exit 1 for no match, new human wording and no ledger change. In a separate copy inject a bogus transaction category; compare `validate` text to `validate --json` (old JSON issue message/path intact, exit 2). Compare `list --json`, `correct --preview --json` on the same fixture/input against the implementation base and check exit codes and identical data; keep the non-JSON preview's `date=… category=… direction=… hours=…`. Use isolated input/CLI invocation and no shared developer store. |
| `tests/test_starting_balance.py::test_starting_balance_set_rejects_invalid_category` | Add an assertion on captured diagnostic output `Invalid leave category: bogus.` (not on the input `reason`); maintain exit 2 and check the rejected call leaves the ledger unchanged. |

### Candidate checks and visual comparison

1. From `android/`, set `JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64` and prepend `$PWD/../.venv/bin` (Python 3.13) to `PATH`. Run `./gradlew :app:assembleDebug :app:lintDebug :app:testDebugUnitTest` and `./gradlew :app:connectedDebugAndroidTest` on the pinned API 36 AVD or candidate device. From repo root run `QT_QPA_PLATFORM=offscreen make PYTHON=.venv/bin/python check` (named tests plus full check). Report actual exit results, not just that a candidate builds.
2. **Android evidence:** Capture Edit day empty + selected pair + review, Add entry empty (both prompts) + selected, Force Balance form and review, Change accrual and Correct starting balance forms, Year over year with selector visible/open, and nonextendable Expiring lot detail. Compare day forms with `calendar-edit.png` / `calendar-compact-day.png`, Force Balance with `calendar-force-balance-{form,review}.png`, year selector with its panel in `reports-charts.png`, and other affected screens with the corresponding board or same-fixture baseline where the design is ahead of runtime. Record a narrow/large-text pass (long combined label and both Add prompts fit, no clipping/overlap or hidden action) and a TalkBack pass (labels and distinct prompts are read, selected category/direction pair and control actions still understandable). Record any existing mockup differences separately; no redesign in this patch.
3. **Desktop evidence:** Capture Calendar month showing balances and pay-period detail, day edit and replace review, abbreviations, Force Balance, expiring lots and Transactions; Analytics Seasonality (include selector tooltip or its logged text), Heatmap, supporting transactions, Cumulative Usage, and Planner (Scenario rows and Summary/Daily headers). Capture/read the updated Help headings. Compare same fixture and selection before/after; inspect fit at normal and enlarged fonts. For the Month report compare SVG and PNG pay-period/balance/legend excerpts (and desktop print preview); check `Category` fits, no `Type` and neighboring columns unchanged. Include the nine refreshed example paths and the 13 board image comparisons. No claim of full device/design parity from these copy captures.
4. **Copy audit:** Case-insensitive search for `leave\s+(?:types?|groups?)`, `(?:choose|edit)\s+(?:an?\s+)?groups?`, and `choose\s+(?:one|the)\s+groups?`; separately check standalone `Type`, `Category` and `Categories` in classification labels, name fragments in errors, and actual CLI help/output. Inspect Android resources/Kotlin accessibility and bridge presentation, desktop UI/report/Help sources and active documentation/boards. Classify all hits as copy to correct, allowed Month short form or noncopy (identifier, example syntax, unrelated grouping/type, user content, historical record). Zero unresolved user-facing hits, no global regex replacement. This manual, scoped scan complements the automated positive tests.
5. **Evidence files (new only):** `android/qa/reports/terminology-leave-category.md` and `android/reviews/code/terminology-leave-category.md`. Raw before/after candidate captures and logs go in staging outside the tracked source (or an ignored candidate directory); link paths and candidate artifact IDs from QA, do not overwrite existing evidence. Record source base and candidate SHA, fixture identities/overlays, toolchain and device/font settings, automated results, scan/classification, visual/TalkBack comparison, CLI JSON/data/exit-code comparisons, and gaps. Fresh reviewer records a candidate-bound Pass, Fail, or Blocked verdict with QA links and stable finding IDs; this admission is not that decision.

**Exit:** All in-scope user-facing and spoken classification copy follows the rule, no banned terms or unapproved short forms remain, changed text compiles and fits, structured contracts and behaviors remain intact, and all named Android/desktop gates and candidate comparisons pass. Covers the wording only in `T-CAL-DAY-01/02`, `T-CAL-MENU-02`, `T-EXP-02`, and `T-REP-YOY-01`; no A1, no closure of row 6, and no release/integration authorization.
