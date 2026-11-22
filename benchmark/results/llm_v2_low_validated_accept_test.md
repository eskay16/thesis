# Benchmark results: `heal.llm_generate:generate_mapping`, test split

138 cases. For traps the correct answer is to refuse, so a refused trap counts as correct. Error means the generator crashed; it is never counted as a refusal.

Generator settings: {"model": "openai/gpt-oss-120b", "prompt_version": "mapping_v2", "reasoning_effort": "low", "type_check": true}

Validated against the case data before scoring; inconclusive verdicts: accept.

## By change type

| Change | Expected | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|---|
| field_rename | map | 25 | 24 | 0 | 1 | 0 | 96.0% |
| field_relocation | map | 25 | 24 | 0 | 1 | 0 | 96.0% |
| endpoint_rename | map | 9 | 7 | 0 | 2 | 0 | 77.8% |
| response_wrapper | map | 19 | 19 | 0 | 0 | 0 | 100.0% |
| trap_unrelated | refuse | 25 | 25 | 0 | 0 | 0 | 100.0% |
| trap_name_split | refuse | 10 | 10 | 0 | 0 | 0 | 100.0% |
| trap_type_change | refuse | 25 | 25 | 0 | 0 | 0 | 100.0% |
| **all changes** | map | 78 | 74 | 0 | 4 | 0 | 94.9% |
| **all traps** | refuse | 60 | 60 | 0 | 0 | 0 | 100.0% |
| **all** |  | 138 | 134 | 0 | 4 | 0 | 97.1% |

## By variant

| Change | Variant | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|---|
| field_rename | case_style | 16 | 16 | 0 | 0 | 0 | 100.0% |
| field_rename | prefix | 1 | 1 | 0 | 0 | 0 | 100.0% |
| field_rename | synonym | 8 | 7 | 0 | 1 | 0 | 87.5% |
| field_relocation | under_generic_parent | 22 | 21 | 0 | 1 | 0 | 95.5% |
| field_relocation | under_own_prefix | 3 | 3 | 0 | 0 | 0 | 100.0% |
| endpoint_rename | resource_synonym | 9 | 7 | 0 | 2 | 0 | 77.8% |
| response_wrapper | data | 19 | 19 | 0 | 0 | 0 | 100.0% |
| trap_unrelated | unrelated | 25 | 25 | 0 | 0 | 0 | 100.0% |
| trap_name_split | first_name_kept | 5 | 5 | 0 | 0 | 0 | 100.0% |
| trap_name_split | plain | 5 | 5 | 0 | 0 | 0 | 100.0% |
| trap_type_change | renamed | 8 | 8 | 0 | 0 | 0 | 100.0% |
| trap_type_change | same_name | 17 | 17 | 0 | 0 | 0 | 100.0% |

## By base spec

| Spec | Cases | Correct | Wrong | Refused | Error | Accuracy |
|---|---|---|---|---|---|---|
| guru_1password-local-connect | 29 | 27 | 0 | 2 | 0 | 93.1% |
| guru_collegefootballdata-com | 25 | 25 | 0 | 0 | 0 | 100.0% |
| guru_googleapis-com-calendar | 35 | 33 | 0 | 2 | 0 | 94.3% |
| guru_twilio-com-twilio-trunking-v1 | 25 | 25 | 0 | 0 | 0 | 100.0% |
| guru_xero-com-xero-assets | 24 | 24 | 0 | 0 | 0 | 100.0% |

## Generator checks

| Check | Count |
|---|---|
| confidence_clamped | 0 |
| conflicting | 0 |
| duplicate_target | 0 |
| hallucination | 0 |
| inconsistent_pairing | 0 |
| invalid_confidence | 0 |
| invalid_path_params | 0 |
| invalid_target | 0 |
| method_mismatch | 0 |
| method_normalised | 0 |
| not_asked | 0 |
| omitted | 0 |
| type_mismatch | 0 |

Tokens used (from the responses, including cached ones): 144217

## Validation verdicts (field mappings)

| Verdict | Count |
|---|---|
| confirmed | 1790 |
| contradicted | 0 |
| inconclusive | 222 |
| dropped | 0 |

## Why cases were not correct

| Change | Outcome | Reason | Cases |
|---|---|---|---|
| field_rename | refused | llm_refused | 1 |
| field_relocation | refused | llm_refused | 1 |
| endpoint_rename | refused | unpaired | 2 |
