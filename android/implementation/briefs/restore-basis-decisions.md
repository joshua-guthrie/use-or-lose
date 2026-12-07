# Restore basis-decision design — Issue #20

**Owner request:** when a restore/import meets a same-year backup whose ledger
*basis* (opening balances, accrual rates, pay-period schedule, …) differs from the
stored year, the shared restore planner currently blocks with
`INCOMPATIBLE_LEDGER_BASIS` (`src/useorlose/importing.py`, `_same_basis`). Instead
of refusing, the app must **ask the user** what to do.

**Design owner:** planner (R3). **Risk class: R3** (restore, storage generations,
reviewed publication). DeepSeek-only until further notice.

**Scope boundary.** This design changes the *Android restore review* only. The
desktop CLI/GUI keep their existing behavior unchanged (they already offer
"Review Replace" when a merge blocks on a merge-conflict code — see
`src/useorlose_gui/main_window.py::_review_import`, which tests
`MERGE_CONFLICT_CODES`). The shared planner therefore gains an **opt-in**
capability; the desktop/CLI default stays byte-for-byte what it is today.

---

## 0. Decision summary (the three choices)

The user is asked **per leave year** whose basis differs from the stored year,
while the restore is in **Merge** mode. The three choices are:

| Choice | Wire value | Semantics (see §1) |
| --- | --- | --- |
| Replace this year | `"replace"` | Overwrite the stored year's ledger with the backup's version (validated, verbatim/normalized). |
| Merge backup's records | `"merge_as_new_data"` | Keep the stored year's basis; import only the backup's *new user-recorded transactions*. |
| Skip this year | `"skip"` | Leave the stored year untouched; apply the rest of the restore. |

"Merge as new data" is **not offered** when the two years have different leave-year
date bounds or a different pay-period schedule (§1.3). In that case only Replace
and Skip are offered, and choosing merge is rejected as a hard block.

Nothing publishes until the user resolves **every** decision and then applies
through the existing reviewed-generation/I04 path (§4). A decision is not itself
destructive; destruction only happens at the confirmed Apply.

---

## 1. Exact semantics of each choice

### 1.1 Replace (`"replace"`)

Overwrite the stored `leave_years/{year}.json` with the backup's version.

- The incoming ledger is the already-validated `_ledger(incoming, year)` value
  (its `_transactions` and `_basis` have already run in the loop). The write goes
  through the existing generic write path, so it is `archive_verbatim` (byte-preserved)
  or `archive_normalized` (legacy audit history removed) exactly as Replace mode
  does today.
- **Validation that must still hold (all already enforced by existing code — no
  new validation is added):**
  - *Digest/base checks*: `_RestoreReader` still verifies `archive_identity` over
    the exact selected bytes; `_restore_plan` still verifies `current_identity`
    against the I04 `Empty`/`Ready` base. The resolution never weakens these.
  - *Pay-period integrity*: `_basis` → `_periods` already rejects an invalid pay-period
    schedule in the incoming ledger before it can be written.
  - *Transaction integrity*: `_transactions` already rejects duplicate IDs, out-of-bounds
    dates, unknown categories, negative hours, bad directions/effects.
  - *Config compatibility*: after the write, the existing final validation re-resolves
    the candidate through `resolve_snapshot_from`, runs `validate_parental_state` and
    `synchronize_expirations`, and raises `CONFLICTING_CARRYOVER` or a missing-source
    error if the replaced year is inconsistent with the retained `config.json` or its
    carryover ancestry. A failure here still blocks (hard).
- Replace only touches **that one year**. In Merge mode the config/cache files are
  never written (they fall into the `action: "keep"` branch), so a decision-based
  Replace never replaces settings — unlike Replace *mode*.

### 1.2 Merge as new data (`"merge_as_new_data"`)

Reuse the existing `_merge_year` machinery, but **without** the `_same_basis` gate.
`_merge_year` already keeps the stored basis authoritative:

```python
candidate = {**incoming, **current, "transactions": [*current_rows.values(), *added]}
```

`current` wins for every non-transaction key (so opening balances, accrual rates,
dates, initialization, pay periods, carryover ancestry stay the *stored* values),
and `added` is only the incoming rows whose ID is absent from the stored year and
which are **not** structural/derived. `_merge_year` already skips incoming
`auto_accrual`, `carryover_generated` and `starting_balance` rows, and it already
applies forced-balance dedup and `FORCED_BALANCE_CONFLICT` detection. The result is
"keep the stored basis, add the backup's new *user-entered* records."

The result still runs the full final validation (parental state, expiration
synchronization, forced-balance replay). Any accounting incoherence that remains
blocks hard — it is **not** turned into a second choice.

**Safety ruling (the threshold).** `merge_as_new_data` is offered **only when** the
two years share identical `"leave-year dates"` **and** identical `"pay-period
schedule"` (the `_basis` fields). Rationale:

- Identical date scope means every incoming dated transaction falls inside the same
  leave year, so importing it as a new record has the same meaning.
- Identical pay periods means period-keyed accrual/expiry semantics line up even
  though we drop the backup's derived accrual rows.
- If either differs, the two files describe genuinely different years; silently
  splicing their records would misplace or corrupt data. Only Replace or Skip are
  then offered. This is deliberately conservative and can be relaxed only by a
  further owner decision.

### 1.3 Skip (`"skip"`)

Do not write `leave_years/{year}.json`; do not merge it. The other archive entries
(other years, and in non-merge callers the config/cache) apply as planned. A
`{"file": "leave_years/{year}.json", "action": "skip", "year": <year>}` change entry
is added for disclosure. Skip is always offered for a mismatched year.

---

## 2. Where each option applies

- **First-use empty store:** no stored year exists, so `_same_basis` is never reached
  (the merge branch is guarded by `old is not None`). The decision flow does **not**
  apply; Merge and Replace both just add the incoming year. No UI change.
- **Existing year, Merge mode:** this is where `INCOMPATIBLE_LEDGER_BASIS` is raised
  today. The decision flow applies here, **only when the bridge opts in**
  (`basis_decisions=True`). Replace / Merge-as-new-data (if eligible) / Skip are offered.
- **Existing year, Replace mode:** Replace mode never compares bases; it overwrites
  directly. No decision. (The three-choice flow is specific to Merge mode.)
- **Which conflicts are eligible:** only `INCOMPATIBLE_LEDGER_BASIS` becomes a
  decision, and only when `basis_decisions=True`. All other blocks
  (`FORCED_BALANCE_CONFLICT`, `FORCED_BALANCE_BASIS_CHANGED`, `DESTINATION_EXISTS`,
  `MISSING_CONFIG`, `MISSING_LEDGER`, `CONFLICTING_CARRYOVER`, …) remain hard blocks.
- **Desktop/CLI:** unchanged (opt-in defaults off). The desktop GUI keeps its
  "Review Replace" flow.

---

## 3. Android UI flow

### 3.1 ViewModel state and actions

Add to `RestoreUiState`:

```kotlin
val basisResolutions: Map<Int, String> = emptyMap(),  // year -> "replace" | "merge_as_new_data" | "skip"
val confirmingReplace: Boolean = false,
```

New/changed `RestoreViewModel` members:

```kotlin
// Re-plans with the updated resolutions after a user choice. Only valid while
// the current review is needs_decision.
fun chooseBasis(year: Int, action: String) {
    val summary = _state.value.review?.summary ?: return
    if (!summary.needsDecision) return
    val resolutions = _state.value.basisResolutions + (year to action)
    preview(_state.value.mode, stale = false, resolutions = resolutions)
}

// Public apply entry point from the Apply button.
fun requestApply() {
    val state = _state.value
    val summary = state.review?.summary ?: return
    if (state.loading || summary.blocked || summary.needsDecision || state.completion != null) return
    if (state.basisResolutions.values.any { it == "replace" }) {
        _state.update { it.copy(confirmingReplace = true) }
    } else {
        apply()
    }
}

fun confirmReplace() {
    if (!_state.value.confirmingReplace) return
    _state.update { it.copy(confirmingReplace = false) }
    apply()
}

fun dismissReplaceConfirm() {
    _state.update { it.copy(confirmingReplace = false) }
}
```

`preview` gains a `resolutions` parameter and threads it to the bridge:

```kotlin
private fun preview(mode: String, stale: Boolean, resolutions: Map<Int, String> = emptyMap()) {
    val archive = selected ?: return
    _state.update { it.copy(mode = mode, basisResolutions = resolutions, review = null, loading = true, stale = stale, error = null) }
    launchWork { id ->
        val snapshot = openBase()
        val summary = maintenance.restorePreview(snapshot, archive.text, mode, archive.identity, zoneFor(snapshot), resolutions)
        if (id == requestId) showReview(snapshot, archive.identity, mode, summary, stale)
    }
}
```

- `begin()` keeps calling `preview("merge", stale = false)` (resolutions default empty).
- `switchMode(mode)` keeps calling `preview(mode, stale = false)` — this **resets**
  resolutions, which is correct because Replace mode has no basis decisions.
- `apply()` passes `_state.value.basisResolutions` into `restoreApply` and keeps the
  existing guard; add `|| review.summary.needsDecision` to its early return.

### 3.2 Where the choice appears (per-year)

The decision is **per leave year** (a multi-year archive can have several mismatched
years). Each `RestoreDecision` renders its own option set. When `status ==
"needs_decision"` the screen shows the decision blocks and **hides** the change list
and the Apply button (the plan is not yet committable). After the user chooses,
`chooseBasis` re-plans; remaining decisions re-render; when none remain the plan is
`ready` (or `blocked` if the chosen action still conflicts) and Apply appears.

### 3.3 Confirmation (destructive)

Choosing **Replace** is not itself destructive — nothing is published until Apply.
Because Replace overwrites user data, Apply for a plan containing any `"replace"`
resolution shows a confirmation dialog before publication. `merge_as_new_data` and
`skip` are additive/skip and need no extra dialog beyond Apply.

### 3.4 Screen changes (`RestoreReviewScreen.kt`)

- After the `summary?.blocked == true` branch, add:
  ```kotlin
  else if (summary?.needsDecision == true) {
      DecisionList(summary.decisions, onChoose = viewModel::chooseBasis)
  }
  ```
- Apply button visibility: change `summary != null && !summary.blocked` to
  `summary != null && !summary.blocked && !summary.needsDecision`, and change its
  `onClick` from `viewModel::apply` to `viewModel::requestApply`.
- Render the confirm dialog:
  ```kotlin
  if (state.confirmingReplace) {
      ReplaceConfirmDialog(
          years = state.basisResolutions.filterValues { it == "replace" }.keys.sorted(),
          onConfirm = viewModel::confirmReplace,
          onDismiss = viewModel::dismissReplaceConfirm,
      )
  }
  ```

New composables:

```kotlin
@Composable
private fun DecisionList(
    decisions: List<com.westmouthbay.useorlose.core.RestoreDecision>,
    onChoose: (Int, String) -> Unit,
)

@Composable
private fun ReplaceConfirmDialog(
    years: List<Int>,
    onConfirm: () -> Unit,
    onDismiss: () -> Unit,
)
```

`DecisionList` renders, for each decision: title `restore_decision_title`, body
`restore_decision_body` (with `decision.leaveYear`), then one option row per
`decision.options` entry using the copy below. The `merge_as_new_data` option, when
absent from `options`, is replaced by the disabled `restore_decision_merge_unavailable`
note. Each option button has a test tag (`restore_decision_replace`,
`restore_decision_merge`, `restore_decision_skip`).

### 3.5 Copy (exact strings — planner-owned)

Append to `android/app/src/main/res/values/strings.xml`:

```xml
<string name="restore_decision_title">This year can\'t be merged as-is</string>
<string name="restore_decision_body">The backup\'s leave year %1$d uses a different basis than what is stored. Choose what to do with it.</string>
<string name="restore_decision_replace">Replace with this backup</string>
<string name="restore_decision_replace_body">Overwrite the stored year with the backup\'s version.</string>
<string name="restore_decision_merge">Merge backup\'s records</string>
<string name="restore_decision_merge_body">Keep the stored balances and rates; add the backup\'s new records.</string>
<string name="restore_decision_merge_unavailable">Records can\'t be merged because this backup uses different dates or pay periods.</string>
<string name="restore_decision_skip">Skip this year</string>
<string name="restore_decision_skip_body">Leave the stored year unchanged.</string>
<string name="restore_change_skipped">Skipped</string>
<string name="restore_replace_confirm_title">Replace leave year %1$s?</string>
<string name="restore_replace_confirm_body">This overwrites the stored year with the backup\'s version. Its balances and records will be replaced and can\'t be undone.</string>
<string name="restore_replace_confirm_replace">Replace</string>
```

The confirm dialog uses the system `Cancel` label for the dismiss action.
`%1$s` in the title is the comma-joined year list (`years.joinToString()`).

Test tags: `restore_decision`, `restore_decision_replace`, `restore_decision_merge`,
`restore_decision_skip`, `restore_replace_confirm`, `restore_replace_confirm_replace`,
`restore_replace_confirm_cancel`.

---

## 4. Bridge and shared-core changes

### 4.1 Shared core — `src/useorlose/importing.py`

Add a module constant:

```python
BASIS_ACTIONS = ("replace", "merge_as_new_data", "skip")
```

Add a field and a method to `ImportPlan`:

```python
@dataclass
class ImportPlan:
    ...
    decisions: list[dict] = field(default_factory=list)

    def decide(self, code: str, year: int, *, fields: list[str], options: list[str], message: str) -> None:
        self.decisions.append(
            {"code": code, "leave_year": year, "fields": fields, "options": options, "message": message}
        )
```

Change `summary()`:

```python
    def summary(self) -> dict:
        if self.conflicts:
            status = "blocked"
        elif self.decisions:
            status = "needs_decision"
        else:
            status = "ready"
        return {
            "status": status,
            "mode": self.mode,
            "preview_fingerprint": self.preview_fingerprint,
            "affected_years": self.affected_years,
            "changes": self.changes,
            "warnings": self.warnings,
            "conflicts": self.conflicts,
            "decisions": self.decisions,
        }
```

Add `_basis_decision` (keep `_same_basis` untouched for the legacy path):

```python
def _basis_decision(
    plan: ImportPlan,
    year: int,
    current: dict,
    incoming: dict,
    basis_resolutions: dict[int, str] | None,
) -> str:
    """Return 'merge', 'replace', 'merge_as_new_data', 'skip', or 'pending'.

    Only called when basis_decisions=True. `current`/`incoming` are already
    validated ledgers (_ledger output).
    """
    current_basis, incoming_basis = _basis(current), _basis(incoming)
    differing = [field for field in current_basis if current_basis[field] != incoming_basis[field]]
    if not differing:
        return "merge"
    mergeable = (
        current_basis["leave-year dates"] == incoming_basis["leave-year dates"]
        and current_basis["pay-period schedule"] == incoming_basis["pay-period schedule"]
    )
    options = ["replace", "merge_as_new_data", "skip"] if mergeable else ["replace", "skip"]
    resolution = (basis_resolutions or {}).get(year)
    if resolution is None:
        plan.decide(
            "INCOMPATIBLE_LEDGER_BASIS",
            year,
            fields=differing,
            options=options,
            message=f"Leave year {year} has a different " + ", ".join(differing) + ".",
        )
        return "pending"
    if resolution == "replace":
        return "replace"
    if resolution == "skip":
        return "skip"
    if resolution == "merge_as_new_data":
        if not mergeable:
            plan.block(
                "INCOMPATIBLE_LEDGER_BASIS",
                f"Leave year {year} cannot be merged because its dates or pay periods differ.",
                leave_year=year,
                fields=differing,
            )
            return "pending"
        return "merge_as_new_data"
    plan.block("INVALID_BASIS_RESOLUTION", f"Unknown basis resolution for leave year {year}.", leave_year=year)
    return "pending"
```

Extend `plan_import` signature (two new keyword-only params, both defaulted for
CLI/desktop compatibility):

```python
def plan_import(
    current: dict[str, dict],
    archive: object,
    mode: str,
    *,
    current_identity: str,
    archive_identity: str,
    restore_representation: bool = False,
    first_use_defaults: dict | None = None,
    basis_decisions: bool = False,
    basis_resolutions: dict[int, str] | None = None,
) -> ImportPlan:
```

In the main loop, initialize `effective_action = mode` next to `origin`, and replace
the Merge branch. Current code:

```python
            if old is not None and mode == "merge":
                if year is None:
                    plan.changes.append({"file": path, "action": "keep"})
                    continue
                old = _ledger(current, year)
                if not _same_basis(plan, year, old, payload):
                    continue
                payload = _merge_year(
                    plan,
                    year,
                    _resolve(current, year, current_cache),
                    _resolve(origins, year, incoming_cache),
                    old,
                    payload,
                    incoming,
                )
                if payload is None:
                    continue
                origin = "merged"
```

New code:

```python
            if old is not None and mode == "merge":
                if year is None:
                    plan.changes.append({"file": path, "action": "keep"})
                    continue
                old = _ledger(current, year)
                if basis_decisions:
                    action = _basis_decision(plan, year, old, payload, basis_resolutions)
                    if action == "pending":
                        continue
                    if action == "skip":
                        plan.changes.append({"file": path, "action": "skip", "year": year})
                        continue
                    if action == "replace":
                        effective_action = "replace"  # payload stays the validated incoming ledger
                    else:  # "merge" or "merge_as_new_data"
                        payload = _merge_year(
                            plan, year,
                            _resolve(current, year, current_cache),
                            _resolve(origins, year, incoming_cache),
                            old, payload, incoming,
                        )
                        if payload is None:
                            continue
                        origin = "merged"
                else:
                    if not _same_basis(plan, year, old, payload):
                        continue
                    payload = _merge_year(
                        plan, year,
                        _resolve(current, year, current_cache),
                        _resolve(origins, year, incoming_cache),
                        old, payload, incoming,
                    )
                    if payload is None:
                        continue
                    origin = "merged"
```

Change the generic change entry to use `effective_action`:

```python
            change = {"file": path, "action": "add" if old is None else effective_action}
```

Change the validation guard and the final discard:

```python
        if not plan.conflicts and not plan.decisions:
            ...  # unchanged validation body (config, caches, affected years, snapshots)
```

```python
    if plan.conflicts or plan.decisions:
        plan.discard_writes()
    return plan
```

Notes:

- `ImportPlan.preview_fingerprint` is left unchanged (CLI/desktop never pass
  resolutions; the Android bridge computes its own token, §4.2).
- `MERGE_CONFLICT_CODES` is left unchanged; `INCOMPATIBLE_LEDGER_BASIS` remains in it
  so the desktop GUI's "Review Replace" detection still works.

### 4.2 Bridge — `android/bridge/src/useorlose_maintenance.py::_restore_plan`

Inside `_restore_plan`, after parsing `mode`/identities, parse the new field:

```python
    basis_resolutions = body.get("basis_resolutions")
    if basis_resolutions is not None:
        if not isinstance(basis_resolutions, dict):
            raise AccountingError("INVALID_REQUEST", "basis_resolutions must be an object.")
        parsed: dict[int, str] = {}
        for key, value in basis_resolutions.items():
            if not valid_year_key(str(key)) or not isinstance(value, str) or value not in BASIS_ACTIONS:
                raise AccountingError(
                    "INVALID_REQUEST",
                    "basis_resolutions must map years to replace, merge_as_new_data, or skip.",
                )
            parsed[int(key)] = value
        basis_resolutions = parsed
```

(Extend the function's import to
`from useorlose.importing import BASIS_ACTIONS, canonical_json, plan_import, valid_year_key`.)

Pass the params into the planner:

```python
    plan = plan_import(
        files,
        archive,
        mode,
        current_identity=current_identity,
        archive_identity=archive_identity,
        restore_representation=True,
        first_use_defaults=first_use_defaults,
        basis_decisions=True,
        basis_resolutions=basis_resolutions,
    )
```

Bind resolutions into the token (append the element only when non-empty, so
**no-resolution restores keep today's token byte-identical**):

```python
    resolution_pairs = sorted((str(year), action) for year, action in (basis_resolutions or {}).items())
    token_parts = [
        "restore-v1", mode, current_identity, archive_identity, default_zone_id,
        defaults_sha256, config_provenance,
    ]
    if resolution_pairs:
        token_parts.append(resolution_pairs)
    token_parts.extend([sorted(write_hashes.items()), sorted(plan.write_origins.items())])
    token = sha256(canonical_json(token_parts)).hexdigest()
```

(The rest of the preview dict — `dict(plan.summary(), token=token, ...)` — now carries
`status: "needs_decision"` and the `decisions` list automatically.)

**Invariant preserved:** a `needs_decision` plan has empty `writes` (discarded),
hence empty `write_hashes`/`write_origins` and empty `result.files` on apply; the
existing `INVALID_RESTORE_BASE`/I04 Empty-or-Ready base checks run before planning and
are unchanged. A resolution does not publish — only the reviewed `restore_apply`
returns files, and only Kotlin's `StoreCoordinator.publish` (I04) writes, gated by
the reviewed-generation + token + hash checks already in `RestoreViewModel.apply`.

### 4.3 Kotlin bridge types — `core/MaintenanceBridge.kt`

New data class (place next to `RestoreConflict`):

```kotlin
/** One user-actionable basis mismatch (T-DATA-RESTORE-01 decision flow). */
data class RestoreDecision(
    val leaveYear: Int,
    val fields: List<String>,
    val options: List<String>,
    val message: String,
)
```

Add to `RestoreSummary` (defaulted to keep existing constructors compiling):

```kotlin
    val decisions: List<RestoreDecision> = emptyList(),
) {
    val blocked: Boolean get() = status == "blocked"
    val needsDecision: Boolean get() = status == "needs_decision"
}
```

Change `MaintenanceRead` signatures (add trailing param with default):

```kotlin
    suspend fun restorePreview(
        snapshot: StorageSnapshot?, archiveText: String, mode: String, archiveIdentity: String,
        defaultZoneId: String?, basisResolutions: Map<Int, String> = emptyMap(),
    ): RestoreSummary

    suspend fun restoreApply(
        snapshot: StorageSnapshot?, archiveText: String, mode: String, archiveIdentity: String,
        defaultZoneId: String?, basisResolutions: Map<Int, String> = emptyMap(),
    ): RestoreSummary
```

In `MaintenanceBridge.restore(...)`, add to the request JSON:

```kotlin
            .put("basis_resolutions", JSONObject().apply {
                for ((year, action) in basisResolutions) put(year.toString(), action)
            })
```

In `parseSummary`, decode decisions:

```kotlin
        val status = preview.optString("status")
        val blocked = status == "blocked"
        val needsDecision = status == "needs_decision"
        val decisions = mutableListOf<RestoreDecision>()
        preview.optJSONArray("decisions")?.let { array ->
            for (index in 0 until array.length()) {
                val row = array.getJSONObject(index)
                decisions += RestoreDecision(
                    leaveYear = row.getInt("leave_year"),
                    fields = row.stringList("fields"),
                    options = row.stringList("options"),
                    message = row.optString("message"),
                )
            }
        }
```

Tighten the existing invariants:

- `if (blocked && (writeHashes.isNotEmpty() || ...))` → `if ((blocked || needsDecision) && (writeHashes.isNotEmpty() || writeOrigins.isNotEmpty() || defaultsStaged))`.
- `if (!blocked && writeHashes.keys != writeOrigins.keys)` → `if (!blocked && !needsDecision && writeHashes.keys != writeOrigins.keys)`.
- Return `status = status`, `decisions = decisions` in the constructed `RestoreSummary`.

`stringList` already exists (`core/CoreModels.kt:746`).

### 4.4 Call sites that must add the new parameter (fakes)

The `MaintenanceRead` implementers to update (add
`basisResolutions: Map<Int, String> = emptyMap()` and forward it in the real bridge;
ignore it in fakes unless the test asserts it):

- `android/app/src/test/java/com/westmouthbay/useorlose/calendar/RestoreViewModelTest.kt` (FakeMaintenance)
- `android/app/src/test/java/com/westmouthbay/useorlose/calendar/CalendarViewModelTest.kt` (three fakes)
- `android/app/src/test/java/com/westmouthbay/useorlose/calendar/ShareLeaveYearViewModelTest.kt`
- `android/app/src/main/java/com/westmouthbay/useorlose/core/MaintenanceBridge.kt` (real)

---

## 5. Test plan

### 5.1 Shared-core tests (`tests/test_import_merge.py`, or new
`tests/test_restore_basis_decision.py` — reuse `_ledger()` / `manual_ledger` helpers)

Synthetic store recipe: current `leave_years/2026.json` with basis A (opening
`{"annual": 20}`, 6 h annual rate, 26 periods from `2026-01-11`) plus a manual `use`
transaction `"use-1"`; incoming backup year 2026 with a different opening
(`{"annual": 24}`) or rate, **same** dates and pay periods, plus `"use-1"` (same ID)
and a new manual `"use-2"`, and its own `auto_accrual` rows.

1. **Legacy unchanged** — `plan_import(current, archive, "merge", ...)` with no
   `basis_decisions` → `status == "blocked"`, `conflicts[0]["code"] ==
   "INCOMPATIBLE_LEDGER_BASIS"`, `not plan.writes`. (Existing test stays green.)
2. **Decision requested** — `basis_decisions=True`, no resolutions → `status ==
   "needs_decision"`, `decisions[0]["code"] == "INCOMPATIBLE_LEDGER_BASIS"`,
   `options == ["replace", "merge_as_new_data", "skip"]`, no writes.
3. **Replace** — `basis_resolutions={2026: "replace"}` → `ready`, the write equals the
   incoming ledger (`deepcopy`), origin `archive_verbatim` (or `archive_normalized`
   for a legacy-audit incoming), change `action == "replace"`.
4. **Merge as new data** — `basis_resolutions={2026: "merge_as_new_data"}` → `ready`,
   origin `merged`; merged ledger keeps current opening (24 ≠ current's 20 → assert
   20) and rate, keeps `"use-1"`, adds `"use-2"`, and does **not** add incoming
   `auto_accrual`/`starting_balance` rows.
5. **Skip** — two-year archive (2026 mismatched, 2027 clean),
   `basis_resolutions={2026: "skip"}` → `ready`, no write for 2026, 2027 written,
   change for 2026 has `action == "skip"`.
6. **Merge not offered on differing dates/schedule** — parametrize `manual_ledger`
   with different `leave_year_start` (or different `pay_periods`): `basis_decisions=True`
   → `options == ["replace", "skip"]`; `basis_resolutions={2026:"merge_as_new_data"}`
   → `blocked` `INCOMPATIBLE_LEDGER_BASIS`; `{2026:"replace"}` → `ready`.
7. **Merge forced-balance conflict still hard-blocks** — incoming has a forced-balance
   row conflicting with current → resolution `merge_as_new_data` → `blocked`
   `FORCED_BALANCE_CONFLICT`, not a decision.
8. **Unknown resolution** — `basis_resolutions={2026: "bogus"}` → `blocked`
   `INVALID_BASIS_RESOLUTION`.

### 5.2 Bridge tests (`tests/test_android_restore_bridge.py`)

9. **Preview needs decision** — `restore_preview` on a mismatched archive, no
   `basis_resolutions` → `ok: true`, `preview.status == "needs_decision"`,
   `preview.decisions` populated, `preview.write_hashes == {}`, `result.files == {}`.
10. **Apply with resolution returns files** — `restore_apply` with
    `basis_resolutions={"2026":"replace"}` → `ok: true`, `result.files` contains the
    year text, `preview.status == "ready"`.
11. **Token binds resolutions** — `restore_preview` with `{"2026":"replace"}` and
    `restore_apply` without resolutions produce different `token` values; apply with
    the same resolutions reproduces the preview token.
12. **Invalid resolutions rejected** — `{"2026":"bogus"}`, `{"abc":"replace"}`, or a
    non-object → `ok: false`, `INVALID_REQUEST`.
13. **No-resolution token stability** — a no-resolution restore token equals the
    pre-change golden (regression: the conditional token insertion did not shift it).

### 5.3 Android ViewModel tests (`RestoreViewModelTest.kt`)

14. **needs_decision disables apply** — preview returns a `needs_decision` summary with
    one `RestoreDecision`; `requestApply()`/`apply()` → `applyCalls == 0`, state shows
    the decision.
15. **choose → replace → confirm → publish** — `chooseBasis(2026,"replace")` re-calls
    preview (with resolutions) returning `ready`; `requestApply()` sets
    `confirmingReplace == true` and `applyCalls == 0`; `confirmReplace()` →
    `applyCalls == 1` and a completion.
16. **skip publishes without confirm** — `chooseBasis(2026,"skip")` → `ready`;
    `requestApply()` publishes directly (no `confirmingReplace`).
17. **confirm can be dismissed** — `requestApply()` (replace resolution) →
    `confirmingReplace == true`; `dismissReplaceConfirm()` → `false`, `applyCalls == 0`.
18. **mode switch clears resolutions** — after `chooseBasis`, `switchMode("replace")`
    resets `basisResolutions` to empty and re-previews.
19. **resolution change invalidates stale review** — apply returns a different token
    than the reviewed one → `stale == true`, no publish (extend the existing
    `changedApplyPlanInvalidatesTheReviewWithoutPublishing` pattern).

### 5.4 Verification commands (closeout)

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests/test_import_merge.py \
  tests/test_android_restore_bridge.py tests/test_android_historical_storage.py
QT_QPA_PLATFORM=offscreen make PYTHON=.venv/bin/python check
# From android/, JDK 21 / Python 3.13 venv on PATH:
./gradlew :app:testDebugUnitTest :app:lintDebug :app:assembleDebug
```

Device acceptance (`RestoreFlowTest.kt`): pick a same-year backup with a different
opening balance/rate into a Ready store (Merge), verify the three-option prompt,
choose each option in separate runs, confirm Replace's dialog, and verify the
committed store + unchanged-source hashes. TalkBack/large-text read the decision and
confirm copy.

---

## 6. Rollout, gates, and records

- **Risk class R3**; planner-led. Implementation requires a new/updated brief
  (indexed in `android/implementation/briefs/README.md`) and a dated passdown under
  `android/implementation/passdowns/I17.md` and root `passdown.md`.
- Independent code review into `android/reviews/code/I17.md` (new finding IDs), and QA
  evidence in `android/qa/reports/I17.md`, before a candidate-bound Pass verdict.
- No change to I04 storage wire format, the sole `StoreCoordinator` publish path, or
  the desktop/CLI import behavior (opt-in default keeps them unchanged).
- `android/README.md`: update the restore description to mention the basis-decision
  flow if it lands.
