# I222 · Split the Analytics result into focused table builders

[#222](https://github.com/joshua-guthrie/use-or-lose/issues/222) ·
M-12/OOP-001 / roadmap 21a. **R1**, mechanical extraction of read-only
view-model code. Any change to eligibility, accrual, lot arithmetic,
rounding, labels or report semantics would exceed this approval. Design
base and governing revision: `origin/release/1.4.1` at
`e84e8dc31b5a51e67520ee0498a13f44942c2e22`; CORE-004 (#217) is merged.
Target `release/1.4.1`. No owner decision needed.

### Exact write allowlist

- `src/useorlose_analytics/analytics.py`
- `tests/test_analytics_table_builders.py` (new)
- `android/qa/reports/I222.md`, `android/implementation/passdowns/I222.md`
  (evidence outside the tested source snapshot)

`android/reviews/code/I222.md` is for independent review. All other
paths read-only, particularly `useorlose_analytics/app.py`, renderer and
report data, existing tests and fixtures, Calendar, Android app code,
READMEs, root passdown, resources, CI and Gradle.

### Design

Keep `analyze_leave_year(payload, today=None)` as the input adapter and
result assembler; leave `app.py::load_analytics_data` and the subprocess
protocol untouched. Resolve the cutoff once. Preserve the order and the
identity of input rows as seen by the existing filters and consumers;
do not mutate the supplied payload. Keep the `seasonality_context`
deep copy, `parental_report` call, source counts, transaction detail
shape, fallback keys, and returned key order. New helpers are private
typed functions in `analytics.py`, not a new class or a second loader.

Move the existing code in the following bounded groups. Preserve
arithmetic expression order, loops, sorting, warning order, exact
strings, and the choice of transaction/absence/tracking lists. Separate
builders by table; two sibling tables that already share the same
traversal may stay in one builder. Factor only the inputs each group
already uses, not a generic service or an untyped context bag.

| New helper or helper group | Exact existing result coverage |
| --- | --- |
| `_build_month_tables`, `_build_weekdays`, `_build_pay_periods` | `months` and `month_categories`, `weekdays`, `pay_periods`; physical absence, cutoff, month labels and empty buckets |
| `_build_heatmap_options` | `heatmap_options` only; `tracking_rows` and visible categories in current order; do not calculate/restore a heatmap grid here; preserve `desktop_heatmap_compatibility` and shared lazy selection |
| `_build_overtime_months`, `_build_net_accumulation`, `_build_monthly_work_tables` | `overtime_months`, `net_accumulation` plus `net_accumulation_categories`, and the three monthly work tables under `lifecycle`; a common ordered monthly input is fine, provided none of the original row membership or addition order changes |
| `_build_lifecycle_summary`, `_build_lifecycle_details` | Summary rows and named facts consumed by Summary; lot/allocation/maturity tables and warning inputs. Reuse `_comp_lots` **unchanged**. Extract its caller's age, consumption, and message projections verbatim; preserve ordering of the credit-worked and opening-comp advisories. Do not introduce new lot, accounting or rounding logic. |
| `_build_summary` | Shared headline via `_shared_summary_rows`, month/period maxima, comp/credit facts, and the exact old `metric,value,units,period_or_date,basis` rows |

Use focused helper tests for bucketing, order and cutoff, plus net
movement with a loss and FMLA exclusion, lifecycle fact wiring and
warning order, and heatmap options with/without derived FMLA. Test
values, not which helper calls another. Prefer a reviewable move-only
commit before any small cleanup or additional tests; only the final
candidate can be approved.

### Backward-compatibility risk assessment

This is a move of existing read-only calculations, not a correction.
The output includes UI-visible wording and IDs, not just totals.
Check the whole result and contributors so aligned totals cannot hide
a changed bucket, label, source link or drilldown. Roll back incidental
arithmetic or wording changes instead of updating expected values.

### Fixtures, commands and acceptance

Use `android/qa/fixtures/calendar-2026` (adjacent manifest tree SHA-256
`03e9e1757f73015b356b900703a13a88390e854f274c7bce78bd2f9f00c7aea9`)
and `android/qa/fixtures/analytics-history-fixture/analytics-history-11`
(adjacent manifest tree SHA-256
`cf4c48f63ef63a2688690e033a0facb572caa5dc0e0a52556c0a59bb61492ab0`).
Use `2026-01-16`, `America/New_York` and `LC_ALL=C`. Capture the CLI
payload using the **base** once so the same normalized snapshot is
fed to both implementations.

```bash
# Repository root; python is the candidate's editable .[dev] environment.
set -eu
export QT_QPA_PLATFORM=offscreen LC_ALL=C TZ=America/New_York
root="$PWD"
tmp=$(mktemp -d /tmp/opencode/i222-oracle.XXXXXX)
mkdir "$tmp/base" "$tmp/before" "$tmp/after"
git archive e84e8dc31b5a51e67520ee0498a13f44942c2e22 src | tar -x -C "$tmp/base"
cp -R android/qa/fixtures/calendar-2026 "$tmp/calendar"
cp -R android/qa/fixtures/analytics-history-fixture/analytics-history-11 "$tmp/history"
PYTHONPATH="$tmp/base/src" python - "$tmp" <<'PY'
import sys
from datetime import date
from pathlib import Path
from typer.testing import CliRunner
from useorlose import expirations, ledger, parental
from useorlose.cli import app

class FrozenDate(date):
    @classmethod
    def today(cls):
        return cls(2026, 1, 16)

for module in (expirations, ledger, parental):
    module.date = FrozenDate
root = Path(sys.argv[1])
for name in ("calendar", "history"):
    response = CliRunner().invoke(app, ["list", "--year", "2026", "--json", "--data-dir", str(root / name)])
    assert response.exit_code == 0, (response.output, response.exception)
    (root / f"{name}.json").write_bytes(response.stdout_bytes)
PY
for side in before after; do
  src="$root/src"
  if [ "$side" = before ]; then src="$tmp/base/src"; fi
  PYTHONPATH="$src" python - "$tmp" "$side" <<'PY'
import copy
import json
import sys
from datetime import date
from pathlib import Path
from useorlose_analytics.analytics import analyze_leave_year

root, side = Path(sys.argv[1]), sys.argv[2]
calendar = json.loads((root / "calendar.json").read_text(encoding="utf-8"))
history = json.loads((root / "history.json").read_text(encoding="utf-8"))
empty = {**copy.deepcopy(calendar), "transactions": []}
for name, source in (("calendar", calendar), ("history", history), ("empty", empty)):
    original = copy.deepcopy(source)
    result = analyze_leave_year(source, today=date(2026, 1, 16))
    assert source == original
    body = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    (root / side / f"{name}.json").write_bytes((body + "\n").encode("ascii"))
    (root / side / f"{name}.ordered.json").write_text(
        json.dumps(result, ensure_ascii=True, allow_nan=False), encoding="ascii"
    )
PY
  PYTHONPATH="$src" python -m pytest -q tests/test_analytics_gui.py \
    -k 'heatmap_drilldown_dialogs_keep_original_ids or seasonality_sorted_drilldown_uses_only_contributing_credits'
done
diff -ru "$tmp/before" "$tmp/after"
sha256sum "$tmp"/after/{calendar,history,empty}.json
python -m pytest -q tests/test_analytics_table_builders.py \
  tests/test_analytics.py tests/test_analytics_gui.py
make check
```

Expected: `diff` silent (including key/list order), both before/after
drilldown runs pass. Expected canonical SHA-256 on the frozen base:

| Result | SHA-256 |
| --- | --- |
| `calendar.json` | `98e5fc9fc509e2e79431c557527ddbb7487365d00a8b65820f80b0cff5b93618` |
| `history.json` | `87ccbec34f03377b392d7057cafd293879feb54783fe376b40977fefcb9615ae` |
| `empty.json` | `01d8c249beea6b8237ca085ddf4af2888bfe6290db73ce8ce0fea9364be34d7c` |

For the drilldown cases the existing GUI tests compare the ordered IDs
and contributions in the actual dialog: `ppl-8, comp-2, fmla-1` for
all-used, only `fmla-1` for FMLA tracking, and only `comp-new` (10 h)
in each sorted Seasonality view. Preserve zero-data states. Keep the
existing comp maturity, paid out, credit worked, forecast, and
shared-heatmap cases green. On the base, both drilldown tests passed
and the planner measured all three hashes above on Linux / Python 3.13.7.
Add a representative complete result
snapshot assertion (canonical SHA) in the new test using a pinned
input and make any new helper tests independent of the candidate
assembler. Keep generated capture files scratch only. No screenshots or
device run required. Record candidate-bound QA and the independent
verdict per [07.02](../../specification/chapters/07-organization/07-02-multi-model-development-workflow.md).
