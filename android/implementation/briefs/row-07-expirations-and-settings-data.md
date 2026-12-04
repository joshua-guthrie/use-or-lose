# Row 7 · Expirations, Settings and Data

Draft for owner approval, not a coding assignment. Findings: [I11-01/02](../../reviews/code/I11.md#findings) and [I18-01/02/03](../../reviews/code/I18.md#findings).

## What is wrong today

- **I11-01/02:** If you enter a June 1 extension for travel comp that expires May 1, the button saves it without a separate old-versus-new review. You can set reminder thresholds, but Calendar never uses them to show a reminder.
- **I18-01:** If you preview a repair for one old year and another year with the same problem arrives before you confirm, the phone can fix **both** under that first review.
- **I18-02/03:** There is no working path to reconcile one entry against payroll or to regenerate holidays offline. The first-weekday and payday-offset controls are missing. Check data can say the store is unavailable without identifying the damaged year or offering recovery. On a readable store it can miss an imported work tour when it checks parental leave.

## Why it matters / consequences

You can miss a deadline or save a wrong extension without seeing what will change. You may approve a repair without knowing which years it edits, or get no useful next step when a file is damaged. If we ship as-is, a user who relies on a payroll check, holiday refresh or reminder must work around the phone or may trust a misleading result.

## What it affects

- **Phone data paths:** Edit day or transaction → Reconcile entry; Settings → Data and backups → Check data → recovery or legacy opening repair. Start at `Data*`, `Repair*`, `UseOrLoseApp.kt`, `android/bridge/src/useorlose_probe.py` (validate), `useorlose_maintenance.py` (repair), and `StoreCoordinator.kt` (verified active copy). Cases: `T-DATA-PAYROLL-01`, `T-DATA-VALIDATE-01`, `T-DATA-REPAIR-01`.
- **Phone display paths:** Calendar preferences and year chooser, separate Reports year chooser, Holidays and reminders, Expiring leave and its lot detail, and Help and about. Start at `PreferencesScreen.kt`, `DisplayPrefsStore.kt`, `CalendarScreen.kt`, `Expirations*`, `HelpScreen.kt` and the host routes. Cases: `T-PREF-YEAR-01`, `T-PREF-CAL-01`, `T-PREF-HOL-01`, `T-PREF-REM-01`, `T-HELP-01`, `T-EXP-01/02`.
- **Desktop and CLI references:** `src/useorlose/commands/transactions.py::reconcile`, `commands/data.py`, `commands/expirations.py`, `editing.py::extend_expiring_lot`, `parental.py`, `holidays.py`, and the desktop expiration status/reminder (`src/useorlose_gui/main_window.py::check_expiration_reminders`). [Data and preference cases](../../specification/verification/acceptance-tests.md#data-and-preferences-acceptance) · [Expiration cases](../../specification/verification/acceptance-tests.md#ledger-and-leave-year-acceptance).

## Options

1. **Finish both halves separately.** Build and prove the safe data actions apart from display and Help; review extensions independently. More small checkpoints, less chance a screen fix accidentally changes accounting.
2. **Ship the display half first and withhold unfinished write actions.** Useful sooner and safer than the current repair, but the missing data and extension paths still block full acceptance. A narrower release would need an explicit scope change.
3. **Defer all of it.** No new work now; the silent reminder and unchecked review paths remain and this row stays open.

## Recommendation

Choose **1**. Use separate candidates for the data work and the local settings work, so a good Help or reminder result is not mistaken for a safe repair.

- **7A · Payroll, Check data and repair (Sol-led, R3 for writes):** Sol owns the one-entry payroll plan and the read-only diagnostic and repair contracts. Check each affected stored leave year, not the Calendar or Reports selection or the calendar year of the date. Pass the config actually resolved from the same verified store to the shared parental check, including the imported tour and history. If the active ledger is unreadable, report the year/path when known from the store check and offer the existing recovery path; never open damaged data as if it were verified. For repair reuse the verified-generation guard: review the exact files and before/after opening values, bind those changes to the reviewed generation, and verify them again before publish. A new year or changed file means a new review, not “apply all.” After admission the coder may wire the read-only diagnostics and approved review/error screens and tests. Payroll is manual: choose one existing row, type the verified hours and reason, preserve its ID, mark it reconciled; no payroll import or automatic match.
- **7B · Extension review (Sol-led, R3 for publication):** Sol owns the reviewed write and successor handling. Show the lot, old and new deadlines, reason and what changes: deadline, reason, extension time/history and original deadline on first extension. Confirm only that plan; decline or stale data saves nothing. Use the shared lot rules; never extend PPL. Coder may wire the form, confirmation and return after admission.
- **7C · Display, Help and reminders (R1 screens / R2 wiring):** Sol owns the integration design and any cache publication; after admission the coder may wire the screens and tests.
  - Add Sunday/Monday, **0–13** days for the displayed payday, and the four visibility switches without changing accounting dates or tours. Keep Calendar and Reports year choices independent. Show the holiday source and dates; regenerate offline and keep the last valid cache on failure. Bundle the Help pages.
  - Use the user's actual local thresholds in pay periods (distinct, nonnegative numbers), with desktop defaults **1, 3, 6, 12**, not just the current phone fallback of **1, 3**. Recommend desktop behavior: one Calendar reminder for all still-eligible lots with hours left and a deadline within the **largest selected threshold**, inclusive. The expiration report uses the selected thresholds for its breakdown. Link to Expiring leave and record the local date only when the reminder is shown. Don't warn for used-up, expired, nonexpiring or unavailable lots; don't repeat on re-entry, rotation or restart the same day. Recheck after local midnight using row 9's date signal, not a historical balance date.

**Acceptance to add:**

- **Data:** In the two-entry payroll case (2 h and 1 h on the same date), change only the chosen 2 h to 3 h; verify the other ID and hours stay put. Check a valid store, a damaged year and invalid parental data under a nondefault imported tour; verify the named year, recovery action and unchanged bytes. Preview one legacy mirror, add a second affected year, and confirm the old review writes neither. Confirm a fresh review, preserve genuine activity, count the opening once and repeat for a no-op.
- **Extensions:** Review **May 1 → June 1, 2027** travel comp; cancel, reject earlier date/no reason/disabled category/PPL, make a preview stale, and verify the confirmed fields and linked successor. Recheck the last eligible day and a nonexpiring award.
- **Reminders and display:** Change thresholds to **1 and 3**; put lots inside, exactly at and outside 3 periods. Show once with multiple eligible lots, reopen twice and cross midnight. Retest the four switches, date/tour isolation, the picker marker, year choices, offline holiday refresh and failure, and offline Help including TalkBack and Back.

## Owner sign-offs at approval

- **Keep a separate “Reconcile entry” action?** Recommend **yes**, as the current acceptance case specifies. It records that one entry was checked against payroll, which ordinary **Correct entry** does not do. No automatic payroll matching.
- **One reminder or one per lot?** Recommend **one combined reminder per local day**, using the largest saved threshold like desktop. This resolves the conflict between [I11's single reminder](I11-expirations.md#decisions) and [I18's earlier per-lot wording](I18-settings-data.md#decisions).
