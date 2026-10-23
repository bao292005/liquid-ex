"""The evidence module: a reader must be able to rebuild the numbers from the raw strings alone."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from liqex.api import evidence
from liqex.engine import v3_rules as v3
from liqex.engine.math import RAY
from liqex.forensics.attribution import explain
from liqex.forensics.transfers import Transfer
from liqex.ingest.v3_position import ReserveInfo
from tests.fixtures import USDC, WETH, simple_position
from tests.test_attribution import _event_from_engine

POOL = "0x" + "10" * 20
ORACLE = "0x" + "20" * 20
PROVIDER = "0x" + "30" * 20
A_WETH = "0x" + "a1" * 20
V_USDC = "0x" + "b2" * 20
LIQUIDATOR = "0x" + "c3" * 20

REGISTRY = {
    0: ReserveInfo(WETH, 0, "WETH", A_WETH, "0x" + "b1" * 20),
    1: ReserveInfo(USDC, 1, "USDC", "0x" + "a2" * 20, V_USDC),
}


def case(position=None):
    pos = position or simple_position()
    event = replace(_event_from_engine(pos), liquidator=LIQUIDATOR, pool=POOL)
    return pos, event, explain(pos, event)


def ledger(pos, prev=None):
    prices_prev = prev if prev is not None else {r.asset.lower(): r.price for r in pos.reserves}
    return evidence.ledger_view(pos, REGISTRY, prices_prev, 1_000, POOL, ORACLE, PROVIDER)


def hf_from_strings(view: dict) -> float:
    """What a reader does with a calculator, using nothing but the strings in the table."""
    weighted = debt = 0
    for r in view["rows"]:
        scaled, index, price = (
            int(r["scaled"]["raw"]),
            int(r["index"]["raw"]),
            int(r["price"]["tx_raw"]),
        )
        unit = 10 ** r["decimals"]
        if r["role"] == "collateral":
            balance = scaled * index // RAY  # rounded down
            weighted += balance * price // unit * r["threshold"]["bps"]
        else:
            balance = -(-(scaled * index) // RAY)  # rounded up
            debt += -(-(balance * price) // unit)
    return weighted / 10_000 / debt


class TestLedger:
    def test_the_health_factor_can_be_rebuilt_from_the_raw_strings(self):
        pos = simple_position(eth_price=1_700.0)
        view = ledger(pos)
        assert hf_from_strings(view) == pytest.approx(
            int(view["totals"]["hf_raw"]) / 1e18, rel=1e-12
        )

    def test_big_integers_travel_as_strings(self):
        view = ledger(simple_position())
        for r in view["rows"]:
            assert isinstance(r["scaled"]["raw"], str) and isinstance(r["index"]["raw"], str)
            assert isinstance(r["price"]["tx_raw"], str) and isinstance(r["balance"]["raw"], str)
        assert isinstance(view["totals"]["hf_raw"], str)

    def test_one_row_per_balance_with_the_right_token_and_block(self):
        view = ledger(simple_position())
        by_role = {r["role"]: r for r in view["rows"]}
        assert by_role["collateral"]["scaled"]["token"] == A_WETH
        assert by_role["debt"]["scaled"]["token"] == V_USDC
        assert (
            by_role["collateral"]["scaled"]["block"] == 999
        )  # balances are read one block earlier
        assert by_role["collateral"]["index"]["block"] == 1_000
        assert by_role["collateral"]["balance"]["rounding"] == "xuống"
        assert by_role["debt"]["balance"]["rounding"] == "lên"

    def test_commands_reproduce_the_exact_read(self):
        row = ledger(simple_position())["rows"][0]
        assert row["scaled"]["cmd"].startswith(
            f'cast call {A_WETH} "scaledBalanceOf(address)(uint256)"'
        )
        assert "--block 999" in row["scaled"]["cmd"] and row["scaled"]["cmd"].endswith(
            "--rpc-url $RPC_URL"
        )
        assert (
            f'cast call {POOL} "getReserveNormalizedIncome(address)(uint256)" {WETH} --block 1000'
            in row["index"]["cmd"]
        )
        assert "--block 999" in row["price"]["prev_cmd"] and ORACLE in row["price"]["prev_cmd"]

    def test_price_change_is_flagged_only_when_the_prices_differ(self):
        pos = simple_position()
        weth_price = pos.reserve(WETH).price
        prev = {WETH.lower(): weth_price * 101 // 100, USDC.lower(): pos.reserve(USDC).price}
        rows = {r["symbol"]: r for r in ledger(pos, prev)["rows"]}
        assert (
            rows["WETH"]["price"]["changed"] is True and rows["USDC"]["price"]["changed"] is False
        )

    def test_missing_previous_price_is_unknown_not_false(self):
        rows = ledger(simple_position(), {WETH.lower(): None, USDC.lower(): None})["rows"]
        assert all(r["price"]["changed"] is None and r["price"]["prev_raw"] is None for r in rows)

    def test_a_reserve_that_is_both_collateral_and_debt_gets_two_rows(self):
        pos = simple_position()
        both = replace(pos.reserve(USDC), used_as_collateral=True, scaled_a_token_balance=5 * 10**6)
        pos = replace(pos, reserves=(pos.reserve(WETH), both))
        assert [r["role"] for r in ledger(pos)["rows"] if r["symbol"] == "USDC"] == [
            "collateral",
            "debt",
        ]

    def test_the_whole_view_is_valid_json(self):
        json.dumps(ledger(simple_position()), allow_nan=False)


class TestTransfers:
    def moved(self, event, pos, *, value_off=0, drop=()):
        w = explain(pos, event).waterfall
        all_t = [
            Transfer(
                event.debt_asset,
                event.liquidator,
                "0x" + "99" * 20,
                event.debt_to_cover + value_off,
            ),
            Transfer(
                event.collateral_asset,
                "0x" + "88" * 20,
                event.liquidator,
                event.liquidated_collateral_amount,
            ),
            Transfer(A_WETH, event.user, "0x" + "77" * 20, w.protocol_fee),
        ]
        keep = [t for i, t in enumerate(all_t) if i not in drop]
        return evidence.transfers_view(keep, event, w.protocol_fee, A_WETH, pos), w

    def test_every_leg_matches_when_the_chain_agrees(self):
        pos, event, _ = case()
        view, _ = self.moved(event, pos)
        assert [t["role"] for t in view] == [
            "debt_paid",
            "collateral_to_liquidator",
            "protocol_fee",
        ]
        assert all(t["equal"] and t["found"] for t in view)

    def test_a_different_amount_on_chain_is_shown_not_hidden(self):
        pos, event, _ = case()
        view, _ = self.moved(event, pos, value_off=1)
        leg = view[0]
        assert leg["found"] and not leg["equal"]
        assert int(leg["found_raw"]) - int(leg["expected_raw"]) == 1

    def test_a_missing_transfer_is_reported_as_not_found(self):
        pos, event, _ = case()
        view, _ = self.moved(event, pos, drop=(1,))
        assert not view[1]["found"] and view[1]["found_raw"] is None

    def test_receiving_a_token_removes_the_underlying_transfer_leg(self):
        pos, event, _ = case()
        event = replace(event, receive_a_token=True)
        view, _ = self.moved(event, pos)
        assert "collateral_to_liquidator" not in [t["role"] for t in view]


class TestSelfCheck:
    def test_equal_and_unequal(self):
        ok = evidence.selfcheck_view(10**18, 10**18, 99, POOL, "0xU")
        bad = evidence.selfcheck_view(10**18, 10**18 + 1, 99, POOL, "0xU")
        assert ok["equal"] is True and bad["equal"] is False
        assert "--block 99" in ok["cmd"] and "getUserAccountData" in ok["cmd"]

    def test_unavailable_carries_the_reason(self):
        v = evidence.selfcheck_view(10**18, None, 99, POOL, "0xU", "eMode custom price source")
        assert v["available"] is False and "eMode" in v["reason"]


class TestRule:
    def rule(self, pos):
        pos, event, ex = case(pos)
        return evidence.rule_view(pos, event, ex)

    def test_the_liquidator_repaid_the_most_the_rule_allowed(self):
        r = self.rule(simple_position())  # HF 0.97, both sides above $2,000: the 50% regime
        assert r["regime"] == "50%" and r["reason"] == "half"
        assert r["actual_share_of_max"] == pytest.approx(1.0, abs=1e-6)
        assert r["minimum"] < r["actual"] <= r["max_allowed"] * (1 + 1e-9)

    def test_deep_distress_allows_the_whole_debt(self):
        r = self.rule(simple_position(eth_price=1_200.0))  # HF below 0.95
        assert r["regime"] == "100%" and r["reason"] == "full_low_hf"
        assert r["inputs"]["hf_above_095"] is False

    def test_small_positions_are_fully_liquidatable(self):
        # $1,900 of collateral and $1,600 of debt: HF 0.98 (above 0.95) but under the $2,000 floor
        r = self.rule(simple_position(collateral_eth=0.95, eth_price=2_000.0, debt_usdc=1_600.0))
        assert (
            r["inputs"]["hf_above_095"] is True and r["inputs"]["collateral_at_least_2000"] is False
        )
        assert r["regime"] == "100%" and r["reason"] == "full_small"

    def test_exactly_2000_dollars_counts_as_at_least_2000(self):
        # The rule says "at least": a reserve worth exactly $2,000 is not the small case.
        r = self.rule(simple_position(collateral_eth=1.0, eth_price=2_000.0, debt_usdc=1_800.0))
        assert r["inputs"]["reserve_collateral_usd"] == pytest.approx(2_000.0)
        assert r["inputs"]["collateral_at_least_2000"] is True

    def test_share_of_max_is_actual_over_max(self):
        pos, event, ex = case()
        half = replace(ex, waterfall=replace(ex.waterfall, debt_repaid=ex.waterfall.debt_repaid // 2))
        r = evidence.rule_view(pos, event, half)
        assert r["actual_share_of_max"] == pytest.approx(0.5, abs=1e-3)

    def test_the_inputs_explain_the_regime(self):
        i = self.rule(simple_position())["inputs"]
        assert i["collateral_at_least_2000"] and i["debt_at_least_2000"] and i["hf_above_095"]


class TestParties:
    def test_gas_is_netted_only_when_the_tx_holds_a_single_liquidation(self):
        pos, event, ex = case()
        one = evidence.gas_view(900_000, 300_000_000, 2_000 * 10**8, 1)
        many = evidence.gas_view(900_000, 300_000_000, 2_000 * 10**8, 3)
        a, b = (
            evidence.parties_view(pos, event, ex, one),
            evidence.parties_view(pos, event, ex, many),
        )
        assert a["liquidator"]["net_after_gas_usd"] == pytest.approx(
            a["liquidator"]["gross_bonus_usd"] - one["cost_usd"]
        )
        assert b["liquidator"]["net_after_gas_usd"] is None
        assert "flash loan" in a["liquidator"]["note"]

    def test_gas_cost_arithmetic(self):
        g = evidence.gas_view(1_000_000, 10**9, 2_000 * 10**8, 1)  # 0.001 ETH at $2,000
        assert g["cost_eth"] == pytest.approx(0.001) and g["cost_usd"] == pytest.approx(2.0)
        assert evidence.gas_view(None, 1, 1, 1) == {"available": False}

    def test_borrower_bonus_equals_the_two_shares_that_split_it(self):
        pos, event, ex = case()
        p = evidence.parties_view(pos, event, ex, {"available": False})
        w = ex.waterfall
        assert p["borrower"]["bonus_lost_usd"] == pytest.approx(
            (w.protocol_fee_base + w.liquidator_bonus_base) / 1e8
        )
        assert p["protocol"]["bad_debt"] is False and p["protocol"]["collateral_ratio"] > 1

    def test_bad_debt_is_reported_for_the_protocol(self):
        pos = simple_position(
            collateral_eth=1.0, eth_price=2_000.0
        )  # far more debt than collateral
        pos, event, ex = case(pos)
        assert (
            evidence.parties_view(pos, event, ex, {"available": False})["protocol"]["bad_debt"]
            is True
        )


class TestLimits:
    def build(self, *, engine_hf=10**18, chain_hf=10**18, drop_transfer=False, event_kw=None):
        pos, event, ex = case()
        event = replace(event, **(event_kw or {}))
        transfers = (
            []
            if drop_transfer
            else [
                Transfer(event.debt_asset, event.liquidator, "0x" + "99" * 20, event.debt_to_cover)
            ]
        )
        return evidence.build_evidence(
            event=event, pre=pos, ex=ex, registry=REGISTRY,
            prices_prev={r.asset.lower(): r.price for r in pos.reserves},
            chain_hf=chain_hf, engine_hf_prev=engine_hf, selfcheck_reason="",
            transfers=transfers, gas_used=900_000, gas_price=10**9, eth_price_raw=2_000 * 10**8,
            events_in_tx=1, pool=POOL, oracle=ORACLE, data_provider=PROVIDER,
        )  # fmt: skip

    def test_the_whole_bundle_is_valid_json(self):
        json.dumps(self.build(), allow_nan=False)

    def test_a_disagreeing_self_check_warns_loudly(self):
        text = " ".join(self.build(engine_hf=10**18 + 1)["limits"])
        assert "KHÔNG trùng" in text

    def test_a_mismatched_transfer_is_listed_as_a_limit(self):
        text = " ".join(self.build(drop_transfer=True)["limits"])
        assert "không khớp" in text

    def test_the_standing_caveats_are_always_present(self):
        text = " ".join(self.build()["limits"])
        assert "đưa hệ số về đúng 1,0" in text and "không phải con số có sẵn trên chain" in text

    def test_commands_point_at_the_event(self):
        cmds = {c["id"]: c for c in self.build(event_kw={"block": 1_000})["commands"]}
        assert "getUserAccountData" in cmds["hf"]["cmd"] and "--block 999" in cmds["hf"]["cmd"]
        assert cmds["receipt"]["cmd"].startswith("cast receipt 0x")
        assert "debug_traceTransaction" in cmds["trace"]["cmd"] and ORACLE in cmds["trace"]["why"]

    def test_sources_are_quoted_with_the_date_they_were_checked(self):
        src = self.build()["sources"]
        assert src["checked_on"] == "2026-10-19" and len(src["items"]) == 3
        assert all(i["url"].startswith("https://") and i["quotes"] for i in src["items"])
        blog = next(i for i in src["items"] if i["id"] == "aave-labs-blog")
        assert (
            "The fixed close factor means that borrowers are often over-liquidated."
            in blog["quotes"]
        )


def test_v3_helpers_the_module_relies_on_still_exist():
    assert (
        v3.MIN_BASE_MAX_CLOSE_FACTOR_THRESHOLD == 2000 * 10**8
        and v3.CLOSE_FACTOR_HF_THRESHOLD == 95 * 10**16
    )


class TestV4Evidence:
    """The spoke's own numbers next to ours, and the commands to read them again."""

    SPOKE = "0x" + "d1" * 20
    ORACLE = "0x" + "d2" * 20

    def pos(self, *, tamper=False):
        from liqex.engine.v4_account import account
        from tests.test_v4_account import position, usdc_debt, weth

        p = position(weth(), usdc_debt())
        chain = account(p)
        if tamper:
            chain = replace(chain, health_factor=chain.health_factor + 1)
        return replace(p, chain=chain, block=500)

    def test_matching_numbers_are_marked_equal_and_are_strings(self):
        v = evidence.v4_position_evidence(self.pos(), self.SPOKE, self.ORACLE)
        assert all(c["equal"] for c in v["compare"])
        assert all(
            isinstance(c["chain_raw"], str) and isinstance(c["local_raw"], str)
            for c in v["compare"]
        )
        json.dumps(v, allow_nan=False)

    def test_a_one_unit_difference_is_not_hidden(self):
        v = evidence.v4_position_evidence(self.pos(tamper=True), self.SPOKE, self.ORACLE)
        hf = v["compare"][0]
        assert hf["equal"] is False and int(hf["chain_raw"]) - int(hf["local_raw"]) == 1

    def test_no_snapshot_means_nothing_to_compare(self):
        from tests.test_v4_account import position, usdc_debt, weth

        v = evidence.v4_position_evidence(position(weth(), usdc_debt()), self.SPOKE, self.ORACLE)
        assert v["compare"] is None

    def test_commands_read_the_same_block_from_the_right_contracts(self):
        v = evidence.v4_position_evidence(self.pos(), self.SPOKE, self.ORACLE)
        cmds = {c["id"]: c["cmd"] for c in v["commands"]}
        assert (
            cmds["account"].startswith(f"cast call {self.SPOKE} ")
            and "--block 500" in cmds["account"]
        )
        assert "getUserAccountData(address)" in cmds["account"]
        assert any(
            k.startswith("position-") and "getUserPosition(uint256,address)" in c
            for k, c in cmds.items()
        )
        price = next(c for k, c in cmds.items() if k.startswith("price-"))
        assert price.startswith(f"cast call {self.ORACLE} ") and "getReservePrice(uint256)" in price

    def test_only_reserves_with_a_balance_are_listed(self):
        from dataclasses import replace as rep

        from tests.test_v4_account import usdc_debt, weth

        empty = rep(weth(rid=2, amount=0), supplied_shares=0, collateral_assets=0)
        p = rep(self.pos(), holdings=(weth(rid=0), empty, usdc_debt()))
        v = evidence.v4_position_evidence(p, self.SPOKE, self.ORACLE)
        assert {h["reserve_id"] for h in v["holdings"]} == {0, 1}
