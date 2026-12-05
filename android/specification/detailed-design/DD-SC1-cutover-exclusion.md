# DD-SC1 · Exclusion for desktop default-store cutover

Superseded December 5, 2026. SC1-GATE-09 is retired, not passed. No cutover implementation, test or release work remains. For the selected-store contract see [SC-legacy-removal](../../implementation/briefs/SC-legacy-removal.md).

[Original design and evidence at `66dd5b0`](https://github.com/joshua-guthrie/use-or-lose/blob/66dd5b0498d9101b73c6464af0136423fd0e4595/android/specification/detailed-design/DD-SC1-cutover-exclusion.md).

<!-- Anchors retained for dated references. -->
<a id="1-what-failed-and-what-must-be-proved"></a>
<a id="2-linux-exclusion-first-then-a-two-phase-switch"></a>
<a id="what-an-ordinary-process-can-and-cannot-exclude"></a>
<a id="lock-and-identity-sequence-under-a-proven-fence"></a>
<a id="mandatory-post-switch-checks-before-any-cleanup-both-platforms"></a>
<a id="3-windows-native-handle-proof-not-windows-flavored-flock"></a>
<a id="4-enabling-and-release-rules"></a>
<a id="5-native-process-proof-plan"></a>
