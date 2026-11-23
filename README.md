# Self-healing API proxy

Bachelor thesis project. When an API provider releases a breaking change (renamed fields, moved fields, a renamed
endpoint, a response wrapper), existing consumers break. This project detects the change from the two OpenAPI specs,
generates a mapping from the old response shape to the new one (with a rule-based generator or an LLM generator),
validates the mapping against real values, and runs a proxy that rebuilds the old response for the old consumer.

Research questions:
- RQ1: how well do a rule-based and an LLM-based generator repair breaking changes?
- RQ2: how well does value-based validation remove wrong mappings, and at what cost?
- RQ3: how much latency does the proxy add?

All decisions, runs and results are recorded in `notes/log.md` (decisions D1-D26).

## Layout

| Path | Content |
|---|---|
| `heal/detect.py` | change detection between two OpenAPI specs |
| `heal/score_pair.py`, `heal/generate.py` | rule-based mapping generator |
| `heal/llm_prompt.py`, `heal/llm_generate.py`, `heal/prompts/` | LLM mapping generator (prompt versions v1, v2) |
| `heal/validate.py` | activation rules and value-based validation |
| `heal/transform.py`, `heal/paths.py`, `proxy/main.py` | the proxy (with `POST /_heal/reload` and `GET /_heal/samples`) |
| `heal/controller.py` | the self-healing controller: watches the provider, generates, validates and activates mappings |
| `heal/monitor.py` | consumer-contract check and the responses the proxy remembers for validation |
| `providers/v1.py`, `providers/v2.py`, `specs/` | the two versions of my own example service |
| `mappings/` | hand-written and generated mappings |
| `benchmark/` | mutation benchmark: base specs, mutator, data generator, evaluation, latency, time to recovery |
| `benchmark/results/` | every reported result (Markdown table plus one CSV row per case) |
| `llm_cache/` | every LLM request and response, keyed by a hash of the request |

## Install

Python 3.12.

```
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m pytest
```

The LLM generator reads three settings from the environment or from a `.env` file in the project folder (never
committed): `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`. Optional: `LLM_REASONING_EFFORT` (default `low`),
`LLM_PROMPT_VERSION` (default `mapping_v2`), `LLM_CACHE_DIR` (default `llm_cache/`). The reported runs used Groq's
OpenAI-compatible endpoint (`https://api.groq.com/openai/v1`) with `openai/gpt-oss-120b` (D20, D22, D23). Every
answer of the reported runs is in `llm_cache/`, so the LLM results can be reproduced without an API key: a cached
request is never sent again.

## Run the example service and the proxy

```
uvicorn providers.v1:app --port 8001
uvicorn providers.v2:app --port 8002
HEAL_MAPPING=mappings/v1_v2.generated.yaml uvicorn proxy.main:app --port 8000
python consumer.py
```

The consumer was written against v1 and calls the proxy on port 8000, which rewrites `/users/{id}` to
`/customers/{id}` on v2 and rebuilds the v1 response.

## Self-healing at runtime (D28-D33)

The controller closes the loop without manual steps: every `--interval` seconds it fetches the provider's
OpenAPI spec; when the spec changed and breaks the consumer contract, it generates a mapping, validates it against
the responses the proxy remembered before the change, writes it to the proxy's mapping file and calls
`POST /_heal/reload`. Only confirmed mappings are activated; the rest is reported as escalated. Every step is in
`heal_state/events.jsonl`, every activated mapping in `heal_state/versions/`, every unconfirmed one in
`heal_state/candidates/`.

```
uvicorn providers.v1:app --port 8001
HEAL_MAPPING=heal_state/active.yaml HEAL_TARGET_URL=http://127.0.0.1:8001 HEAL_CONTRACT=specs/v1.json uvicorn proxy.main:app --port 8000
python -m heal.controller --contract specs/v1.json --provider-url http://127.0.0.1:8001 --proxy-url http://127.0.0.1:8000 --mapping heal_state/active.yaml
```

`HEAL_CONTRACT` turns on remembering correct responses (without it the proxy is the one measured for RQ3);
`HEAL_TARGET_URL` lets the proxy start in pass-through before the controller has written a mapping. Now stop v1
and start `uvicorn providers.v2:app --port 8001`: within one interval the controller repairs the proxy and
`python consumer.py` works again, unchanged. `--generator heal.llm_generate:generate_mapping` uses the LLM
generator instead of the rules.

Demo (starts everything, deploys v2 after a few seconds, prints the consumer's and the controller's view live):

```
python -m benchmark.recovery --demo
```

Time to recovery (D32; 10 runs per interval, outputs `<out>.md`, `<out>_runs.csv`, `<out>_requests.csv`):

```
python -m benchmark.recovery --runs 10 --interval 0.5 --out benchmark/results/recovery_i05
python -m benchmark.recovery --runs 10 --interval 2 --out benchmark/results/recovery_i2
python -m benchmark.recovery --runs 10 --interval 5 --after 8 --out benchmark/results/recovery_i5
```

## Generate a mapping

```
python -m heal.generate specs/v1.json specs/v2.json --provider customer-service --consumer-version 1 --provider-version 2 --target-url http://127.0.0.1:8002
python -m heal.llm_generate specs/v1.json specs/v2.json
```

The first writes `mappings/v1_v2.generated.yaml`, the second `mappings/v1_v2.llm.yaml`.

## Benchmark (RQ1, RQ2)

The base specs are fixed in `benchmark/base_specs/` (my own services and the test fixture form the dev split, the
five `guru_*` specs from APIs.guru the test split; selection in `guru_manifest.json`). Do not rerun
`benchmark.fetch_specs`: the saved specs, not the live directory, make the benchmark reproducible.

Build the cases (deterministic, seed 2026; `benchmark/cases/` is not committed):

```
python -m benchmark.mutate
```

Evaluate a generator (`--split test|dev|all`, default `test`; outputs `<out>_<split>.md` and `<out>_<split>_cases.csv`):

```
python -m benchmark.evaluate --split test --out benchmark/results/run3
python -m benchmark.evaluate --split test --generator heal.llm_generate:generate_mapping --out benchmark/results/llm_v2_low
```

With value-based validation before scoring (`refuse` is the primary policy for inconclusive verdicts, D25):

```
python -m benchmark.evaluate --split test --validate refuse --out benchmark/results/run3_validated_refuse
python -m benchmark.evaluate --split test --validate refuse --generator heal.llm_generate:generate_mapping --out benchmark/results/llm_v2_low_validated_refuse
```

Validate a mapping live against the running old and new providers:

```
python -m heal.validate mappings/v1_v2.generated.yaml --old-url http://127.0.0.1:8001 --new-url http://127.0.0.1:8002 --ids 1 2 3
```

## Latency (RQ3)

Start the servers without reload and without access logs:

```
uvicorn providers.v2:app --port 8002 --no-access-log
HEAL_MAPPING=mappings/v1_v2.generated.yaml uvicorn proxy.main:app --port 8000 --no-access-log
```

Then, in a third terminal:

```
python -m benchmark.latency http --direct http://127.0.0.1:8002/customers/1 --proxy http://127.0.0.1:8000/users/1 --passthrough http://127.0.0.1:8000/customers/1 --out benchmark/results/latency_shared
python -m benchmark.latency transform
python -m benchmark.latency client
```

The self-healing configuration (recording on, D34) is measured with one command that starts the providers and
three proxies itself (ports 8000-8004) and interleaves recording on and off in the same run:

```
python -m benchmark.latency recording
```

The current proxy forwards through one shared `httpx.AsyncClient`. The first measurement
(`benchmark/results/latency_http.md`, "prototype forwarding", D26) was made with the earlier proxy, which called
`httpx.get()` for every request; that version is `proxy/main.py` in commit `9dcc804`. The shared-client
measurement is `benchmark/results/latency_shared_http.md`; the client-creation cost is `latency_client.md` and the
`transform()` timing `latency_transform.md` (protocol in D26, comparison in D27).

## Reproducibility

- Benchmark cases and their data are generated with fixed seeds; the same commands give byte-identical cases.
- LLM answers are cached by a hash of model, prompt version, messages and settings; prompt versions are files in
  `heal/prompts/` and are never edited after their first real call.
- Thresholds and generator parameters were fixed before the test split was used (D9, D17, D22, D23, D25).
- API definitions in `benchmark/base_specs/guru_*` were supplied by APIs.guru (https://APIs.guru).
