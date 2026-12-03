# Follow-up scope · Share leave year (bare ledger)

**Product scope approved December 2, 2026 (A6). Schedule after SC2 lands.**
This is a separate small milestone, not part of SC0–SC4 execution or an SC4
prerequisite. This is a scope brief, not a coder assignment: pin the post-SC2
base, codec symbol, tests and mockups before admission. Sol owns the export
contract and review; the selector, chooser UI and test wiring are bounded R2
coder work once admitted. No changes to canonical storage or import behavior.
[Approval and SC4 boundary](storage-compatibility-plan.md#owner-sign-offs-answered-december-2-2026)

## Entry and year selection

- **Primary placement:** **Settings → Data**, directly beside **Share backup**
  (proposed order: Share backup, Share leave year, Restore backup). This is
  where users already transfer data; Calendar Share continues to mean the
  displayed month's PDF. No second entry on Calendar in this milestone.
- **Share leave year** opens a scrollable single-choice list of stored years
  from one verified Ready snapshot, newest first, labeled by leave year with
  actual start/end dates. No default selection or auto-handoff, even for one
  year. **Share** enables after selection; **Cancel** or Back returns to Data
  with focus on the action. The picker explains that the file includes one
  year's leave records and comments, not preferences, caches, or other years;
  use **Share backup** for a complete backup. A linked year may require its
  predecessor on the receiving store. No export on Empty or Recoverable;
  keep the existing recovery path authoritative.
- Bind the selection to the verified generation. If it changed before
  confirmation, reload the list and require a new confirmation. After capture,
  prepare only that immutable year's data. Show progress and allow cancellation;
  report preparation or chooser-launch failure with Retry. Discard obsolete
  callbacks after cancel or replacement. Dismissal/return from the Sharesheet
  returns to Data without replay.

## Attachment and scope boundary

Export the stored `leave_years/<year>.json` **object**, not a calculated report
or the Share backup envelope. Use the exact shared SC2 serializer through the
packaged bridge, without normalization or dropping compatible fields. An
already SC2-encoded ledger has matching attachment bytes; older representations
may differ in formatting only. No write to the source generation, and no
promise that this attachment is a forensic copy. SC4 instead extracts exact
committed bytes with test-only instrumentation/adb and does not exercise this
feature. SC3's unchanged Restore passthrough is also a separate byte contract.

Hand off one attachment named `use-or-lose-leave-year-2026.json` for 2026 via
native Sharesheet (`ACTION_SEND`, `application/json`, `EXTRA_STREAM`, temporary
read grant; no inline JSON). Reuse the existing FileProvider handoff with a
narrow cache scope, a unique internal directory per export so repeated shares
never overwrite an earlier URI, and a separate bounded retention policy fixed
before assignment. Close the file before handoff; never grant access to the
store itself. Offer any installed target Android advertises for JSON attachments
(e.g. email, Bluetooth, messaging); the app does not choose or filter receivers.

Starting anchors to recheck at intake: `MaintenanceSettingsScreen.kt` (Data
rows), `UseOrLoseApp.kt` (navigation/handoff), `ShareBackupViewModel.kt`
(verified snapshot and cancellation pattern), `ReportExporter.shareUri`,
`res/xml/file_paths.xml`, and the SC2 serializer. Desktop/CLI bare `import-data`
and Android bare-ledger Restore already support this shape on compatible
targets. Only Android's outbound action is new; SC3 independently enables
no-config first use on Empty. No changes to Share backup or app-private paths.

## Mockups and milestone acceptance

Before coding, add annotated editable-source mockups for the Data row, year
picker (one and multiple years), progress, unavailable/error and return states.
Update the Data/settings and navigation chapters, parity matrix and acceptance
list in the follow-up. Run the [visual and accessibility gates](../../specification/chapters/05-quality/05-02-quality-gates.md#compare-every-affected-gui-to-the-mockups)
on compact and regular screens with large text, TalkBack and light/dark themes.
The Sharesheet and receiver chrome are system-owned; capture the actual handoff.

| Proposed case | Acceptance obligation |
| --- | --- |
| `T-DATA-SHARE-YEAR-01` · selector and bytes | Use the pinned Calendar 2026 and linked History fixture inputs from SC0; verify selection with one and multiple years. Export 2026 and receive a single `use-or-lose-leave-year-2026.json` with JSON MIME and shared-codec bytes. Assert stored fields/IDs and absence of a wrapper, config, caches and other years. Hash the source tree before/after and check both URIs from two rapid shares of the same year. |
| `T-DATA-SHARE-YEAR-02` · supported round trip | Share from a handset to a real attachment receiver (exercise email save and an additional available target such as Bluetooth or messaging). Import the received file directly with existing CLI `import-data --input` on a disposable matching desktop store; verify the installed desktop import path too. Reverse: send a compatible desktop bare ledger, save the received file on the handset, and pick it in the existing Android Restore picker against a compatible store. Verify IDs, dates, balances and transfer hashes without hand editing or an envelope. Verify linked-year context is preserved, not bundled or inferred. |
| `T-DATA-SHARE-YEAR-03` · cancellation and failure | Cancel from the selector, preparation and chooser; test unavailable store, stale selection, cache/chooser failure, retry, rotation and late callbacks. Assert no unintended launch, store mutation or replay; rerun Share backup, Calendar PDF Share and Restore controls. |

Record candidate-bound JVM/connected results, screenshots, actual receiver bytes
and handset/desktop identities in the milestone QA report with fresh independent
review and a passdown. The [SC0 manifest and digests](storage-compatibility-plan.md#storage-generation-policy-and-permanent-regression-gate)
are the starting fixture references; pin exact post-SC2 inputs and run commands
at assignment rather than treating this scope as candidate evidence.
