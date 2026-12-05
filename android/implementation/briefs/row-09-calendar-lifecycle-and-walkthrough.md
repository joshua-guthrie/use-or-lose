# Row 9 · Calendar rollover, Back and the full menu walkthrough

Owner-approved direction; not yet a coding assignment. Findings: [I05-01-FC01](../../reviews/code/I05-01.md#final-candidate-supplement-november-30-2026), [I05-02-FC01](../../reviews/code/I05-02.md#final-candidate-supplement-november-30-2026), [I05-03-FC01](../../reviews/code/I05-03.md#final-candidate-supplement-november-30-2026) and [I19-02](../../reviews/code/I19.md#findings).

## What is wrong today

- **I05-01:** If Calendar is following Today and you leave the phone open past midnight, it can still show yesterday's balance date. The date-change logic exists and passes state tests, but the real app does not call it when the day changes or when you come back.
- **I05-03:** In **Choose date**, tap a different day and then the visible Back arrow. It looks cancelled, but the draft, picker month and pending read can remain in memory. System Back already cancels properly. The committed balance date is not overwritten; the bug is the leftover draft, not lost ledger data.
- **I05-02 / I19-02:** Old screenshots and the green tab smoke test don't show that focus, large text and spoken labels work in the final app. The test visits the tabs and the Help markers page and checks February on return. It never picks a historical cutoff, changes the report year, opens all approved routes or checks expanded-chart Back.

## Why it matters / consequences

The balance card can say “Today” while answering yesterday's question. An unfinished picker action can keep doing work after the user backed out. And we could ship a menu that looks complete but has unreachable screens or loses the user's place, especially for someone using TalkBack or large text. A passing state test or earlier screenshot doesn't settle those questions.

## What it affects

- **Phone:** `MainActivity.kt`, `ui/UseOrLoseApp.kt`, `ui/AppRoutes.kt`, `core/TimeSource.kt`, and `calendar/{CalendarViewModel,CalendarUiState,CalendarScreen,BalanceScreen,BalanceDatePicker}.kt`. Applies to active and resumed Calendar, the balance-date picker, the Calendar menu and day/list return, and opening and backing out of Settings, Help and Reports. There is no CLI, desktop accounting or file-format change.
- **Tests:** Extend `CalendarViewModelTest.kt`, `BalanceScreenTest.kt`, `CalendarScreenTest.kt`, `CalendarMarkersTest.kt` and `NavMenuWalkthroughTest.kt` as applicable. Use the pinned Calendar and marker fixtures plus a verified two-year fixture for changing report year. [Calendar acceptance](../../specification/verification/acceptance-tests.md#calendar-acceptance-cases): `T-CAL-BAL-01/02/03/05/06/08`, `T-CAL-NAV-01`, `T-CAL-MARK-01`, `T-CAL-MENU-01/02`, `T-NAV-MENU-01`. Also [T-CAL-YEAR-01](../../specification/verification/acceptance-tests.md#ledger-and-leave-year-acceptance), `T-PREF-YEAR-01`, `T-HELP-01` and `T-REP-EXPAND-01` for the cross-screen checks.

## Options

1. **Connect the existing date transition, share one cancel path, and test the whole app.** Keeps the established behavior and catches integration gaps. Needs fresh device and accessibility evidence once the upstream routes are ready.
2. **Refresh only on resume and fix the Back arrow.** Smaller change, but still leaves an app that stays open at midnight showing the wrong cutoff, and the walkthrough remains incomplete.
3. **Defer and rely on Menu → Today or relaunch.** A workaround for the user, not the promised behavior or a passing release check.

## Recommendation

Choose **1**. Recheck local date on resume and deliver a real date-change signal while the app remains open. Use the app's clock and ignore repeats for the same local date. Following Today updates the cutoff and follows into a new month if the previous Today month was on screen; keep a deliberately browsed month. An explicitly confirmed cutoff stays fixed. Use the existing unavailable/setup flow if Today belongs to a missing successor; don't create a year without confirmation. Share the local-date signal with row 7's Calendar expiring-leave notation; no reminder delivery logic.

- **9A · Calendar and picker (R2 for shared state):** Sol freezes when the host checks the date, when it refreshes the cutoff, and what each Back action restores. After admission, the coder may connect the host to `onLocalDateAdvance`, route the toolbar and system Back through `onCancelPicker` before leaving, and wire focus return. No balance math or setup write changes. Cancellation clears the draft, month, anchor, loaded picker result and pending request; it keeps the confirmed date and figures.
- **9B · Integrated walkthrough:** Sol owns the checklist and reviews evidence against the [approved menu and Back rules](../../specification/chapters/01-calendar/01-07-menu-structure.md). The coder may extend the real-app walkthrough after admission. Close only on a candidate with rows 6–8 and the other applicable destinations ready; don't count hidden items, placeholders or direct test navigation as working routes. Record any missing route against its own brief. Run the final device, TalkBack, large-text and paired mockup checks on that same build; this does not clear row 10's broader release matrix.

**Acceptance to add:**

- Drive the real host with a controllable local clock, not just a direct call to the ViewModel. Cross Jan 16 → 17 in the foreground (Today moves; **90 h annual / 20 h sick** remain), and repeat by returning after midnight. Cross a month boundary both while showing Today's month and while browsing another month; also test a confirmed Jan 13 cutoff (**92 h / 20 h**) and a late old result. With only the 2026 fixture, Jan 9, 2027 uses 2026; Jan 10 shows unavailable Today and offers the existing 2027 setup. Cancel without a store change; confirm only once on a separate attempt and resume the lookup. Passive browsing still creates nothing.
- Select Jan 13, browse February, then choose a different picker month/shortcut and exit separately with the visible arrow and system Back. Immediately verify that nothing pending survives, including a delayed read; reopen at Jan 13. Check February, the cutoff, scroll and focus on the opener when returning from the picker, balance detail, day detail and full list. Check the narrow picker and the period-end marker even when hidden on Calendar. Recheck the final toolbar, separate Share button, dropdown order and dismiss/focus behavior, and the marker collision with visible text and spoken labels.
- From that historical cutoff and browsed month, change the Reports year, then open **each of the eight Reports rows** and exercise their selectors, exact values, expanded charts and Back where applicable. Visit **each of the five Settings sections** and their listed destinations, including applicable Data/recovery paths and all Help articles. Verify **Calendar date markers → Help → Settings**, chart → same report and selection, report → same Reports year and scroll, and Settings/Reports home → same Calendar month and cutoff. Check opener focus, exact visible/spoken labels and no clipping at large text. Record real tap paths and flag any route not tested; a screenshot of a tab is not a pass.

## Owner decisions (December 5, 2026)

1. **Option 1 approved.** Connect real Today rollover, use one cancel path for both picker Back actions, and run the integrated menu walkthrough. The approved menu, cutoff and Back rules stand, subject to the recorded row 7/8 decisions and terminology directive.
2. **Evidence gates unchanged.** Run 9B after rows 6–8 are integrated on the actual candidate. Device, TalkBack, large-text and mockup evidence are still required; approval of the approach does not close any finding.

**Next step:** After row 8, Sol pins the 9A state and lifecycle handoff and the 9B checklist. No coder admission yet.
