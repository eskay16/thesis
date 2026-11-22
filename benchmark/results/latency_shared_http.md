# RQ3: latency (HTTP)

Measured 2026-11-22T13:04:29+00:00 on macOS-15.7.9-x86_64-i386-64bit, Python 3.12.0.
1000 sequential requests per series after 50 warm-up requests, 3 repeats, one keep-alive client per series. Times in milliseconds, measured on the client.

| Setup | URL | Repeat | Mean | P50 | P95 | P99 |
|---|---|---|---|---|---|---|
| direct | http://127.0.0.1:8002/customers/1 | 1 | 1.446 | 1.266 | 2.390 | 3.377 |
| proxy_mapped | http://127.0.0.1:8000/users/1 | 1 | 3.588 | 3.342 | 4.264 | 5.035 |
| proxy_passthrough | http://127.0.0.1:8000/customers/1 | 1 | 3.364 | 3.284 | 3.988 | 4.914 |
| direct | http://127.0.0.1:8002/customers/1 | 2 | 1.281 | 1.173 | 1.906 | 2.367 |
| proxy_mapped | http://127.0.0.1:8000/users/1 | 2 | 3.618 | 3.519 | 4.440 | 5.301 |
| proxy_passthrough | http://127.0.0.1:8000/customers/1 | 2 | 3.418 | 3.330 | 4.218 | 4.754 |
| direct | http://127.0.0.1:8002/customers/1 | 3 | 1.317 | 1.149 | 1.758 | 2.648 |
| proxy_mapped | http://127.0.0.1:8000/users/1 | 3 | 3.577 | 3.474 | 4.320 | 4.839 |
| proxy_passthrough | http://127.0.0.1:8000/customers/1 | 3 | 3.403 | 3.341 | 3.940 | 4.754 |

## Median over repeats

| Setup | Mean | P50 | P95 | P99 |
|---|---|---|---|---|
| direct | 1.317 | 1.173 | 1.906 | 2.648 |
| proxy_mapped | 3.588 | 3.474 | 4.320 | 5.035 |
| proxy_passthrough | 3.403 | 3.330 | 3.988 | 4.754 |

## Overhead against direct (median over repeats)

| Setup | Mean | P50 | P95 | P99 |
|---|---|---|---|---|
| proxy_mapped | 2.271 | 2.301 | 2.413 | 2.387 |
| proxy_passthrough | 2.086 | 2.157 | 2.082 | 2.106 |

## First response of each setup

- direct: `{"id": 1, "customer": {"fullName": "Anna Smith"}, "totalAmount": 99.9}`
- proxy_mapped: `{"id": 1, "customer_name": "Anna Smith", "amount": 99.9}`
- proxy_passthrough: `{"id": 1, "customer": {"fullName": "Anna Smith"}, "totalAmount": 99.9}`
