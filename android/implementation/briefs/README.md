# Android implementation briefs

Start with the [milestones and dependencies](../../specification/chapters/06-delivery/06-02-implementation-milestones.md). A brief is ready to assign when the prerequisites pass, its source and fixture revisions are recorded, file and symbol anchors resolve in that starting tree, and its commands and expected evidence are executable.

| Brief | Status and scope |
| --- | --- |
| [I01-01 Start the Android project](I01-01-start-the-android-project.md) | Complete. Toolchain pinned in the README; smoke test and offline launch pass on the API 36 emulator. [QA report](../../qa/reports/I01-01.md) |
| [I02 Bridge packaging experiment](I02-bridge-experiment.md) | Complete. Chaquopy 17.2.0 and Python 3.13 pass parity, offline, dependency-audit and timing checks. [QA report](../../qa/reports/I02.md) |
| [I03 Read-only core boundary](I03-read-only-core.md) | Complete. `src/useorlose/read_api.py` powers the desktop read commands and the bridge; golden and regression evidence in the [QA report](../../qa/reports/I03.md). |
| [I04 Private JSON store](I04-private-store.md) | Complete. No-backup canonical store, pinned generation identity, single writer and recovery pass unit and device suites. [QA report](../../qa/reports/I04.md) |
| [I05 Calendar navigation and balances](I05-calendar.md) | Detailed handoff draft. I01–I04 supply the pinned source, actual module paths, bridge calls, and run settings. |
| [I06-02 Start with Today’s balances](I06-02-today-balances.md) | Adds a dated starting point after I06-01 provides independent setup. |
| [Final-candidate review dispositions](final-candidate-dispositions.md) | Repair order, finding IDs, verified baseline, and answered owner decisions. |
| [I04 follow-up · Private generation recovery](I04-recovery-hardening.md) | Verify complete generations, block writes during recovery, and wire the recovery screen. |
| [I06–I10 follow-up · Reviewed ledger writes](I06-I10-reviewed-ledger-writes.md) | Bind setup and Force Balance to the reviewed base and share linked-year planning with the CLI. |
| [I16–I17 follow-up · Backup and restore](I16-I17-backup-restore-follow-up.md) | Correct the backup handoff and apply only an exact reviewed restore plan. |
| [I19 follow-up · Storage and interchange verification](I19-storage-upgrade-and-parity.md) | Supported portable-format and byte-parity evidence. |
| [Row 6 · Parental leave and accounting preferences](row-06-parental-and-preferences.md) | Owner approved December 5. Start with Sol-led 6A/6B contract and baseline freeze; 6C is physical file proof. |
| [Leave Category terminology](terminology-leave-category.md) | Separate R0 cross-app copy task after row 6 and explicit admission. |
| [Row 7 · Expirations, Settings and Data](row-07-expirations-and-settings-data.md) | Owner approved December 5. Guarded data actions, ordinary payroll correction, and Calendar deadline notation without alerts. Admission pending. |
| [Row 8 · Reports, charts and sharing](row-08-reports-charts-and-share.md) | Owner approved December 5. [Shared PNG decision](row-08-reports-charts-and-share.md#binding-decision-one-shared-png-pipeline); owner visual sign-off follows the prototype. |
| [Row 9 · Calendar rollover, Back and the full menu walkthrough](row-09-calendar-lifecycle-and-walkthrough.md) | Owner approved December 5. Keep Today current, cancel either way, and exercise all approved routes after integration. Admission pending. |
| [Storage compatibility](storage-compatibility-plan.md) | Selected-store safety, supported portable formats, and SC2–SC4 verification. |
| [Remove FedLeave handling](SC-legacy-removal.md) | December 5 owner decision. Frozen removal plan; bounded Qt wiring and tests admitted, storage and installer changes Sol-owned. |
| [Share leave year (bare ledger)](share-leave-year.md) | Owner-approved product scope; separate follow-up after SC2, not part of SC0–SC4. |
| [Inputs by milestone](milestone-inputs.md) | Source anchors, acceptance families and handoffs for I01–I20. |
| [Implementation brief template](template.md) | Required for each bounded implementation task, including splits within a milestone. |

The person or model preparing the brief resolves product behavior and compatibility questions before assigning code. A smaller coding model should be able to follow the brief with chapter links and repository access. Close the work with the [QA loop](../../specification/chapters/05-quality/05-02-quality-gates.md) and a separate linked code review. Record unfinished work in the passdown.

For delegated work, use the [design and packet gate](../../specification/chapters/07-organization/07-03-design-and-implementation-handoffs.md). Pin this brief's revision in the task manifest and generate the worker packet from those inputs. For orchestration development, use the [pilot milestones](../../specification/chapters/06-delivery/06-03-orchestrator-pilot-milestones.md) and their acceptance cases.
