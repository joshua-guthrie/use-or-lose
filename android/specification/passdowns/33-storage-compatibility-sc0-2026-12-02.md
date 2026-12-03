# Checkpoint 33 · Storage compatibility SC0 freeze · December 2, 2026

SC0 is complete. This follows, and does not amend, the
[December 2 owner approval](32-storage-compatibility-approved-2026-12-02.md).
Sol budget at intake: direct ChatGPT route has no tracked percent; no OpenAI
usage-limit errors in the previous five hours. The coder's committed baseline
at `e6a16f0` is the [SC0 control record](../../../passdown.md#storage-plan-sc0-control-record-december-2-2026).
Its ancestor, suite and fixture checks were inherited, not rerun. No
production code, tests, fixtures, QA results or developer README changed.

Planner aligned DD-I04-01 and marked superseded rules in the I19 and I16–I17
follow-up briefs without changing dated evidence. The governing topics already
have homes: [desktop architecture startup/data directory](../../../docs/ARCHITECTURE.md#desktop-data-directory-and-startup),
Android [04.01 Core and compatibility](../chapters/04-architecture/04-01-core-and-compatibility.md),
[04.02 Device storage](../chapters/04-architecture/04-02-device-storage.md), and
[03.03 Restore review and recovery](../chapters/03-reports-data/03-03-data-and-settings-screens.md#restore-review-and-recovery).
No new chapter is needed. The existing Restore board shows ordinary success;
the additional acknowledgment board is specified textually and must be
rendered and planner-reviewed before SC3 UI wiring. It is not visual evidence.

The [SC0 contracts](../../implementation/briefs/storage-compatibility-plan.md#sc0-contracts)
freeze durable desktop intent/restart/cleanup, native Linux/Windows exclusion
and no-clobber proof, shared codec literals, Restore spans/provenance/hash and
exact-request completion, acknowledgment screen obligations, and SC4 platform
evidence locations. Checkpoint ownership and product scope are unchanged.
There is no new owner sub-decision now. If native proof or compatibility
evidence requires a departure from the approved behavior, report the blocker
and escalate; do not silently change policy. SC0 is not candidate verification,
integration, signing, or release approval.

**Next:** on `e6a16f0` plus this documentation freeze, coder is admitted to
SC1 scratch-only PATH-01…08 resolver/precedence and Qt/process hash/barrier
harness preparation; report native runner availability. ADOPT behavior tests
attach to the Sol-pinned seam or runnable candidate. SC2 and SC3 wait for the
specific handoffs in the [admission table](../../implementation/briefs/storage-compatibility-plan.md#coder-admission--checkpoint-split-unchanged).
SC4 can run attributed release-vs-SC0 controls early after reference identity
is pinned; only the integrated candidate can close the gate. Share leave year
remains a separately admitted post-SC2 follow-up.
