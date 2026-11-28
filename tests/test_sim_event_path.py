"""Đường giá theo sự kiện (prereg v2 §3): dữ liệu tự dựng – SVR trễ, đổi nguồn, nhóm C/D."""

import csv

from liqex.sim import event_path as ep

AGG, AGG2 = "0x" + "a1" * 20, "0x" + "b2" * 20


def proxy(agg, answer, addr="0x" + "c3" * 20):
    return {"address": addr, "kind": "chainlink_proxy", "aggregator": agg, "children": {},
            "probes": {"latestAnswer()": answer, "decimals()": 8}}


def rnd(rid, block, answer, ts=None, sec=None, same=False):
    ts = 1_000_000 + 12 * block if ts is None else ts
    return ep.Round(rid, block, ts, answer, f"tx{rid}", 0, ts, sec_block=sec, sec_same_tx=same)


def clock(lo=0, hi=400, missed=()):
    """Block -> ts, slot 12 s; ``missed`` = block mà trước nó có một slot trống."""
    out, t = {}, 1_000_000
    for b in range(lo, hi):
        t += 12 * (1 + (b in missed)) if b > lo else 0
        out[b] = t
    return out


def test_int256_negative():
    assert ep.int256("0x" + "f" * 64) == -1
    assert ep.int256("0x" + "0" * 63 + "5") == 5


def test_svr_primary_visible_after_cutoff_strict():
    ck = ep.Clock(clock())
    r = rnd(1, 100, 5, ts=clock()[100])
    assert ep.visible_block(r, True, ck, ep.SvrRule(60)) == (106, False)  # +72 s > 60
    assert ep.visible_block(r, True, ck, ep.SvrRule(60, strict=False)) == (105, False)  # +60 s ≥ 60
    assert ep.visible_block(r, True, ck, ep.SvrRule(None))[0] == 100
    assert ep.visible_block(r, False, ck, ep.SvrRule(60))[0] == 100  # aggregator thường


def test_svr_round_and_secondary_update_visible_early():
    ck = ep.Clock(clock())
    same = rnd(1, 100, 5, ts=clock()[100], sec=100, same=True)
    assert ep.visible_block(same, True, ck, ep.SvrRule(60))[0] == 100
    later = rnd(2, 100, 5, ts=clock()[100], sec=103)
    assert ep.visible_block(later, True, ck, ep.SvrRule(60))[0] == 103


def test_missed_slot_counts_seconds_not_blocks():
    c = clock(missed={103})  # block 103 trễ 24 s
    r = rnd(1, 100, 5, ts=c[100])
    assert ep.visible_block(r, True, ep.Clock(c), ep.SvrRule(60))[0] == 105  # ts(105) − ts(100) = 72


def test_clock_bounds_between_known_blocks():
    ck = ep.Clock({10: 1000, 20: 1132})  # một slot trống trong khoảng
    assert ck.bounds(10) == (1000, 1000)
    assert ck.bounds(15) == (1060, 1072)


def test_answer_steps_higher_round_wins_and_never_goes_back():
    ck = ep.Clock(clock())
    c = clock()
    rounds = [rnd(1, 100, 11, ts=c[100]), rnd(2, 102, 22, ts=c[102], sec=102, same=True)]
    bl, an, _ = ep.answer_steps(rounds, True, ck, ep.SvrRule(60), 10)
    assert (bl, an) == ([102], [22])  # round 1 hiện ở 106 nhưng round 2 lớn hơn đã hiện
    assert ep.value_at(bl, an, 10, 101) == 10


def _ctx(rounds, grid, start=0, dual=()):
    logs = ep.ScenarioLogs("t", rounds={k: v for k, v in rounds.items()}, dual=set(dual), clock=clock())
    return ep.Context(logs, start, ep.SvrRule(60), grid, {AGG: 100, AGG2: 7})


def test_group_a_steps_and_source_switch_to_fixed():
    ctx = _ctx({AGG: [rnd(1, 30, 120), rnd(2, 80, 130)]}, [0, 25, 50, 75, 100])
    info = {"symbol": "X", "group": "A", "group_end": "E", "tree_start": proxy(AGG, 100),
            "tree_end": {"address": "0xfix", "kind": "fixed_or_unknown", "children": {},
                         "probes": {"latestAnswer()": 99}},
            "source_start": "0xold", "source_end": "0xfix"}
    ctx.logs.source_updates = [(60, "0xasset", "0xfix")]
    s = ep.build_asset(ctx, "0xasset", info, None)
    assert s.groups == ["A", "E"]
    assert (s.initial, s.blocks, s.values) == (100, [30, 60], [120, 99])  # round 80 sau đổi nguồn: bỏ
    assert s.at(79) == 99 and s.at(29) == 100


def test_group_c_ratio_from_v1_jump_at_first_grid_point():
    grid = [0, 25, 50]
    base = {"address": "0xbase", "kind": "chainlink_proxy", "aggregator": AGG, "children": {},
            "probes": {"latestAnswer()": 100_000, "decimals()": 8}}
    tree = {"address": "0xad", "kind": "capo_ratio", "children": {"BASE_TO_USD_AGGREGATOR()": base},
            "probes": {"RATIO_DECIMALS()": 18, "getRatio()": 2 * 10**18}}
    ctx = _ctx({AGG: [rnd(1, 10, 200_000)]}, grid)
    ctx.init[AGG] = 100_000
    v1 = [200_000, 400_000, 420_000]  # tỷ giá đổi 2 → 2.1 giữa 25 và 50
    info = {"symbol": "C", "group": "C", "group_end": None, "tree_start": tree, "tree_end": None,
            "source_start": "0xad", "source_end": "0xad"}
    s = ep.build_asset(ctx, "0xc", info, v1)
    assert [s.at(g) for g in grid] == v1
    assert s.at(40) == 400_000  # giữa hai điểm lưới: R cũ
    assert [g for g, _ in s.ratio_jumps] == [50]
    assert s.blocks == [10, 50]
    row = ep.check(s, grid, v1)
    assert (row.mismatched, row.uncovered, row.ratio_jumps_big) == (0, 0, 1)


def test_group_d_interpolates_and_creates_no_event():
    grid = [0, 25, 50]
    tree = {"address": "0xpt", "kind": "pendle", "children": {"ASSET_TO_USD_AGGREGATOR()": proxy(AGG, 100)},
            "probes": {}}
    info = {"symbol": "D", "group": "D", "group_end": None, "tree_start": tree, "tree_end": None,
            "source_start": "0xpt", "source_end": "0xpt"}
    s = ep.build_asset(_ctx({}, grid), "0xd", info, [1000, 1100, 1100])
    assert s.at(10) == 1040 and s.at(25) == 1100 and s.blocks == []
    path = ep.event_path("t", 0, 50, {"0xd": s})
    assert path.blocks == [0]


def test_check_flags_missing_events():
    s = ep.AssetSeries("0xa", "A", ["A"], [30], [120], 100)
    row = ep.check(s, [0, 25, 50, 75], [100, 110, 120, 120])
    assert (row.mismatched, row.changed_points, row.uncovered) == (1, 2, 1)


def test_read_logs_decodes_csv(tmp_path):
    f = tmp_path / "u.csv"
    rid = "0x" + f"{7:064x}"
    rows = [
        {"topic0": ep.ANSWER_UPDATED, "topic1": "0x" + "f" * 64, "topic2": rid,
         "data_head": "0x" + f"{99:064x}", "log_index": 2, "transaction_hash": "0xt"},
        {"topic0": ep.T0_SECONDARY + "0" * 56, "topic1": rid, "topic2": "", "data_head": "0x",
         "log_index": 1, "transaction_hash": "0xt"},
    ]
    with open(f, "w", newline="") as fh:
        w = csv.DictWriter(fh, ["scenario", "address", "block_number", "block_timestamp", "log_index",
                                "transaction_hash", "topic0", "topic1", "topic2", "data_head"])
        w.writeheader()
        for r in rows:
            w.writerow(dict(r, scenario="s", address=AGG.upper(), block_number=5,
                            block_timestamp="2025-10-09 00:00:23+00:00"))
    logs = ep.read_logs("s", f)
    (r,) = logs.rounds[AGG]
    assert (r.rid, r.answer, r.updated_at, r.sec_same_tx) == (7, -1, 99, True)
    assert AGG in logs.dual and logs.clock == {5: 1759968023}
