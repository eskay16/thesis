# RQ3: cost of creating an HTTP client

Measured 2026-11-22T13:02:04+00:00 on macOS-15.7.9-x86_64-i386-64bit, Python 3.12.0 with timeit (20 clients per run, 5 runs); each client is created and closed. Times in milliseconds per client.

| Client | Best | Median |
|---|---|---|
| httpx.Client() (what httpx.get() creates per call) | 30.947 | 31.331 |
| httpx.AsyncClient() | 31.584 | 31.842 |
