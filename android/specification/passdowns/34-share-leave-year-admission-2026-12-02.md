# Checkpoint 34 · Share leave year admission

December 2, 2026 · Owner sign-off A6 · Planner (Sol 6.2)

- Pin Android source at `fb2fa7c50f7ddca8445616bacc26efef2907b4bf` and the SC2
  codec at ancestor `f2825ab0cfba5ad793c0e6f5f871aa133160e8ef`. A6 is separate
  from SC0–SC4 and does not block SC4.
- The [frozen export contract](../../implementation/briefs/share-leave-year.md#frozen-export-contract)
  covers snapshot, encoder, error envelope and FileProvider scope. The
  [admitted R2 slice](../../implementation/briefs/share-leave-year.md#admitted-work-r2)
  covers the UI and test wiring only; Sol owns the bridge/provider declaration
  and independent review. No new owner decision is needed for coding.
- [Data screen callouts](../chapters/03-reports-data/03-03-data-and-settings-screens.md#share-leave-year),
  [menu path](../chapters/01-calendar/01-07-menu-structure.md#settings-and-help),
  [parity](../verification/feature-parity.md#data-settings-and-help), and
  [acceptance 01–03](../verification/acceptance-tests.md#share-leave-year-acceptance)
  now agree on the action, stale confirmation, and return behavior.
- This is admission, not candidate approval. The read-only host codec matched
  the three frozen attachment hashes. Production code, tests and fixtures were
  not changed; the emulator stays off. Candidate host, later connected,
  TalkBack, actual receiver and installed desktop evidence are still open.
