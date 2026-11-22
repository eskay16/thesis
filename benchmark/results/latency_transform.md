# RQ3: transform() alone

Measured 2026-11-22T12:49:10+00:00 on macOS-15.7.9-x86_64-i386-64bit, Python 3.12.0 with timeit (10000 calls per run, 5 runs). Times in microseconds per call.

| Mapping | Fields | Best | Median |
|---|---|---|---|
| real (v1_v2.generated.yaml) | 3 | 3.581 | 5.587 |
| synthetic (100 fields) | 100 | 139.105 | 147.617 |
