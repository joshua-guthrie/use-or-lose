# Checkpoint 38 · Row 6 shared save safeguards (December 5, 2026)

[Row 6 owner question and Sol decision](../../implementation/briefs/row-06-parental-and-preferences.md#owner-decision-december-5-2026): keep desktop behavior as the baseline, with the CLI and phone both calling the same portable parental write check and settings validator. The confirmation UI and each platform's writer stay outside the checks. `dump_store_json` is already shared; device bytes and installed file interchange remain separate evidence (6C).

Source trace at `067a563`. Next: confirm the carryover-cap reset choice and row 6 go-ahead, then freeze the 6A and 6B R3 interfaces and test baseline before admitting bridge/UI work. Retain T-PARENT-01/02, T-CAL-DAY-01/02 and T-PREF-RULE-01 and the existing SC2/SC4 proof requirements. No implementation or candidate verdict.

Budget at intake: no tracked percentage and no OpenAI usage-limit errors in the last five hours.
