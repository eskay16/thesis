# Benchmark results: `heal.generate:generate_mapping`

173 cases. For traps the correct answer is to refuse, so a refused trap counts as correct.

## By change type

| Change | Expected | Cases | Correct | Wrong | Refused | Accuracy |
|---|---|---|---|---|---|---|
| field_rename | map | 31 | 21 | 0 | 10 | 67.7% |
| field_relocation | map | 30 | 30 | 0 | 0 | 100.0% |
| endpoint_rename | map | 11 | 11 | 0 | 0 | 100.0% |
| response_wrapper | map | 21 | 19 | 0 | 2 | 90.5% |
| trap_unrelated | refuse | 31 | 26 | 5 | 0 | 83.9% |
| trap_name_split | refuse | 14 | 7 | 7 | 0 | 50.0% |
| trap_type_change | refuse | 35 | 35 | 0 | 0 | 100.0% |
| **all changes** | map | 93 | 81 | 0 | 12 | 87.1% |
| **all traps** | refuse | 80 | 68 | 12 | 0 | 85.0% |
| **all** |  | 173 | 149 | 12 | 12 | 86.1% |

## By variant

| Change | Variant | Cases | Correct | Wrong | Refused | Accuracy |
|---|---|---|---|---|---|---|
| field_rename | case_style | 19 | 19 | 0 | 0 | 100.0% |
| field_rename | prefix | 2 | 2 | 0 | 0 | 100.0% |
| field_rename | synonym | 10 | 0 | 0 | 10 | 0.0% |
| field_relocation | under_generic_parent | 27 | 27 | 0 | 0 | 100.0% |
| field_relocation | under_own_prefix | 3 | 3 | 0 | 0 | 100.0% |
| endpoint_rename | resource_synonym | 11 | 11 | 0 | 0 | 100.0% |
| response_wrapper | data | 21 | 19 | 0 | 2 | 90.5% |
| trap_unrelated | unrelated | 31 | 26 | 5 | 0 | 83.9% |
| trap_name_split | first_name_kept | 7 | 0 | 7 | 0 | 0.0% |
| trap_name_split | plain | 7 | 7 | 0 | 0 | 100.0% |
| trap_type_change | renamed | 13 | 13 | 0 | 0 | 100.0% |
| trap_type_change | same_name | 22 | 22 | 0 | 0 | 100.0% |

## By base spec

| Spec | Cases | Correct | Wrong | Refused | Accuracy |
|---|---|---|---|---|---|
| guru_1password-local-connect | 29 | 22 | 3 | 4 | 75.9% |
| guru_collegefootballdata-com | 25 | 23 | 0 | 2 | 92.0% |
| guru_googleapis-com-calendar | 35 | 28 | 4 | 3 | 80.0% |
| guru_twilio-com-twilio-trunking-v1 | 25 | 24 | 0 | 1 | 96.0% |
| guru_xero-com-xero-assets | 24 | 21 | 3 | 0 | 87.5% |
| own_customer_v1 | 18 | 16 | 1 | 1 | 88.9% |
| own_customer_v2 | 17 | 15 | 1 | 1 | 88.2% |

## Why cases were not correct

| Change | Outcome | Reason | Cases |
|---|---|---|---|
| field_rename | refused | below_min_score | 9 |
| field_rename | refused | no_candidate | 1 |
| response_wrapper | refused | ambiguous | 2 |
| trap_unrelated | wrong | wrong_field | 5 |
| trap_name_split | wrong | wrong_field | 7 |
