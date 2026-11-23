# Time to recovery (D32)

Runs: 10; controller interval 2.0 s; consumer period 0.1 s; warm-up 5.0 s plus a random 0-2.0 s (seed 2026); observed 6.0 s after deployment; generator `heal.generate:generate_mapping`.
Machine: darwin, Python 3.12.0; date 2026-11-23.

Times are seconds after v2 was up (first answer of `/openapi.json`).

| Run | Jitter | Time to recovery | Detection | Repair | Deploy gap | Failed after deploy | Wrong responses | Correct after repair |
|---|---|---|---|---|---|---|---|---|
| 1 | 0.238 | 0.381 | 0.309 | 0.034 | 0.764 | 3 | 0 | 55/55 |
| 2 | 1.005 | 1.596 | 1.514 | 0.035 | 0.776 | 15 | 0 | 43/43 |
| 3 | 1.024 | 1.699 | 1.561 | 0.038 | 0.736 | 16 | 0 | 43/43 |
| 4 | 1.72 | 0.814 | 0.751 | 0.035 | 0.852 | 7 | 0 | 51/51 |
| 5 | 0.205 | 0.433 | 0.345 | 0.037 | 0.777 | 4 | 0 | 55/55 |
| 6 | 0.447 | 0.227 | 0.14 | 0.033 | 0.736 | 2 | 0 | 57/57 |
| 7 | 1.202 | 1.566 | 1.44 | 0.036 | 0.687 | 15 | 0 | 44/44 |
| 8 | 1.113 | 1.488 | 1.449 | 0.036 | 0.778 | 14 | 0 | 45/45 |
| 9 | 1.567 | 1.07 | 1.01 | 0.035 | 0.736 | 10 | 0 | 49/49 |
| 10 | 1.096 | 1.67 | 1.545 | 0.036 | 0.668 | 16 | 0 | 43/43 |

| Measure (s, or requests) | Median | Mean | Min | Max |
|---|---|---|---|---|
| time_to_recovery_s | 1.279 | 1.094 | 0.227 | 1.699 |
| detection_s | 1.225 | 1.006 | 0.140 | 1.561 |
| repair_s | 0.036 | 0.036 | 0.033 | 0.038 |
| deploy_gap_s | 0.750 | 0.751 | 0.668 | 0.852 |
| failed_after_deploy | 12.000 | 10.200 | 2.000 | 16.000 |

Detection = the controller's `change_detected` event; repair = `change_detected` to `activated` (generate, validate against remembered responses, write the mapping, reload the proxy). Failed after deploy = consumer requests answered after v2 was up and before the first repaired response. Wrong responses = HTTP 200 with data different from v1 (over the whole run).
