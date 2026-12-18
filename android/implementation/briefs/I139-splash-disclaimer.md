# I139 · Splash: "Additional Terms of Use" link and disclaimer screen

Issue [#139](https://github.com/joshua-guthrie/use-or-lose/issues/139). This brief is
**design-only**: it pins the screen change and supplies the planner's **draft**
disclaimer copy for the owner's approval. The owner chose "the planner drafts the
wording for the owner's approval", so the copy below is **not final text** — no code
may be written against it until the owner approves the exact wording (see P-D6 and
the Approval gate). The implementation itself is a later coder slice.

## Assignment

- Status: **draft copy ready for owner wording approval** (P-D6 gate). Pinned
  decisions P-D1…P-D5 are design-owner decisions; they stand unless the owner
  amends them while reviewing the wording.
- Starting commit: `da6d40a` (`origin/master`, December 17, 2026 tip; the splash,
  license screen and their tests below are byte-identical here to the tree the
  planner explored).
- Risk class: **R2** — a small splash-flow addition that mirrors issue #113. It
  touches the splash ViewModel, the splash composable, and adds one screen modeled
  on the existing License screen. No accounting, store, storage-generation,
  restore, security, packaging, or release semantics change. No shared-core,
  bridge, or desktop change.
- Scope: **Android-only** (P-D1). No navigation route is added; the disclaimer is
  reachable only from the splash, exactly like the license overlay.
- Read order for the implementer: `ui/SplashScreen.kt` → `ui/SplashViewModel.kt` →
  `ui/LicenseScreen.kt` (the screen to mirror) → `res/values/strings_splash.xml`,
  `res/values/strings_license.xml`, `res/values/strings.xml` (for the existing
  `splash_*`, `license_title`, `back_to_calendar` entries) →
  `app/src/test/java/com/westmouthbay/useorlose/ui/SplashViewModelTest.kt` →
  `app/src/androidTest/java/com/westmouthbay/useorlose/SplashScreenTest.kt`.
- Prerequisite evidence to read first: [I113 QA report](../../qa/reports/I113.md)
  and [I113 passdown](../../implementation/passdowns/I113.md) (the exact same
  splash-flow overlay pattern this brief reuses), and the splash design doc
  `assets/Splash Screen Designs/splash-design.md` (copy table and launch notes).

### File ownership (one task, no split)

| Files owned (new unless noted) | Delivers |
| --- | --- |
| `ui/SplashScreen.kt` (modified) | The "Additional Terms of Use" link directly under the MIT License link; the overlay branch extended from `if (licenseVisible)` to a `when` over license / disclaimer / footer. |
| `ui/SplashViewModel.kt` (modified) | `disclaimerVisible` StateFlow, `openDisclaimer()` (mirror of `openLicense()`), and the `maybeStartTimer` gate extended to hold while the disclaimer is on screen. |
| `ui/DisclaimerScreen.kt` (new) | The disclaimer screen, modeled on `LicenseScreen`: top bar (back arrow + title), scrollable body, and an optional pinned OK button for the splash-flow variant. |
| `res/values/strings_splash.xml` (modified) | Appends `splash_terms` = "Additional Terms of Use" (the link text, alongside the existing `splash_license`). |
| `res/values/strings_disclaimer.xml` (new) | `disclaimer_title`, `disclaimer_body` (the owner-approved copy), `disclaimer_ok`. |
| Tests: `ui/SplashViewModelTest.kt` (modified), `SplashScreenTest.kt` (modified) | JVM cases for `openDisclaimer()`; device cases for the link, overlay, Back, timer-pause, and the updated copy assertion. |

The implementer must **not** touch: root `strings.xml` (the new entries stay in the
two per-feature files per the December 12 working rules), `ui/LicenseScreen.kt`
(the disclaimer gets its own screen; the license screen is unchanged), any Settings
surface, the desktop app, the shared core, the bridge, Gradle files, `.github/`,
READMEs, or root `passdown.md`.

## Draft disclaimer copy (owner approves; NOT final)

**Primary draft** (three short paragraphs; rendered with a blank line between them):

> Use or Lose is provided for your convenience and is not a substitute for official records.
>
> The author is not responsible for errors in the software, or for any lost leave, mistakes, or over-use of leave that result from using it.
>
> You are responsible for checking the results this app shows against official sources, and you use the app at your own risk.

**Shorter alternative** (three terse sentences, same three points):

> The author is not responsible for software errors that cause lost leave, mistakes, or over-use of leave.
>
> Check the results this app shows against official sources.
>
> Use at your own risk.

The exact on-device body string is `disclaimer_body` in
`res/values/strings_disclaimer.xml`; it uses `\n\n` between the paragraphs so they
render as three short, scannable blocks. The body is plain English, no legalese,
no all-caps, and avoids apostrophes so the resource needs no `\'` escaping (the
planner kept it apostrophe-free on purpose). The owner may rewrite any part; the
coder waits for the approved string (P-D6).

## Pinned decisions (P-D1…P-D6)

- **P-D1 · Android-only; the desktop app is out of scope.** The owner's issue
  targets "the splash screen", which exists only on Android. The desktop app
  (`src/useorlose_gui/`, PySide6/Qt) has **no splash screen** — `app.py` shows the
  main window directly (`window.show()` after `select_store`) — and **no license or
  disclaimer surface**: its Help menu has only "About Use or Lose Calendar" and an
  "About useorlose Backend" version box. There is therefore no desktop place to put
  the link. No desktop, shared-core, bridge, store, or packaging change is in scope.
- **P-D2 · Link placement and styling.** On the splash footer, add the
  "Additional Terms of Use" link **directly under the existing "MIT License" link**
  (which itself sits under the version line), with a 4 dp spacer between the two
  legal links, and keep the existing 24 dp spacer before the `splash_website` link.
  The new link uses **exactly the MIT License link's styling**:
  `MaterialTheme.typography.bodySmall`, `colorScheme.onSurfaceVariant`,
  `TextDecoration.Underline`, `TextAlign.Center`, and a `heightIn(min = 48.dp)`
  minimum touch target. New stable test tag **`splash_terms_link`**. The existing
  footer order becomes: author → version → MIT License → Additional Terms of Use →
  website → federal disclaimer → OK.
- **P-D3 · A new `DisclaimerScreen`, modeled on `LicenseScreen`.** Reuse the
  license screen's structure rather than a dialog: a 56 dp top bar with the
  standard back arrow (content description `R.string.back_to_calendar`, reused as
  `LicenseScreen` does) and a `titleLarge` title; a `weight(1f)` scrollable body
  (`verticalScroll(rememberScrollState())`) holding the `bodyMedium` text; and,
  when `onOk` is non-null, a pinned `PrimaryAction` OK below the body. Test tags
  **`disclaimer_screen`**, **`disclaimer_back`**, **`disclaimer_ok`**. The splash
  passes `onBack` and `onOk`; there is no Settings call site, so `onOk` defaults to
  null exactly as `LicenseScreen` does.
- **P-D4 · Text lives in per-feature resources.** Link text `splash_terms` =
  "Additional Terms of Use" joins `strings_splash.xml` (beside `splash_license`).
  New `strings_disclaimer.xml` holds `disclaimer_title` = "Terms of Use",
  `disclaimer_body` = the owner-approved copy, and `disclaimer_ok` = "OK". Nothing
  is added to root `strings.xml`; lint is run to prove the new files resolve. The
  screen title "Terms of Use" and the link text "Additional Terms of Use" are the
  planner's picks and are owner-editable at the wording gate.
- **P-D5 · Splash-flow behavior mirrors the license overlay.** The disclaimer opens
  in place of the splash content inside the same `splash_screen` box (the splash
  `visible` flag never toggles — no dismiss-then-replay). `SplashViewModel` gains
  `disclaimerVisible: StateFlow<Boolean>` and `openDisclaimer()`, a mirror of
  `openLicense()`: it is ignored once the splash is dismissed, it cancels the
  pending timer, and `maybeStartTimer` now also gates on `disclaimerVisible` so no
  configure/resume/rotation path can start a countdown while the disclaimer is on
  screen. The flow is one-way — splash → disclaimer → app: the overlay's OK, its
  top-bar arrow, and system Back all call `viewModel.dismiss()`. The two overlays
  are mutually exclusive by construction (the footer that hosts both links is only
  rendered when neither flag is set), so no extra guard is required; the `when`
  branch renders the footer only in the `else` arm.
- **P-D6 · Owner-approval gate on the wording before any code.** The copy above is
  a **draft**. The coder slice must not start until the owner has approved the
  exact `disclaimer_title`, `disclaimer_body`, `disclaimer_ok`, and `splash_terms`
  strings (the owner edits the draft in the PR or issue). Until then this brief is
  a design record, not an assignment. After approval, the approved wording becomes
  the verbatim fixture for the body-assertion test.

## Behavior and contracts

- No data is read or written; the disclaimer path is fully offline and touches only
  the splash ViewModel and composables. The splash's existing dismissal rules are
  unchanged: OK or Back dismisses; otherwise auto-dismiss after 3 s of foreground
  display (or the recommended accessibility timeout); touch exploration or
  content that must scroll leaves dismissal to the user.
- **Opening**: tapping `splash_terms_link` calls `viewModel.openDisclaimer()`. A
  stale tap after the splash is already dismissed is a no-op (mirror of
  `openLicense()`).
- **Reading**: while `disclaimerVisible` is true the countdown cannot fire (the
  pending job is cancelled and `maybeStartTimer` gates on the flag).
- **Exit**: `disclaimer_ok`, `disclaimer_back`, and system Back all dismiss the
  splash flow into the app (fade, then the existing startup destination — Calendar,
  Welcome, or recovery). Back never returns to the splash footer from the overlay.
- **Rotation**: the activity-scoped ViewModel owns the flag, so a visible disclaimer
  survives rotation and a dismissed splash never re-shows.
- The License overlay and the Settings License route are **unchanged**; no
  regression is expected in `LicenseScreenTest`.

## Screen and resource checklist

- New link `splash_terms_link` under `splash_license_link`, same small/muted/underline
  style, ≥ 48 dp target, `TextAlign.Center`.
- New screen `disclaimer_screen` with `disclaimer_back` (arrow, "Back to Calendar"
  content description), `disclaimer_title` = "Terms of Use" (`titleLarge`),
  scrollable `disclaimer_body` (`bodyMedium`, `onSurface`), and — splash flow only —
  `disclaimer_ok` (`PrimaryAction`, "OK") pinned below the body.
- TalkBack reads in order: title → body → OK (or back arrow). The body renders
  three paragraphs from the `\n\n` separators. Text wraps and scales; the body
  scrolls above the pinned OK on short screens, matching the license screen.
- No new platform-owned UI, no new route, no bottom-bar or menu change.

## Verification

Commands from `android/` (see `android/README.md`; the skill's toolchain is pinned):

```bash
JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 PATH="$PWD/../.venv/bin:$PATH" \
  ./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug
# device (emulator-run.sh, serialized):
/tmp/opencode/emulator-run.sh ./gradlew :app:connectedDebugAndroidTest
```

**Tests to add** (mirror the I113 license cases):

- `SplashViewModelTest.kt` (JVM): `openDisclaimerStopsAPendingTimerAndKeepsTheSplashVisible`,
  `openDisclaimerAfterDismissalIsIgnored`, `openDisclaimerBeforeConfigurationHoldsAgainstTheTimer`
  — mirrors of the three `openLicense` cases.
- `SplashScreenTest.kt` (device): `termsLinkOpensTheDisclaimerAndOkLandsInTheApp`,
  `backFromTheDisclaimerDismissesTheSplashFlow`, `disclaimerReadingPausesTheAutoDismissTimer`,
  and a capture test (`capturesTheSplashWithTheDisclaimer`, screenshot under
  `qa/I139`). Extend `showsApprovedCopyAndOkDismissesIntoTheApp` to assert
  `splash_terms_link` is displayed and reads "Additional Terms of Use".
- Body-verbatim assertion: after the owner approves the wording, assert the
  `disclaimer_screen` body text matches the approved `disclaimer_body` (substring on
  the first and last approved sentences, as `LicenseScreenTest` does for the MIT
  text) so a later drift fails the test.
- `LicenseScreenTest.kt` needs **no change** (no Settings surface touched).

**Acceptance cases:**

1. Fresh launch shows "Additional Terms of Use" directly under "MIT License", same
   style, ≥ 48 dp target, and the rest of the candidate-01 footer is unchanged.
2. Tapping the link replaces the splash content with the disclaimer overlay
   (`disclaimer_screen` present, `splash_screen` still present underneath,
   `splash_ok` gone), titled "Terms of Use" with the approved body and a pinned OK.
3. The overlay's OK, its back arrow, and system Back each dismiss the splash flow
   into the app; Back never returns to the splash footer.
4. The auto-dismiss countdown stays stopped while the disclaimer is on screen
   (reading past the 3 s default does not dismiss).
5. The rendered body matches the owner-approved wording verbatim.
6. Rotation keeps a visible disclaimer visible; a dismissed splash never re-shows.
7. The License overlay and Settings License route still behave exactly as before.

Screenshots land in `qa/I139` (device captures) and visual confirmation is queued
for the coordinator's image agent, as I113 did.

## Handoff

- Deliverables: this brief, the design checkpoint record
  `android/specification/passdowns/61-splash-disclaimer-2026-12-16.md`, and the
  draft copy above (posted verbatim on issue #139).
- The coder slice later produces `android/qa/reports/I139.md`,
  `android/reviews/code/I139.md`, and `android/implementation/passdowns/I139.md`
  following the I113 pattern, and does **not** merge the per-feature strings into
  `strings.xml` (the coordinator may do that at wrap-up).
- Condition to mark complete: owner approves the wording; the coder lands the
  link + screen with the green JVM/device/lint evidence above; the independent
  review passes with a recorded verdict.
- `android/README.md` is **not** updated: no setup, build/test, toolchain,
  architecture, or directory-layout change.
