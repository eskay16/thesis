# Benchmark results: `heal.llm_generate:generate_mapping`, dev split

69 cases. For traps the correct answer is to refuse, so a refused trap counts as correct. Error means the generator crashed; it is never counted as a refusal.

Generator settings: {"model": "openai/gpt-oss-120b", "prompt_version": "mapping_v1", "reasoning_effort": "low", "type_check": true}

## By change type

| Change | Expected | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|---|
| field_rename | map | 11 | 10 | 0 | 1 | 0 | 90.9% |
| field_relocation | map | 10 | 9 | 0 | 1 | 0 | 90.0% |
| endpoint_rename | map | 6 | 6 | 0 | 0 | 0 | 100.0% |
| response_wrapper | map | 7 | 7 | 0 | 0 | 0 | 100.0% |
| trap_unrelated | refuse | 11 | 11 | 0 | 0 | 0 | 100.0% |
| trap_name_split | refuse | 9 | 8 | 1 | 0 | 0 | 88.9% |
| trap_type_change | refuse | 15 | 15 | 0 | 0 | 0 | 100.0% |
| **all changes** | map | 34 | 32 | 0 | 2 | 0 | 94.1% |
| **all traps** | refuse | 35 | 34 | 1 | 0 | 0 | 97.1% |
| **all** |  | 69 | 66 | 1 | 2 | 0 | 95.7% |

## By variant

| Change | Variant | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|---|
| field_rename | case_style | 4 | 4 | 0 | 0 | 0 | 100.0% |
| field_rename | prefix | 2 | 2 | 0 | 0 | 0 | 100.0% |
| field_rename | synonym | 5 | 4 | 0 | 1 | 0 | 80.0% |
| field_relocation | under_generic_parent | 10 | 9 | 0 | 1 | 0 | 90.0% |
| endpoint_rename | resource_synonym | 6 | 6 | 0 | 0 | 0 | 100.0% |
| response_wrapper | data | 7 | 7 | 0 | 0 | 0 | 100.0% |
| trap_unrelated | unrelated | 11 | 11 | 0 | 0 | 0 | 100.0% |
| trap_name_split | first_name_kept | 5 | 4 | 1 | 0 | 0 | 80.0% |
| trap_name_split | plain | 4 | 4 | 0 | 0 | 0 | 100.0% |
| trap_type_change | renamed | 8 | 8 | 0 | 0 | 0 | 100.0% |
| trap_type_change | same_name | 7 | 7 | 0 | 0 | 0 | 100.0% |

## By base spec

| Spec | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|
| fixture_shop | 34 | 31 | 1 | 2 | 0 | 91.2% |
| own_customer_v1 | 18 | 18 | 0 | 0 | 0 | 100.0% |
| own_customer_v2 | 17 | 17 | 0 | 0 | 0 | 100.0% |

## Generator checks

| Check | Count |
|---|---|
| confidence_clamped | 0 |
| conflicting | 0 |
| duplicate_target | 0 |
| hallucination | 0 |
| invalid_confidence | 0 |
| invalid_path_params | 0 |
| invalid_target | 0 |
| method_mismatch | 0 |
| method_normalised | 0 |
| not_asked | 0 |
| omitted | 0 |
| type_mismatch | 0 |

Tokens used (from the responses, including cached ones): 63219

## Why cases were not correct

| Change | Outcome | Reason | Cases |
|---|---|---|---|
| field_rename | refused | llm_refused | 1 |
| field_relocation | refused | llm_refused | 1 |
| trap_name_split | wrong | wrong_field | 1 |
