# I206 · Wiki: soften absolute rule wording and add OPM pointers

## Assignment

| Field | Value |
| --- | --- |
| Issue | #206 "Wiki: soften absolute rule wording and add OPM pointers" |
| Scope | Customer-facing wiki copy only (the `use-or-lose.wiki` repo). No code, no data, no build, no release. |
| Risk class | **R1** — planner-owned customer-facing copy with compliance sensitivity (OPM sourcing / Play "Misleading Claims" follow-up), but zero code/data/build/release impact. |
| Authoring model | Planner on DeepSeek V4 Pro at max reasoning (Sol usage-capped per owner directive, 2026-12-24). |
| Wiki baseline | `use-or-lose.wiki` @ `d5edf2ac10c73b8ba92775936df693792a66c25c` (published master tip; docs wave #272–#276). |
| Main-repo record baseline | `release/1.4.1` @ `0c222d367f84a5ec0858cdf647c9539dc5ca3f5a` (this brief's commit point). |
| Prerequisites | #215 CLI help copy (PR #258) merged — but see "Out of scope" below: its command-reference refresh is **not** part of this brief. |
| Published baseline verified | `git ls-remote origin release/1.4.1` → `0c222d367f84a5ec0858cdf647c9539dc5ca3f5a` (re-checked 2026-12-30). |

This brief follows the government-facts audit (issue #199; report
`untracked/Critical Deisgn Review/21-government-facts-audit.md`), findings
**W1, W2, W3, W4, W5, W8, W10**. The copy is authored here by the planner and is
**pinned** — the coder applies it verbatim and does not rewrite or reword it.

## Wiki-page allowlist (exact, and disjoint from in-flight lanes)

| Page | Action |
| --- | --- |
| `Operator-Manual-CLI.md` | 5 edits (glossary accrual + carryover, worked-example table, use-or-lose report line, "Where to get help") |
| `Operator-Manual-Android.md` | 2 edits ("Where to get help", Chapter 5 policy-sources line) |
| `Terms-of-Use.md` | 1 edit (add OPM source pointer) |

**Disjointness (verified):** the in-flight lanes #277 (Android accrual-rate
dropdowns — app code), #232 (Android/desktop in-app disclosure strings — app
code + GUI), and #264 (Android setup layout — app code) touch **no wiki pages**,
so they cannot collide with this allowlist. The only wiki-adjacent pending item
is #215's command-reference refresh, which regenerates
`Operator-Manual-CLI-Command-Reference.md` **from the supported build** — a page
this brief deliberately does **not** touch (see below).

**Explicitly out of scope (do not edit):**

- `Operator-Manual-CLI-Command-Reference.md` — owned by #215's "Done when"
  (refreshed from the supported build, not hand-edited). The flat `(default 6)`
  at its line 135 and the "15-year service" example are #215/C2–C3 fixes that
  flow from the already-merged CLI help; they must not be hand-edited here or
  the two lanes will collide.
- `Operator-Manual-Desktop.md` — audited clean: its "default 6" (line 72) is
  already default-framed and its PPL chapter defers to CLI Chapter 6, which
  already carries the OPM policy sources (line 688). Its only "240" mention
  (line 180) describes the configured-cap carryover preview, not "the rule".
- `User-Manual-Parental-Leave.md` — this is the **model** page (W9); it already
  links OPM PPL and OPM FMLA. No change.
- Website (`www/`), `README.md`, and Android app strings — out of scope per the
  **#207 outcome** (owner: "leave the website alone"). This brief is wiki-only.

## OPM source URLs (canonical — verified HTTP 200 on 2026-12-30)

| Label | URL |
| --- | --- |
| OPM Pay & Leave | `https://www.opm.gov/policy-data-oversight/pay-leave/` |
| OPM PPL fact sheet | `https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/fact-sheets/paid-parental-leave/` |
| OPM FMLA fact sheet | `https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/fact-sheets/family-and-medical-leave/` |
| OPM home | `https://www.opm.gov/` |

These are the same URLs already used by the model page
`User-Manual-Parental-Leave.md` and by CLI manual line 688. The OPM PPL and FMLA
fact-sheet labels match the model page exactly ("OPM PPL", "OPM FMLA").

## Pinned replacement copy

All "before" text is quoted from the wiki at `d5edf2ac`. Line numbers are
advisory (they identify the location); the edit is the exact string match below.
Apply each edit exactly; do not alter adjacent text, headings, or links.

### File 1 — `Operator-Manual-CLI.md`

**Edit 1.1 — "Where to get help" (line 9): append the OPM Pay & Leave pointer (W10).**

BEFORE:
```
**Where to get help:** each chapter ends with its common problems and the safe way back. [Chapter 9](#9-troubleshoot) groups symptoms by cause, and [Chapter 10](#10-command-reference) links the complete command reference. For project support, use the links on the [official project website](https://useorloseapp.com/). For questions about your leave itself — schedules, accrual rates, entitlement, expiration dates — ask **your agency**; this ledger records and checks what you enter, and does not decide eligibility.
```

AFTER:
```
**Where to get help:** each chapter ends with its common problems and the safe way back. [Chapter 9](#9-troubleshoot) groups symptoms by cause, and [Chapter 10](#10-command-reference) links the complete command reference. For project support, use the links on the [official project website](https://useorloseapp.com/). For questions about your leave itself — schedules, accrual rates, entitlement, expiration dates — ask **your agency**; this ledger records and checks what you enter, and does not decide eligibility. For general guidance on accrual and carryover, see [OPM Pay & Leave](https://www.opm.gov/policy-data-oversight/pay-leave/).
```

**Edit 1.2 — glossary "Accrual" (line 23): soften the flat sick-accrual claim (W2).**

BEFORE:
```
| **Accrual** | Hours your agency adds automatically each pay period. In this ledger, annual leave accrues at the rate you configured (default 6 hours per period) and sick leave accrues 4 hours per period. |
```

AFTER:
```
| **Accrual** | Hours your agency adds automatically each pay period. In this ledger, annual leave accrues at the rate you configured (default 6 hours per period) and sick leave accrues at the rate you configured (default 4 hours per period). |
```

**Edit 1.3 — glossary "Carryover" (line 24): default framing + SES/overseas note (W3).**

BEFORE:
```
| **Carryover** | What remains available at year-end and becomes the next year's opening state. Annual leave carries up to a cap (default **240** hours; anything above is itemized separately), sick leave carries in full, and comp, travel comp and similar categories carry the remaining *eligible lots* with their original earning dates and deadlines. |
```

AFTER:
```
| **Carryover** | What remains available at year-end and becomes the next year's opening state. The ledger applies your annual leave carryover cap (app default **240** hours) and itemizes anything above it separately. Your cap can differ — for example if you work overseas or are in the Senior Executive Service. Sick leave carries in full by default (a configured limit takes precedence), and comp, travel comp and similar categories carry the remaining *eligible lots* with their original earning dates and deadlines. |
```

**Edit 1.4 — worked-example table (line 181): qualify the accrual rates (W5).**

BEFORE:
```
| Annual accrual | 6 hours per pay period; sick accrues 4 |
```

AFTER:
```
| Accrual rates in this example | Annual **6** hours per pay period; sick **4** hours per pay period (the app defaults — enter the rates your agency confirms) |
```

**Edit 1.5 — "The use-or-lose number" (line 454): remove the absolute cap claim (W4).**

BEFORE:
```
This shows the year-end picture for annual leave: how much you are projected to carry over, how much stays available, and how much you stand to **lose** above the 240-hour carryover cap — the number the product is named for. (The compatibility spelling `use-or-loose` runs the same report.)
```

AFTER:
```
This shows the year-end picture for annual leave: how much you are projected to carry over, how much stays available, and how much you stand to **lose** above the carryover cap you set (app default: 240 hours) — the number the product is named for. (The compatibility spelling `use-or-loose` runs the same report.)
```

### File 2 — `Operator-Manual-Android.md`

**Edit 2.1 — "Where to get help" (line 19): append the OPM Pay & Leave pointer (W10).**

BEFORE:
```
**Where to get help:** Calendar menu → **Settings** → **Help** → **Open the user manual** opens the online Android manual (the Help row opens the Help screen; the **Open the user manual** button opens the browser). The splash screen shows the installed version. For project support, use the [official project website](https://useorloseapp.com/). For schedule, entitlement, or payroll questions, ask **your agency** — the app records and checks what you enter; it does not decide eligibility.
```

AFTER:
```
**Where to get help:** Calendar menu → **Settings** → **Help** → **Open the user manual** opens the online Android manual (the Help row opens the Help screen; the **Open the user manual** button opens the browser). The splash screen shows the installed version. For project support, use the [official project website](https://useorloseapp.com/). For schedule, entitlement, or payroll questions, ask **your agency** — the app records and checks what you enter; it does not decide eligibility. For general guidance on accrual and carryover, see [OPM Pay & Leave](https://www.opm.gov/policy-data-oversight/pay-leave/).
```

**Edit 2.2 — Chapter 5 (insert a policy-sources line after the "Coverage and history" bullet, line 120, before the "Preferences" paragraph): add the OPM PPL/FMLA pointers, matching the model page (W8).**

The "Coverage and history" bullet ends:
```
- **Coverage and history:** FMLA remaining shows as unavailable until the relevant history is reviewed; expiration and balance views show window dates and provisional labels for future or unresolved use. Dates in the expiration and balance views follow the rules in the [CLI manual — Chapter 6](Operator-Manual-CLI#6-track-paid-parental-leave-and-fmla).
```

AFTER (insert this new paragraph immediately after that bullet, before the "**Preferences that change what you see**" paragraph):
```
Policy sources: [OPM PPL](https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/fact-sheets/paid-parental-leave/) · [OPM FMLA](https://www.opm.gov/policy-data-oversight/pay-leave/leave-administration/fact-sheets/family-and-medical-leave/).
```

This line is identical in form to the model page (`User-Manual-Parental-Leave.md` line 11) and CLI manual line 688.

### File 3 — `Terms-of-Use.md`

**Edit 3.1 — disclaimer (line 11): add the OPM source pointer (W1).**

BEFORE:
```
You are responsible for checking the results this app shows against official sources, and you use the app at your own risk.
```

AFTER:
```
You are responsible for checking the results this app shows against official sources, and you use the app at your own risk. For the rules that apply to you, see the [U.S. Office of Personnel Management](https://www.opm.gov/) and ask your agency's human resources office.
```

## Verification checks

Run all of these in the wiki worktree **before** reporting the commit. None of
them change behavior; they prove the copy landed correctly.

1. **Grep sweep — no absolute wording remains (the core acceptance).**
   ```
   grep -rn "240-hour\|sick leave accrues 4\|sick accrues 4\|the 240" Operator-Manual-CLI.md Operator-Manual-Android.md Terms-of-Use.md
   ```
   Expected: **no output** from these three pages. (Other pages may still match;
   they are out of scope and must be left untouched.)

2. **OPM pointer presence.** Confirm each new OPM link appears exactly where
   pinned:
   ```
   grep -n "opm.gov" Operator-Manual-CLI.md Operator-Manual-Android.md Terms-of-Use.md
   ```
   Expected (this brief's edits only; CLI line 688's pre-existing links also match):
   - CLI: `policy-data-oversight/pay-leave/` on the "Where to get help" line.
   - Android: `policy-data-oversight/pay-leave/` on "Where to get help", plus the
     PPL and FMLA fact-sheet URLs on the new Chapter 5 policy-sources line.
   - Terms-of-Use: `https://www.opm.gov/` on the disclaimer line.

3. **Link/anchor walk.** Verify every internal anchor referenced from the edited
   lines still resolves (no heading was changed, but confirm): `#9-troubleshoot`,
   `#10-command-reference`, `#words-used-throughout-this-manual`,
   `#6-track-paid-parental-leave-and-fmla`, and the Android
   `#5-track-ppl-fmla-and-accounting-preferences` (referenced by
   `User-Manual-Parental-Leave.md`). Verify the four OPM URLs and the existing
   `https://useorloseapp.com/` link each return HTTP 200 (already verified
   2026-12-30; re-verify at review time).

4. **Rendering spot checks.** Render each edited page (e.g. `pandoc` to HTML or
   the GitHub wiki preview) and confirm: the glossary table still renders as a
   2-column table (no stray unescaped `|` introduced in the Accrual/Carryover
   cells), the worked-example table renders, the `**bold**`, `*eligible lots*`,
   backticks, and the new links render as links with the correct hrefs.

5. **No behavior claims.** Diff against `d5edf2ac` and confirm the only changes
   are the eight pinned edits: no numeric default changed (6, 4, 240 remain the
   same values), no heading changed, no code fence or command example changed,
   and no new hard entitlement numbers introduced (the SES/overseas note names
   the groups but deliberately does not print 360/720).

6. **Cross-page consistency.** Confirm the Android "Shared definitions" pointer
   (line 21) still lands on the CLI glossary that now contains the softened
   Accrual/Carryover definitions.

## Publication gate (coder must not publish)

- The coder works **only** in its own wiki worktree off `d5edf2ac`, applies the
  eight pinned edits, commits locally as Fedleave Bot, and **never pushes to
  `use-or-lose.wiki.git`** and **never publishes**.
- Publication is **owner-authorized and coordinator-performed**: the coordinator
  reviews the coder's diff against this brief's pinned copy, then the owner
  authorizes the push to wiki master (the live published surface). The coder
  reports the diff and QA evidence but does not publish anything.
- The coder does **not** touch the project website, `README.md`, or Android app
  strings (the #207 outcome stands).

## Acceptance cases

1. `grep -rn "240-hour\|sick leave accrues 4\|sick accrues 4\|the 240"` over the
   three allowlisted pages returns nothing — the two flat facts named in #206
   are gone.
2. All four OPM URLs and the existing `useorloseapp.com` link return HTTP 200,
   and the internal anchors referenced from the edited lines resolve.
3. The three pages render correctly (tables intact, links clickable, bold and
   emphasis preserved) in a spot check.
4. The diff against `d5edf2ac` is exactly the eight pinned edits — no numeric
   default changed, no heading changed, no command example changed, and no new
   entitlement numbers introduced.
5. The coder's work is commit-only (local, Fedleave Bot identity); no push, no
   publication, and no website/README/strings edits occurred.

## Handoff

- Deliverable: the wiki-worktree commit containing the eight pinned edits, plus
  `android/qa/reports/I206.md` (QA evidence: the grep sweeps, link/anchor walk,
  render spot checks) and `android/implementation/passdowns/I206.md` (what was
  done and what remains).
- Do **not** update `android/README.md`, root `README.md`, or any Gradle/`.github`
  file — nothing here affects build, test, or directory layout.
- The command-reference refresh remains **#215's** work item (regenerate
  `Operator-Manual-CLI-Command-Reference.md` from the supported build in this
  same documentation wave); this brief must not hand-edit that page.

## Owner decision (optional, flagged)

- **Desktop "Where to get help" parity:** the Desktop manual's help line (line 7)
  carries the same "ask your agency" disclaimer but no OPM Pay & Leave pointer.
  It was left out of this brief's allowlist because the Desktop manual carries no
  absolute-rule wording (its "default 6" is already default-framed). If the owner
  wants full parity, add the same one-sentence OPM Pay & Leave pointer to
  `Operator-Manual-Desktop.md` line 7 in a separate, equally small change. Not
  required to close #206.
