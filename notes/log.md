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

### What the generator does
`generate(old_spec, new_spec)` turns two OpenAPI specs into a mapping YAML for the proxy:
1. **Detect** (week 4): `diff_specs` lists removed, added and common endpoints.
2. **Pair endpoints** (step 2): decide which removed/added endpoint pairs are renames, and map their path
   parameters (D12, D13).
3. **Match fields** (step 3): map old response fields to new ones (D6-D11).
4. **Write the mapping** (step 4): same format as the hand-written file, plus a `confidence` on every endpoint
   and field mapping, `path_params` when parameter names changed, and an `unresolved` list with the reason for
   every old field that was not mapped (`no_candidate`, `below_min_score`, `ambiguous`). Endpoints that could not
   be paired are listed under `unpaired_endpoints`.

Command: `python -m heal.generate specs/v1.json specs/v2.json --provider customer-service --consumer-version 1
--provider-version 2 --target-url http://127.0.0.1:8002` writes `mappings/v1_v2.generated.yaml`.
For the v1 -> v2 example it produces the same mappings as the hand-written `customer_v1_v2.yaml`
(endpoint confidence 0.974; `id` 1.0, `customer_name -> customer.fullName` 0.7987, `amount -> totalAmount` 0.7974).

### Field score: measured values
Values asserted by `tests/test_score_pair.py` (rapidfuzz 3.14.6). Both fields typed `string` unless stated.
If the scorer changes, update this table from the tests.

| old | new | score | rule that fired |
|---|---|---|---|
| id | id | 1.0 | same path, same type |
| id | data.id | 0.9 | same last part (wrapper) |
| customer_name | customer.name | 0.9 | same words in the full path (relocation) |
| customer_name | customer.fullName | 0.799 | fuzzy, full path |
| amount | total_amount | 0.797 | fuzzy |
| name | first_name | 0.797 | fuzzy |
| name | last_name | 0.797 | fuzzy |
| zip | postal_code | 0.114 | fuzzy |
| amount (integer) | amount (string) | 0.0 | type filter |

Observation: the correct rename `amount -> total_amount` scores the same as the wrong pair
`name -> first_name`. A single score cannot tell a correct match from an ambiguous one; the gap between the best
and second-best candidate for the same old field can (D11).

## Design decisions (week 5)

### D6: Types are a hard filter
A pair with different types is never a candidate (score 0), and this is checked before any other rule. Type
conversions are out of scope, so a field whose type changed is not a rename. Copying a value of the wrong type
would not crash the proxy; the consumer would silently get e.g. a string where it expects an integer, which is
worse. The filter also removes impossible pairs before scoring. `integer` and `number` are treated as different
types for now.

### D7: Name similarity = token_set_ratio, with ratio only as a tie-break
`token_set_ratio` compares words and treats a subset as a full match, so `amount` vs `total amount` scores high.
Taking the maximum of `ratio` and `token_set_ratio` would always let the subset rule win, so `ratio` is added
with a small weight (0.01) only to separate otherwise equal scores. Names are first split into lowercase words
by one function, `split_name` (separators `. _ - / [ ]` and camelCase boundaries), because the token scorers
split on spaces. The same function is used everywhere, so there is one behaviour to describe.

### D8: Compare both the full path and the last part; no structure signal
The full path catches relocation (`customer_name` -> `customer.fullName`: the parent name carries meaning). The
last part catches the response wrapper (`id` -> `data.id`). The higher of the two scores is kept.
No penalty for a change in nesting depth: relocation and wrapper change the depth on purpose, so a depth penalty
would punish the correct answer for 2 of the 4 change types. A "many fields moved under the same new parent"
bonus is a possible later addition.

### D9: Ranked rules instead of a weighted sum
0. Different types: 0.0 (D6).
1. Same full path: 1.0.
2. Same words in the full path, or in the last part, with a different path: 0.9 (structural evidence, e.g.
   wrapper or relocation).
3. Otherwise the higher fuzzy name score of full path and last part, scaled to at most 0.8, so a fuzzy guess can
   never outrank structural evidence.

Every score can be explained by which rule fired. What needs justifying is the order of the tiers, not the exact
numbers. No weights are tuned; any later tuning (e.g. the acceptance threshold) is done on my own services only,
never on the benchmark that results are reported on.

### D10: No synonym list in the rule-based generator
`zip` -> `postalCode` is expected to fail (score 0.114). A hand-written synonym list would end up tuned to my own
benchmark and make the comparison with the LLM unfair. Leaving it out keeps the baseline honest and makes the
low-similarity trap a measured case where the LLM can show its value.

### D11: Field matching: minimum score, ambiguity gap, one-to-one
For each endpoint, old fields are decided one at a time, starting with the old field whose best remaining
candidate scores highest (ties broken by name, so the output is deterministic):
- no new field of the same type left: unresolved, `no_candidate`;
- best score below `MIN_FIELD_SCORE` (0.6): unresolved, `below_min_score` ("no repair" is better than a guess);
- best and second-best closer than `AMBIGUITY_GAP` (0.05): unresolved, `ambiguous`; the new field stays
  available for other old fields. This catches `name -> first_name / last_name` and `id -> customer.id / order.id`;
- otherwise mapped, and the new field is removed from the pool, so two old fields can never map to the same new
  field (one-to-one).

Unchanged fields are matched too (score 1.0), because `transform()` builds the old response from scratch and only
copies fields that have a mapping. Every decision keeps its score as `confidence` for the week 8 threshold sweep.
Both thresholds are named constants at the top of `generate.py`; they are not tuned on the benchmark (D9).

### D12: Endpoint pairing: field overlap is the main signal
A removed endpoint and an added endpoint are compared only if they pass two hard filters: the same HTTP method,
and the same number of path parameters in the same positions. The pair's score is

`score = (overlap + 0.1 * path_similarity) / 1.1`

- `overlap` = share of the old endpoint's response fields that get mapped by D11. Two endpoints that return the
  same data are the same endpoint, whatever the URL says.
- `path_similarity` = name similarity of the static path words (`users` vs `customers`). It is only a weak extra
  signal (weight `PATH_NAME_WEIGHT` = 0.1), because a renamed endpoint often has a completely different name;
  that is exactly why it cannot be the main signal.

Pairs scoring below `MIN_ENDPOINT_SCORE` (0.5) are not renames. The rest are paired one-to-one, highest score
first. Endpoints left over are reported under `unpaired_endpoints` (removed or genuinely new endpoints).
Method names are normalised (`get` from detect.py, `GET` in the mapping YAML).

### D13: Path parameters are mapped by position
`/users/{user_id}` -> `/customers/{customer_id}`: parameters are paired by their segment position, giving
`path_params: {user_id: customer_id}`. The key is only written when a name actually changed. The proxy captures
values with the old names (`match_path` on `old_path`), renames them with `path_params`, then fills `new_path`.
Limitation: an endpoint whose parameters moved to other positions (`/users/{id}` -> `/v2/customers/{id}`) is not
paired. Prefixes such as a version segment are a known gap.

### D14: Known limitation: one-to-one matching can hide an ambiguity
When a competing candidate is taken by an exact match first, the ambiguity rule never fires. Example
(`tests/test_generate.py`): old `{first_name, name}`, new `{first_name, last_name}`. `first_name` is matched
exactly, so `name` has only `last_name` left and is mapped to it with a fuzzy score of about 0.8, not flagged as
ambiguous. With real data this is a wrong mapping ("Anna Smith" would become "Smith").
Decision: not fixed in the generator. The generator only proposes; this is the kind of wrong mapping that the
value-level validation (week 7) must catch, by comparing v1 and v2 values for the same entity. The case goes into
the benchmark as a trap and is a concrete example for RQ2.

### D15: The proxy forwards requests it has no mapping for
The generator only writes entries for endpoints that changed. Before this change, the proxy returned 404 for every
other path, so the consumer broke on endpoints that had not changed at all. Now:
- a request whose path matches an `old_path` is rewritten (`path_params`, `new_path`) and its 200 response is
  transformed into the old shape;
- a request with no matching entry is forwarded unchanged (same path, same query string) and the provider's
  response is returned as it is (status, body, content type);
- a non-200 response on a mapped endpoint is also returned as it is, so the consumer sees the provider's own error
  instead of a made-up message;
- if the provider cannot be reached, the proxy returns 502 Bad Gateway.
The proxy only intervenes where a mapping exists. This matches a real deployment, and the benchmark needs it,
because mutated specs keep many unchanged endpoints. Only GET is handled for now.
Tests: `tests/test_proxy.py` (httpx is replaced by a fake provider, so no servers are needed).

### Run 5: end-to-end with the generated mapping
Proxy started with the generated file instead of the hand-written one:
`HEAL_MAPPING=mappings/v1_v2.generated.yaml python -m proxy.main` (v2 running on port 8002).

Consumer, `PATH = /users/1`:
```
{'id': 1, 'customer_name': 'Anna Smith', 'amount': 99.9}
Anna Smith 99.9
```
Consumer, `PATH = /users/99`:
```
Traceback (most recent call last):
  File "/Users/quwam/Desktop/main/projects/thesis/consumer.py", line 16, in <module>
    asyncio.run(makeRequest())
  File "/Library/Frameworks/Python.framework/Versions/3.12/lib/python3.12/asyncio/runners.py", line 194, in run
    return runner.run(main)
           ^^^^^^^^^^^^^^^^
  File "/Library/Frameworks/Python.framework/Versions/3.12/lib/python3.12/asyncio/runners.py", line 118, in run
    return self._loop.run_until_complete(task)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/Library/Frameworks/Python.framework/Versions/3.12/lib/python3.12/asyncio/base_events.py", line 664, in run_until_complete
    return future.result()
           ^^^^^^^^^^^^^^^
  File "/Users/quwam/Desktop/main/projects/thesis/consumer.py", line 10, in makeRequest
    response.raise_for_status()
  File "/Users/quwam/Desktop/main/projects/thesis/.venv/lib/python3.12/site-packages/httpx/_models.py", line 829, in raise_for_status
    raise HTTPStatusError(message, request=request, response=self)
httpx.HTTPStatusError: Client error '404 Not Found' for url 'http://127.0.0.1:8000/users/99'
For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/404
```
