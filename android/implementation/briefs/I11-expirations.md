# I11 · Expirations

**Draft for your sign-off.** I11 delivers the expiring-leave surfaces: the lot list with inclusive deadlines, deterministic allocation behavior, and the extension review. Bound to the tree at `e0c71ed` (I10 complete, spec v1.4).

## What lands

1. **Expiring leave list** — the lots (comp, travel comp, restored annual, time-off award) with remaining hours and the inclusive last-eligible date; nonexpiring awards show no deadline. Read-only, from the shared core.
2. **Extension review** (`T-EXP-02`) — extend one eligible lot to a later date with a reason; the review shows old → new with the exact fields that change (`expiration_date`, `expiration_extension_reason`, `expiration_extended_at`, the recorded extension history, `original_expiration_date` on first extension). Earlier dates, missing reasons, PPL extensions and disabled categories are rejected.
3. **Reminders** — the urgent upcoming-deadline reminder appears once per local date (the applicable part of `T-PREF-REM-01`); the full reminder preferences arrive with I18.

The extension mutation moves into the shared core (`editing.extend_expiring_lot`) with the CLI rewired to it; the Android read joins the facade as an `expirations` operation.

## Decisions

- **D-X1 · Extension scope.** One lot at a time by its internal id (never shown); the review lists the exact changed fields. Generated carryover lots extend through their origin's rules, matching the CLI.
- **D-X2 · The list.** Grouped by category, each lot shows remaining hours and the inclusive deadline; the row opens the detail with the extension entry (extension-enabled categories only).
- **D-X3 · Reminders.** A single "expires soon" reminder on the Calendar for lots within the configured reminder window, shown once per local date; the per-category reminder windows follow the stored rules.

## Verification

- Desktop: `extend_expiring_lot` parity against the CLI `expiration-extend` (byte-identical ledgers); full `make check` green.
- Android: the expirations read + the extension review + the reminder, fixtures via the builder, `T-EXP-01`/`T-EXP-02` on device, and the visual loop against the expiring-leave boards.

Reply "approve" (or adjust) and I'll implement in the usual phases.
