# RQ3: latency (HTTP)

Measured 2026-11-22T12:49:02+00:00 on macOS-15.7.9-x86_64-i386-64bit, Python 3.12.0.
1000 sequential requests per series after 50 warm-up requests, 3 repeats, one keep-alive client per series. Times in milliseconds, measured on the client.

| Setup | URL | Repeat | Mean | P50 | P95 | P99 |
|---|---|---|---|---|---|---|
| direct | http://127.0.0.1:8002/customers/1 | 1 | 1.144 | 1.100 | 1.430 | 1.703 |
| proxy_mapped | http://127.0.0.1:8000/users/1 | 1 | 35.506 | 33.904 | 46.716 | 53.365 |
| proxy_passthrough | http://127.0.0.1:8000/customers/1 | 1 | 35.447 | 33.872 | 46.582 | 52.948 |
| direct | http://127.0.0.1:8002/customers/1 | 2 | 1.084 | 1.066 | 1.246 | 1.363 |
| proxy_mapped | http://127.0.0.1:8000/users/1 | 2 | 35.360 | 33.888 | 46.416 | 53.037 |
| proxy_passthrough | http://127.0.0.1:8000/customers/1 | 2 | 35.286 | 33.846 | 46.659 | 52.793 |
| direct | http://127.0.0.1:8002/customers/1 | 3 | 1.092 | 1.071 | 1.268 | 1.371 |
| proxy_mapped | http://127.0.0.1:8000/users/1 | 3 | 35.446 | 33.936 | 48.617 | 53.377 |
| proxy_passthrough | http://127.0.0.1:8000/customers/1 | 3 | 35.935 | 34.071 | 49.163 | 54.501 |

## Median over repeats

| Setup | Mean | P50 | P95 | P99 |
|---|---|---|---|---|
| direct | 1.092 | 1.071 | 1.268 | 1.371 |
| proxy_mapped | 35.446 | 33.904 | 46.716 | 53.365 |
| proxy_passthrough | 35.447 | 33.872 | 46.659 | 52.948 |

## Overhead against direct (median over repeats)

| Setup | Mean | P50 | P95 | P99 |
|---|---|---|---|---|
| proxy_mapped | 34.355 | 32.833 | 45.449 | 51.994 |
| proxy_passthrough | 34.355 | 32.801 | 45.391 | 51.577 |

## First response of each setup

- direct: `{"id": 1, "customer": {"fullName": "Anna Smith"}, "totalAmount": 99.9}`
- proxy_mapped: `{"id": 1, "customer_name": "Anna Smith", "amount": 99.9}`
- proxy_passthrough: `{"id": 1, "customer": {"fullName": "Anna Smith"}, "totalAmount": 99.9}`
