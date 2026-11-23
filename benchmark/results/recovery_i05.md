# Time to recovery (D32)

Runs: 10; controller interval 0.5 s; consumer period 0.1 s; warm-up 5.0 s plus a random 0-0.5 s (seed 2026); observed 6.0 s after deployment; generator `heal.generate:generate_mapping`.
Machine: darwin, Python 3.12.0; date 2026-11-23.

Times are seconds after v2 was up (first answer of `/openapi.json`).

| Run | Jitter | Time to recovery | Detection | Repair | Deploy gap | Failed after deploy | Wrong responses | Correct after repair |
|---|---|---|---|---|---|---|---|---|
| 1 | 0.06 | 0.194 | 0.113 | 0.041 | 0.728 | 1 | 0 | 57/57 |
| 2 | 0.251 | 0.518 | 0.376 | 0.037 | 0.728 | 5 | 0 | 54/54 |
| 3 | 0.256 | 0.467 | 0.34 | 0.036 | 0.779 | 4 | 0 | 55/55 |
| 4 | 0.43 | 0.291 | 0.154 | 0.032 | 0.777 | 2 | 0 | 56/56 |
| 5 | 0.051 | 0.21 | 0.07 | 0.036 | 0.727 | 2 | 0 | 57/57 |
| 6 | 0.112 | 0.597 | 0.475 | 0.036 | 0.776 | 5 | 0 | 53/53 |
| 7 | 0.301 | 0.51 | 0.372 | 0.036 | 0.683 | 4 | 0 | 54/54 |
| 8 | 0.278 | 0.403 | 0.334 | 0.036 | 0.735 | 3 | 0 | 55/55 |
| 9 | 0.392 | 0.421 | 0.291 | 0.036 | 0.682 | 4 | 0 | 55/55 |
| 10 | 0.274 | 0.408 | 0.355 | 0.035 | 0.726 | 4 | 0 | 55/55 |

| Measure (s, or requests) | Median | Mean | Min | Max |
|---|---|---|---|---|
| time_to_recovery_s | 0.414 | 0.402 | 0.194 | 0.597 |
| detection_s | 0.337 | 0.288 | 0.070 | 0.475 |
| repair_s | 0.036 | 0.036 | 0.032 | 0.041 |
| deploy_gap_s | 0.728 | 0.734 | 0.682 | 0.779 |
| failed_after_deploy | 4.000 | 3.400 | 1.000 | 5.000 |

Detection = the controller's `change_detected` event; repair = `change_detected` to `activated` (generate, validate against remembered responses, write the mapping, reload the proxy). Failed after deploy = consumer requests answered after v2 was up and before the first repaired response. Wrong responses = HTTP 200 with data different from v1 (over the whole run).
