# I10 · Reconciliation and adjustments

**Draft for your sign-off.** I10 is the largest ledger milestone: it delivers the linked-chain reconciliation review, the Force Balance and accrual-change editors, starting-balance correction, the year-end use-or-lose forecast, the completed Calendar menu, and the Android 02-02 warning card. Bound to the tree at `2d0247f` (I09 complete, spec v1.4).

## What lands, in plain terms

1. **The stale-carryover warning (02-02's Android half)** — a warning card on the affected year's Calendar/balance ("2026 changed after 2027 was created") with **Review the change** and **Keep as-is**. Keep-as-is records the acknowledged fingerprint; Review opens the reconciliation review below.
2. **Carryover reconciliation review** (`YEAR-REC-01`) — the read-only recomputed openings and reductions, the affected successors, before/after rows, and one confirmed apply that refreshes only the generated carryover records while preserving genuine activity. Interrupted writes recover first.
3. **Force Balance** (`T-CAL-FORCE-01`) — Calendar menu + Settings maintenance: pick a date, category and target balance with a reason; the review shows the exact decrease/increase row; zero targets are exact even on accrual days.
4. **Accrual change** (`T-YEAR-ACC-01`) — change the annual or sick rate effective a date; the review shows the affected accrual rows; repeats replace one effective change.
5. **Starting-balance correction** (`T-YEAR-OPEN-01`) — manual years only: change an opening with a reason; linked years route to the carryover review instead.
6. **Year-end forecast** (`T-YEAR-CAP-01`) — the balance card shows the projected year-end balance, the carryover cap, and the potentially-lost hours.

Every mutation goes through the shared pure core, exactly like I08/I09: the CLI and the Android bridge call the same functions (`cross_year.reconciliation_plan`/`apply_reconciliation`/`recover_reconciliation`, `create_transaction`, `upsert_accrual_rate_change`), the Android side adds thin request adapters and the I04 publish contract.

## Decisions needing your sign-off

- **D-R1 · Reconciliation scope.** The review handles one linked chain at a time, starting from the first stale year, showing every affected successor. Applying refreshes **only generated carryover records**; genuine destination activity and additive fields stay byte-identical. A missing source or usage beyond the revised entitlement blocks apply with the reason shown. Recovery (`RECOVERY_REQUIRED`) restores the originals before a fresh review. **Option:** defer multi-year interruption drills to the same milestone (they're covered by the desktop tests; the phone test replays one interrupted apply).
- **D-R2 · The warning card placement.** The card shows on the Calendar for the displayed linked year and as a row in leave-year maintenance. Review opens the reconciliation review; Keep-as-is records the acknowledgment and dismisses. It re-appears only when the source changes again.
- **D-R3 · Force Balance flow.** One target per review (category + date + hours + reason). The review shows the existing forced row (replaced), the computed adjustment (increase or decrease), and the resulting balance. Cancel/preview write nothing; save publishes once. PPL and FMLA are disabled with the reason.
- **D-R4 · Accrual change.** One category at a time (annual or sick), effective date, new hours-per-period, and a review showing the rows that change. Re-applying the same category/date replaces the earlier change (one effective record).
- **D-R5 · Starting balance.** Manual/independent years only; linked years show the guidance to the carryover review. The review shows old → new with the required reason; one authoritative starting balance remains.
- **D-R6 · The forecast.** The balance card's year-end area shows projected balance, cap, and potentially-lost hours for annual, computed read-only by the existing `use_or_lose` flag on the dated balance.

## Acceptance cases

- **`T-YEAR-REC-01`** — the reconciliation fixture (100 h source, 8 h late use): the warning shows the recomputed 92 h opening without changing the stored 100 h; apply refreshes the generated state and keeps the genuine 4 h row (88 h as of that row); repeat apply is a no-op; an interrupted apply recovers; missing sources and over-consumption block.
- **`T-YEAR-OPEN-01`** — 20 h → 25 h with a reason on a manual year; the linked year routes to the carryover review.
- **`T-CAL-FORCE-01`** — 20 h → 5 → 8 → 20 h with the exact forced rows, invalid inputs, disabled PPL/FMLA, stale reviews, and a zero target on an accrual day.
- **`T-YEAR-ACC-01`** — 6 h effective Jul 12: Jul 11 earns 4 h, Jul 25 and Jan 9 earn 6 h; the change updates 13 rows; sick-only copy closes correctly; repeats leave one effective change.
- **`T-YEAR-CAP-01`** — the carryover fixture + 8 h Oct 1 use: Today 280 h; the forecast shows 272 h through Jan 9, 2027, the 240 h cap, and 32 h potentially lost. Writes nothing.
- **`T-CAL-MENU-02`** — the complete Calendar menu walkthrough (Today, Transactions, Force Balance).

## Verification

- Desktop: every new shared-core operation parity-checked against the CLI (byte-identical ledgers, timestamps normalized); the full `make check` stays green with the new tests.
- Android: `./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug :app:connectedDebugAndroidTest`; new fixtures (reconciliation, accrual, force-balance) via the fixture builder; the visual loop against the maintenance and force-balance boards plus the warning card.

## Handoff

- I11 (expirations) consumes the generated-row links; the lot route for reminders stays intact.

Reply "approve" (or name the decisions to change) and I'll implement, phased with frequent commits: shared core → CLI parity → Android warning card → reconciliation review → Force Balance → accrual change → starting balance → forecast → menu + fixtures + visual loop.
