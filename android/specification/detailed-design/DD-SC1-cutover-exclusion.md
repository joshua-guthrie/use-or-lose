# DD-SC1 · Exclusion for desktop default-store cutover

**Status (2026-12-04): Sol design complete (R3); implementation, native proof
and release approval pending. Automatic cutover remains disabled on both platforms.**
The owner authorized this design, not a change to [SC1 / decision A2][sc1] or the
[SC0 intent and native proof contract][sc0]. This addresses
[`SC1-GATE-09`][review] and acceptance cases ADOPT-06–10. Starting source:
`2ca9bf681d345be5fb46139edc028abccc8bff5f`. This is a directory operation only:
no ledger rewrite, merge, copy/delete fallback, Android runtime change, or
change to explicit/MCP selection precedence.

## 1. What failed and what must be proved

The archived writer (`4ece606^`, `07813ab58da586c12255c64c29bbcfba2ea1d29b`)
resolves `fedleave`, calls `mkdir(..., exist_ok=True)`, opens `.fedleave.lock`,
and acquires the lock on that open file. The callback still uses the original
pathname. On Linux an open file description refers to the same inode after a
directory rename; `flock` locks the open file description, not the directory
name. A second process can open the leaf file while the candidate holds an
exclusive lock. Renaming the parent directory of that file changes neither the
candidate's lock nor the waiter's open file. When the candidate unlocks, the
waiter can acquire the lock on the **moved** inode and then recreate `fedleave`
by pathname. The moved tree may look entirely intact while the new write goes
into a second tree. ADOPT-09 reproduced this. A reader can also skip the leaf
lock when it observes the file absent, and a writer can be paused even before
its `mkdir`. Neither has announced itself through `flock` at that point.

There are two separate proof obligations:

1. **Before the first move:** exclude both active transactions and commands
   that could still act on a pre-switch pathname. Prevent new access through
   that window. An in-flight archived command must not be able to resume on the
   wrong tree or recreate `fedleave`, including after the candidate unlocks.
   A successful atomic rename proves nothing about this obligation.
2. **After the move:** verify which objects actually moved and durably record
   that fact. If exclusion was lost or `fedleave` reappears, do not clean up,
   roll back the legacy move, retire the intent, or run a new collision decision.
   Detection limits the damage; it does not make an unsafe move acceptable.

## 2. Linux: exclusion first, then a two-phase switch

### What an ordinary process can and cannot exclude

The parent locks exclude cooperating candidates, not archived clients. Taking
the legacy leaf lock exclusively detects an incompatible **held** lock; it does
not detect a descriptor opened but not yet locked. An immediate, nonblocking
`flock` on a second open of the moved lock file will conflict with our own lock;
a `dup` shares our lock and tests nothing. Dropping our lock and reacquiring on
an independent open detects a holder at that instant, not a waiter that has yet
to run. The waiter can be paused for longer than any grace period. Likewise an
absence check, PID/FD scan, process-name check, and `FEDLEAVE_LOCK_TIMEOUT` do not
exclude a pre-open writer or a lockless reader. A file lease on just the leaf
would not cover `mkdir`, earlier reads, or readers that bypass the file. None of
these is a positive result for `_require_cutover_proof()`.

**Required capability: a real admission fence.** It must bar access to the
actual parent and store (including aliases), drain or rule out earlier commands
and open handles, and remain effective from before validation through durable
commit or a safe hold on failure. This is not available to the current ordinary
Linux startup path. One concrete deployment that does not modify archived
clients is a trusted offline maintenance boot: fully shut down the normal OS
(no hibernated/resumable sessions); mount the actual local store volume read-write
only in a restricted maintenance environment that runs the cutover helper, not
legacy applications or user jobs. No other host, writable export, passthrough or
alternate access to that storage may remain. Bind the helper to the boot/session,
volume and opened parent it controls; the supervisor keeps that isolation on
helper failure and across recovery, or recovery stays blocked. The transaction
uses a live, non-serializable guard from that supervisor, bound to the verified
parent, not a flag that can be carried from an earlier run. A user assertion,
environment switch, or installer that merely replaces the main executable is not
such a fence. This would be a different rollout from first-use adoption and
requires owner approval before implementation. Until an admissible fence is
proved, Linux keeps the existing preserve-and-warn path, with no provisional
production rename, detach, or purge.

### Lock and identity sequence under a proven fence

1. Establish the fence **before** entering the destructive transaction. Open
   the intended parent as a no-follow directory FD. Hold its exclusive
   directory `flock` (`store_namespace`), then open the stable same-parent
   `.use-or-lose-adoption.lock` and take an exclusive `flock` on that FD. Only
   pending work needs the lock file. Candidate store operations take the
   namespace gate before any leaf lock, even on absent/lockless roots and on
   explicit selection of either reserved name. Capture explicit selection's
   identity (or absence) before waiting and reject a stale selection after it
   acquires the gate. Nothing is held across a GUI event loop or backend launch.
2. Open existing old, new and recorded private roots relative to that parent FD
   using `O_DIRECTORY | O_NOFOLLOW`. Check the configured parent still names the
   open parent, and compare each entry by name to its open FD. Use `statx` on
   both (`AT_SYMLINK_NOFOLLOW`; `AT_EMPTY_PATH` for FDs): require type, device,
   inode, a supported nonzero birth time and mount ID. Persist device, inode and
   birth time as in v1; check mount ID against the parent and between named and
   open objects at each live check, not as a persistent reboot identifier.
   Never downgrade missing or contradictory evidence to a pathname or `ctime`.
   Refuse roots/control files on another mount (including bind mounts); reject
   nested mounts before moving/purging a tree, and check again during cleanup.
   Validate control files as same-mount ordinary single-link files. Only
   verified not-found is absence.
3. Load or durably publish the parent intent for the checked identities before
   any move or protected fallback write. Record attempt, action, parent, source,
   expected new identity/absence and exact private name/identity. On a fresh
   attempt an early decision is provisional; confirm it with exclusion below.
   Reusing a prior intent must not turn a failed adoption into a collision purge.
   Use a unique same-parent temp, flush bytes with file `fsync`, atomically
   publish, then `fsync` the parent FD. Preserve bad or contradictory markers.
4. For each lock family, `.fedleave.lock` **then** `.useorlose.lock`, open any
   existing regular lock with `O_NOFOLLOW` relative to the verified root FD and
   take `flock(LOCK_EX | LOCK_NB)` in old → new → private order (one open/lock per
   object). Keep those FDs open; no creation for presence checks and no unlink
   of a live lock. A conflicting held lock means busy: allow only a bounded
   acquisition wait, otherwise warn with no move. A lock that appears or changes
   after inspection invalidates the check; absence depends on the admission
   fence, not on the leaf. Recheck the fence, parent/lock/intent, all root and
   lock bindings (including absences), and scaffold contents just before each
   rename. SC1's material-vs-scaffold table still governs adoption vs. detach.
5. Under that exclusion only, use `renameat2(parent_fd, src, parent_fd, dst,
   RENAME_NOREPLACE)`. Move verified empty new aside only if needed for adoption;
   adopt old intact or detach it to the recorded private name on a verified
   collision. The same parent FD anchors both names. The kernel rejects even
   an empty raced target. There is no conditional-on-source-ID flag: the fence
   and candidate locks must exclude source-name replacement between check and
   syscall. `EEXIST`, cross-device, access failure or missing native capability
   is not permission to substitute another move. If the old tree has not moved,
   rollback of a displaced scaffold is allowed only under the same exclusion,
   with exact verified still-empty scaffold, original legacy still in place,
   and a no-clobber return into an absent new name.

### Mandatory post-switch checks, before any cleanup (both platforms)

The two phases are a grace period for **detecting** trouble, not an alternative
to the pre-move fence. Run them for adoption and detach, including resumed
cleanup. Keep the intent and candidate namespace exclusion through both;
do not drop the admission fence to see what happens. No user-driven waits.

- **Phase A — verify placement.** Immediately after each rename, revalidate the
  configured parent, its coordination object(s), the recorded source at its
  exact target and the other expected entries/absences; flush the namespace.
  A scaffold displacement alone leaves the marker at `intent`. For the completed
  switch, require `fedleave` absent, `use-or-lose` exactly the adopted or kept
  object, and any private directory exactly the recorded identity. Rebind the
  moved lock name with a no-follow lookup and compare it to the held FD/handle
  (or the recorded absence); do not unlock to probe. Once verified and flushed,
  durably publish `switched`. This phase establishes placement, not permission
  to purge. A restart may infer placement from the identities and namespace
  flush, never solely from absence of `fedleave`.
- **Phase B — verify again before cleanup.** After a separate monotonic
  observation interval (one second from durable Phase A on the proposed
  path), repeat the no-follow checks from fresh lookups against the open
  identities and revalidate the continuously held fence and marker. A resumed
  attempt starts the observation interval anew. Neither elapsed time nor two
  quiet samples establishes that an old process is gone. Before any purge,
  inspect the recorded private tree under exclusion; verify its permitted
  contents and refuse traversal across links, mounts or reparse points. Recheck
  the fence, bindings and old-name absence just before the first deletion.
  Delete only from the exact recorded detached tree or the still-empty displaced
  scaffold. Flush emptied directories and durably publish `cleanup_ready`.
  Recheck the private identity, remove the verified empty entry, and flush the
  namespace. Do not unlink a held lock: release a private leaf lock only when
  the stronger fence and parent gate still exclude all access to it. No cleanup
  targets `fedleave` by name. Reverify placements and old-name absence, durably
  retire the intent, then release locks in reverse order and release the fence.

**If old reappears, or any proof fails:** leave the moved tree and anything at
the old name or private path where they are. Do not make a fresh attempt UUID,
delete either tree, or automatically undo the switch. Retain the original
intent even on a later run, and warn with both paths, any retained private path,
what is known to have moved, and recovery/explicit-selection guidance. Check
for the recreated name **before** cleanup, not only at marker retirement.
An interrupted switch can continue only with exact expected placements and
proof that the fence covered the prior switch and remained effective up to
recovery. A new quiet interval in the normal OS cannot recover that proof.
Observed recreation or contradictory bindings invalidate the fence for that
attempt. Resume after a process exit only if the independent supervisor can
account for the full interval and rule out such a violation; otherwise keep
the intent even if the recreated name is later absent. The v1 marker itself
does not carry that proof. A `cleanup_ready` record allows a missing private
directory only if all the other checks pass.

Safe new can serve reads with the warning; unsafe new cannot be opened. Refuse
default and inherited GUI writes on an unresolved switch or split; hooks in
`adopt_default` / `fallback_protected` and `session_identity` must use the same
phase-and-placement decision. Old-name absence alone must not authorize a
write. Retain existing pre-switch protected fallback only with a durable intent
and verified unchanged legacy at its original name, unambiguous new, and the
session recheck before write/creation under the gate. An independently selected
explicit store still uses ordinary candidate transaction locks; a denied GUI
session is not converted into one by passing a path to a child.

## 3. Windows: native handle proof, not Windows-flavored `flock`

There is no verified Windows namespace backend in the candidate. Stage the
following for **local NTFS on named supported Windows builds only**. Other
volumes, remote/redirected parents, unsupported access and ambiguous identity
fail closed. Use the same pre-switch fence and the same Phase A / Phase B,
restart and refusal rules as Linux. For the offline variant, this means a
trusted Windows maintenance boot after a full shutdown, not a suspended or
Fast Startup session, with the NTFS volume writable only in that environment.

1. **Candidate gate and identity.** Use an ACL-protected machine-wide mutex
   keyed by the verified volume and parent file ID (exclusive for all candidate
   accesses is sufficient); account for the missing-parent case by guarding
   creation at the nearest verified existing ancestor before binding the real
   parent. No persistent file just to read or select absent roots. For pending
   work follow it with `.use-or-lose-adoption.lock`, opened read/write, sharing
   read/write but not delete; acquire exclusive `LockFileEx` on a fixed range
   under the mutex. An abandoned mutex means re-open and revalidate before any
   work, not commit. Use directory handles opened with
   `FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT`; pin the ancestor
   chain against renames or use no-reparse handle-relative component opens from
   a trusted volume root. `OPEN_REPARSE_POINT` alone on the last component does
   not protect ancestors. Inspect `FileAttributeTagInfo`, `FileIdInfo`
   (volume serial and file ID) and `FileBasicInfo` creation time, and verify the
   volume GUID. Prove the tuple disambiguates deletion/reuse on the supported
   NTFS versions (creation time can be copied or tunneled; it is not identity
   on its own). Reject junctions/reparse points as roots/control files, mounted
   volumes, aliases with ambiguous resolution, and unsafe hardlinked controls.
2. **Archive-handle check.** In legacy-then-current order, attempt an
   `OPEN_EXISTING` data handle on each checked leaf (`GENERIC_READ | GENERIC_WRITE`,
   `FILE_SHARE_DELETE` only; no read/write sharing, no truncation, no-follow).
   This is a candidate primitive for detecting an already-open reader or writer
   and denying later incompatible data opens while held, regardless of whether
   the old process has taken its byte-range lock. Verify the archived CPython/
   portalocker access flags, return codes and retry behavior with native traces.
   A sharing violation or access denial is a no-move result, not evidence that
   the process will go away. Byte-range locking alone does not exclude already
   opened handles; directory share flags do not block every descendant open or
   prevent a later `mkdir` at the old spelling. A writer suspended before
   `mkdir`, or an already lockless reader, still requires a real admission
   fence. Prove the behavior of in-flight opens as well as already-open handles;
   don't assume a failing open is never retried on a stale binding.
3. **No-clobber namespace operations.** Use the semantics of `MoveFileExW`
   without `MOVEFILE_REPLACE_EXISTING`, `MOVEFILE_COPY_ALLOWED` or
   `MOVEFILE_DELAY_UNTIL_REBOOT`. Prefer
   `SetFileInformationByHandle(FileRenameInfo, ReplaceIfExists=FALSE)`
   on the verified source handle opened with `DELETE`, with a single sibling
   name in the same verified parent. This binds the operation to the source
   object. A pathname-based `MoveFileExW` is admissible only if the fence and
   pinned parent/source bindings rule out substitution all the way through
   lookup. Prove that holding legacy-sharing guards and the chosen directory
   handles is compatible with each rename; `FILE_SHARE_DELETE` does not by
   itself guarantee that an ancestor can be renamed with open descendants. If
   NTFS rejects the candidate's own child handles, keep the ordinary path
   blocked. A separately proved maintenance-only variant may close its own
   child probes **under continuous stronger offline isolation** and re-open
   at the destination to verify identity; never handle a sharing error by
   closing the last protective handle and retrying.
   For cleanup, use verified no-follow handles and checked handle disposition
   (e.g., `SetFileInformationByHandle(FileDispositionInfo)`); refuse any reparse
   entry whose removal as an entry cannot be proved. Confirm deletion completed,
   not merely delete-pending, before advancing the durable phase that depends
   on its absence.
4. **Durability.** Flush the temp marker with `FlushFileBuffers`, atomically
   publish/replace the verified *control file only*, and require a proven
   volume/namespace barrier before any store change or fallback-write grant.
   Repeat the barrier after displacing a scaffold, switching, advancing phases,
   removing the private entry and retiring the intent. For an approved offline
   variant, prototype an administrative `FlushFileBuffers` on the pinned local
   volume handle and prove ordering and recovery on NTFS. A standard-user
   backend needs an independently proved barrier; a directory handle, reread,
   successful `MoveFileExW`, or `MOVEFILE_WRITE_THROUGH` alone is not proof of
   the whole marker/rename/retirement sequence. No automatic elevation from
   ordinary startup. Until both intent and namespace durability are verified,
   retain current Windows behavior: safe reads with a warning where applicable,
   no fallback writes with legacy or pending work, no move/detach/purge.

Reference semantics: [CreateFileW sharing and directory handles][createfile],
[MoveFileExW flags][movefile], [handle rename][renameinfo], and [file/volume
flush][flushfile]. API availability is not platform proof.

## 4. Enabling and release rules

`_require_cutover_proof()` remains closed in this design change. A future change
may admit an **exact supported backend/environment**, not generally “Linux” or
“Windows.” All of the following must hold:

- **Reviewed build:** Sol implementation and independent R3 review of the lock
  order, native identity/no-follow and no-clobber primitives, intent/session
  rules and durable recovery; owner accepts the candidate-bound native evidence.
  Linux needs proof beyond ext4 `renameat2`/`flock`: a fence covering archived
  open-but-unlocked, pre-open, pre-`mkdir`, and absent-lock read cases. Windows
  needs a native backend and the corresponding sharing **and** namespace fence,
  identity, non-clobber and durability proof on each supported NTFS environment.
  Missing platform evidence or a safe abort is not positive proof of cutover.
- **Each attempt:** verify the live, supported environment and actual admission
  fence, parent/leaf coordination and all identities/absences; durably record
  intent. Check authorization before even the first scaffold displacement or
  detach, and again on restart before any cleanup/retirement. Require both
  post-switch phases for success. No opt-in env/config, elapsed time, user
  promise, or unreviewed volume/OS/build may stand in for proof.
- **Rollout scope:** proof covers already-in-flight commands, not a future fresh
  launch of an archived binary after marker retirement. Such a launch can
  create old by design. Do not enable for a deployment that allows archived
  clients to keep using the retired default without a separate, owner-approved
  protection (e.g., block their access or design a durable completion record).
  Do not silently change v1's marker-retirement rules or claim mixed-version
  support.
- **Release remains separate:** proof on **both** Linux and Windows remains an
  A2 blocker even if one backend qualifies earlier. [SC4][sc4] still needs the
  exact installers on disposable v1.0.0 profiles on both platforms, verified
  archived build/lock behavior, first Calendar/Analytics and CLI use, a real
  write and restart, warning/fallback and protected GUI-child behavior, and
  byte hashes including backups/journals/unknown files. Record owner run or
  approval and independent I19 verdict; the wider SC4 interchange, same-package
  upgrade, reinstall/restore and other release gates are unchanged.

**Owner decision:** no new decision is needed to keep cutover blocked. Decide
whether to pursue a separate, enforced maintenance/installer rollout (and its
retirement policy for archived clients), or retain the approved first-use scope
and leave release blocked until an in-app fence can be proved. Recommendation:
do not ship a timed or move-first workaround. A maintenance proof would not
authorize ordinary startup adoption.

## 5. Native process proof plan

Extend [`tests/test_default_store_adoption.py`][tests]. The existing harness
already has `spawn_holder`, `_wait`, `_worker`, archived `_get_fh` barriers
(`before-open`, `opened`), native `_rename` target injection, phase/purge fault
wrappers and `tree_hash`. Reuse these on temporary profiles; verify SHA-256 by
relative path of every payload file, including CRLF, opaque backups and journals,
and assert control files and directory IDs separately. The archived test flag
loads the pinned lock source from Git and instruments the open; the current
callback reproduces the archived pathname behavior. Also prove the real archived
command and packaged v1.0.0 route for each supported environment. Scratch-only
gate overrides can demonstrate counterexamples and state-machine behavior, not
qualify the product gate.

| Case | Process ordering and required result |
| --- | --- |
| ADOPT-09a · held and competing candidates | Legacy shared reader/exclusive writer and new holder each block before any move; repeat with candidate readers and writers before leaf creation. Two simultaneous defaults cause at most one switch under real exclusion. Check order and bounded timeout, and stale explicit selection of either name (including absence changing while waiting). |
| ADOPT-09b · archived waiter, negative control | Pause once before open and once after open but before acquiring; also release the latter into actual lock contention. In scratch only, rename while holding the legacy lock, keep the waiter paused across both observation samples, optionally show an independent moved-FD nonblocking probe succeeding after unlock while the waiter is still paused, then resume the waiter. Record the matching pre/post lock inode and `queued-write` only at the recreated pathname. With the real product gate, assert no rename or purge in these same schedules. Repeat for detach as well as adopt. |
| ADOPT-09c · invisible before move | Pause a writer after path resolution but before `mkdir`, and a reader after deciding no leaf lock exists but before payload access. Show they are invisible to the parent/leaf probes. Include Windows denied opens before and during a guarded rename and a fresh `mkdir`/leaf open once old is absent in scratch. Require the genuine admission fence to drain or deny these clients before a positive move; unknown fence means no move. |
| ADOPT-08/09d · late recreation and restart | In scratch seed a provisional switch and durable intent. Recreate `fedleave` between phases, after Phase B but before the final pre-purge check, and across a killed candidate/restart. Preserve the original moved tree, the recreated tree and any unpurged private tree; retain the original attempt, refuse writes and never decide a new collision. Repeat with recreated old later absent after lost fence. Update the existing restart oracle that currently allows private purge before noticing the re-created root; the proposed check stops earlier. |
| ADOPT-06/07/09e · native namespace/identity | Race an empty and a populated target at the actual rename for adoption, scaffold displacement and detach. Preserve both objects; demonstrate kernel no-clobber, not a mock. Exercise replaced parent/lock/marker/root/private identity, missing birth/creation evidence, nested/bind mounts on Linux and case/reparse/junction/volume hazards on Windows; refuse unsafe paths. |
| ADOPT-08/09f · positive and interrupted commit | Run successful adopt/scaffold/detach with the actual reviewed fence and native backend. Kill at temp flush/publication, namespace sync, both observation phases, cleanup and retirement. Exact placements plus continuous fencing allow only the recorded recovery; never use `fedleave` absence alone. Include real interrupted volume/power recovery, separate from kill tests, for durability claims. |
| ADOPT-09g · Windows handle matrix | Hold archived read/write handles before byte-range acquisition, with and without delete sharing; observe sharing refusal before rename. Reverse the order: try archived opens with the candidate guard held, including while the namespace changes in the positive native variant. Trace lookup, denial or retry; no old handle may bind to the moved object. Record whether candidate descendant handles block rename, with no retry in an unprotected gap. |
| ADOPT-06/10 · application boundary | Exercise default CLI/Qt, inherited GUI children and import/export writes, including late changes to protection. Safe reads and CLI JSON framing continue; split/uncertain writes refused and warning visible in both GUIs. Explicit/MCP/smoke/metadata still bypass adoption; no artifacts with neither old nor intent. |

**New seams:** barriers after archived resolve/before `mkdir`, after missing-lock
read observation, and after archived lock acquisition/before the callback;
observe actual lock contention separately from an open pause. Add observation
hooks at the fence check, pre-rename binding check, Phase A completion, Phase B
entry/exit, first purge and retirement; test waits use barriers rather than wall
clock sleeps. On Windows add a native helper for precise handle access/share
modes (including open-before-lock and in-flight opens) and hooks for handle and
volume operations. The fence tests must exercise its real enforcement and
recovery lifetime; a fake capability only tests refusal or state transitions.
None of these seams belongs in production CLI options or environment variables.

**Evidence:** Linux baseline on kernel `6.17.0-41-generic`, ext4: six existing
ADOPT-09 cases passed with `SC1_ARCHIVED_LOCK_PROOF=1`, including the expected
archived exclusion failure. It is not a positive proof. Run the focused native
suite in required Linux/ext4 and Windows/NTFS jobs (no skip for claimed scopes).
Record exact host/volume and runtime/build IDs, process/barrier ordering, Linux
`statx`/`flock`/`renameat2`/`fsync` trace or Windows open access/share flags,
native statuses and rename/flush trace, fence lifetime, and before/after hashes.
Windows CI must show native deny/busy cases **and** positive moves with a proven
fence; collect privileged crash/durability evidence on an owner-approved native
runner or VM if CI cannot do it. The owner supplies/approves that evidence and
the separately installed Windows upgrade; a mocked Windows platform string or
an unsupported skips-only job cannot close `SC1-GATE-09`.

[sc1]: ../../implementation/briefs/storage-compatibility-plan.md#sc1--desktop-default-directory-adoption-decision-1
[sc0]: ../../implementation/briefs/storage-compatibility-plan.md#sc1-adoption-intent-and-native-proof
[sc4]: ../../implementation/briefs/storage-compatibility-plan.md#sc4--release-oracle-re-verification-and-interchange-rehearsal
[review]: ../../reviews/code/I19.md
[tests]: ../../../tests/test_default_store_adoption.py
[createfile]: https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew
[movefile]: https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-movefileexw
[renameinfo]: https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_rename_info
[flushfile]: https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-flushfilebuffers
