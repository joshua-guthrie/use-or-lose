# Secret-scan baseline for release 1.4.1 history

This note records the secret-scan baseline for the pinned `release/1.4.1`
ancestry. It is the companion note for `.gitleaksignore` at the repository
root. Issue: #234 (SEC-003, roadmap item 28a).

## What happened

A historical secret scan of the release 1.4.1 ancestry reported 82
findings. Every finding was reviewed by hand, twice: first in the private
SEC-003 audit, then again when the baseline was adjudicated. All 82 are
synthetic test data, not credentials. This note records that review so the
scan can run as a gate without a person re-reviewing the same 82 findings
every time.

## The scan

- Tool: Gitleaks `8.30.1` (official upstream release, checksum-pinned).
- Rules: the default Gitleaks ruleset. The repository has no
  `.gitleaks.toml`, and `GITLEAKS_CONFIG` / `GITLEAKS_CONFIG_TOML` are
  unset, so the default config is used.
- Scope: the ancestors of commit
  `930ebf973afa0cf5378c55ee73ed22863a920fb5` (779 commits), the pinned tip
  of `release/1.4.1`. The scan never looks at commits outside this ancestry.
- Result with no baseline: exit code 1 (Gitleaks' "findings" signal) and
  82 findings, all rule `generic-api-key`.
- Result with the baseline below: exit code 0 and no findings.

## The findings, and why they are safe

| File | Reviewed findings |
| --- | ---: |
| `android/app/src/androidTest/resources/renderer/hit_regions/balance-annual.json` | 26 |
| `android/app/src/test/resources/renderer/hit_regions/balance-annual.json` | 26 |
| `tests/goldens/renderer/hit_regions/balance-annual.json` | 26 |
| `android/app/src/test/java/com/westmouthbay/useorlose/calendar/ReportChartViewModelTest.kt` | 3 |
| `android/app/src/test/java/com/westmouthbay/useorlose/core/CoreModelsTest.kt` | 1 |

All 82 findings are synthetic date-bearing identifiers inside canned chart
geometry ("hit regions") that the chart tests feed through
`RecordingBridge`. The JSON files hold `period_end=YYYY-MM-DD`-style keys
next to x/y coordinates. The Kotlin files hold `HitRegion(key = …)` entries
of the same kind. The strings look like API keys, which is why the
`generic-api-key` rule flags them, but they are labels for test fixture
geometry: no credential, token, or production configuration is involved.

80 of the 82 findings were part of the original private audit of 160
findings (SEC-003). The other two are in `ReportChartViewModelTest.kt` at
lines 87 and 581 (commit
`7939befd9513f29b7b35c0e56c006f52151329f2`). They are the same kind of
synthetic identifier and were reviewed the same way.

## The baseline file

`.gitleaksignore` holds exactly 82 entries, one per reviewed finding, in
Gitleaks' commit-fingerprint form:

    commit:file:rule-id:start-line

- There are no path wildcards, rule wildcards, or commit wildcards.
- Each entry names one commit, one file, one rule, and one line.
- The pinned SHA-256 digest of the file is
  `3dc4a6f1caf75b00dde46c8a9c8e886f2bd559f67dba36e639ac6dc614de0c45`.

Because each entry is pinned to an old commit hash, a finding in a new
commit can never match one of them, even at the same file and the same
line.

## What the baseline does not cover

New work is scanned with **no** baseline. The gate fails on any new
finding, even in one of the five files above. Adding a new value to an
already-reviewed file is caught. The exceptions affect only the explicitly
baselined historical command: scanning the pinned ancestry with this
`.gitleaksignore`.

## A separate reviewed finding that is not in this baseline

The audit also reviewed one vendored finding that Gitleaks does not flag:
an unverified TruffleHog placeholder at
`lib/python3.13/site-packages/pip/_vendor/urllib3/util/url.py:148`. It was
introduced in the initial commit
`a9a5db31d806da9605b455e700ff9d5be84aa2db` (Git blob
`a960b2f3c5f3d11fc9ae43638da9877d635e8d91`). The historical context around
it included `bin/`, `lib/`, `lib64/`, `pyvenv.cfg`, and public certifi CA
roots; the generated virtualenv tree was removed from the repository in
`5481462cbff22e5d713f6d6bc3a41130867c1f23`.

The matched string is not reproduced anywhere in this repository, and no
Gitleaks suppression was added for it. It is a TruffleHog-only match, and
this baseline records Gitleaks findings only.

## How to re-check

Historical scan (pinned ancestry), no baseline. Expect exit 1 and exactly
the 82 reviewed fingerprints:

```bash
gitleaks git --redact=100 --ignore-gitleaks-allow \
  -i /path/to/empty.gitleaksignore \
  --log-opts=930ebf973afa0cf5378c55ee73ed22863a920fb5 \
  --report-format=json --report-path=history.json .
```

Historical scan with the baseline. Expect exit 0 and no findings:

```bash
gitleaks git --redact=100 --ignore-gitleaks-allow \
  -i .gitleaksignore \
  --log-opts=930ebf973afa0cf5378c55ee73ed22863a920fb5 \
  --report-format=json --report-path=history-baselined.json .
```

New-change scan (base..candidate), no baseline. Expect exit 0 and no
findings; any finding fails the gate:

```bash
gitleaks git --redact=100 --ignore-gitleaks-allow \
  -i /path/to/empty.gitleaksignore \
  --log-opts="-m --first-parent <base>..<candidate>" \
  --report-format=json --report-path=newchange.json .
```

Keep report output outside the repository (mode 0700 directory, 0600
files). Never commit scanner binaries, report JSON, or raw findings.

## Compatibility

This change is documentation and one data file. No runtime, installer,
data, or API behavior changes. No class in the code base is affected, and
no UML diagram changes. Historical exceptions apply only to the explicitly
baselined historical command; new work remains unconditionally scanned
with the default ruleset.
