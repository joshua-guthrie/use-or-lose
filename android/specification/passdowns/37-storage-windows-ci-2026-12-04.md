# Checkpoint 37 · Windows storage-test CI disposition (December 4, 2026)

Approved a [bounded R0 repair](../../implementation/briefs/SC-windows-ci.md) on `a3d8e7d`: preserve the committed fixture bytes on checkout, make the fixture writer emit LF, and use POSIX keys in the read-immutability test maps. Skip only the Linux-oriented ADOPT scratch harness self-check on Windows. Keep the other Windows ADOPT coverage and the pinned byte oracles; defer Actions version upgrades.

This approval is for implementation, not a candidate verdict or push. Close the CI incident after candidate-bound review and a green CI matrix. [SC1-GATE-09](../../implementation/briefs/storage-compatibility-plan.md#sc1--desktop-default-directory-adoption-decision-1) and installed SC4 evidence remain open, with automatic cutover blocked on both platforms.

Budget at intake: no tracked percentage and no OpenAI usage-limit errors in the last five hours. No implementation, commit, or push in this disposition.
