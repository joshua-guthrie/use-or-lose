# I12 · Parental leave and accounting preferences

**Draft for your sign-off.** I12 delivers the PPL/FMLA surfaces and the accounting-preferences editor. Bound to the tree at `d4d2542` (I11 complete, spec v1.4).

## What lands

1. **Parental details** (`T-PARENT-01/02`) — the active PPL windows with their identities, deadlines and remaining hours, and the FMLA usage summary with derived versus manual hours. Read-only, from the shared `parental` core (already bundled and exercised by the desktop suite).
2. **PPL/FMLA entry confirmations** — adding dated PPL or FMLA entries surfaces the overlap and coverage confirmations the core already enforces (decline writes nothing; confirm records the derived physical absence).
3. **Accounting preferences** (`T-PREF-RULE-01`) — a settings editor for the category rules (carryover caps, expiration flags, extension toggles) that writes through the shared config validation; the canonical rules stay the single source.

## Decisions

- **D-P1 · Parental read.** One `parental` operation on the facade returning the windows (identity, deadline, scheduled/available hours) and the FMLA summary; the entry forms use the existing add path with the core's validations.
- **D-P2 · Overlap confirmations.** The editor shows the core's exact prompt text; declining writes nothing; confirming proceeds with the derived absence. Same as the desktop behavior.
- **D-P3 · Preferences editor.** The editor lists the rule fields per category with the current defaults; saving validates through the shared core and publishes once. Tour/increment/reminders remain with I18.

## Verification

- Desktop: the parental core is untouched (already parity); the preferences write reuses the config path with the full `make check` gate.
- Android: the parental detail read, the PPL/FMLA add flows, the preferences editor, the `T-PARENT-01/02` and `T-PREF-RULE-01` device checks, fixtures via the builder, and the visual loop.

Reply "approve" (or adjust) and I'll implement in the usual phases.
