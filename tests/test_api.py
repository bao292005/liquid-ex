"""The HTTP API and its JSON builders, offline: engine objects in, JSON out, no RPC."""

from __future__ import annotations

import json
import math
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from liqex.api import service
from liqex.api.main import app
from liqex.api.service import ApiError
from liqex.chain.rpc import RpcError, TxNotFoundError
from liqex.engine.v4_account import account
from liqex.forensics.attribution import explain
from liqex.ingest.v3_liquidations import LiquidationEvent
from tests.fixtures import simple_position
from tests.test_attribution import _event_from_engine
from tests.test_v4_account import position, usdc_debt, weth

client = TestClient(app, raise_server_exceptions=False)
ADDR = "0x" + "ab" * 20
TX = "0x" + "cd" * 32


def verified(pos):
    """A position whose 'chain snapshot' equals the local maths, as a healthy read would be."""
    return replace(pos, chain=account(pos))


def error_of(response) -> dict:
    assert set(response.json()) == {"error"}, response.text
    return response.json()["error"]


# --- helpers ---------------------------------------------------------------


class TestHelpers:
    def test_clean_removes_values_json_cannot_hold(self):
        data = {
            "a": float("inf"),
            "b": [float("nan"), 1.5],
            "c": {"d": -math.inf},
            "e": "x",
            "f": 3,
        }
        out = service.clean(data)
        assert out == {"a": None, "b": [None, 1.5], "c": {"d": None}, "e": "x", "f": 3}
        json.dumps(out, allow_nan=False)

    def test_health_factor_float_and_no_debt(self):
        assert service.hf_float(10**18) == 1.0
        assert service.hf_float(2**256 - 1) is None

    @pytest.mark.parametrize("bad", ["", "0x12", "vitalik.eth", "0x" + "g" * 40, "0x" + "a" * 41])
    def test_bad_addresses_are_rejected(self, bad):
        with pytest.raises(ApiError) as exc:
            service.require_address(bad)
        assert exc.value.status == 422 and exc.value.code == "bad_address"

    def test_address_is_checksummed_and_trimmed(self):
        out = service.require_address(f"  {ADDR.upper().replace('0X', '0x')}  ")
        assert out.lower() == ADDR and out != out.lower()

    def test_tx_must_be_64_hex(self):
        assert service.require_tx(f" {TX.upper().replace('0X', '0x')} ") == TX
        with pytest.raises(ApiError):
            service.require_tx("0x" + "a" * 40)

    def test_iso_timestamp(self):
        assert service.iso(0) == "1970-01-01T00:00:00Z"


class TestSelectEvent:
    def _ev(self, log_index, user="0x" + "11" * 20):
        base = _event_from_engine(simple_position())
        return replace(base, log_index=log_index, user=user)

    def test_single_match_without_filters(self):
        e = self._ev(3)
        assert service.select_event([e], None, None) is e

    def test_filters_pick_one_of_many(self):
        a, b = self._ev(3), self._ev(9, user="0x" + "22" * 20)
        assert service.select_event([a, b], None, 9) is b
        assert service.select_event([a, b], "0x" + "22" * 20, None) is b

    def test_ambiguous_is_409_and_missing_is_404(self):
        a, b = self._ev(3), self._ev(9)
        with pytest.raises(ApiError) as many:
            service.select_event([a, b], None, None)
        assert many.value.status == 409
        with pytest.raises(ApiError) as none:
            service.select_event([a, b], None, 5)  # "no matching" must not read as "many matches"
        assert none.value.status == 404 and none.value.code == "no_match"


class TestWindows:
    def test_meta_lists_the_four_cached_windows(self):
        m = service.meta()
        assert [w["id"] for w in m["windows"]] == ["jan2026", "oct2025", "dec2025", "mar2026"]
        assert all(w["blocks"] > 0 for w in m["windows"])
        assert "Main" in m["spokes"] and len(m["spokes"]) == 13

    def test_each_window_has_real_dates_and_study_totals(self):
        by_id = {w["id"]: w for w in service.meta()["windows"]}
        assert by_id["oct2025"]["start"].startswith("2025-10-09")
        assert by_id["oct2025"]["end"].startswith("2025-10-11")
        assert by_id["mar2026"]["start"].startswith("2026-03-10")
        assert all(w["start"] < w["end"] for w in by_id.values())

    def test_study_totals_skip_errors_and_same_block_repeats(self, tmp_path, monkeypatch):
        rows = [
            {"v3_debt_repaid_base": 100 * 10**8, "repeat_in_block": False},
            {"v3_debt_repaid_base": 50 * 10**8, "repeat_in_block": True},
            {"error": "boom", "repeat_in_block": False},
            {"v3_debt_repaid_base": 25 * 10**8, "repeat_in_block": False},
        ]
        (tmp_path / service.COHORT_FILES["oct2025"]).write_text(
            "".join(json.dumps(r) + "\n" for r in rows)
        )
        monkeypatch.setattr(service, "DATA", tmp_path)
        service.cohort_totals.cache_clear()
        try:
            assert service.cohort_totals("oct2025") == {"cases": 2, "repaid_usd": 125.0}
            assert service.cohort_totals("mar2026") is None  # no cohort study for this window
            assert service.cohort_totals("dec2025") is None  # file missing
        finally:
            service.cohort_totals.cache_clear()

    def test_recent_window_checks_days(self):
        class Rpc:
            def block_number(self):
                return 26_000_500

        label, w = service.resolve_window(Rpc(), "recent", 2)
        assert w.blocks == 2 * 7_200 and "2" in label
        for days in (0, 8, None):
            with pytest.raises(ApiError) as exc:
                service.resolve_window(Rpc(), "recent", days)
            assert exc.value.code == "bad_days"

    def test_unknown_window(self):
        with pytest.raises(ApiError) as exc:
            service.resolve_window(None, "nope", None)
        assert exc.value.code == "bad_window"


# --- V3 views --------------------------------------------------------------


class TestV3Views:
    def _case(self):
        pos = simple_position()
        event = _event_from_engine(pos)
        return event, pos, explain(pos, event)

    def test_case_view_matches_the_waterfall_and_is_valid_json(self):
        event, pos, ex = self._case()
        view = service.case_view(
            event, pos, ex, chain_hf=10**18 + 5, timestamp=1_700_000_000, capo=[], verification={}
        )
        text = json.dumps(service.clean(view), allow_nan=False)
        view = json.loads(text)
        w = ex.waterfall
        assert view["waterfall"]["bonus_usd"] == pytest.approx(w.bonus_base / 1e8)
        assert view["waterfall"]["seized_usd"] == pytest.approx(
            view["waterfall"]["debt_repaid_usd"] + view["waterfall"]["bonus_usd"], rel=1e-9
        )
        assert view["waterfall"]["bonus_usd"] == pytest.approx(
            view["waterfall"]["protocol_fee_usd"] + view["waterfall"]["liquidator_bonus_usd"],
            abs=1e-6,
        )
        assert view["excess"]["reachable"] and view["excess"]["ratio"] > 1
        assert view["hf"]["at_tx"] < 1 <= view["hf"]["previous_block"]
        assert view["oracle_moved_in_block"] is True
        assert view["time"] == "2023-11-14T22:13:20Z"

    def test_oracle_flag_is_off_when_the_previous_block_was_already_unsafe(self):
        event, pos, ex = self._case()
        view = service.case_view(event, pos, ex, 9 * 10**17, 0, [], {})
        assert view["oracle_moved_in_block"] is False

    def test_summary_carries_the_columns_of_the_table(self):
        _, _, ex = self._case()
        s = service.summary_view(ex, oracle_wrongful=True)
        assert s["oracle_wrongful"] is True and s["reachable"] is True
        assert set(s) >= {
            "hf_before",
            "debt_repaid_usd",
            "bonus_usd",
            "excess_bonus_usd",
            "over_ratio",
        }
        assert s["over_ratio"] == pytest.approx(ex.excess.over_liquidation_ratio)

    def test_rescue_is_sorted_cheapest_first_with_unreachable_last(self):
        rows = service.rescue_views(simple_position())
        assert rows and rows == sorted(rows, key=lambda r: (not r["reachable"], r["amount_usd"]))
        assert {r["kind"] for r in rows} <= {"top_up", "repay"}


class TestV3Network:
    """Wallet and transaction endpoints with the chain replaced by small fakes."""

    @pytest.fixture
    def fake_chain(self, monkeypatch):
        class Rpc:
            def block_number(self):
                return 26_000_500

            def get_block_timestamp(self, block):
                return 1_700_000_000 + block

        base = _event_from_engine(simple_position())
        events = [replace(base, block=24_000_000 + i, log_index=i) for i in range(250)]
        monkeypatch.setattr(service, "get_rpc", lambda: Rpc())
        monkeypatch.setattr(service, "find_liquidations", lambda rpc, m, a, w: events)
        monkeypatch.setattr(service, "liquidations_in_tx", lambda rpc, tx, pool: events[:2])
        monkeypatch.setattr(service, "read_erc20_metadata", lambda rpc, asset, block: ("TKN", 6))
        return events

    def test_wallet_list_is_capped_and_says_so(self, fake_chain):
        r = client.get(f"/api/wallet/{ADDR}/liquidations?window=oct2025")
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 250 and body["truncated"] is True
        assert len(body["events"]) == service.MAX_EVENTS
        first = body["events"][0]
        assert first["collateral"]["symbol"] == "TKN" and first["time"].endswith("Z")
        assert body["window"]["id"] == "oct2025"

    def test_tx_events(self, fake_chain):
        r = client.get(f"/api/tx/{TX}/events")
        assert r.status_code == 200 and len(r.json()["events"]) == 2

    def test_missing_transaction_is_a_404_not_an_rpc_failure(self, monkeypatch):
        monkeypatch.setattr(service, "get_rpc", lambda: object())

        def missing(rpc, tx, pool):
            raise TxNotFoundError("No receipt")

        monkeypatch.setattr(service, "liquidations_in_tx", missing)
        r = client.get(f"/api/tx/{TX}/events")
        assert r.status_code == 404 and error_of(r)["code"] == "tx_not_found"

    def test_transaction_without_liquidations(self, monkeypatch):
        monkeypatch.setattr(service, "get_rpc", lambda: object())
        monkeypatch.setattr(service, "liquidations_in_tx", lambda rpc, tx, pool: [])
        r = client.get(f"/api/tx/{TX}/events")
        assert r.status_code == 404 and error_of(r)["code"] == "no_liquidation"


# --- V4 views --------------------------------------------------------------


class TestV4Views:
    def healthy(self):
        return verified(position(weth(), usdc_debt()))

    def test_position_view_numbers(self):
        v = service.position_view(self.healthy())
        assert v["verified"] is True and v["has_premium"] is False and v["has_debt"] is True
        assert v["hf"] == pytest.approx(16 / 15)
        assert v["collateral_usd"] == pytest.approx(20_000) and v["debt_usd"] == pytest.approx(
            15_000
        )
        assert v["fall"]["status"] == "safe" and v["fall"]["change_pct"] == pytest.approx(-6.25)
        assert {h["role"] for h in v["holdings"]} == {"collateral", "debt"}
        json.dumps(service.clean(v), allow_nan=False)

    def test_a_mismatch_with_the_chain_is_reported(self):
        pos = position(weth(), usdc_debt())
        bad = replace(
            pos, chain=replace(account(pos), health_factor=account(pos).health_factor + 1)
        )
        assert service.position_view(bad)["verified"] is False
        assert (
            service.position_view(position(weth(), usdc_debt()))["verified"] is False
        )  # no snapshot

    def test_a_real_spoke_carries_its_evidence_and_an_unknown_one_does_not(self):
        pos = self.healthy()
        assert (
            service.position_view(pos)["evidence"] is None
        )  # the fixture spoke "Test" is not a real one
        main = replace(pos, spoke="Main")
        ev = service.position_view(main)["evidence"]
        assert ev["compare"] and all(c["equal"] for c in ev["compare"])
        assert ev["spoke_address"].startswith("0x") and ev["commands"]
        json.dumps(service.clean(ev), allow_nan=False)

    def test_empty_reserves_are_not_listed(self):
        empty = replace(weth(rid=2, amount=0), supplied_shares=0, collateral_assets=0)
        v = service.position_view(verified(position(weth(rid=0), empty, usdc_debt())))
        assert {h["reserve_id"] for h in v["holdings"]} == {0, 1}

    def test_premium_is_flagged(self):
        pos = verified(position(weth(), usdc_debt(premium_shares=10 * 10**6)))
        assert service.position_view(pos)["has_premium"] is True

    def test_wallet_without_debt_has_no_hf(self):
        v = service.position_view(verified(position(weth())))
        assert v["has_debt"] is False and v["hf"] is None and v["fall"]["status"] == "no_debt"


class TestSimulate:
    def pos(self):
        return verified(position(weth(), usdc_debt()))

    def test_a_small_move_stays_safe_and_lists_rescue_to_the_target(self):
        out = service.simulate_view(self.pos(), {0: -1}, target_hf=1.2)
        assert not out["liquidatable"] and out["liquidation"] is None
        assert out["hf_scenario"] < out["hf_now"]
        assert out["rescue"] and all(r["hf_after"] >= 1.2 for r in out["rescue"] if r["reachable"])

    def test_a_crash_is_liquidated_and_described(self):
        out = service.simulate_view(self.pos(), {0: -20}, target_hf=1.0)
        assert out["liquidatable"] and out["hf_scenario"] < 1
        liq = out["liquidation"]
        assert liq["debt_symbol"] == "USDC" and liq["collateral_symbol"] == "WETH"
        assert liq["debt_repaid"] > 0 and liq["bonus_pct"] > 0
        json.dumps(service.clean(out), allow_nan=False)

    def test_a_deep_crash_leaves_bad_debt(self):
        liq = service.simulate_view(self.pos(), {0: -60}, target_hf=1.0)["liquidation"]
        assert liq["bad_debt"] is True and liq["unpaid_usd"] > 0

    def test_no_rescue_when_already_at_the_target(self):
        assert service.simulate_view(self.pos(), {}, target_hf=1.0)["rescue"] == []

    def test_moves_are_clamped(self):
        out = service.simulate_view(self.pos(), {0: -1000}, target_hf=1.0)
        assert out["hf_scenario"] > 0  # -95% at most, not a negative price

    def test_unknown_reserve_and_bad_target_are_rejected(self):
        with pytest.raises(ApiError) as a:
            service.simulate_view(self.pos(), {99: -5}, target_hf=1.2)
        assert a.value.code == "bad_reserve"
        for target in (0.5, 3.5):
            with pytest.raises(ApiError) as b:
                service.simulate_view(self.pos(), {}, target_hf=target)
            assert b.value.code == "bad_target"

    def test_unverified_positions_are_refused(self, monkeypatch):
        pos = position(weth(), usdc_debt())  # no chain snapshot, so nothing to trust
        monkeypatch.setattr(service, "_read_position", lambda *a: pos)
        with pytest.raises(ApiError) as exc:
            service.v4_simulate(ADDR, "Main", 100, {}, 1.2)
        assert exc.value.status == 409 and exc.value.code == "unverified"

    def test_endpoint_round_trip(self, monkeypatch):
        monkeypatch.setattr(service, "_read_position", lambda *a: self.pos())
        r = client.post(
            "/api/v4/simulate",
            json={"address": ADDR, "spoke": "Main", "block": 100, "moves": {"0": -20}},
        )
        assert r.status_code == 200 and r.json()["liquidatable"] is True


# --- HTTP layer ------------------------------------------------------------


class TestHttpErrors:
    @pytest.mark.parametrize(
        ("path", "code"),
        [
            ("/api/wallet/0x12/liquidations?window=oct2025", "bad_address"),
            ("/api/tx/0xabc/events", "bad_tx"),
            ("/api/liquidation/summary?tx=nope", "bad_tx"),
            (f"/api/case?tx={TX}&user=zzz", "bad_address"),
            ("/api/v4/wallet/zzz", "bad_address"),
        ],
    )
    def test_bad_input_has_one_error_shape(self, path, code):
        r = client.get(path)
        assert r.status_code == 422 and error_of(r)["code"] == code

    def test_missing_parameters(self):
        r = client.get("/api/case/timeline")
        assert r.status_code == 422 and error_of(r)["code"] == "invalid_request"
        assert "user" in error_of(r)["message"]

    def test_rpc_failures_are_a_502_without_internals(self, monkeypatch):
        def boom():
            raise RpcError("eth_call failed: secret-key-in-url")

        monkeypatch.setattr(service, "meta", boom)
        r = client.get("/api/meta")
        assert r.status_code == 502 and "secret" not in r.text

    def test_unexpected_errors_are_a_500_without_internals(self, monkeypatch):
        def boom():
            raise RuntimeError("secret internals")

        monkeypatch.setattr(service, "meta", boom)
        r = client.get("/api/meta")
        assert r.status_code == 500 and error_of(r)["code"] == "internal" and "secret" not in r.text

    def test_health_and_meta(self):
        assert client.get("/api/health").json()["ok"] is True
        assert len(client.get("/api/meta").json()["windows"]) == 4


def test_event_type_is_what_the_service_expects():
    assert {"tx_hash", "block", "log_index", "user"} <= set(LiquidationEvent.__dataclass_fields__)
