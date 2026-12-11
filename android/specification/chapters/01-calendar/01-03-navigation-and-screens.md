# Chapter 01.03 · Phone navigation and Calendar screens

The [Calendar main-screen boards](01-01-main-screen.md) show the balance card, full list, date and month selectors, day grid, and full-width day list. [Calendar menu and PDF](01-05-menu-and-pdf.md) · [Date markers](01-04-date-markers.md)

Use two destinations on the bottom bar: **Calendar** and **Reports**. **Calendar** opens first. **Calendar → Reports → select a report** opens any analytics view. **Settings** owns preferences, data maintenance and Help and is reached from the Calendar hamburger (**Menu → Settings**); on Settings and its sub-screens the **Calendar** tab stays highlighted as the parent. Opening a detailed task or system sheet retains the calling destination. Use the Calendar and Reports labels alongside any icons; the selected tab renders as a filled pill (`colorScheme.primary` / `onPrimary`) in both themes. The main screens use a fixed blue Material 3 palette for the specification. Implementation also needs a coordinated dark palette, 48 dp touch targets, Android text scaling, keyboard-safe layouts and TalkBack labels. Numbers on the mockups are specification annotations. [Complete menu structure](01-07-menu-structure.md)

[Calendar behavior](01-02-balances.md) · [Ledger and leave-year behavior](../02-ledger/02-01-ledger-and-leave-years.md) · [Acceptance plan](../../verification/acceptance-tests.md#calendar-acceptance-cases)

## First use and leave-year setup

![Three mockups showing first launch, manual inputs, and a carryover preview with numbered annotations](../../artwork/mockups/calendar-setup.png)

| Callout | Interaction and states | Requirements |
| --- | --- | --- |
| 1–2 | First launch offers restore or a new setup. Return from the system picker or a cancelled setup to this screen with the prior choices visible. | `CAL-YEAR-01`, `DATA-RESTORE-01` |
| 3–4 | The start-of-year form summarizes the chosen schedule and accrual rates and accepts initial hours. Keep supported additional balances under one disclosure. Validate the date range and increments before review. Explain that original earning dates and expiry history require dated records. | `CAL-YEAR-01`, `YEAR-MAN-01` |
| 5–7 | Carryover review names the originating task and shows source close, proposed schedule, category quantities and reductions. Lot details and warnings are available before creating. A stale preview reopens review. Cancelling returns to the original task. Manual review uses the same confirmation layout with its own starting balances and no linked source. | `CAL-YEAR-01`, `YEAR-CARRY-01` |

### Choose the balance date at setup

![A choice between start-of-year and Today balances, a dated hours form, and the review before creating the file](../../artwork/mockups/calendar-setup-today.png)

| Callout | Interaction and states | Requirements |
| --- | --- | --- |
| 1–3 | Confirm the schedule and accrual rates, then choose the balance date. **Balances at start of leave year** opens the starting balances form. **Balances as of Today** opens the dated form. When the proposed year excludes Today, explain why only the start-of-year choice applies. | `YEAR-MAN-01`, `YEAR-TODAY-01` |
| 4 | Accept exact hours using the configured increment, with blank fields treated as zero. Show inline validation and retain the draft after Back from review. | `YEAR-TODAY-01` |
| 5–6 | Show the entered balances, the earlier range that will have zero balances and the next scheduled accrual if any. If Today is the first day, omit the empty earlier range. **Create leave year** publishes the reviewed file once. Cancellation preserves the original task and files. | `CAL-YEAR-01`, `YEAR-TODAY-01` |

## Pay-period closing balances

![Closing balance and expanded pay-period activity in Balances & date](../../artwork/mockups/calendar-balances.png)

| Callout | Interaction and states | Requirements |
| --- | --- | --- |
| 1–3 | Show the exact end date and matching balances. Start with period activity collapsed. Expanded activity includes period number, inclusive dates, payday, and earned and used totals by category. **View transactions** opens history with the period range preset. **Choose date** reopens the picker. | `CAL-BAL-02`, `CAL-BAL-03`, `CAL-BAL-04`, `CAL-HISTORY-01` |

## Other balance states

![Three variants of the same balance panel showing a historical result, a future projection, and an unavailable state](../../artwork/mockups/calendar-date-states.png)

| Callout | Interaction and states | Requirements |
| --- | --- | --- |
| 1 | Show the precise date and matching values after selection. Back out of a cancelled picker to the previous result. | `CAL-BAL-02`, `CAL-BAL-07` |
| 2 | Label a future result **Projected balance** and show the date. A fresh Calendar view and the Today action restore Today. | `CAL-BAL-04`, `CAL-BAL-05` |
| 3 | Keep the requested date and display retry or change-date controls. An uncovered Today also offers setup. Surface a conflict or unreadable data as an unavailable balance. | `CAL-BAL-06`, `CAL-YEAR-01` |

## Add and review leave

![Three mockups showing the day editor, review of replaced entries, and adding an individual entry](../../artwork/mockups/calendar-edit.png)

| Callout | Interaction and states | Requirements |
| --- | --- | --- |
| 1–2 | Use **Leave Category and Direction** to select the editable entries for the total. Prefill its total and comment and show the configured increment. **View current entries** expands the selected IDs. If a total cannot preserve the original metadata, open the individual correction path. Use native numeric entry and keep form controls visible above the keyboard. | `CAL-DAY-01`, `PARENT-01` |
| 3–4 | Review the selected group's current and proposed hours, its comment, and the exact IDs to be replaced. Back keeps the draft. Show a stale review, invalid amount or save failure inline and keep the draft editable. | `CAL-DAY-01` |
| 5–6 | **Add entry** uses the selected date and accepts leave category, direction, hours and comment. The same form works on past and future dates. Overlapping PPL and FMLA usage has a [dedicated confirmation](../03-reports-data/03-03-data-and-settings-screens.md#ppl-windows-and-fmla-tracking). | `CAL-DAY-02`, `PARENT-02` |

## History and corrections

![Four mockups showing a sortable transaction range, details for one record, and separate correction and deletion reviews](../../artwork/mockups/calendar-history.png)

| Callout | Interaction and states | Requirements |
| --- | --- | --- |
| 1–2 | Date-range controls include both boundary dates. Preserve date or sorting selection on Back. Report empty ranges, invalid inputs and unavailable ledgers separately. | `CAL-HISTORY-01` |
| 3–4 | Show the stored ID, source and full comment in details. Identify cancelled, denied or voided entries when viewing history. Give each available action an accessible label. Generated and dependent records link to the appropriate source or maintenance view. | `CAL-HISTORY-01`, `CAL-TX-01` |
| 5–6 | Correcting and deleting use separate review confirmations. Either path retains the original list filters on return. | `CAL-TX-01` |

Rebuild these images with `python android/specification/artwork/mockups/render.py android/specification/artwork/mockups/calendar.json` using Pillow and Lato.
