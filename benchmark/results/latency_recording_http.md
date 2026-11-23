# RQ3: latency (HTTP)

Measured 2026-11-23T18:38:40+00:00 on macOS-15.7.9-x86_64-i386-64bit, Python 3.12.0.
1000 sequential requests per series after 50 warm-up requests, 3 repeats, one keep-alive client per series. Times in milliseconds, measured on the client.

| Setup | URL | Repeat | Mean | P50 | P95 | P99 |
|---|---|---|---|---|---|---|
| direct | http://127.0.0.1:8002/customers/1 | 1 | 1.219 | 1.145 | 1.624 | 1.945 |
| proxy_mapped | http://127.0.0.1:8000/users/1 | 1 | 3.321 | 3.281 | 3.745 | 4.065 |
| proxy_passthrough | http://127.0.0.1:8000/customers/1 | 1 | 3.278 | 3.238 | 3.660 | 3.875 |
| recording_mapped | http://127.0.0.1:8003/users/1 | 1 | 3.411 | 3.378 | 3.807 | 4.067 |
| recording_passthrough | http://127.0.0.1:8003/customers/1 | 1 | 3.243 | 3.210 | 3.661 | 3.924 |
| direct_v1 | http://127.0.0.1:8001/users/1 | 1 | 1.137 | 1.108 | 1.356 | 1.515 |
| recording_contract_passthrough | http://127.0.0.1:8004/users/1 | 1 | 3.402 | 3.355 | 3.942 | 4.455 |
| direct | http://127.0.0.1:8002/customers/1 | 2 | 1.235 | 1.161 | 1.661 | 2.672 |
| proxy_mapped | http://127.0.0.1:8000/users/1 | 2 | 3.185 | 3.128 | 3.653 | 3.852 |
| proxy_passthrough | http://127.0.0.1:8000/customers/1 | 2 | 3.015 | 2.962 | 3.408 | 3.798 |
| recording_mapped | http://127.0.0.1:8003/users/1 | 2 | 3.285 | 3.246 | 3.728 | 3.983 |
| recording_passthrough | http://127.0.0.1:8003/customers/1 | 2 | 3.114 | 3.066 | 3.583 | 3.866 |
| direct_v1 | http://127.0.0.1:8001/users/1 | 2 | 1.195 | 1.144 | 1.494 | 1.696 |
| recording_contract_passthrough | http://127.0.0.1:8004/users/1 | 2 | 3.073 | 3.027 | 3.423 | 3.775 |
| direct | http://127.0.0.1:8002/customers/1 | 3 | 1.134 | 1.096 | 1.394 | 1.719 |
| proxy_mapped | http://127.0.0.1:8000/users/1 | 3 | 3.399 | 3.291 | 4.018 | 4.420 |
| proxy_passthrough | http://127.0.0.1:8000/customers/1 | 3 | 3.169 | 3.143 | 3.610 | 3.971 |
| recording_mapped | http://127.0.0.1:8003/users/1 | 3 | 3.313 | 3.262 | 3.696 | 3.983 |
| recording_passthrough | http://127.0.0.1:8003/customers/1 | 3 | 3.264 | 3.199 | 3.837 | 4.308 |
| direct_v1 | http://127.0.0.1:8001/users/1 | 3 | 1.119 | 1.088 | 1.357 | 1.562 |
| recording_contract_passthrough | http://127.0.0.1:8004/users/1 | 3 | 3.222 | 3.177 | 3.694 | 4.068 |

## Median over repeats

| Setup | Mean | P50 | P95 | P99 |
|---|---|---|---|---|
| direct | 1.219 | 1.145 | 1.624 | 1.945 |
| proxy_mapped | 3.321 | 3.281 | 3.745 | 4.065 |
| proxy_passthrough | 3.169 | 3.143 | 3.610 | 3.875 |
| recording_mapped | 3.313 | 3.262 | 3.728 | 3.983 |
| recording_passthrough | 3.243 | 3.199 | 3.661 | 3.924 |
| direct_v1 | 1.137 | 1.108 | 1.357 | 1.562 |
| recording_contract_passthrough | 3.222 | 3.177 | 3.694 | 4.068 |

## Overhead against the direct call to the same provider (median over repeats)

| Setup | Against | Mean | P50 | P95 | P99 |
|---|---|---|---|---|---|
| proxy_mapped | direct | 2.102 | 2.136 | 2.121 | 2.120 |
| proxy_passthrough | direct | 1.950 | 1.998 | 1.986 | 1.930 |
| recording_mapped | direct | 2.095 | 2.117 | 2.104 | 2.038 |
| recording_passthrough | direct | 2.024 | 2.054 | 2.037 | 1.979 |
| recording_contract_passthrough | direct_v1 | 2.085 | 2.070 | 2.337 | 2.506 |

Setups (D34): `proxy_*` is the proxy measured for RQ3 (no recording); `recording_*` is the same proxy with `HEAL_CONTRACT=specs/v1.json` (the self-healing configuration). `*_mapped` = `/users/1` rewritten to v2 and transformed; `*_passthrough` = `/customers/1`, not a contract endpoint, forwarded unchanged; `recording_contract_passthrough` = `/users/1` on a proxy with no mapping in front of v1, so the response is parsed, checked against the contract and remembered (the state before any change).
Remembered by `recording_contract_passthrough` at the end (evidence that recording was on): `{"GET /users/{user_id}": [{"params": {"user_id": "1"}, "body": {"id": 1, "customer_name": "Anna Smith", "amount": 99.9}}]}`

## First response of each setup

- direct: `{"id": 1, "customer": {"fullName": "Anna Smith"}, "totalAmount": 99.9}`
- proxy_mapped: `{"id": 1, "customer_name": "Anna Smith", "amount": 99.9}`
- proxy_passthrough: `{"id": 1, "customer": {"fullName": "Anna Smith"}, "totalAmount": 99.9}`
- recording_mapped: `{"id": 1, "customer_name": "Anna Smith", "amount": 99.9}`
- recording_passthrough: `{"id": 1, "customer": {"fullName": "Anna Smith"}, "totalAmount": 99.9}`
- direct_v1: `{"id": 1, "customer_name": "Anna Smith", "amount": 99.9}`
- recording_contract_passthrough: `{"id": 1, "customer_name": "Anna Smith", "amount": 99.9}`
