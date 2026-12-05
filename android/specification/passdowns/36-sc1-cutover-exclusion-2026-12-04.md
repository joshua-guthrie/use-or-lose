# Checkpoint 36 · SC1 cutover exclusion design (December 4, 2026)

**Superseded scope:** The [December 5 owner decision](../../implementation/briefs/storage-compatibility-plan.md#owner-decision--december-5-legacy-fedleave-data-is-out-of-scope) retires the SC1 work and proof gate. The observations below remain historical evidence.

Sol 6.2, R3, base `2ca9bf681d345be5fb46139edc028abccc8bff5f`. The owner approved
the design work, not a rollout change. [DD-SC1](../detailed-design/DD-SC1-cutover-exclusion.md)
retains A2: require a real pre-move admission fence, use the two post-move
checks only to verify and detect, and retain intent and refuse writes on an
unresolved switch. Both platforms and release stay blocked. No implementation
or activation is admitted by this checkpoint.

1. **Scratch proof harness:** the existing six ADOPT-09 cases passed on
   Linux/ext4 with the archived lock harness active, including the expected
   exclusion failure. Next, pin the negative cases and new seams in DD-SC1.
2. **Platform proof:** first identify a supportable fence for the approved
   scope, or obtain owner approval to explore the offline maintenance variant.
   Then Sol owns implementation and native Linux/Windows evidence, including
   Windows namespace durability and the real archived command. Independent R3
   review on the candidate precedes any enabling change.
3. **Installed acceptance:** with positive proof on both platforms, run the
   separate SC4 installer upgrades on disposable v1.0.0 profiles; the other
   SC4 gates remain in place.

Budget at intake: no tracked percentage and no OpenAI usage-limit errors in
the last five hours. Documentation only; no commit.
