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

## Week 4 : Change detection (heal/detect.py)

### Step 0: suspected leading-slash bug in the proxy
Suspicion: FastAPI passes `file_path` as `users/1` (no leading `/`), so `match_path("/users/{user_id}", file_path)`
would always fail.
Result: not a bug. `match_path` calls `.strip("/")` on both arguments, so both forms match:
```
match_path('/users/{user_id}', 'users/1')   -> {'user_id': '1'}
match_path('/users/{user_id}', '/users/1')  -> {'user_id': '1'}
match_path('/users/{user_id}', 'users')     -> None
```
The `"/" + file_path` added in proxy/main.py is redundant but harmless.
Lesson: reproduce a suspected bug with a test before changing code.

### What detect.py does
- `resolve_ref(spec, ref)`: follows a local `$ref` such as `#/components/schemas/User`.
- `flatten_schema(spec, schema)`: turns a response schema into `field path -> type`, following nested `$ref`s.
- `findSchema(response)`: finds the schema inside a response object (`content -> media type -> schema`).
- `extract_endpoints(spec)`: returns `(method, path) -> flattened 200-response fields`.
- `diff_specs(old, new)`: returns `removed_endpoints`, `added_endpoints`, and for endpoints present in both,
  `removed_fields` / `added_fields`.

Output on the thesis specs:
```
extract_endpoints(v1) -> {('get', '/users/{user_id}'): {'id': 'integer', 'customer_name': 'string', 'amount': 'number'}}
extract_endpoints(v2) -> {('get', '/customers/{customer_id}'): {'id': 'integer', 'customer.fullName': 'string', 'totalAmount': 'number'}}
diff_specs(v1, v2)    -> removed_endpoints: [('get', '/users/{user_id}')]
                         added_endpoints:   [('get', '/customers/{customer_id}')]
                         common_endpoints:  {}
```

### Tests (tests/test_detect.py)
22 tests: 18 pass, 4 are marked `xfail(strict=True)` for known bugs (see below). When a bug is fixed, its test
starts passing, pytest reports it as XPASS and fails the run, which is the reminder to remove the marker.
Covered: `$ref` resolution, nested and inline flattening, multiple methods on one path, and one test per
in-scope change type on a shared endpoint (field rename, field relocation, response wrapper). Endpoint rename
is covered by the v1/v2 specs.

### Comparison with oasdiff
oasdiff version: 1.37.0

`oasdiff diff specs/v1.json specs/v2.json`
```
paths:
    added:
        - /customers/{customer_id}
    deleted:
        - /users/{user_id}
endpoints:
    added:
        - method: GET
          path: /customers/{customer_id}
    deleted:
        - method: GET
          path: /users/{user_id}
components:
    schemas:
        added:
            - Customer
            - Order
        deleted:
            - User
```

`oasdiff changelog specs/v1.json specs/v2.json`
```
4 changes: 1 error, 0 warning, 3 info
error	[api-path-removed-without-deprecation] at specs/v1.json
	in API GET /users/{user_id}
		API path removed without deprecation

info	[api-schema-removed]
	in components/schemas
		removed the schema 'User'

info	[api-version-not-bumped]
	in info
		a breaking change was detected but the version is still '0.1.0'

info	[endpoint-added] at specs/v2.json
	in API GET /customers/{customer_id}
		endpoint added
```

`oasdiff breaking specs/v1.json specs/v2.json`
```
1 changes: 1 error, 0 warning, 0 info
error	[api-path-removed-without-deprecation] at specs/v1.json
	in API GET /users/{user_id}
		API path removed without deprecation
```

| | oasdiff | heal/detect.py |
|---|---|---|
| Endpoint rename | deleted + added, not paired | removed + added, not paired |
| Field changes | only schema names (User deleted; Customer, Order added) | field paths and types per endpoint (`$ref`s resolved) |
| Path parameter rename (`user_id` -> `customer_id`) | not mentioned in this output | not reported |
| Produces a repair / mapping | no | no (the week 5 generator's job) |

Finding: both tools detect the change, but neither says how a v1 consumer could keep working. oasdiff stops at
detection, which is the research gap the generator and proxy address.

## Design decisions (week 4)

### D4: An endpoint rename is reported as one removed and one added endpoint
Detection only reports what disappeared and what appeared. Deciding that `/users/{user_id}` and
`/customers/{customer_id}` are the same resource is a guess, so it belongs to the candidate generator, where it
can be scored and validated. oasdiff makes the same choice. Consequence: for v1 -> v2 there are no common
endpoints, so the generator has to compare the fields of removed and added endpoints itself (via
`extract_endpoints`). It also has to map the path parameter name (`user_id` -> `customer_id`).

### D5: Set operations on extracted endpoints instead of DeepDiff on the raw spec
The first version ran DeepDiff on the raw `paths` object. That reports changes the generator doesn't need
(`operationId`, `summary`, `title`) and never resolves `$ref`s. Comparing the output of `extract_endpoints` with
set difference (`-`) and intersection (`&`) gives exactly the endpoints and fields the generator needs, and it
removes a dependency.

## detect.py: fixes and known limitations

### Fixed in week 4 (each has a regression test in tests/test_detect.py)
- `findSchema` looks only inside dict values. Strings such as `description` are skipped, so a description
  that contains the word "schema" no longer matches by substring.
- `extract_endpoints` reads only the eight operation keys OpenAPI allows in a path item (`get`, `put`, `post`,
  `delete`, `options`, `head`, `patch`, `trace`). Other keys such as `parameters`, `summary` and `servers` are
  skipped.
- Success response (`pick_success_response`):
  - the lowest explicit 2xx code wins (`200` over `201` over `204`);
  - `2XX` is used only if there is no explicit 2xx code;
  - `default` is ignored, because it usually describes errors, not success;
  - an endpoint with no success response, or one without a body (e.g. only `204`), gets `None` as its fields.
- Status codes are converted with `str()` before they are compared. `yaml.safe_load` turns `200:` into the
  int `200`, while `json.load` keeps the string `"200"`, so YAML specs used to crash.
- A `$ref` that cannot be resolved now raises `ValueError` naming the ref and the field path where it was
  found, instead of failing later in `flat.update(None)`. `resolve_ref` itself still returns `None`;
  `flatten_schema` is where the error is raised.

### Still open
- A response given as a `$ref` (`#/components/responses/...`) is not followed, so the endpoint gets `None` as
  its fields. Common in APIs.guru specs; must be fixed before the benchmark (week 6).
- `allOf`, `oneOf` and `anyOf` are not handled: a schema built only from `allOf` flattens to `{}`.
- Arrays are not looked into: `{"tags": "array"}`. Notation such as `items[].id` is still undecided.
- If a response has several media types, the first schema found is used (e.g. `application/xml` before
  `application/json`). Preferring `application/json` would be safer.
- `resolve_ref` handles only local refs (`#/...`). No external files, and no JSON Pointer escapes (`~0`, `~1`).
- Only response bodies are extracted. Request bodies and parameters are not, so `request_mappings` will need
  more extraction later.
- A type change on a field present in both specs (`id: integer -> string`) is not reported. Type conversions
  are out of scope, but this should be stated in the thesis.
- Endpoint keys use lowercase methods (`'get'`) while the mapping YAML uses `GET`. The generator must
  normalise them.

## Week 5 : Rule-based candidate generator (heal/generate.py, heal/score_pair.py)

### Field score: measured values
From tests/test_score_pair.py (rapidfuzz 3.14.6), both fields typed `string`:

| old | new | score | tier |
|---|---|---|---|
| amount | total_amount | 0.797 | fuzzy |
| customer_name | customer_full_name | 0.799 | fuzzy |
| name | first_name | 0.797 | fuzzy |
| name | last_name | 0.797 | fuzzy |
| zip | postal_code | 0.114 | fuzzy |
| id | data.id | 0.9 | structural |

Observation: the correct rename `amount -> total_amount` scores the same as the wrong pair
`name -> first_name`. The score alone cannot tell a correct match from an ambiguous one; what matters is the gap
between the best and second-best candidate for the same old field (see "Open" below).

## Design decisions (week 5)


### D6: Types are a hard filter
A pair with different types is never a candidate (score 0). Type conversions are out of scope, so a field whose
type changed is not a rename. Copying a value of the wrong type would not crash the proxy; the consumer would
silently get e.g. a string where it expects an integer, which is worse. The filter also removes impossible pairs
before scoring. `integer` and `number` are treated as different types for now.

### D7: Name similarity = token_set_ratio, with ratio only as a tie-break
`token_set_ratio` compares words and treats a subset as a full match, so `amount` vs `total amount` scores high.
Taking the maximum of `ratio` and `token_set_ratio` would always let the subset rule win, so `ratio` is added
with a small weight (0.01) only to separate otherwise equal scores. Names are split into lowercase words first
(`split_name`), because the token scorers split on spaces.

### D8: Compare both the full path and the last part; no structure signal
The full path catches relocation (`customer_name` -> `customer.fullName`: the parent name carries meaning). The
last part catches the response wrapper (`id` -> `data.id`). The higher of the two scores is kept.
No penalty for a change in nesting depth: relocation and wrapper change the depth on purpose, so a depth penalty
would punish the correct answer for 2 of the 4 change types. A "many fields moved under the same new parent"
bonus is a possible later addition.

### D9: Ranked rules instead of a weighted sum
1. Same full path and same type: 1.0.
2. Same last part, different path: 0.9 (structural evidence, e.g. wrapper or relocation).
3. Otherwise the fuzzy name score, scaled to at most 0.8, so a fuzzy guess can never outrank structural evidence.
Every score can be explained by which rule fired. What needs justifying is the order of the tiers, not the exact
numbers. No weights are tuned; any later tuning (e.g. the acceptance threshold) is done on my own services only,
never on the benchmark that results are reported on.

### D10: No synonym list in the rule-based generator
`zip` -> `postalCode` is expected to fail (score 0.114). A hand-written synonym list would end up tuned to my own
benchmark and make the comparison with the LLM unfair. Leaving it out keeps the baseline honest and makes the
low-similarity trap a measured case where the LLM can show its value.

### Open (step 3, field matching)
- Ambiguity: if the best and second-best candidates for one old field are too close (e.g. `name` -> `first_name`
  vs `last_name`), mark the match as ambiguous (low confidence or no repair) instead of picking one. Links to
  the accept / refuse / flag rule in week 7.
- Every generated mapping stores its score as `confidence:` for the week 8 threshold sweep.
- A minimum score below which an old field stays unmapped ("no repair").
