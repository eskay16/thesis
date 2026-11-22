# Benchmark results: `heal.generate:generate_mapping`, test split

138 cases. For traps the correct answer is to refuse, so a refused trap counts as correct. Error means the generator crashed; it is never counted as a refusal.

Validated against the case data before scoring; inconclusive verdicts: refuse.

## By change type

| Change | Expected | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|---|
| field_rename | map | 25 | 15 | 0 | 10 | 0 | 60.0% |
| field_relocation | map | 25 | 22 | 0 | 3 | 0 | 88.0% |
| endpoint_rename | map | 9 | 3 | 0 | 6 | 0 | 33.3% |
| response_wrapper | map | 19 | 5 | 0 | 14 | 0 | 26.3% |
| trap_unrelated | refuse | 25 | 25 | 0 | 0 | 0 | 100.0% |
| trap_name_split | refuse | 10 | 10 | 0 | 0 | 0 | 100.0% |
| trap_type_change | refuse | 25 | 25 | 0 | 0 | 0 | 100.0% |
| **all changes** | map | 78 | 45 | 0 | 33 | 0 | 57.7% |
| **all traps** | refuse | 60 | 60 | 0 | 0 | 0 | 100.0% |
| **all** |  | 138 | 105 | 0 | 33 | 0 | 76.1% |

## By variant

| Change | Variant | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|---|
| field_rename | case_style | 16 | 14 | 0 | 2 | 0 | 87.5% |
| field_rename | prefix | 1 | 1 | 0 | 0 | 0 | 100.0% |
| field_rename | synonym | 8 | 0 | 0 | 8 | 0 | 0.0% |
| field_relocation | under_generic_parent | 22 | 19 | 0 | 3 | 0 | 86.4% |
| field_relocation | under_own_prefix | 3 | 3 | 0 | 0 | 0 | 100.0% |
| endpoint_rename | resource_synonym | 9 | 3 | 0 | 6 | 0 | 33.3% |
| response_wrapper | data | 19 | 5 | 0 | 14 | 0 | 26.3% |
| trap_unrelated | unrelated | 25 | 25 | 0 | 0 | 0 | 100.0% |
| trap_name_split | first_name_kept | 5 | 5 | 0 | 0 | 0 | 100.0% |
| trap_name_split | plain | 5 | 5 | 0 | 0 | 0 | 100.0% |
| trap_type_change | renamed | 8 | 8 | 0 | 0 | 0 | 100.0% |
| trap_type_change | same_name | 17 | 17 | 0 | 0 | 0 | 100.0% |

## By base spec

| Spec | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|
| guru_1password-local-connect | 29 | 21 | 0 | 8 | 0 | 72.4% |
| guru_collegefootballdata-com | 25 | 21 | 0 | 4 | 0 | 84.0% |
| guru_googleapis-com-calendar | 35 | 24 | 0 | 11 | 0 | 68.6% |
| guru_twilio-com-twilio-trunking-v1 | 25 | 19 | 0 | 6 | 0 | 76.0% |
| guru_xero-com-xero-assets | 24 | 20 | 0 | 4 | 0 | 83.3% |

## Validation verdicts (field mappings)

| Verdict | Count |
|---|---|
| confirmed | 1856 |
| contradicted | 4 |
| inconclusive | 229 |
| dropped | 48 |

## Why cases were not correct

| Change | Outcome | Reason | Cases |
|---|---|---|---|
| field_rename | refused | below_min_score | 7 |
| field_rename | refused | no_candidate | 1 |
| field_rename | refused | validation_inconclusive | 2 |
| field_relocation | refused | validation_inconclusive | 3 |
| endpoint_rename | refused | validation_inconclusive | 6 |
| response_wrapper | refused | ambiguous,validation_inconclusive | 2 |
| response_wrapper | refused | validation_inconclusive | 12 |
