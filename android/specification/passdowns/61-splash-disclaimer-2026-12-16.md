# Checkpoint 61 · Splash "Additional Terms of Use" disclaimer (December 16, 2026)

Design-owner record for issue #139. Working tree
`issue/139-splash-disclaimer` on `da6d40a` (`origin/master`). DeepSeek-only
(Sol dormant). This is a **design brief + draft copy**; no implementation landed.

The owner asked for an "additional terms of use" link on the Android splash,
styled like the existing MIT License link (issue #113), opening a disclaimer that
covers three points: the author is not responsible for programming errors causing
lost leave, mistakes, or over-use of leave; the user must check this app's results
against official sources; and the app is used at the user's own risk. The owner
chose "the planner drafts the wording for the owner's approval", so the copy below
is a **draft** the owner will edit/approve.

## What this record pins

The brief `android/implementation/briefs/I139-splash-disclaimer.md` pins:

- **P-D1 · Android-only.** The desktop Qt app (`src/useorlose_gui/`) has no splash
  (`app.py` shows the main window directly) and no license/disclaimer surface (only
  "About" dialogs), so there is nowhere to put the link. Desktop, shared core,
  bridge, store and packaging are out of scope.
- **P-D2 · Link placement.** "Additional Terms of Use" sits directly under the
  MIT License link, same `bodySmall`/`onSurfaceVariant`/underline styling and a
  48 dp min touch target; test tag `splash_terms_link`.
- **P-D3 · Screen.** A new `DisclaimerScreen` modeled on `LicenseScreen` (top bar
  with back arrow + `titleLarge` title, scrollable body, optional pinned OK for the
  splash-flow variant). Test tags `disclaimer_screen` / `disclaimer_back` /
  `disclaimer_ok`. Splash-only; no Settings route.
- **P-D4 · Resources.** `splash_terms` joins `strings_splash.xml`;
  `disclaimer_title` / `disclaimer_body` / `disclaimer_ok` live in a new
  `strings_disclaimer.xml`. Root `strings.xml` untouched.
- **P-D5 · Flow.** `SplashViewModel` gains `disclaimerVisible` + `openDisclaimer()`,
  a mirror of `openLicense()`; the countdown holds while the disclaimer is on
  screen; OK / back arrow / system Back all dismiss the splash flow into the app.
- **P-D6 · Approval gate.** The wording is a draft. The coder does not implement
  until the owner approves the exact strings; the approved wording then becomes the
  verbatim test fixture.

Risk class **R2** (mirrors I113). No accounting, store, security, or release change.

## Draft copy (owner approves — NOT final)

**Primary draft:**

> Use or Lose is provided for your convenience and is not a substitute for official records.
>
> The author is not responsible for errors in the software, or for any lost leave, mistakes, or over-use of leave that result from using it.
>
> You are responsible for checking the results this app shows against official sources, and you use the app at your own risk.

**Shorter alternative:**

> The author is not responsible for software errors that cause lost leave, mistakes, or over-use of leave.
>
> Check the results this app shows against official sources.
>
> Use at your own risk.

The body renders as three paragraphs via `\n\n` separators; it is apostrophe-free
on purpose (no `\'` escaping in the resource). Link text "Additional Terms of Use",
screen title "Terms of Use", and OK "OK" are the planner's picks and owner-editable.

## Follow-up

- Post the draft copy verbatim on issue #139 for the owner's wording review.
- After the owner approves, a coder slice implements the brief and records
  `android/qa/reports/I139.md`, `android/reviews/code/I139.md`,
  `android/implementation/passdowns/I139.md`. Root `passdown.md` and the READMEs
  are owner/planner-owned and not touched here.
