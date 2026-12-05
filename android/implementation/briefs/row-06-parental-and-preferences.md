# Row 6 · Parental leave and accounting preferences

Owner-approved direction; 6A/6B are ready for Sol-led R3 admission work, not yet a coder assignment. Findings: [I12-01 and I12-02](../../reviews/code/I12.md#findings) and [I08-03, December 2 follow-up](../../reviews/code/I08.md#review-follow-up-december-2-2026).

## What is wrong today

- **I12-01:** On the phone you can record 8 h of paid parental leave (PPL), then add 4 h of manual FMLA on the same day without being asked if those are *additional* hours. The desktop CLI checks that before saving. The phone's Add entry path does not call the desktop save-time checks for duplicate grants, work tours and overlapping windows, even though it shares the parental calculations used for reads.
- **I12-02:** The phone's rules editor shows three carryover caps. It can save a negative annual cap, can't clear a saved cap correctly, and doesn't offer the promised expiration and extension controls. Reading the right rules is not the same as checking a change before saving it.
- **I08-03:** The phone used to save the same ledger information in a different file layout. The shared writer now passes the host comparison. What remains is proof of the actual bytes on the phone and Windows and of direct file exchange with installed apps, not another rewrite of the writer.

## Why it matters / consequences

The phone can save a record the desktop would have refused to save. An unconfirmed FMLA overlap can make protected time look used up sooner than it is; an invalid cap can feed the next carryover or use-or-lose calculation. If we ship as-is, users cannot count on the same safeguards on both devices, and the file interchange promise is still unproven on the devices they use.

## What it affects

- **Phone:** Calendar → Edit day → Add entry and any supported day replacement that changes parental accounting (`DayEdit*`, `EditingBridge.kt`, `android/bridge/src/useorlose_editing.py`); Settings → Accounting and leave years → Accounting settings, Paid parental leave and FMLA tracking (`Preferences*`, `Parental*`, `MaintenanceBridge.kt`, `useorlose_maintenance.py`). History's existing lock on changes to parental dates/directions stays until those changes have explicit shared validation and acceptance; don't lift it as a side effect.
- **Desktop and CLI:** `src/useorlose/parental.py` (`validate_write` and `validate_parental_state`), `storage.py` (`write_json` and `dump_store_json`), `config_models.py`, `rule_defaults.py`, and the CLI `add` / `set-day` reference. The desktop GUI must reopen edited settings and ledgers, not just accept parsed JSON in a test.
- **Acceptance:** [T-PARENT-01/02 and T-CAL-DAY-01/02](../../specification/verification/acceptance-tests.md#ledger-and-leave-year-acceptance), [T-PREF-RULE-01](../../specification/verification/acceptance-tests.md#data-and-preferences-acceptance), and [SC2](storage-compatibility-plan.md#sc2--one-physical-ledger-serializer-decision-3-option-a) / [SC4](storage-compatibility-plan.md#sc4--release-oracle-re-verification-and-interchange-rehearsal) for physical file parity.

## Options

1. **Move the desktop safeguards into the shared core and call them from every app.** One implementation with desktop behavior as the baseline, a real review, and portable files. Desktop GUI uses the checks through its CLI backend for mediated saves and must not bypass them on any direct save in scope.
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
- **Settings:** Reject negative and conflicting values. Distinguish untouched from **Use default** (delete just the override, show the resulting default) and **No cap** (explicit, only where allowed); blank never resets. Review a tour and history-start change, and reopen the result on desktop with old records and unknown fields intact.
- **Files:** On copies of identical input, compare actual CLI and connected-phone bytes (same operation, timestamp controlled). Include Unicode, fractional hours, old CRLF, read, no-op, cancelled, rejected and untouched-file checks. Run native Windows LF and [SC4 COPY-01–03](storage-compatibility-plan.md#sc4--release-oracle-re-verification-and-interchange-rehearsal): copy the bare `.json` directly in both directions, open **and edit** on the handset and installed Linux/Windows desktop (check CLI and GUI), then alternate the order. Compare hashes and accounting separately. Do not substitute parsed equality or the December 2 host pass for this evidence.

## Owner decision (December 5, 2026)

The owner asked why the phone diverges if both apps already use the same core.
The source trace below records Sol's answer. The [full approval](#owner-decisions-december-5-2026) supersedes the pending sign-offs from that exchange.

1. **Why the behavior differs today.** Both apps share the calculations, rule
   defaults and `storage.dump_store_json` encoder. The desktop CLI saves through
   `storage.write_json`, which calls the file-based `parental.validate_write`
   hook. Android's `useorlose_editing.py` builds and encodes the edited ledger
   without that hook. On settings, desktop config handling and policy checks are
   outside the phone save path; `useorlose_maintenance.py` patches the rules and
   the phone store checks shape, not whether the changed values make sense.
   Sharing defaults or writing identical JSON does not validate a proposed save.
2. **6A · Parental writes (R3).** Extract the decision logic from the desktop
   save hook into a portable check over the original and proposed data and the
   full verified linked-year context supplied by the caller. Reuse the existing
   parental validation; do not copy it into the bridge. The core determines
   when additional FMLA needs confirmation and when duplicate grants, invalid
   tours or window violations block a save. Route the desktop save hook and the
   phone's Add entry and supported day replacements through it. Keep the phone
   prompt and CLI flag/messages in their respective interfaces. An acknowledgment
   covers only the reviewed change and never overrides a hard failure. On the
   phone, decline keeps the draft without saving; changed data requires a new
   review. Keep the existing `planned` status, History restrictions and protected
   rows.
3. **6B · Accounting settings (R3).** Provide one shared validator for the
   supported settings in this brief, using the existing rule defaults and
   desktop policy checks where applicable. Both the Android maintenance bridge
   and desktop validation of those changes must use it. This is not a new
   desktop settings screen or CLI command, nor a stricter rule for opening or
   restoring legacy files. Keep unrelated and unknown settings intact, and do
   not rewrite ledgers. Make **Use default**
   explicitly remove the saved cap override and show the resulting default in
   review; leave untouched fields alone and offer **No cap** as a separate
   choice only where supported. Blank and zero are not reset actions.
4. **Packaging, scope and next step.** Both checks and their dependency chain
   must be standard-library-only Python, with no pydantic or desktop framework
   imports. Checks work on supplied data; callers load and publish it. Package
   the same source through `prepareBridgePython`. This makes desktop wiring
   and regression tests explicit in 6A/6B; it does not widen the supported edit
   paths or change 6C. Verify matching accept/reject/confirm decisions through
   both callers, separately from the remaining SC2/SC4 on-device byte and
   installed interchange proof.

## Owner decisions (December 5, 2026)

1. **Option 1 approved — one shared set of save-time safeguards.** Move the
   checks into the shared library, with desktop behavior as the baseline. All
   apps must use them: desktop CLI, desktop GUI (via its backend where it
   delegates), and the Android bridge. Sharing read calculations or the JSON
   encoder alone is not enough. Keep acknowledgment UI and publication in
   their callers, not in the checks.
2. **Unit tests required on both desktop and Android.** Add shared/desktop
   unit coverage and Android JVM unit coverage, with caller/bridge regressions
   proving matching accept/reject/confirm outcomes, preservation, and no write
   on refusal or stale review. Test GUI saves through the backend and run the
   connected phone cases too; those checks do not substitute for the unit tests.
3. **Carryover-cap clearing approved.** **Use default** explicitly removes the
   saved override and shows the resulting default in review and on return after
   save. **No cap** is a separate choice only where rules allow it. Blank is
   never a reset, and zero is not a reset alias. Leave untouched values alone.
4. **File contract unchanged.** The [December 2 decision](final-candidate-dispositions.md#owner-decisions-answered-december-2-2026)
   still applies. 6C is remaining SC2/SC4 byte and direct-interchange proof,
   not a new writer or a reason to treat host parity as device proof.

**Next step:** Sol freezes the 6A and 6B interfaces, field/clear rules, caller
inventory, pinned desktop/Android baseline, and executable checks. Both are R3
and stay Sol-led; no coder bridge or UI slice is admitted yet. Close findings
only on candidate-bound QA and independent review.
