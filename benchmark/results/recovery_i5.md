# Time to recovery (D32)

Runs: 10; controller interval 5.0 s; consumer period 0.1 s; warm-up 5.0 s plus a random 0-5.0 s (seed 2026); observed 8.0 s after deployment; generator `heal.generate:generate_mapping`.
Machine: darwin, Python 3.12.0; date 2026-11-23.

Times are seconds after v2 was up (first answer of `/openapi.json`).

| Run | Jitter | Time to recovery | Detection | Repair | Deploy gap | Failed after deploy | Wrong responses | Correct after repair |
|---|---|---|---|---|---|---|---|---|
| 1 | 0.596 | 4.087 | 3.999 | 0.034 | 0.733 | 39 | 0 | 39/39 |
| 2 | 2.513 | 2.129 | 2.067 | 0.041 | 0.74 | 19 | 0 | 56/56 |
| 3 | 2.559 | 2.022 | 1.98 | 0.032 | 0.766 | 19 | 0 | 57/57 |
| 4 | 4.3 | 0.31 | 0.263 | 0.041 | 0.798 | 3 | 0 | 73/73 |
| 5 | 0.513 | 4.166 | 4.048 | 0.036 | 0.774 | 39 | 0 | 37/37 |
| 6 | 1.116 | 3.544 | 3.409 | 0.056 | 0.799 | 33 | 0 | 43/43 |
| 7 | 3.005 | 1.672 | 1.544 | 0.047 | 0.772 | 16 | 0 | 60/60 |
| 8 | 2.783 | 1.819 | 1.746 | 0.038 | 0.808 | 17 | 0 | 59/59 |
| 9 | 3.917 | 0.632 | 0.583 | 0.044 | 0.844 | 5 | 0 | 70/70 |
| 10 | 2.739 | 1.898 | 1.791 | 0.035 | 0.777 | 17 | 0 | 58/58 |

| Measure (s, or requests) | Median | Mean | Min | Max |
|---|---|---|---|---|
| time_to_recovery_s | 1.960 | 2.228 | 0.310 | 4.166 |
| detection_s | 1.885 | 2.143 | 0.263 | 4.048 |
| repair_s | 0.040 | 0.040 | 0.032 | 0.056 |
| deploy_gap_s | 0.776 | 0.781 | 0.733 | 0.844 |
| failed_after_deploy | 18.000 | 20.700 | 3.000 | 39.000 |

Detection = the controller's `change_detected` event; repair = `change_detected` to `activated` (generate, validate against remembered responses, write the mapping, reload the proxy). Failed after deploy = consumer requests answered after v2 was up and before the first repaired response. Wrong responses = HTTP 200 with data different from v1 (over the whole run).
