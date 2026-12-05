# Checkpoint 40 · SC1 owner-manual migration (December 4, 2026)

**Superseded in full:** The [later December 5 owner decision](../../implementation/briefs/storage-compatibility-plan.md#owner-decision--december-5-legacy-fedleave-data-is-out-of-scope) removes manual and automatic migration from scope. This is a historical decision record, not user guidance.

**Question 5, Sol ruling:** Yes for the owner's machine, where there are no
production users to migrate. A manual transfer avoids first-run cutover, not
the archived-writer hazard. An old command that's still running or waiting on
its lock can write to or recreate the old folder. Keep FedLeave closed.

1. Exit both apps, finish CLI commands and stop background jobs using either store.
2. Copy the entire old store, including settings and backups, without merging
   or overwriting: `~/.local/share/fedleave` → `~/.local/share/use-or-lose` on
   Linux; `%LOCALAPPDATA%\FedLeave` → `%LOCALAPPDATA%\use-or-lose` on Windows.
   Confirm any custom paths. If the destination contains data or an adoption
   intent already exists, stop and preserve both; do not clear the intent.
3. Rename the original to an unused backup name before opening Use or Lose on
   the new copy. Check expected leave years, familiar entries and balances for
   the same dates; **Tools → Validate Data** is an optional extra check.
4. Delete the renamed original only if verification succeeds. On any failure
   or unexpected warning, close the app and keep both copies. Do not reopen FedLeave.

The December 4 ruling retired first-run adoption for this release. No wizard
or offline-maintenance variant; SC1-GATE-09 is deferred, not passed, and still
blocks future automatic enablement on both platforms. SC4 substitutes a
disposable installed manual rehearsal for automatic adoption; existing
safeguards and other gates stand.
Docs only; nothing migrated, enabled or approved for release.

## Owner final decision (December 5, 2026)

The owner extends the same [copy → verify → delete procedure](../../implementation/briefs/storage-compatibility-plan.md#manual-desktop-procedure)
to **any legacy FedLeave desktop user**, not just the owner's machine. Even
if FedLeave is still installed, users move their own files. The project will
not build or maintain automatic migration code, a wizard, an installer move,
or a maintenance tool. The November 30 automatic first-run move is superseded.

FedLeave is expected to retire well before Android releases. No
`com.westmouthbay.fedleave` build was installed anywhere; Android's installed
builds have always stored data under `useorlose`. The rename migration does not
apply to Android. Ordinary updates, recovery and Restore are unchanged.

SC1-GATE-09 remains deferred, not passed, and automatic cutover stays disabled
on Linux and Windows. SC4 documents and verifies the manual steps on disposable
desktop profiles, not an app feature. Other SC4 and release gates still apply.
