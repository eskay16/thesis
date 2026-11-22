import json

import pytest

from benchmark.latency import (
    BadResponse,
    REAL_V2_RESPONSE,
    http_markdown,
    measure,
    percentile,
    real_mapping,
    series,
    summary,
    synthetic_mapping,
    transform_timing,
    write_http,
    write_transform,
)
from heal.transform import transform


class FakeResponse:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self._body = body if body is not None else {"ok": True}

    def json(self):
        return self._body


class FakeClient:
    def __init__(self, log, status=200):
        self.log, self.status = log, status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get(self, url):
        self.log.append(url)
        return FakeResponse(self.status, {"url": url})


def fake_clock(step=0.002):
    state = {"t": 0.0}

    def clock():
        state["t"] += step / 2
        return state["t"]
    return clock


def test_percentile_interpolates_linearly():
    values = list(range(1, 101))
    assert percentile(values, 50) == pytest.approx(50.5)
    assert percentile(values, 95) == pytest.approx(95.05)
    assert percentile(values, 99) == pytest.approx(99.01)
    assert percentile([5], 99) == 5


def test_percentile_needs_values():
    with pytest.raises(ValueError):
        percentile([], 50)


def test_summary():
    s = summary([1.0, 2.0, 3.0, 4.0])
    assert s["n"] == 4 and s["mean"] == 2.5 and s["p50"] == 2.5


def test_series_times_only_the_measured_requests():
    log = []
    times = series(FakeClient(log).get, "http://x/a", requests=10, warmup=3, clock=fake_clock())
    assert len(times) == 10 and len(log) == 13
    assert all(t == pytest.approx(1.0) for t in times)


def test_series_rejects_failed_requests():
    with pytest.raises(BadResponse):
        series(FakeClient([], status=404).get, "http://x/a", requests=2, warmup=0)


def test_measure_interleaves_setups_and_repeats():
    log = []
    setups = {"direct": "http://v2/customers/1", "proxy_mapped": "http://proxy/users/1"}
    samples, bodies = measure(setups, requests=4, warmup=1, repeats=3,
                              client_factory=lambda: FakeClient(log), clock=fake_clock())
    assert list(samples) == [("direct", 1), ("proxy_mapped", 1), ("direct", 2), ("proxy_mapped", 2),
                             ("direct", 3), ("proxy_mapped", 3)]
    assert all(len(t) == 4 for t in samples.values())
    assert bodies == {"direct": {"url": setups["direct"]}, "proxy_mapped": {"url": setups["proxy_mapped"]}}


def test_http_report_has_overhead_and_raw_csv(tmp_path):
    setups = {"direct": "d", "proxy_mapped": "p"}
    samples = {("direct", 1): [1.0, 1.0], ("proxy_mapped", 1): [3.0, 3.0]}
    md = write_http(tmp_path / "latency", setups, samples, {"direct": {}, "proxy_mapped": {}}, 2, 0, 1)
    assert "## Overhead against direct" in md and "| proxy_mapped | 2.000 | 2.000 | 2.000 | 2.000 |" in md
    rows = (tmp_path / "latency_http_raw.csv").read_text().splitlines()
    assert rows[0] == "setup,repeat,request,ms" and len(rows) == 5


def test_synthetic_mapping_rebuilds_every_field():
    mapping, response = synthetic_mapping(100)
    old = transform(response, mapping)
    assert len(mapping) == 100 and old == {f"field_{i}": i for i in range(100)}


def test_transform_timing_reports_microseconds(tmp_path):
    mapping, response = synthetic_mapping(10)
    result = transform_timing(mapping, response, number=50, repeat=2)
    assert result["fields"] == 10 and 0 < result["best_us"] <= result["median_us"]
    md = write_transform(tmp_path / "latency", {"synthetic": result})
    assert "| synthetic | 10 |" in md and (tmp_path / "latency_transform.md").exists()


def test_real_mapping_is_the_generated_v1_v2_mapping():
    from pathlib import Path
    mapping = real_mapping(Path(__file__).resolve().parent.parent / "mappings" / "v1_v2.generated.yaml")
    assert transform(REAL_V2_RESPONSE, mapping) == {"id": 1, "customer_name": "Anna Smith", "amount": 99.9}


def test_client_creation_timing_reports_milliseconds(tmp_path):
    from benchmark.latency import client_creation_timing, write_client
    calls = []
    result = client_creation_timing(lambda: calls.append(1), number=4, repeat=3)
    assert len(calls) == 12 and 0 <= result["best_ms"] <= result["median_ms"]
    md = write_client(tmp_path / "latency", {"fake client": result})
    assert "| fake client |" in md and (tmp_path / "latency_client.md").exists()
