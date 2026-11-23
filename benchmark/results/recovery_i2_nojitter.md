# Time to recovery (D32)

Runs: 10; controller interval 2.0 s; consumer period 0.1 s; warm-up 5.0 s; observed 6.0 s after deployment; generator `heal.generate:generate_mapping`.
Machine: linux, Python 3.13.18; date 2026-11-22.

Times are seconds after v2 was up (first answer of `/openapi.json`).

| Run | Time to recovery | Detection | Repair | Deploy gap | Failed after deploy | Wrong responses | Correct after repair |
|---|---|---|---|---|---|---|---|
| 1 | 0.725 | 0.639 | 0.031 | 0.509 | 7 | 0 | 53/53 |
| 2 | 0.65 | 0.542 | 0.029 | 0.581 | 6 | 0 | 54/54 |
| 3 | 0.72 | 0.685 | 0.022 | 0.509 | 7 | 0 | 53/53 |
| 4 | 0.659 | 0.605 | 0.023 | 0.568 | 6 | 0 | 54/54 |
| 5 | 0.778 | 0.695 | 0.023 | 0.452 | 7 | 0 | 53/53 |
| 6 | 0.681 | 0.627 | 0.033 | 0.553 | 6 | 0 | 54/54 |
| 7 | 0.672 | 0.571 | 0.023 | 0.556 | 6 | 0 | 54/54 |
| 8 | 0.793 | 0.694 | 0.025 | 0.439 | 7 | 0 | 53/53 |
| 9 | 0.628 | 0.562 | 0.026 | 0.604 | 6 | 0 | 54/54 |
| 10 | 0.641 | 0.569 | 0.029 | 0.588 | 6 | 0 | 54/54 |

| Measure (s, or requests) | Median | Mean | Min | Max |
|---|---|---|---|---|
| time_to_recovery_s | 0.677 | 0.695 | 0.628 | 0.793 |
| detection_s | 0.616 | 0.619 | 0.542 | 0.695 |
| repair_s | 0.026 | 0.026 | 0.022 | 0.033 |
| deploy_gap_s | 0.554 | 0.536 | 0.439 | 0.604 |
| failed_after_deploy | 6.000 | 6.400 | 6.000 | 7.000 |

Detection = the controller's `change_detected` event; repair = `change_detected` to `activated` (generate, validate against remembered responses, write the mapping, reload the proxy). Failed after deploy = consumer requests answered after v2 was up and before the first repaired response. Wrong responses = HTTP 200 with data different from v1 (over the whole run).
