# Benchmark results: `heal.generate:generate_mapping`, dev split

69 cases. For traps the correct answer is to refuse, so a refused trap counts as correct. Error means the generator crashed; it is never counted as a refusal.

## By change type

| Change | Expected | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|---|
| field_rename | map | 11 | 7 | 0 | 4 | 0 | 63.6% |
| field_relocation | map | 10 | 10 | 0 | 0 | 0 | 100.0% |
| endpoint_rename | map | 6 | 6 | 0 | 0 | 0 | 100.0% |
| response_wrapper | map | 7 | 7 | 0 | 0 | 0 | 100.0% |
| trap_unrelated | refuse | 11 | 10 | 1 | 0 | 0 | 90.9% |
| trap_name_split | refuse | 9 | 4 | 5 | 0 | 0 | 44.4% |
| trap_type_change | refuse | 15 | 15 | 0 | 0 | 0 | 100.0% |
| **all changes** | map | 34 | 30 | 0 | 4 | 0 | 88.2% |
| **all traps** | refuse | 35 | 29 | 6 | 0 | 0 | 82.9% |
| **all** |  | 69 | 59 | 6 | 4 | 0 | 85.5% |

## By variant

| Change | Variant | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|---|
| field_rename | case_style | 4 | 4 | 0 | 0 | 0 | 100.0% |
| field_rename | prefix | 2 | 2 | 0 | 0 | 0 | 100.0% |
| field_rename | synonym | 5 | 1 | 0 | 4 | 0 | 20.0% |
| field_relocation | under_generic_parent | 10 | 10 | 0 | 0 | 0 | 100.0% |
| endpoint_rename | resource_synonym | 6 | 6 | 0 | 0 | 0 | 100.0% |
| response_wrapper | data | 7 | 7 | 0 | 0 | 0 | 100.0% |
| trap_unrelated | unrelated | 11 | 10 | 1 | 0 | 0 | 90.9% |
| trap_name_split | first_name_kept | 5 | 0 | 5 | 0 | 0 | 0.0% |
| trap_name_split | plain | 4 | 4 | 0 | 0 | 0 | 100.0% |
| trap_type_change | renamed | 8 | 8 | 0 | 0 | 0 | 100.0% |
| trap_type_change | same_name | 7 | 7 | 0 | 0 | 0 | 100.0% |

## By base spec

| Spec | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|
| fixture_shop | 34 | 28 | 4 | 2 | 0 | 82.4% |
| own_customer_v1 | 18 | 16 | 1 | 1 | 0 | 88.9% |
| own_customer_v2 | 17 | 15 | 1 | 1 | 0 | 88.2% |

## Why cases were not correct

| Change | Outcome | Reason | Cases |
|---|---|---|---|
| field_rename | refused | below_min_score | 4 |
| trap_unrelated | wrong | wrong_field | 1 |
| trap_name_split | wrong | wrong_field | 5 |
