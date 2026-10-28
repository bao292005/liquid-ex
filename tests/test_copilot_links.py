"""Liên kết chat → trang: chỉ dựng từ args đã kiểm, path trong danh sách trắng, không lấy URL từ văn bản."""

from __future__ import annotations

from urllib.parse import parse_qs, urlencode

import pytest

from liqex.chain.abi import to_checksum
from liqex.copilot import links
from liqex.copilot.links import build_links

ADDR = "0x" + "ab" * 20
TX = "0x" + "CD" * 32


def ok(name: str, args: dict, **kw) -> dict:
    return {"name": name, "args": args, "ok": True, "ms": 1, "error": None, **kw}


def test_positions_link_opens_simulate_with_checksummed_address() -> None:
    out = build_links([ok("get_positions", {"address": ADDR})])
    assert out == [
        {
            "label": "Mở trong Mô phỏng V4",
            "path": "/simulate",
            "params": {"address": to_checksum(ADDR)},
        }
    ]


@pytest.mark.parametrize(
    "tool", ["get_positions", "liquidation_distance", "rescue_options", "simulate_price_change"]
)
def test_every_v4_tool_maps_to_simulate_with_spoke(tool: str) -> None:
    out = build_links([ok(tool, {"address": ADDR, "spoke": "Main", "moves": [{"pct": -5}]})])
    assert len(out) == 1 and out[0]["path"] == "/simulate"
    assert out[0]["params"] == {"address": to_checksum(ADDR), "spoke": "Main"}


def test_only_params_the_page_reads_today() -> None:
    out = build_links(
        [
            ok(
                "simulate_price_change",
                {
                    "address": ADDR,
                    "spoke": "Main",
                    "block": 7,
                    "moves": [{"symbol": "WETH", "pct": -30}],
                    "target_hf": 1.5,
                },
            )
        ]
    )
    assert set(out[0]["params"]) <= {"address", "spoke"}


def test_case_link_has_tx_user_and_log() -> None:
    out = build_links([ok("explain_liquidation", {"tx": TX, "user": ADDR, "log_index": 101})])
    assert out[0]["path"] == "/case"
    assert out[0]["params"] == {"tx": TX.lower(), "user": to_checksum(ADDR), "log": "101"}


def test_case_link_minimal_and_log_zero_kept() -> None:
    assert build_links([ok("explain_liquidation", {"tx": TX})])[0]["params"] == {"tx": TX.lower()}
    assert (
        build_links([ok("explain_liquidation", {"tx": TX, "log_index": 0})])[0]["params"]["log"]
        == "0"
    )


def test_failed_calls_and_other_tools_make_no_link() -> None:
    calls = [
        {
            "name": "get_positions",
            "args": {"address": ADDR},
            "ok": False,
            "ms": 1,
            "error": "no_position",
        },
        ok("get_spoke_params", {"spoke": "Main"}),
        ok("get_research_findings", {"topic": "capo"}),
        ok("not_a_tool", {"address": ADDR}),
    ]
    assert build_links(calls) == []


@pytest.mark.parametrize(
    "args",
    [
        {"address": "0xabc"},
        {"address": ADDR + "00"},
        {"address": "javascript:alert(1)"},
        {"address": 123},
        {"address": None},
        {},
    ],
)
def test_bad_address_gives_no_link(args: dict) -> None:
    assert build_links([ok("get_positions", args)]) == []


def test_unknown_spoke_is_dropped_but_link_survives() -> None:
    out = build_links([ok("liquidation_distance", {"address": ADDR, "spoke": "Evil&x=1"})])
    assert out[0]["params"] == {"address": to_checksum(ADDR)}


def test_bad_tx_user_log_are_dropped() -> None:
    assert build_links([ok("explain_liquidation", {"tx": "0x12"})]) == []
    out = build_links([ok("explain_liquidation", {"tx": TX, "user": "bad", "log_index": -1})])
    assert out[0]["params"] == {"tx": TX.lower()}
    out = build_links([ok("explain_liquidation", {"tx": TX, "log_index": True})])
    assert "log" not in out[0]["params"]


def test_duplicates_are_removed_and_order_kept() -> None:
    calls = [
        ok("get_positions", {"address": ADDR}),
        ok("explain_liquidation", {"tx": TX}),
        ok("get_positions", {"address": ADDR.upper().replace("0X", "0x")}),
    ]
    assert [x["path"] for x in build_links(calls)] == ["/simulate", "/case"]


def test_english_labels_and_unknown_lang_falls_back_to_vietnamese() -> None:
    call = [ok("get_positions", {"address": ADDR})]
    assert build_links(call, "en")[0]["label"] == "Open in V4 Simulator"
    assert build_links(call, "fr")[0]["label"] == "Mở trong Mô phỏng V4"


def test_args_not_a_dict_are_ignored() -> None:
    assert build_links([ok("get_positions", None)]) == []
    assert build_links([ok("get_positions", "0x" + "ab" * 20)]) == []


def test_params_survive_url_encoding_round_trip() -> None:
    out = build_links([ok("explain_liquidation", {"tx": TX, "user": ADDR, "log_index": 3})])[0]
    parsed = parse_qs(urlencode(out["params"]))
    assert {k: v[0] for k, v in parsed.items()} == out["params"]


def test_register_new_path_outside_whitelist_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(
        links.BUILDERS, "xray_tool", lambda a, lang: [{"label": "x", "path": "/xray", "params": {}}]
    )
    assert build_links([ok("xray_tool", {})]) == []
    monkeypatch.setattr(links, "ALLOWED_PATHS", links.ALLOWED_PATHS | {"/xray"})
    assert [x["path"] for x in build_links([ok("xray_tool", {})])] == ["/xray"]


def test_stress_link_has_address_and_scenario() -> None:
    out = build_links(
        [ok("stress_test", {"address": ADDR, "scenario": "oct2025", "compare_spokes": True})]
    )
    assert out == [
        {"label": "Mở trong Stress test", "path": "/stress",
         "params": {"address": to_checksum(ADDR), "scenario": "oct2025"}}
    ]  # fmt: skip
    assert (
        build_links([ok("stress_test", {"address": ADDR, "scenario": "jan2026"})], "en")[0]["label"]
        == "Open in Stress test"
    )


@pytest.mark.parametrize(
    "args",
    [
        {"address": ADDR, "scenario": "evil"},
        {"address": "0x1", "scenario": "oct2025"},
        {"address": ADDR},
        {},
    ],
)
def test_bad_stress_args_make_no_link(args: dict) -> None:
    assert build_links([ok("stress_test", args)]) == []


def test_failed_stress_call_makes_no_link() -> None:
    call = {"name": "stress_test", "args": {"address": ADDR, "scenario": "oct2025"}, "ok": False}
    assert build_links([call]) == []
