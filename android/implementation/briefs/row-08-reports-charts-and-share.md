# Row 8 · Reports, charts and sharing

Draft for owner approval, not a coding assignment. Findings: [I13-01/02](../../reviews/code/I13.md#findings), [I14-01/02](../../reviews/code/I14.md#findings) and [I15-01/02](../../reviews/code/I15.md#findings).

## What is wrong today

- **I13:** If you took 8 h of annual leave before Today, planned 4 h later in the year and had 20 h denied, Summary should say **8 h through Today** and **12 h for the leave year**. It shows a single combined total instead. Seasonality shows a static list, Heatmap counts days, and neither lets you follow a value to its entries as approved.
- **I14:** The app has a chart screen but no normal way to open it from Reports, and no seven-view Overtime, comp and credit report. Cumulative usage uses only one leave type. The available charts don't consistently expose exact dates, values or contributing entries, including to TalkBack.
- **I15:** Calendar Share sends a portrait text page instead of the desktop-style landscape calendar. The Month report has no on-screen month selector. Sharing the same month and format again can replace the file behind an earlier link before its recipient opens it.

## Why it matters / consequences

Users can't distinguish leave taken from leave planned, trace a number to the entry behind it, or reach several reports they were promised. A recipient can get an incomplete calendar or a newer copy than the one the user sent. Shipping as-is would leave both the Reports menu and the Share promise incomplete, even if some numbers pass a test behind the screen.

## What it affects

- **Phone:** Calendar → **Reports** → **Summary**, **Seasonality**, **Calendar heatmap**, **Overtime, comp and credit**, **Cumulative usage**, **Balance charts**, **Yearly comparison**, **Month report**, in that [approved order](../../specification/chapters/01-calendar/01-07-menu-structure.md#reports-and-analytics). Includes exact values, **View entries**, full-screen charts, the independent Reports year selector, and the Back paths. Start at `ui/UseOrLoseApp.kt`, `calendar/Reports*`, `Chart*`, `YearOverYear*`, `MonthReport*`, `core/CoreBridge.kt` and `CoreModels.kt`.
- **Sharing:** Calendar's upper-right **Share calendar PDF** goes straight to the Android Sharesheet after preparation. A shareable report offers PDF or PNG. Start at `CalendarScreen.kt`, `MonthReport*`, `share/ReportExporter.kt` and `android/app/src/main/res/xml/file_paths.xml`. No printing, raw data exports or backup changes in this row.
- **Desktop / CLI:** Desktop Analytics (`src/useorlose_analytics/`) and `src/useorlose/{read_api,charting,usage_comparison}.py` are the references for values; the desktop Calendar and `src/useorlose_month_report_graphic/report.py` are the PDF references. Keep the CLI and desktop output contracts intact; compare the phone's typed read results with the desktop references rather than importing GUI packages or redoing the math on the phone.
- **Acceptance:** [T-REP-SUM/SEA/HEAT/EXPAND/HISTORY/CHART/CUM/LIFE/YOY/MONTH/SHARE-01](../../specification/verification/acceptance-tests.md#reports-acceptance) and [T-CAL-SHARE-01](../../specification/verification/acceptance-tests.md#calendar-acceptance-cases). Row 9 checks that the integrated app reaches these screens and returns correctly.

## Options

1. **Deliver the approved Reports and Share behavior in small slices.** Prove the numbers and selection first, then the screens and finally the receiver files. More work up front, but users can trust that the chart, its entries and the attachment agree.
2. **Release only a smaller set of reports and hold unfinished charts/Share back.** Fewer paths to test now, but requires owner approval to change the menu and leaves users without promised workflows.
3. **Defer and keep the current cards and exporter.** No immediate work, but incorrect or missing results and replaceable attachments remain release findings.

## Recommendation

Choose **1**. Make the chart, exact table, matching entries and share file use the same result for the selected year, dates and filters. A failed or older load must not replace a newer selection or present old figures under a new heading. An empty, valid result is not the same as unreadable data.

- **8A · Data and numbers (Sol-led for accounting, R3):** Freeze the desktop reference outputs and the fields the phone receives. Use the shared rules for which entries count. Show category totals for **Through Today** and **Leave-year total**, with their actual ranges, and return the real dates and source entries for the other families. Coder may build data comparison tests and connect the typed reads after admission, not decide which entries count.
- **8B · Reports, charts and Back (R1 views / R2 wiring):** Sol owns the shared rules for keeping the year, filters, selected date/value, scroll and focus. After admission the coder may build the routes, groupings, selectors, exact tables and source links. Tapping a chart expands it in landscape where supported; an adapted full-screen view works where Android won't rotate. Back from source entries returns to the same point; both Back actions return to the original chart opener with prior screen orientation, filters, scroll and focus. Read out chart title, range, units, exact date/value and actionable entries, and keep controls reachable at large text.
- **8C · Month and Share (R2 wiring; Sol-led for file-access policy):** The Month report selects a month within its chosen leave year; the screen and both export formats use that selection. Calendar Share uses the **displayed Calendar month**, but the PDF's balance summary follows **Today**, not the balance card's custom date. Match the [approved single landscape A4 reference](../../specification/chapters/01-calendar/01-05-menu-and-pdf.md#share-the-displayed-month): grid with activity and markers, pay-period tables, Today balances, applicable year-end figures and the full legend/abbreviations. No clipping or overprinting for long content. After admission the coder may implement rendering and handoff: prepare a distinct private file for every request, keep the approved visible filename, and never replace a file already handed out. Before admission Sol pins a bounded retention policy that allows delayed reads after chooser close and revokes access when copies are removed. Failure offers Retry without opening the chooser; cancellation preserves the launching screen and selections.

**Acceptance to add:**

- Prove the **8/12/20 h** Summary fixture and failed, cancelled and out-of-order loads. Seasonality: **17 h** January annual in four entries; switch Month/Weekday/Pay Period, distinguish genuine from carried credit, restore the leave filter and open the sorted row's sources. Heatmap: Jan 13 **8 h**, exact date and source; both month and year views, **364/378** real dates including the following January, Monday start, empty year and narrow fallback.
- Exercise all **seven lifecycle views** and matching lot/allocation records and performance numbers; cumulative **17 h annual / 19 h annual plus sick**, with FMLA tracking excluded. Check all six balance series and Jan 24 **92 h annual / 24 h sick**; all seven yearly comparison categories and the leap-day example (**19 h** on Feb 29, 2024; **28 h** on Feb 28, 2025). Run the three history fixtures (**10/52/94 h**), the July addition (**55 h** running total), and the filtered June chart (**12 h**) through exact values, source entries, rotation, both Back actions, large text and TalkBack. Exercise expand from every plotted family, including both Heatmaps.
- Select January and then another month in Month report; check the Jan 11–24 period, Jan 30 payday, the 92/24 h close and 90/20 h Today, and inspect both formats in a receiver. On Calendar, display January with the balance card set to Jan 13; confirm the actual received `use-or-lose-2026-01.pdf` is landscape and matches the desktop reference with Jan 16 Today. Repeat with another month. Share the same month twice with different input and open the **first** attachment after the second share and chooser close; check original bytes, type and filename. Include cancellation, render failure/Retry, long-content overflow, and actual handset email/messaging receivers. Verify no report or share action changes the ledger bytes.

## Owner sign-offs at approval

**No new product decision.** Keep all eight approved routes, the approved Calendar PDF and report formats, and the existing Back behavior. Reducing scope or substituting a different PDF would need a separate approval.
