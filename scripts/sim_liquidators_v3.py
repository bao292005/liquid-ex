"""Ước lượng tham số liquidator v3 (prereg-montecarlo-v3 §3a–b, R1) – KHÔNG mô phỏng, chỉ oct2025.

Quy tắc áp máy móc (định nghĩa chính xác ghi cả vào JSON đầu ra):
- Nửa R1: ``keccak256(20 byte thô của địa chỉ user)``, lấy byte cuối của digest; bit thấp nhất = 0 → nửa A, 1 → B.
  MỌI ước lượng §3 (gộp cụm, xếp hạng, d, R, I, θ, c) chỉ dùng vụ của nửa A; nửa B chỉ báo cáo (§3d).
- Ghép ``sim_liq_q1_events.csv`` với cohort theo (tx, log_index); thiếu khớp > 1% (bất kỳ phía nào) → dừng.
- Định danh = ``tx.to``. Gộp cụm: đồ thị hai phía bot (tx.to) – EOA (tx.from) dựng từ các tx thanh lý của nửa A;
  mỗi thành phần liên thông = một cụm (một EOA gọi nhiều bot → các bot đó cùng cụm, bắc cầu).
- Xếp cụm theo số vụ nửa A giảm dần (đồng hạng: địa chỉ bot đại diện nhỏ hơn); lấy loại riêng lần lượt tới khi tích
  luỹ ≥ 80% số vụ nửa A hoặc đủ 8 loại; mọi cụm còn lại gộp thành "đuôi" (tham số tính trên vụ gộp của đuôi).

    uv run python scripts/sim_liquidators_v3.py [--out data/sim_liquidators_oct2025.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from eth_utils import keccak

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

DATA = ROOT / "data"
ERA = "oct2025"
SHARE_TARGET = 0.80
MAX_TYPES = 8
SWAP_KHO_BELOW = 0.50
MAX_MISMATCH = 0.01
TAIL = "duoi"
SWAP_COLS = ("n_swap_univ3", "n_swap_univ2", "n_swap_univ4", "n_swap_balancer", "n_swap_curve")
FLASH_COLS = ("n_flash_aave", "n_flash_balancer", "n_flash_morpho", "n_flash_univ3")


# ---------------------------------------------------------------------------- quy tắc thuần (có test)
def half_of(user: str) -> str:
    """Nửa R1 của một địa chỉ: bit thấp nhất của byte cuối keccak256(20 byte địa chỉ)."""
    raw = bytes.fromhex(user.lower().removeprefix("0x"))
    if len(raw) != 20:
        raise ValueError(f"địa chỉ không hợp lệ: {user!r}")
    return "A" if keccak(raw)[-1] & 1 == 0 else "B"


def clusters(pairs) -> list[dict]:
    """Thành phần liên thông của đồ thị bot–EOA từ các cặp (tx.to, tx.from).

    Trả list {"bots": [...], "eoas": [...]} (sắp xếp), mỗi bot thuộc đúng một cụm.
    """
    par: dict[str, str] = {}

    def find(x: str) -> str:
        par.setdefault(x, x)
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    for bot, eoa in pairs:
        a, b = find("t" + bot.lower()), find("f" + eoa.lower())
        if a != b:
            par[max(a, b)] = min(a, b)
    groups: dict[str, set[str]] = defaultdict(set)
    for x in list(par):
        groups[find(x)].add(x)
    out = [{"bots": sorted(x[1:] for x in g if x[0] == "t"), "eoas": sorted(x[1:] for x in g if x[0] == "f")}
           for g in groups.values()]  # fmt: skip
    return sorted(out, key=lambda c: c["bots"][0])


def pick_types(counts: list[tuple[str, int]], share: float = SHARE_TARGET, max_types: int = MAX_TYPES) -> list[str]:
    """Tên cụm thành loại riêng: xếp (số vụ giảm, tên tăng), lấy tới khi tích luỹ ≥ share·tổng hoặc đủ max_types."""
    total = sum(n for _, n in counts)
    chosen, acc = [], 0
    for name, n in sorted(counts, key=lambda x: (-x[1], x[0])):
        if len(chosen) >= max_types or acc >= share * total:
            break
        chosen.append(name)
        acc += n
    return chosen


def route(swap_flags) -> str:
    """KHO nếu < 50% tx của loại có swap trong tx, ngược lại DEX."""
    f = np.asarray(swap_flags, dtype=bool)
    return "KHO" if f.mean() < SWAP_KHO_BELOW else "DEX"


def mode_min(values) -> int:
    """Giá trị thường gặp nhất (đồng hạng: nhỏ hơn)."""
    c = Counter(int(v) for v in values)
    return min(c, key=lambda v: (-c[v], v))


# ---------------------------------------------------------------------------- nạp + ghép
def load_events() -> tuple[pd.DataFrame, dict]:
    """q1 ghép cohort theo (tx, log_index). Cột thêm: half, repaid_usd, bonus_usd, swap, flash."""
    q1 = pd.read_csv(DATA / "sim_liq_q1_events.csv")
    for c in ("transaction_hash", "user", "from_address", "to_address", "liquidator"):
        q1[c] = q1[c].str.lower()
    coh = pd.DataFrame([json.loads(x) for x in (DATA / "cohort_cascade_oct2025_final.jsonl").open()])
    coh["tx"] = coh["tx"].str.lower()
    m = q1.merge(coh[["tx", "log_index", "user", "block", "v3_debt_repaid_base", "v3_seized_base"]],
                 left_on=["transaction_hash", "log_index"], right_on=["tx", "log_index"], how="outer",
                 suffixes=("", "_coh"), indicator=True)  # fmt: skip
    rep = {"q1": len(q1), "cohort": len(coh), "matched": int((m["_merge"] == "both").sum()),
           "q1_only": int((m["_merge"] == "left_only").sum()), "cohort_only": int((m["_merge"] == "right_only").sum())}
    both = m[m["_merge"] == "both"].copy()
    rep["user_or_block_disagree"] = int(((both.user != both.user_coh) | (both.block_number != both.block)).sum())
    miss = max(rep["q1_only"] / max(len(q1), 1), rep["cohort_only"] / max(len(coh), 1))
    rep["mismatch_frac"] = miss
    if miss > MAX_MISMATCH or rep["user_or_block_disagree"]:
        raise SystemExit(f"Ghép q1–cohort thiếu khớp {miss:.2%} / lệch user-block {rep['user_or_block_disagree']}; dừng.")
    ev = both.drop(columns=["_merge", "tx", "user_coh", "block"]).reset_index(drop=True)
    ev["half"] = [half_of(u) for u in ev.user]
    ev["repaid_usd"] = ev.v3_debt_repaid_base / 1e8
    ev["bonus_usd"] = (ev.v3_seized_base - ev.v3_debt_repaid_base) / 1e8
    ev["swap"] = ev[list(SWAP_COLS)].sum(axis=1) > 0
    ev["flash"] = ev[list(FLASH_COLS)].sum(axis=1) > 0
    return ev.sort_values(["block_number", "transaction_index", "log_index"]).reset_index(drop=True), rep


def assign_types(ev: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    """Cụm + loại từ nửa A; gán cột ``type`` cho mọi vụ (B: theo bot, rồi EOA của cụm A, còn lại → đuôi)."""
    a = ev[ev.half == "A"]
    cl = clusters(zip(a.to_address, a.from_address))
    n_by_bot = a.to_address.value_counts()
    for c in cl:
        c["n_A"] = int(sum(n_by_bot.get(b, 0) for b in c["bots"]))
        c["name"] = min(c["bots"], key=lambda b: (-n_by_bot.get(b, 0), b))
    chosen = pick_types([(c["name"], c["n_A"]) for c in cl])
    bot2t, eoa2t = {}, {}
    for c in cl:
        t = c["name"] if c["name"] in chosen else TAIL
        c["type"] = t
        bot2t.update(dict.fromkeys(c["bots"], t))
        eoa2t.update(dict.fromkeys(c["eoas"], t))
    ev = ev.copy()
    ev["type"] = [bot2t.get(b) or eoa2t.get(f) or TAIL for b, f in zip(ev.to_address, ev.from_address)]
    ev["type_via"] = ["bot" if b in bot2t else ("eoa" if f in eoa2t else "moi")
                      for b, f in zip(ev.to_address, ev.from_address)]  # fmt: skip
    return ev, sorted(cl, key=lambda c: (-c["n_A"], c["name"]))


# ---------------------------------------------------------------------------- đường giá sự kiện, d_j
def first_under_blocks() -> tuple[dict[str, int], np.ndarray, dict]:
    """{user: block E đầu tiên có HF < 1} với vị thế snapshot ĐÓNG BĂNG trên đường giá sự kiện (giá cuối block e).

    Trả kèm E và giá WETH USD tại từng e (để quy đổi phí ưu tiên).
    """
    import sim_gate as g1
    import sim_gate_v2 as g2

    from liqex.sim import fast_v3 as fv
    from liqex.sim import run_path as rp
    from liqex.sim.snapshot import load_snapshot

    path, E = g2.event_path(ERA)
    positions = load_snapshot(g1.snapshot_path(ERA))
    batch, price0 = fv.from_positions(positions)
    ratios = rp.path_ratios(path, batch.assets)
    users = [p.user.lower() for p in positions]
    first = np.full(len(users), -1, dtype=np.int64)
    for t, blk in enumerate(E):
        hf = fv.health_factor(batch, price0 * ratios[t])
        first[(hf < 1.0) & (first < 0)] = int(blk)
    z = np.load(DATA / f"sim_event_path_{ERA}.npz", allow_pickle=False)
    j = [str(s) for s in z["symbols"]].index("WETH")
    assert (z["blocks"].astype(np.int64) == E).all()
    weth = z["prices"][:, j].astype(float) / 1e8
    out = {u: int(b) for u, b in zip(users, first) if b >= 0}
    info = {"n_snapshot_users": len(users), "n_ever_under_1": len(out), "n_event_blocks": len(E),
            "snapshot_users": users}  # fmt: skip
    return out, (E, weth), info


def price_at(E: np.ndarray, series: np.ndarray, block: int) -> float:
    """Giá tại block = giá sự kiện cuối ≤ block (như run_path_v2)."""
    return float(series[max(int(np.searchsorted(E, block, side="right")) - 1, 0)])


def first_liquidations(ev: pd.DataFrame) -> pd.DataFrame:
    """Lần thanh lý ĐẦU của mỗi user (block, transaction_index, log_index nhỏ nhất)."""
    return ev.sort_values(["block_number", "transaction_index", "log_index"]).groupby("user", as_index=False).first()


def delays(ev: pd.DataFrame, first_under: dict[str, int], oracle: pd.DataFrame) -> pd.DataFrame:
    """Mỗi user: d = block thanh lý đầu − block đầu HF<1 (đóng băng). Cột ``status``:
    ok | no_snapshot_or_never_under (user không có HF<1 trên đường) | liq_before_under (thanh lý trước block đó).
    d = 0 thì ``after_oracle`` = có log oracle (q3) cùng block ở transaction_index nhỏ hơn tx thanh lý.
    """
    f = first_liquidations(ev).copy()
    fu = f.user.map(first_under)
    f["first_under"] = fu
    f["d"] = f.block_number - fu
    f["status"] = np.where(fu.isna(), "no_snapshot_or_never_under", np.where(f.d < 0, "liq_before_under", "ok"))
    omin = oracle.groupby("block_number").transaction_index.min()
    f["after_oracle"] = [bool(b in omin.index and omin[b] < ti) if d == 0 else None
                         for b, ti, d in zip(f.block_number, f.transaction_index, f.d)]  # fmt: skip
    return f


# ---------------------------------------------------------------------------- tham số theo loại
def tx_table(ev: pd.DataFrame, E: np.ndarray, weth: np.ndarray) -> pd.DataFrame:
    """Một dòng / tx (mọi vụ trong tx, cả hai nửa): phí ưu tiên + coinbase USD, G thật USD, Σ bonus USD."""
    g = ev.groupby("transaction_hash")
    t = g.agg(block=("block_number", "first"), prio=("priority_fee_wei", "first"), cb=("coinbase_wei", "first"),
              base=("base_fee_per_gas", "first"), gas=("receipt_gas_used", "first"), swap=("swap", "first"),
              flash=("flash", "first"), bonus_tx=("bonus_usd", "sum"))  # fmt: skip
    px = np.array([price_at(E, weth, int(b)) for b in t.block])
    t["fee_usd"] = (t.prio.astype(float) + t.cb.astype(float)) / 1e18 * px
    t["G_usd"] = t.base.astype(float) * t.gas.astype(float) / 1e18 * px
    t["theta"] = t.fee_usd / t.bonus_tx
    return t


def type_params(ev_a: pd.DataFrame, tx: pd.DataFrame, dl: pd.DataFrame, t: str) -> dict:
    """(d, R, I, θ) + đo thêm §3c cho loại t, CHỈ từ vụ nửa A của loại."""
    e = ev_a[ev_a.type == t]
    txs = tx.loc[e.transaction_hash.unique()]
    r = route(txs.swap)
    per_block = e.groupby("block_number").repaid_usd.sum()
    ok = dl[(dl.type == t) & (dl.status == "ok")]
    theta_ev = e.transaction_hash.map(tx.theta)
    return {
        "type": t, "n_events_A": len(e), "n_tx_A": len(txs), "n_users_A": int(e.user.nunique()),
        "d": None if ok.empty else float(np.median(ok.d)), "d_n_users": len(ok),
        "R": r, "swap_tx_share": float(txs.swap.mean()),
        "I_usd": float(per_block.max()) if r == "KHO" else None, "max_block_repaid_usd": float(per_block.max()),
        "theta": float(np.median(theta_ev)), "theta_n_events": int(theta_ev.notna().sum()),
        "extra_3c": {"G_usd_median_tx": float(txs.G_usd.median()), "G_usd_sum": float(txs.G_usd.sum()),
                     "flash_tx_share": float(txs.flash.mean()), "fee_usd_sum": float(txs.fee_usd.sum()),
                     "repaid_usd_sum": float(e.repaid_usd.sum()), "bonus_usd_sum": float(e.bonus_usd.sum())},
    }  # fmt: skip


def reverts(bots_by_type: dict[str, list[str]]) -> dict:
    """§3c: tx tới bot trong q2 (mọi block cửa sổ, KHÔNG chia nửa được – cận dưới, chỉ báo cáo)."""
    q2 = pd.read_csv(DATA / "sim_liq_q2_bots.csv", usecols=["bot", "block_number", "n_tx", "n_reverted", "n_with_liq"])
    q2["bot"] = q2.bot.str.lower()
    out = {}
    for t, bots in bots_by_type.items():
        s = q2[q2.bot.isin(bots)]
        out[t] = {"n_bots_in_q2": int(s.bot.nunique()), "n_tx": int(s.n_tx.sum()), "n_reverted": int(s.n_reverted.sum()),
                  "n_with_liq": int(s.n_with_liq.sum())}  # fmt: skip
    return out


def describe_half(ev_h: pd.DataFrame, types: list[str]) -> dict:
    """§3d mô tả một nửa: thị phần số vụ theo loại, vụ lặp cùng block, (user, tx) nhiều vụ."""
    n = len(ev_h)
    share = {t: {"n": int((ev_h.type == t).sum()), "share": float((ev_h.type == t).mean())} for t in types}
    ub = ev_h.groupby(["user", "block_number"])
    sz, ntx = ub.size(), ub.transaction_hash.nunique()
    ut = ev_h.groupby(["user", "transaction_hash"]).size()
    return {"n_events": n, "n_users": int(ev_h.user.nunique()), "n_tx": int(ev_h.transaction_hash.nunique()),
            "share_by_type": share, "user_block_pairs_ge2": int((sz >= 2).sum()),
            "repeat_events_same_block": int((sz - 1).clip(lower=0).sum()),
            "repeat_rate_same_block": float((sz - 1).clip(lower=0).sum() / n) if n else 0.0,
            "user_block_pairs_ge2_distinct_tx": int((ntx >= 2).sum()), "user_tx_pairs_ge2": int((ut >= 2).sum()),
            "n_types_multi_in_block": int((ub.type.nunique() >= 2).sum())}  # fmt: skip


DEFINITIONS = {
    "half": "keccak256(20 byte thô địa chỉ user, chữ thường) → byte cuối digest; bit thấp nhất 0 = A, 1 = B",
    "match": "q1 ⋈ cohort theo (tx, log_index), outer; dừng nếu tỷ lệ thiếu khớp một phía > 1% hoặc lệch user/block",
    "identity": "liquidator = tx.to (chữ thường)",
    "cluster": "thành phần liên thông đồ thị hai phía bot(tx.to)–EOA(tx.from) trên tx thanh lý nửa A; tên = bot nhiều "
               "vụ A nhất (đồng hạng: địa chỉ nhỏ)",
    "types": "xếp cụm (số vụ A giảm, tên tăng); thêm loại riêng khi tích luỹ < 80% tổng vụ A và < 8 loại; còn lại = duoi",
    "type_B": "vụ nửa B: loại của cụm chứa tx.to; không có → cụm chứa tx.from; không có → duoi",
    "d": "trung vị trên user nửa A có status ok của (block thanh lý ĐẦU của user − block E đầu tiên có HF<1 với vị thế "
         "snapshot đóng băng, giá cuối block e của sim_event_path_oct2025.npz); loại = loại của tx thanh lý đầu; bỏ user "
         "không có trong snapshot/không bao giờ HF<1 và user thanh lý TRƯỚC block HF<1 (đếm riêng); d=0 kiểm q3: có log "
         "oracle cùng block ở transaction_index nhỏ hơn (chỉ báo cáo, d vẫn = 0)",
    "R": "KHO nếu tỷ lệ tx (của loại, có ≥1 vụ nửa A) có swap (Σ n_swap_univ2/v3/v4/balancer/curve > 0) < 0.5, còn lại DEX",
    "I": "KHO: max theo block của Σ nợ trả USD (cohort v3_debt_repaid_base/1e8) các vụ nửa A của loại; DEX: ∞ (null)",
    "theta": "trung vị trên vụ nửa A của θ_tx = (priority_fee_wei + coinbase_wei)/1e18 × giá WETH sự kiện cuối ≤ block "
             "/ Σ bonus gộp mọi vụ trong tx ((v3_seized_base − v3_debt_repaid_base)/1e8)",
    "c": "mode số vụ / (user, tx) trên nửa A (đồng hạng: nhỏ hơn)",
    "G_real": "base_fee_per_gas × receipt_gas_used /1e18 × giá WETH (chỉ báo cáo)",
}


def build() -> dict:
    ev, match = load_events()
    ev, cl = assign_types(ev)
    fu, (E, weth), info = first_under_blocks()
    oracle = pd.read_csv(DATA / "sim_liq_q3_oracle_pos.csv")
    ev_a, ev_b = ev[ev.half == "A"], ev[ev.half == "B"]
    tx = tx_table(ev, E, weth)
    dl = delays(ev_a, fu, oracle)
    types = [c["name"] for c in cl if c["type"] != TAIL] + [TAIL]
    rows = [type_params(ev_a, tx, dl, t) for t in types]
    bots = {t: [b for c in cl if c["type"] == t for b in c["bots"]] for t in types}
    c = mode_min(ev_a.groupby(["user", "transaction_hash"]).size())
    d0 = dl[(dl.status == "ok") & (dl.d == 0)]
    users = sorted(set(ev.user) | set(info.pop("snapshot_users")))
    return {
        "prereg": "docs/prereg-montecarlo-v3.md (79c2475) §3a–b, R1", "era": ERA, "definitions": DEFINITIONS,
        "constants": {"share_target": SHARE_TARGET, "max_types": MAX_TYPES, "swap_kho_below": SWAP_KHO_BELOW},
        "match": match, "path_info": info, "M": len(types), "c": c, "types": rows,
        "clusters": [{k: v for k, v in x.items()} for x in cl],
        "delay_status_A": dl.status.value_counts().to_dict(),
        "d0_after_oracle_A": {"after": int((d0.after_oracle == True).sum()),
                              "not_after": int((d0.after_oracle == False).sum())},
        "extra_3c_reverts_q2": reverts(bots), "x_over_X": "không đo (cần nợ trước lệnh – replay_actual; ngoài phạm vi)",
        "describe_3d": {"B": describe_half(ev_b, types), "A_ref": describe_half(ev_a, types),
                        "B_type_via": ev_b.type_via.value_counts().to_dict()},
        "users_A": [u for u in users if half_of(u) == "A"], "users_B": [u for u in users if half_of(u) == "B"],
    }  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DATA / f"sim_liquidators_{ERA}.json"))
    args = ap.parse_args()
    res = build()
    Path(args.out).write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float))
    print(f"ghi {args.out}: M={res['M']} c={res['c']} khớp={res['match']['matched']}/{res['match']['q1']}")
    for r in res["types"]:
        i = "∞" if r["I_usd"] is None else f"{r['I_usd']:,.0f}"
        print(f"  {r['type'][:12]:12} nA={r['n_events_A']:4} {r['R']} d={r['d']} I={i} θ={r['theta']:.3f}")


if __name__ == "__main__":
    main()
