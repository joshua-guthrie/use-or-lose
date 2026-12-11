# Chapter 03.03 · Data, maintenance, and settings screens

Settings groups week and display preferences, leave-year maintenance, holiday and reminder controls, data and backups, and help. Routes from Calendar or Reports open the relevant detail and return to the calling task. Show record changes before approving them. Device-owned pickers and Sharesheets are illustrative in the mockups.

[Exact Settings and Help paths](../01-calendar/01-07-menu-structure.md#settings-and-help) · [Data and preference requirements](03-01-reports-data-and-preferences.md#data-and-maintenance) · [Ledger requirements](../02-ledger/02-01-ledger-and-leave-years.md) · [Acceptance cases](../../verification/acceptance-tests.md#data-and-preferences-acceptance)

## Backups and system file picker

![Settings, data and backups, the Android share handoff, and the restore picker](../../artwork/mockups/settings-data.png)

| Callout | Interaction and states | Requirements |
| --- | --- | --- |
| 1–3 | Open Settings, then Data and backups. Show which years are on this phone and make Share backup and Restore backup easy to find. Shared backups include ledger data and comments. Report preparation status and allow retry after error. | `DATA-SHARE-01`, `DATA-RESTORE-01` |
| 4–5 | Hand the prepared backup to Android Share. For restore open Android's file picker. Dismissing either returns to the caller, with the active store intact. | `DATA-SHARE-01`, `DATA-RESTORE-01` |
| 6 | In **Settings → Data**, put **Share leave year** between **Share backup** and **Restore backup**. The action opens the picker; it does not send a file by itself. | `DATA-SHARE-YEAR-01` |

## Share leave year

![One-year and multi-year pickers, explicit selection, and a stale selection that must be made again](../../artwork/mockups/settings-share-year-picker.png)

| Callout | Interaction and states |
| --- | --- |
| 1 | Explain that the attachment includes one year’s leave records and comments, not preferences, caches or other years. Point to **Share backup** for a complete backup. Disclose that a linked year may need its predecessor on the receiving store. |
| 2–3 | List stored years newest first with their actual start and end dates. Use one scrollable single-choice list. **Share** is disabled until the user selects a year, even when there is only one option. |
| 4–5 | **Share** checks that the reviewed generation is still current. If it changed, show the fresh list with no selection and announce “Leave data changed. Choose a year again.” Require a new selection and **Share**. |

![Cancellable preparation, unavailable and retry states, and return to Data with focus on Share leave year](../../artwork/mockups/settings-share-year-states.png)

| Callout | Interaction and states |
| --- | --- |
| 7 | Announce indeterminate preparation progress. **Cancel** or Back stops the current attempt and returns to Data. Hand off only the confirmed snapshot’s selected ledger as a single JSON attachment; the Sharesheet and receiver chrome are system-owned. |
| 8–9 | Do not offer export without a verified year. Keep Recoverable on the existing recovery path. If preparation or chooser launch fails, offer **Retry** for a fresh attempt and generation check, and **Cancel** to return. |
| 10 | After cancellation or return from Android Share, restore focus to **Share leave year** in Data. No share replay or delivery confirmation. |

This is the A6 outbound follow-up, not a Calendar entry, a replacement for **Share backup**, or an SC4 prerequisite. The result is a bare JSON ledger for compatible desktop/CLI import. **Restore backup** remains the only inbound picker on Android. [Frozen contract and copy](../../../implementation/briefs/share-leave-year.md#contract-and-admission--december-2-2026) · [Acceptance 01–03](../../verification/acceptance-tests.md#share-leave-year-acceptance)

## Restore review and recovery

![Restore preview with merge and replace choices, a result, invalid backup, and interrupted restore recovery](../../artwork/mockups/settings-restore.png)

| Callout | Interaction and states | Requirements |
| --- | --- | --- |
| 1–3 | Show the source filename, candidate years, record collisions and affected settings and caches for the selected mode. A verified Empty restore with no supplied config lists the staged `config.json` add and its blank-setup defaults, separately from imported year facts; disclose any reviewed normalization or merge. Unchanged accepted input passes through verbatim. A failed validation disables confirmation. Confirm changes only from a current, complete preview. | `DATA-RESTORE-01`, `DATA-RESTORE-02` |
| 4–6 | Show applied or retained record counts on ordinary success, a cause and another-picker action on rejection, and a recovery action after interruption. Recovery takes priority over displaying incomplete data. The ordinary result shown in the board does not replace the separate defaults acknowledgment below. | `DATA-RESTORE-01` |

### First-use defaults acknowledgment

After verified completion of the same live apply that added staged defaults,
show a dedicated **Default settings applied** screen once. Display “This backup
had no saved settings. Use or Lose is using defaults. Review them in
Settings → Preferences.” The sole action is **OK**; the Preferences text is
guidance, not a link or a required visit. Back does not dismiss this screen.
OK clears it immediately and reveals Calendar refreshed from the committed
generation. Rotation preserves the active screen; process restart or a later
restore never replays it. No acknowledgment on preview, cancel, a failed or
stale apply, no-change, or config-bearing restore. Keep ordinary success and
no-change feedback for those successful routes. The December 2 sign-off
supersedes the original direct-to-Calendar board for this one path; see the
[SC3 annotated screen spec](../../../implementation/briefs/storage-compatibility-plan.md#sc3-acknowledgment-screen-mockup) for the pending additions to the `settings-restore` board and visual review.

## Manual payroll review

This workflow is for correcting or marking one existing ledger entry as verified after you compare it with a timecard or pay statement you have open elsewhere. You read the payroll record yourself and type the verified hours. The app uses only the entries already saved in Use or Lose. It does not import statements, find payroll discrepancies automatically, or reconcile an entire pay period.

![Choose a stored transaction and review the manually entered change](../../artwork/mockups/settings-reconcile.png)

The example shows two separate annual leave entries on January 13. Entry `20260113-001` records 2 h and entry `20260113-002` records 1 h. If your payroll record says the first entry should be 3 h, select `20260113-001`, enter **3 h** and give the reason. The review shows **2 h → 3 h** on that one record. After confirmation, that ID records 3 h and is marked reconciled, with your explanation. The second entry stays at 1 h. Total annual leave used that day changes from 3 h to 4 h, which reduces the dated annual balance by another hour.

| Callout | What the screen shows |
| --- | --- |
| 1 | Open **Reconcile entry** from a transaction or day. When several entries share the selected date, leave category and direction, the list shows their individual IDs and recorded hours. Choose the one you can identify in your own records. |
| 2 | Enter the exact verified hours and reason. The review shows the chosen date, leave category, record ID and a before-and-after comparison. |
| 3 | **Save reconciliation** updates the selected row in place and marks it reconciled. The save keeps the record ID and the other entries. Cancel returns to the caller without changing the ledger. |

**Decision for review.** Keep **Reconcile entry** as a dedicated action if payroll verification is a recurring task and the reconciled status helps you distinguish entries you checked. If the useful part is changing the hours on a known entry, **Correct entry** already covers that job. Use **Force Balance** when you trust the total on a date and want one adjustment while keeping the original entries. [Ordinary correction](../02-ledger/02-01-ledger-and-leave-years.md#edit-and-review-leave) · [Force Balance](../01-calendar/01-06-force-balance.md) · [Desktop reconciliation behavior](../../../../src/useorlose/commands/transactions.py#L456)

## Calendar, holidays, and reminders

![Year selector, Calendar preferences, offline holidays, and configurable expiration reminders](../../artwork/mockups/settings-calendar.png)

| Callout | Interaction and states | Requirements |
| --- | --- | --- |
| 1–2 | Show actual year bounds in the chooser. Apply Calendar display choices without changing calculation dates. Respect larger system fonts and retain period-end labels in the balance picker. | `PREF-YEAR-01`, `PREF-CAL-01` |
| 3–4 | List locally cached observed holiday dates and their source. Offer offline regeneration and preserve the readable cache if it fails. Keep nonnegative, distinct reminder thresholds in pay periods. | `PREF-HOL-01`, `PREF-REM-01` |

## Calendar summary categories

**Settings → Calendar summary categories** opens a drag-to-reorder list of all 19 categories in the saved order. Position is the selector: slots 1–4 are the Calendar card, left to right, and rows 5+ stay in **Balances & date** but not on the card. The first four rows are highlighted; a muted caption below the fourth row reads "Not shown on the card — these still appear in Balances & date", and there is no divider line — the top-4 highlight alone marks the card slots.

Each row shows a drag handle and the full category name (**Leave without pay**, **Paid parental leave**, and so on). Reorder by long-pressing the handle and dragging (the list scrolls near the top and bottom edges), or with the TalkBack **Move up** / **Move down** actions on each row. There are no up/down buttons and no Save button: every drop saves the new order immediately, and the Calendar card reflects it on return. Dragging an item into the top four pushes the previous fourth item to slot five.

The saved order lives in display preferences (`DisplayPrefsStore`, the `useorlose_prefs.json` app-private file) under the `calendar_summary_categories` key, outside the canonical store. First launch writes the default order — Annual, Sick, Credit, Comp, then the remaining 15 categories sorted A–Z. Every load reconciles the saved list: unknown keys are dropped, repeats are de-duplicated, and any missing category is appended in default order, so a future update that adds or removes a category settles cleanly behind the user's order.

The card is user-configurable, so a user who drags Holiday or Admin into the top four sees them on the card; the issue-#61 day-square and full-day-list hiding is a separate surface and is unchanged. The card uses the short labels (**LWOP**, **PPL**, and so on); the sub-screen and the full **Balances & date** list use the full names. A configured category with no reported value shows `0.00 h` on the card, and usage-tracking categories (overtime, admin, leave without pay, holiday, and so on) always show `0.00 h`. [Card rules](../01-calendar/01-02-balances.md#preview-and-full-list) · [Acceptance cases](../../verification/acceptance-tests.md#data-and-preferences-acceptance)

## Accounting settings and help

![Accounting and FMLA-history settings, offline help index, and version page](../../artwork/mockups/settings-rules-help.png)

| Callout | Interaction and states | Requirements |
| --- | --- | --- |
| 1–2 | Show accounting rules in use. Review changes that influence balances and verify a history start before displaying remaining FMLA hours as known. | `PREF-RULE-01`, `PARENT-02` |
| 3–4 | Group bundled help by user task, with a leave abbreviation list. About gives version and an external project link. | `HELP-01` |

### Calendar date markers in Help

![Offline Help legend showing the four actual-size Calendar symbols beside their names and descriptions](../../artwork/mockups/settings-calendar-markers-help.png)

| Callout | Meaning |
| --- | --- |
| 1 | **Holiday** identifies the applicable holiday date. |
| 2 | **Payday** identifies the scheduled payday. |
| 3 | **Pay-period end** identifies the last day of a pay period. |
| 4 | **Leave-year end** identifies the last day of the leave year. |

Open this page from **Settings → Help and about → Calendar date markers**. Show the glyphs beside the text and read the full descriptions in TalkBack. Back returns to Help. [Bundled legend copy](../../help/calendar-date-markers.md) · [Exact marker artwork](../01-calendar/01-04-date-markers.md#marker-artwork-at-calendar-size)

## Data check, carryover and repair

![Data health, carryover review, duplicate opening repair, and recovery](../../artwork/mockups/settings-health.png)

| Callout | Interaction and states | Requirements |
| --- | --- | --- |
| 1–2 | Check data on demand and identify affected years. Review old and new openings, lots and missing-source conflicts before acknowledging a new result. A stale review reloads and reconfirms. | `DATA-VALIDATE-01`, `YEAR-REC-01` |
| 3–4 | Repair a known legacy mirror explicitly. Interrupted carryover updates open recovery before a new review or other ledger edit. | `DATA-REPAIR-01`, `YEAR-REC-01` |

## Opening balance, balance adjustment, and accrual

![Starting balance correction, the maintenance shortcut for Force Balance, accrual change, and projected annual use-or-lose](../../artwork/mockups/settings-adjustments.png)

| Callout | Interaction and states | Requirements |
| --- | --- | --- |
| 1 | Compare old and revised opening in an independent year. A linked year routes to source or carryover review. | `YEAR-OPEN-01` |
| 2 | **Force Balance** opens the same dated form and review as the Calendar menu. [Force Balance screens](../01-calendar/01-06-force-balance.md) | `CAL-FORCE-01` |
| 3 | Choose an effective date and annual or sick accrual rate. Review the effective date, applicable hours, and reason. Keep the draft on failure. | `YEAR-ACC-01` |
| 4 | Read the dedicated use-or-lose calculation with its forecast close, carryover cap and excess. It does not alter the data. | `YEAR-CAP-01` |

## Expiration and approved deadlines

![Expiring-leave list, earned lot details, extension form and urgent reminder](../../artwork/mockups/settings-expiration.png)

| Callout | Interaction and states | Requirements |
| --- | --- | --- |
| 1–2 | Show upcoming hours and dates. The lot view adds source identity, original quantity, used hours or allocations, extension history and the first ineligible date. An empty list states there are no upcoming deadlines. | `EXP-01` |
| 3–4 | Record a permitted later approved deadline and reason. The urgency reminder deep-links to expiration details and observes local thresholds. | `EXP-01`, `EXP-02`, `PREF-REM-01` |

## PPL windows and FMLA tracking

![Paid parental leave event windows, overlap review and unavailable FMLA capacity](../../artwork/mockups/settings-parental.png)

| Callout | Interaction and states | Requirements |
| --- | --- | --- |
| 1 | Each grant and use is dated. Show the remaining allowance across active windows and the original deadlines. Expand to review totals, protected hours and lost hours by date range. The [day editor](../01-calendar/01-03-navigation-and-screens.md#add-and-review-leave) records the grants and usage. | `PARENT-01` |
| 2–3 | Ask separately about additional manual FMLA. Show derived and additional hours, confirmed or provisional date context, and availability or an explanation when records are incomplete. | `PARENT-02` |

Rebuild the images with `python android/specification/artwork/mockups/render.py android/specification/artwork/mockups/settings.json`.
