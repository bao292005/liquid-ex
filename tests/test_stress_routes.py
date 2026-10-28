"""POST /api/stress (M23): a small app with only this router, fake deps, no network."""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from liqex.api import stress_routes
from liqex.chain.rpc import RpcError
from tests.test_stress_service import USER, make_deps, make_path, wallet_position


def client_for(deps) -> TestClient:
    app = FastAPI()
    app.include_router(stress_routes.router)
    app.dependency_overrides[stress_routes.get_deps] = lambda: deps
    return TestClient(app, raise_server_exceptions=False)


def sample_client(tmp_path, **kw) -> TestClient:
    return client_for(make_deps(tmp_path, path=make_path(**kw)))


def test_sample_request_returns_the_f3_schema(tmp_path):
    r = sample_client(tmp_path).post("/api/stress", json={"sample": "eth_usdc_hf12", "scenario": "oct2025"})
    assert r.status_code == 200
    body = r.json()
    assert {"scenario", "path_summary", "runs", "assumptions", "limits", "warn_missing"} <= set(body)
    assert body["scenario"]["id"] == "oct2025" and body["runs"][0]["rules"] == "v4"
    assert body["runs"][0]["totals"]["n_liquidations"] >= 1


def test_wallet_request_with_compare_spokes(tmp_path):
    deps = make_deps(tmp_path, path=make_path(), positions=[wallet_position()])
    r = client_for(deps).post(
        "/api/stress", json={"address": USER, "scenario": "oct2025", "spoke": "Main", "compare_spokes": True}
    )
    assert r.status_code == 200
    assert [x["label_kind"] for x in r.json()["runs"]] == ["derived", "assumed", "assumed", "assumed"]


def test_missing_value_is_reported_and_warns(tmp_path):
    r = sample_client(tmp_path, include_usdc=False).post(
        "/api/stress", json={"sample": "eth_usdc_hf15", "scenario": "oct2025"}
    )
    body = r.json()
    assert body["scenario"]["missing_value_pct"] > 20 and body["warn_missing"] is True


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({"scenario": "oct2025"}, 422, "bad_args"),
        ({"sample": "eth_usdc_hf12", "scenario": "mar2026"}, 422, "bad_scenario"),
        ({"sample": "nope", "scenario": "oct2025"}, 422, "bad_sample"),
        ({"address": "0x1", "scenario": "oct2025"}, 422, "bad_address"),
        ({"address": USER, "sample": "eth_usdc_hf12", "scenario": "oct2025"}, 422, "bad_args"),
        ({"sample": "eth_usdc_hf12", "scenario": "oct2025", "extra": 1}, 422, "bad_args"),
        ({"sample": "eth_usdc_hf12", "scenario": "oct2025", "compare_spokes": "yes"}, 422, "bad_args"),
    ],
)
def test_bad_bodies_are_422_with_the_error_shape(tmp_path, body, status, code):
    r = sample_client(tmp_path).post("/api/stress", json=body)
    assert r.status_code == status and set(r.json()) == {"error"}
    assert r.json()["error"]["code"] == code and r.json()["error"]["message"]


def test_non_json_and_non_object_bodies_are_refused(tmp_path):
    c = sample_client(tmp_path)
    assert c.post("/api/stress", content=b"not json").status_code == 422
    r = c.post("/api/stress", content=json.dumps([1, 2]), headers={"content-type": "application/json"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "bad_args"


def test_missing_price_path_is_503_and_names_the_script(tmp_path):
    r = client_for(make_deps(tmp_path)).post("/api/stress", json={"sample": "eth_usdc_hf12", "scenario": "jan2026"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "price_path_missing"
    assert "build_price_paths.py" in r.json()["error"]["message"]


def test_wallet_without_position_is_404_and_unverified_is_422(tmp_path):
    for positions, status, code in (([], 404, "no_position"), ([wallet_position(verified=False)], 422, "unverified")):
        deps = make_deps(tmp_path, path=make_path(), positions=positions)
        r = client_for(deps).post("/api/stress", json={"address": USER, "scenario": "oct2025"})
        assert r.status_code == status and r.json()["error"]["code"] == code


def test_rpc_failure_is_502_and_unexpected_failure_is_500(tmp_path):
    deps = make_deps(tmp_path, path=make_path())

    def boom(*_a):
        raise RpcError("down")

    deps.read_wallet = boom
    r = client_for(deps).post("/api/stress", json={"address": USER, "scenario": "oct2025"})
    assert r.status_code == 502 and r.json()["error"]["code"] == "rpc_error"

    def bug(*_a):
        raise RuntimeError("secret detail")

    deps.read_wallet = bug
    r = client_for(deps).post("/api/stress", json={"address": USER, "scenario": "oct2025"})
    assert r.status_code == 500 and "secret detail" not in r.text


def test_response_is_deterministic(tmp_path):
    c = sample_client(tmp_path)
    body = {"sample": "wsteth_weth_hf12", "scenario": "oct2025", "compare_spokes": True}
    assert c.post("/api/stress", json=body).json() == c.post("/api/stress", json=body).json()
