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
Amended in week 6 (D19): before the full-path comparison, the parent path both fields share is removed.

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


## Week 6 : Mutation benchmark (benchmark/)

### What the benchmark does
Each case is one base spec with one mutation applied to one GET endpoint (only GET, because the proxy only handles
GET, D15). A case is saved as the new spec plus a ground-truth file in the mapping YAML format, with an extra
`change` block that says what was changed and whether the correct answer is to map or to refuse.

- Changes (correct answer: map): field rename (`case_style`, `prefix`, `synonym`), field relocation
  (`under_own_prefix`, `under_generic_parent`), endpoint rename (`resource_synonym`), response wrapper (`data`).
- Traps (correct answer: refuse): unrelated field removed and another added (`unrelated`: the two names share no
  word), `name` split into first + last name (`plain`, and `first_name_kept`, the D14 case), type change
  (`same_name`, `renamed`).
- New names come from fixed lists in `benchmark/names.py`, rendered in each spec's own style (snake_case or
  camelCase). Randomness is seeded per base spec and change type (`SEED = 2026`, at most 5 cases per type and
  spec), so the benchmark is exactly reproducible and adding a spec does not change the cases of the others.
- Only the target endpoint's response schema is inlined before it is changed, so a shared `$ref` component never
  changes other endpoints. `check()` then reads both specs with `detect.extract_endpoints` and refuses any case in
  which detect.py would see something else than the ground truth says.

Base specs: my own services (`own_customer_v1`, `own_customer_v2`), the test fixture (`fixture_shop`), and 5 specs
from APIs.guru chosen automatically by `benchmark/fetch_specs.py` (OpenAPI 3, at most 200 KB, readable by
detect.py, at least 3 GET endpoints with JSON responses of 3+ fields, one per provider, fixed seed). The chosen
specs, their URLs and sha256 hashes, and every rejected candidate with its reason are in
`benchmark/base_specs/guru_manifest.json`. API definitions supplied by APIs.guru (https://APIs.guru).

Commands: `python -m benchmark.mutate` builds `benchmark/cases/` (not committed, rebuilt from the seed);
`python -m benchmark.evaluate --split test --out benchmark/results/runN` writes the results table and one CSV row
per case.

### Outcomes
- **correct**: the generator's mapping for the mutated endpoint equals the ground truth for the change. For a trap
  this means the trapped field was left unmapped.
- **wrong**: the generator maps something the ground truth does not: a field to the wrong new field, a trapped
  field to anything, or the endpoint to the wrong new path or path parameters. This is the dangerous outcome,
  because the consumer silently gets wrong data.
- **refused**: no wrong mapping, but at least one target field was not mapped. Safe, but no repair.
- **error**: the generator crashed. A crash is not a decision, so it is never counted as a refusal (D18).

A trap is either correct or wrong, so the refused column is always 0 for traps.

## Design decisions (week 6)

### D16: The benchmark does not use the generator's code to build its cases
In run 1, `names.py` built rename variants with `heal.score_pair.split_name`, the function the generator uses to
compare names. For `case_style` renames the benchmark therefore produced exactly the variations the generator is
built to undo: a threat to validity, because the test set was not independent of the system under test. Visible
example: run 1 renamed `team2Wins` to `team_2_wins`, a spelling that comes from the generator's digit rule, not
from how a person writes the name. `names.py` now has its own small word splitter (camelCase boundaries and
non-alphanumeric separators; digits stay attached, `team2` is one word) and imports nothing from `heal/`; a test
checks this. Expected effect, confirmed by run 2: case-style renames are still easy, because any reasonable
splitter reads `content_path` and `contentPath` the same way. The fix removes the dependency; it does not make
the change type harder.

Remaining shared dependency: `check()` (case validation) and `fetch_specs.py` (spec selection) use
`heal.detect`. A bug in detection would therefore be shared by the benchmark and the system: a field that
detect.py misreads is misread in the ground truth too, and specs detect.py cannot read are never selected
(e.g. cyclic `$ref`s, which make `flatten_schema` hit Python's recursion limit). The benchmark measures the
generator given detect.py's view of a spec, not detection itself.

### D17: Development and test specs are separate
Results are reported only on the 5 APIs.guru specs (`guru_*`, the test split). My own services and the test
fixture are the dev split: generator changes are developed and checked there, never on the test split (D9).
`evaluate.py --split test|dev|all` selects the split; the default is `test`. Run 1 was made before this split
existed and its findings came from the test specs, so the generator change after it (D19) is reported openly as a
change made after inspecting test results.

### D18: A generator crash is its own outcome
A crash used to be counted as refused. It now has its own outcome, `error`, with its own column, so it can never
hide inside the refusal count. It is 0 for the rule-based generator; the LLM generator may produce some.

### D19: Strip the common parent path before the fuzzy comparison (amends D8)
Run 1 found that a shared parent inflates the fuzzy score. The full-path comparison of D8 counts the parent's
words as overlap, so two unrelated fields under the same parent pass `MIN_FIELD_SCORE`:

| old | new | before | after |
|---|---|---|---|
| conferenceData.notes | conferenceData.colorHex | 0.666 | 0.229 |
| bookDepreciationDetail.currentCapitalGain | bookDepreciationDetail.batteryLevel | 0.619 | 0.194 |
| shipping.address.city | shipping.address.coupon_code (dev fixture) | 0.691 | 0.107 |
| customer_name | customer.fullName | 0.799 | 0.799 |
| order.amount | order.totalAmount | 0.798 | 0.797 |

My own example never showed this because its fields are only one level deep.
Principle: if both fields sit under the same parent, the parent says nothing about whether they are the same
field, so only the part that differs is compared. `_strip_common_parent` removes the leading path segments the
two paths share (at least the last part always stays), and the fuzzy tier compares what remains. Relocation is
unaffected, because a relocated field has no common prefix with its new path (`customer_name` vs
`customer.fullName`), and a field gets the same score whether or not it sits under a shared parent (tested).
Structural matches (rule 2 of D9) are unchanged.
The change was motivated by inspecting run 1, which included the test specs. It is justified by the principle
above, not by the numbers; it was developed and checked on the dev split (the fixture contains the same pattern,
`shipping.address.city`), and both runs are reported (run 2 before, run 3 after).

## Benchmark runs

### Run 1: baseline (week 6, before D16-D19)
Recorded unchanged in `benchmark/results/run1_baseline.md` and `run1_baseline_cases.csv`: 173 cases over all
7 base specs (the fixture was not a base spec yet, and there was no dev/test split).

| Change | Expected | Cases | Correct | Wrong | Refused | Accuracy |
|---|---|---|---|---|---|---|
| field_rename | map | 31 | 21 | 0 | 10 | 67.7% |
| field_relocation | map | 30 | 30 | 0 | 0 | 100.0% |
| endpoint_rename | map | 11 | 11 | 0 | 0 | 100.0% |
| response_wrapper | map | 21 | 19 | 0 | 2 | 90.5% |
| trap_unrelated | refuse | 31 | 26 | 5 | 0 | 83.9% |
| trap_name_split | refuse | 14 | 7 | 7 | 0 | 50.0% |
| trap_type_change | refuse | 35 | 35 | 0 | 0 | 100.0% |
| **all changes** | map | 93 | 81 | 0 | 12 | 87.1% |
| **all traps** | refuse | 80 | 68 | 12 | 0 | 85.0% |
| **all** |  | 173 | 149 | 12 | 12 | 86.1% |

Findings:
- **Shared parents inflate the score** (all 5 `trap_unrelated` failures, all in nested fields of the Google
  Calendar and Xero specs, e.g. `conferenceData.notes` -> `conferenceData.colorHex`). Led to D19.
- **D14 confirmed**: `trap_name_split / first_name_kept` was wrong 7 of 7 times, always the old name field mapped
  to the new last-name field (`name` -> `lastName` 4 times, `creator.displayName` -> `creator.lastName`,
  `customer_name` -> `customer_last_name`, `customer.fullName` -> `customer.lastName`).
  The `plain` split was refused as ambiguous 7 of 7 times. This is the clearest case for RQ2: the value check of
  week 7 compares v1 and v2 values for the same entity and should turn these into refusals ("Anna Smith" is not
  "Smith").
- **Synonyms are not repaired**: `field_rename / synonym` 0 of 10, all refused (9 `below_min_score`, 1
  `no_candidate`). The `no_candidate` case is `kind` -> `type`: the two names share no letter, so the score is
  exactly 0, `match_fields` drops zero-score candidates, and every other string field was already taken by an
  exact match. `no_candidate` therefore means "no remaining candidate with a score above 0", not only "no field
  of the same type". This is the D10 prediction; these are the cases where the LLM generator can show its value.
- **Wrapper refusals are safe**: 2 of 21 `response_wrapper` cases were refused as ambiguous: after wrapping,
  `id` has two candidates ending in `id` (`data.id`, `data.section.id`), both structural (0.9), and the same
  for `players.ppa` / `teams.ppa`. The gap rule (D11) refuses instead of guessing.
- `trap_type_change / same_name` is always correct, but only because detect.py does not report a type change on
  a field that keeps its name (week 4 limitation), so the generator never sees it. Reported per variant so it
  can be read separately.

### Run 2: benchmark independence (D16, D17, D18), generator unchanged
Cases rebuilt with the benchmark's own word splitter; the fixture added as a dev base spec. On the test split,
132 of 138 cases are identical to run 1; the 6 that differ are all in `collegefootballdata` (names with digits,
e.g. `team2Wins` -> `team2_wins` instead of `team_2_wins`, and relocations that now pick other fields). The
totals are identical to run 1 on the same specs, so the dependency did not change the results; `case_style`
stays at 16 of 16.

### Run 3: common parent stripped (D19)
Same cases as run 2. Test split (`benchmark/results/run2_test.md`, `run3_test.md`), correct / wrong / refused:

| Change | Cases | Run 1 | Run 2 | Run 3 |
|---|---|---|---|---|
| field_rename | 25 | 17 / 0 / 8 | 17 / 0 / 8 | 17 / 0 / 8 |
| field_relocation | 25 | 25 / 0 / 0 | 25 / 0 / 0 | 25 / 0 / 0 |
| endpoint_rename | 9 | 9 / 0 / 0 | 9 / 0 / 0 | 9 / 0 / 0 |
| response_wrapper | 19 | 17 / 0 / 2 | 17 / 0 / 2 | 17 / 0 / 2 |
| trap_unrelated | 25 | 20 / 5 / 0 | 20 / 5 / 0 | 25 / 0 / 0 |
| trap_name_split | 10 | 5 / 5 / 0 | 5 / 5 / 0 | 6 / 4 / 0 |
| trap_type_change | 25 | 25 / 0 / 0 | 25 / 0 / 0 | 25 / 0 / 0 |
| **all changes** | 78 | 68 / 0 / 10 | 68 / 0 / 10 | 68 / 0 / 10 |
| **all traps** | 60 | 50 / 10 / 0 | 50 / 10 / 0 | 56 / 4 / 0 |
| **all** | 138 | 118 / 10 / 10 | 118 / 10 / 10 | 124 / 4 / 10 |

Run 1 column: the test-spec rows of run 1. Accuracy on the test split: 85.5%, 85.5%, 89.9%.
- All 5 `trap_unrelated` failures are now refused (`below_min_score`). No change type got worse.
- One D14 case is now refused: `creator.displayName` -> `creator.lastName` matched before only because of the
  shared `creator` parent. The 4 remaining D14 failures are all a field whose last part is `name` mapped to
  `lastName` (3 times `name`, once `conferenceData.conferenceSolution.name`); `name` is a word subset of
  `last name` (D7), so they remain for the week 7 value check.
- Dev split (69 cases): 59 / 6 / 4 in run 2, 60 / 4 / 5 in run 3. One dev case got worse:
  `address.zip` -> `address.postal_code` went from correct to refused. Its score fell from 0.621 to 0.114: the
  synonym was only matched because of the shared word `address`, i.e. right for the wrong reason. It now behaves
  like every other synonym (D10).

### Limitations of the benchmark
- Small samples per variant: on the test split `field_rename / prefix` has 1 case, `trap_name_split` 10, and
  `endpoint_rename` 9, while `case_style` has 16 and `trap_type_change` 25. Variants depend on which names the
  base specs contain, so results are reported per variant and small cells are not generalised.
- 5 real specs, selected only among small OpenAPI 3 specs that detect.py can read; this biases the sample
  towards simpler APIs (no Swagger 2.0, no cyclic schemas).
- Shared dependency on detect.py (D16).
- One mutation per case; combined changes (e.g. rename and relocation at once) are not tested yet.
