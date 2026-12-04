# Row 6 · Parental leave and accounting preferences

Draft for owner approval, not a coding assignment. Findings: [I12-01 and I12-02](../../reviews/code/I12.md#findings) and [I08-03, December 2 follow-up](../../reviews/code/I08.md#review-follow-up-december-2-2026).

## What is wrong today

- **I12-01:** On the phone you can record 8 h of paid parental leave (PPL), then add 4 h of manual FMLA on the same day without being asked if those are *additional* hours. The desktop command checks that before saving. The phone's Add entry path also misses that same shared check for duplicate grants, work tours and overlapping windows.
- **I12-02:** The phone's rules editor shows three carryover caps. It can save a negative annual cap, can't clear a saved cap correctly, and doesn't offer the promised expiration and extension controls. Reading the right rules is not the same as checking a change before saving it.
- **I08-03:** The phone used to save the same ledger information in a different file layout. The shared writer now passes the host comparison. What remains is proof of the actual bytes on the phone and Windows and of direct file exchange with installed apps, not another rewrite of the writer.

## Why it matters / consequences

The phone can save a record the desktop would have refused to save. An unconfirmed FMLA overlap can make protected time look used up sooner than it is; an invalid cap can feed the next carryover or use-or-lose calculation. If we ship as-is, users cannot count on the same safeguards on both devices, and the file interchange promise is still unproven on the devices they use.

## What it affects

- **Phone:** Calendar → Edit day → Add entry and any supported day replacement that changes parental accounting (`DayEdit*`, `EditingBridge.kt`, `android/bridge/src/useorlose_editing.py`); Settings → Accounting and leave years → Accounting settings, Paid parental leave and FMLA tracking (`Preferences*`, `Parental*`, `MaintenanceBridge.kt`, `useorlose_maintenance.py`). History's existing lock on changes to parental dates/directions stays until those changes have explicit shared validation and acceptance; don't lift it as a side effect.
- **Desktop and CLI:** `src/useorlose/parental.py`, `storage.py::validate_write` / `dump_store_json`, `config_models.py`, `rule_defaults.py`, and the CLI `add` / `set-day` reference. The desktop GUI must reopen edited settings and ledgers, not just accept parsed JSON in a test.
- **Acceptance:** [T-PARENT-01/02 and T-CAL-DAY-01/02](../../specification/verification/acceptance-tests.md#ledger-and-leave-year-acceptance), [T-PREF-RULE-01](../../specification/verification/acceptance-tests.md#data-and-preferences-acceptance), and [SC2](storage-compatibility-plan.md#sc2--one-physical-ledger-serializer-decision-3-option-a) / [SC4](storage-compatibility-plan.md#sc4--release-oracle-re-verification-and-interchange-rehearsal) for physical file parity.

## Options

1. **Use the desktop checks on every supported phone save.** One set of rules, a real review, and portable files. It takes a shared-core change plus phone wiring and device proof.
2. **Keep parental details and rules read-only on the phone for this release.** Safer than allowing unchecked changes, but users must switch to desktop to enter or change them. This would change the approved scope.
3. **Defer and leave the current forms alone.** Fastest now, but keeps the invalid-save paths and does not close the release findings.

## Recommendation

Choose **1**. Plan from the full verified copy of the store. Show the same additional-FMLA question as desktop when it applies. Decline keeps the draft and saves nothing; confirm authorizes only the reviewed change. If the saved data changed while the review was open, review again. Keep the ordinary Add entry status `planned`; a policy save changes only the explicitly reviewed settings, never past entries.

- **6A · Parental writes (Sol-led, R3):** Sol owns the portable shared check, full linked-year context and exactly what an acknowledgment authorizes. After admission, the coder may wire the prompt, field errors, stale review and retry in the existing editor and add phone tests. Keep the row 5 editing and History protections.
- **6B · Accounting settings (Sol-led, R3):** Sol freezes the shared validator and the field/clear rules before UI work. Cover annual, sick and credit carryover caps; supported expiration flags and extension toggles; and work tour, time increment, supported accrual defaults and verified FMLA history start. Show other imported policy without offering edits. After admission, the coder may build the form and review against those named fields and errors, not define new accounting rules.
  - **Defaults when no override exists:** Read the shared [settings](../../../src/useorlose/config_models.py) and [rule table](../../../src/useorlose/rule_defaults.py). Annual cap **240 h**, sick **no cap**, credit cap **24 h**; blank-setup accrual **6 h annual / 4 h sick**, increment **0.25 h**, work week **Mon–Fri 07:00–15:30 with 11:30–12:00 lunch**; FMLA weekly-hours override and verified history start **unset**. Comp defaults to warning and travel comp to forfeiture after **26 pay periods**; restored annual defaults to **two later leave years**; time-off awards default to no expiration. Those four categories allow extensions under their rules; PPL does not. Show stored overrides instead of these defaults when present.
  - **What must stay:** Preserve absent versus explicit null settings, unrelated work schedule and holiday settings, unknown nested keys and categories, and any rule not changed in review. Keep recorded ledger policy, hours, tours, IDs, dates, comments and links to source years. Do not rewrite a ledger merely because settings were saved.
- **6C · File proof (SC2/SC4):** Retain approved **Option A** and A5: both use `dump_store_json` for changed files, in UTF-8 with the desktop key order, two-space indent, ASCII escapes, finite numbers and one final LF even on Windows. Opening a file or passing through an unchanged copy does not reformat it; untouched files keep exact hashes. Sol owns the byte contract; the coder may run and extend the admitted comparison harness. This is not a new Share or Restore feature.

**Acceptance to add:**

- **Parental:** On a 40-hour tour, decline then confirm the 8 h PPL + 4 h manual FMLA overlap: **12 h FMLA, 8 h derived, 8 h physical paid absence**. Reject a duplicate dated grant, verify two 480 h windows have **472 h available, not 944 h**, and keep the grant when same-day use is edited. Exercise a nondefault tour, incomplete coverage, and a stale acknowledgment.
- **Settings:** Reject negative and conflicting values, distinguish untouched from reset and explicit no-cap where supported, review a tour and history-start change, and reopen the result on desktop with old records and unknown fields intact.
- **Files:** On copies of identical input, compare actual CLI and connected-phone bytes (same operation, timestamp controlled). Include Unicode, fractional hours, old CRLF, read, no-op, cancelled, rejected and untouched-file checks. Run native Windows LF and [SC4 COPY-01–03](storage-compatibility-plan.md#sc4--release-oracle-re-verification-and-interchange-rehearsal): copy the bare `.json` directly in both directions, open **and edit** on the handset and installed Linux/Windows desktop (check CLI and GUI), then alternate the order. Compare hashes and accounting separately. Do not substitute parsed equality or the December 2 host pass for this evidence.

## Owner sign-offs at approval

- **What should clearing a carryover override do?** Recommend an explicit **Use default** action, not treating blank as “leave unchanged,” zero or unlimited. Show the resulting default in review; offer **No cap** separately only where the shared rules allow it.
- **File format:** no new decision. [Approved December 2](final-candidate-dispositions.md#owner-decisions-answered-december-2-2026): same desktop writer, LF everywhere, exact hashes on untouched files. The remaining work is proof.
