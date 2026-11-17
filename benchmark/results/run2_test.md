# Benchmark results: `heal.generate:generate_mapping`, test split

138 cases. For traps the correct answer is to refuse, so a refused trap counts as correct. Error means the generator crashed; it is never counted as a refusal.

## By change type

| Change | Expected | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|---|
| field_rename | map | 25 | 17 | 0 | 8 | 0 | 68.0% |
| field_relocation | map | 25 | 25 | 0 | 0 | 0 | 100.0% |
| endpoint_rename | map | 9 | 9 | 0 | 0 | 0 | 100.0% |
| response_wrapper | map | 19 | 17 | 0 | 2 | 0 | 89.5% |
| trap_unrelated | refuse | 25 | 20 | 5 | 0 | 0 | 80.0% |
| trap_name_split | refuse | 10 | 5 | 5 | 0 | 0 | 50.0% |
| trap_type_change | refuse | 25 | 25 | 0 | 0 | 0 | 100.0% |
| **all changes** | map | 78 | 68 | 0 | 10 | 0 | 87.2% |
| **all traps** | refuse | 60 | 50 | 10 | 0 | 0 | 83.3% |
| **all** |  | 138 | 118 | 10 | 10 | 0 | 85.5% |

## By variant

| Change | Variant | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|---|
| field_rename | case_style | 16 | 16 | 0 | 0 | 0 | 100.0% |
| field_rename | prefix | 1 | 1 | 0 | 0 | 0 | 100.0% |
| field_rename | synonym | 8 | 0 | 0 | 8 | 0 | 0.0% |
| field_relocation | under_generic_parent | 22 | 22 | 0 | 0 | 0 | 100.0% |
| field_relocation | under_own_prefix | 3 | 3 | 0 | 0 | 0 | 100.0% |
| endpoint_rename | resource_synonym | 9 | 9 | 0 | 0 | 0 | 100.0% |
| response_wrapper | data | 19 | 17 | 0 | 2 | 0 | 89.5% |
| trap_unrelated | unrelated | 25 | 20 | 5 | 0 | 0 | 80.0% |
| trap_name_split | first_name_kept | 5 | 0 | 5 | 0 | 0 | 0.0% |
| trap_name_split | plain | 5 | 5 | 0 | 0 | 0 | 100.0% |
| trap_type_change | renamed | 8 | 8 | 0 | 0 | 0 | 100.0% |
| trap_type_change | same_name | 17 | 17 | 0 | 0 | 0 | 100.0% |

## By base spec

| Spec | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|
| guru_1password-local-connect | 29 | 22 | 3 | 4 | 0 | 75.9% |
| guru_collegefootballdata-com | 25 | 23 | 0 | 2 | 0 | 92.0% |
| guru_googleapis-com-calendar | 35 | 28 | 4 | 3 | 0 | 80.0% |
| guru_twilio-com-twilio-trunking-v1 | 25 | 24 | 0 | 1 | 0 | 96.0% |
| guru_xero-com-xero-assets | 24 | 21 | 3 | 0 | 0 | 87.5% |

## Why cases were not correct

| Change | Outcome | Reason | Cases |
|---|---|---|---|
| field_rename | refused | below_min_score | 7 |
| field_rename | refused | no_candidate | 1 |
| response_wrapper | refused | ambiguous | 2 |
| trap_unrelated | wrong | wrong_field | 5 |
| trap_name_split | wrong | wrong_field | 5 |
