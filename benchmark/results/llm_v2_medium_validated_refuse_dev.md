# Benchmark results: `heal.llm_generate:generate_mapping`, dev split

69 cases. For traps the correct answer is to refuse, so a refused trap counts as correct. Error means the generator crashed; it is never counted as a refusal.

Generator settings: {"model": "openai/gpt-oss-120b", "prompt_version": "mapping_v2", "reasoning_effort": "medium", "type_check": true}

Validated against the case data before scoring; inconclusive verdicts: refuse.

## By change type

| Change | Expected | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|---|
| field_rename | map | 11 | 6 | 0 | 5 | 0 | 54.5% |
| field_relocation | map | 10 | 9 | 0 | 1 | 0 | 90.0% |
| endpoint_rename | map | 6 | 3 | 0 | 3 | 0 | 50.0% |
| response_wrapper | map | 7 | 2 | 0 | 5 | 0 | 28.6% |
| trap_unrelated | refuse | 11 | 11 | 0 | 0 | 0 | 100.0% |
| trap_name_split | refuse | 9 | 9 | 0 | 0 | 0 | 100.0% |
| trap_type_change | refuse | 15 | 15 | 0 | 0 | 0 | 100.0% |
| **all changes** | map | 34 | 20 | 0 | 14 | 0 | 58.8% |
| **all traps** | refuse | 35 | 35 | 0 | 0 | 0 | 100.0% |
| **all** |  | 69 | 55 | 0 | 14 | 0 | 79.7% |

## By variant

| Change | Variant | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|---|
| field_rename | case_style | 4 | 4 | 0 | 0 | 0 | 100.0% |
| field_rename | prefix | 2 | 0 | 0 | 2 | 0 | 0.0% |
| field_rename | synonym | 5 | 2 | 0 | 3 | 0 | 40.0% |
| field_relocation | under_generic_parent | 10 | 9 | 0 | 1 | 0 | 90.0% |
| endpoint_rename | resource_synonym | 6 | 3 | 0 | 3 | 0 | 50.0% |
| response_wrapper | data | 7 | 2 | 0 | 5 | 0 | 28.6% |
| trap_unrelated | unrelated | 11 | 11 | 0 | 0 | 0 | 100.0% |
| trap_name_split | first_name_kept | 5 | 5 | 0 | 0 | 0 | 100.0% |
| trap_name_split | plain | 4 | 4 | 0 | 0 | 0 | 100.0% |
| trap_type_change | renamed | 8 | 8 | 0 | 0 | 0 | 100.0% |
| trap_type_change | same_name | 7 | 7 | 0 | 0 | 0 | 100.0% |

## By base spec

| Spec | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|
| fixture_shop | 34 | 22 | 0 | 12 | 0 | 64.7% |
| own_customer_v1 | 18 | 17 | 0 | 1 | 0 | 94.4% |
| own_customer_v2 | 17 | 16 | 0 | 1 | 0 | 94.1% |

## Generator checks

| Check | Count |
|---|---|
| confidence_clamped | 0 |
| conflicting | 0 |
| duplicate_target | 0 |
| hallucination | 0 |
| inconsistent_pairing | 1 |
| invalid_confidence | 0 |
| invalid_path_params | 0 |
| invalid_target | 0 |
| method_mismatch | 0 |
| method_normalised | 0 |
| not_asked | 0 |
| omitted | 0 |
| type_mismatch | 0 |

Tokens used (from the responses, including cached ones): 79783

## Validation verdicts (field mappings)

| Verdict | Count |
|---|---|
| confirmed | 273 |
| contradicted | 0 |
| inconclusive | 34 |
| dropped | 12 |

## Why cases were not correct

| Change | Outcome | Reason | Cases |
|---|---|---|---|
| field_rename | refused | llm_refused | 4 |
| field_rename | refused | validation_inconclusive | 1 |
| field_relocation | refused | llm_refused | 1 |
| endpoint_rename | refused | unpaired | 1 |
| endpoint_rename | refused | validation_inconclusive | 2 |
| response_wrapper | refused | validation_inconclusive | 5 |
