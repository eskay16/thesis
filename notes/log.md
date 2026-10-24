# Project log

## Week 1 : Proof of concept

### Setup
- v1 provider: `GET /users/{user_id}` on port 8001, returns `id`, `customer_name`, `amount`.
- v2 provider: `GET /customers/{customer_id}` on port 8002, returns `id`, `customer.fullName`, `totalAmount`.
  Breaking changes in v2: endpoint renamed, `customer_name` moved to `customer.fullName`, `amount` renamed to `totalAmount`.
- Proxy: port 8000. Receives `/users/{id}`, calls v2 `/customers/{id}`, rebuilds the v1 response with `transform()`.
- Consumer: always sends `GET /users/1`. Only `BASE_URL` changes between runs.

### Run 1: consumer → v1 (BASE_URL = http://127.0.0.1:8001)
Result: works.
```
Anna Smith 99.9
```

### Run 2: consumer → v2 (BASE_URL = http://127.0.0.1:8002)
Result: fails with 404, because v2 has no `/users` route (endpoint was renamed).
```
httpx.HTTPStatusError: Client error '404 Not Found' for url 'http://127.0.0.1:8002/users/1'
```

### Run 3: consumer → proxy → v2 (BASE_URL = http://127.0.0.1:8000)
Result: works again, with no change to the consumer except BASE_URL.
```
{'id': 1, 'customer_name': 'Anna Smith', 'amount': 99.9}
```

### Run 4: non-existent user through the proxy (PATH = /users/99)
Result: the proxy passes v2's 404 on to the consumer instead of returning a 500.
```
httpx.HTTPStatusError: Client error '404 Not Found' for url 'http://127.0.0.1:8000/users/99'
```

## Design decisions

### D1: Should v1 and v2 share one data source or keep separate copies?
Decision: for now, separate copies with identical values. Later, i will use one with shared data source.

Reasoning: v1 and v2 represent the same customers in two formats, so the values must be identical.
If they are different, the proxy would show the consumer different data than v1 did, and later the value-level
validation could not tell a wrong mapping apart from a data difference. Separate hand-copied lists work for
three users but can drift apart by mistake (this already happened once: user 2 and 3 had different amounts).
For the benchmark, where data is generated automatically, both versions should be produced from one source
so they are guaranteed to match.

### D2: What should transform() do when a field is missing in the v2 response?
Decision: write the field with the value None (covered by test_transform_missing_field_becomes_none).

Reasoning: skipping the field would make the consumer crash with a KeyError; writing None means the consumer
may crash later or continue with wrong data. Neither protects the consumer, because the data is simply not
there. A missing value means the mapping is wrong or the provider's data changed, so it must not be hidden.
At runtime the proxy would log a warning. The real protection will belong in the validation layer : a
mapping that produces missing values is rejected before it is activated.
Open point: get_path() returns None both for a missing field and for a field whose value is null. Validation
will need to tell these apart (e.g. a has_path() function).

### D3: Raw-socket proxy replaced by a FastAPI reverse proxy
First prototype was a forward proxy built on raw sockets with hand-parsed HTTP. Replaced because:
- a forward proxy requires configuring the consumer, but the thesis requires an unchanged consumer
  (a reverse proxy sits at the address the consumer already uses);
- hand-parsing HTTP was fragile (fixed header positions, body assumed on last line);
- the transformation logic was mixed into networking code and could not be tested on its own.
