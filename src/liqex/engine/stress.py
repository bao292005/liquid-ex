"""Stress test: replay the *shape* of a past crash on today's position (plan section 5).

Pure functions, no network. The caller loads a :class:`PricePath` (``ingest.price_path.load``).
At each grid point ``t`` every asset with a path is priced at ``p_now * P_t / P_t0`` (integer
maths on the oracle's raw answers); an asset without a path keeps today's price and is counted
in ``missing_value_pct`` (section 5.3, no proxy). While HF < 1 the position is liquidated by
its own rules (V4 by ``v4_account.liquidate_and_apply``, a V3 sample by ``v3_rules``), at most
``max_liq_per_point`` times; then only the balances carry to the next point, never the shocked
prices (section 5.4).

USD figures are floats for display. ``bonus_usd`` is what the borrower lost beyond the debt
relief (collateral seized minus debt repaid, protocol fee included); ``protocol_fee_usd`` is the
part of it that goes to the treasury, reported separately. Assumptions are in section 5.5.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from liqex.engine import v3_rules as v3
from liqex.engine.math import PERCENTAGE_FACTOR, RAY, WAD, mul_div_up
from liqex.engine.types import PositionState
from liqex.engine.v4_account import (
    NotLiquidatable,
    V4Position,
    account,
    liquidate_and_apply,
    usd,
)
from liqex.engine.v4_liquidation import to_value
from liqex.engine.v4_rules import LIVE_SPOKE_CONFIGS, InfeasibleConfig, V4LiquidationConfig
from liqex.ingest.price_path import PricePath, map_position_assets

MAX_LIQ_PER_POINT = 20
MISSING_WARN_PCT = 20.0
"""Above this share of value without a price path the result may be optimistic (F3)."""


@dataclass
class StressRun:
    rules: str
    """``v4`` or ``v3``."""
    spoke: str
    events: list[dict] = field(default_factory=list)
    hf_series: list[tuple[int, float | None]] = field(default_factory=list)
    """``(block, hf)`` at each grid point before any liquidation; ``None`` when there is no debt."""
    totals: dict = field(default_factory=dict)
    missing_value_pct: float = 0.0
    assets_missing: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    stop_reasons: list[dict] = field(default_factory=list)
    """``{block, reason}`` each time a liquidation was due but could not happen."""
    final: object = None
    """Position left at the end of the path (balances only; prices of the last point)."""


def _hf(raw: int) -> float | None:
    return None if raw >= 2**255 else raw / WAD


def _price_at(p_now: int, path: PricePath, addr: str | None, i: int) -> int:
    """``p_now * P_i / P_0`` in integers; unchanged when the asset has no usable path."""
    a = path.asset(addr) if addr else None
    if a is None or not a.prices or int(a.prices[0]) == 0:
        return p_now
    return p_now * int(a.prices[i]) // int(a.prices[0])


def _totals(events: list[dict], hf_series: list) -> dict:
    hfs = [h for _, h in hf_series if h is not None]
    hfs += [e["hf_after"] for e in events if e["hf_after"] is not None]
    return {
        "n_liquidations": len(events),
        "debt_repaid_usd": sum(e["debt_repaid_usd"] for e in events),
        "bonus_lost_usd": sum(e["bonus_usd"] for e in events),
        "protocol_fee_usd": sum(e["protocol_fee_usd"] for e in events),
        "first_liquidation_block": events[0]["block"] if events else None,
        "min_hf": min(hfs) if hfs else None,
    }


def _finish(run: StressRun, values: Mapping[str, float], path: PricePath) -> StressRun:
    mapping = map_position_assets(values, path)
    run.missing_value_pct = mapping.missing_value_pct
    run.assets_missing = list(mapping.assets_missing)
    if run.missing_value_pct > MISSING_WARN_PCT:
        run.flags.append("missing_value_over_20pct")
    run.totals = _totals(run.events, run.hf_series)
    return run


# --------------------------------------------------------------------------
# V4
# --------------------------------------------------------------------------


def _v4_addresses(pos: V4Position, path: PricePath, underlying: Mapping[int, str] | None):
    """reserve_id -> underlying address. Without ``underlying``, match the path by symbol."""
    if underlying is not None:
        return {h.reserve_id: underlying.get(h.reserve_id) for h in pos.holdings}
    by_symbol = {a.symbol.upper(): addr for addr, a in path.assets.items()}
    return {h.reserve_id: by_symbol.get(h.symbol.upper()) for h in pos.holdings}


def _v4_fee_assets(before: V4Position, after: V4Position, result) -> int:
    """Protocol fee in collateral units, recomputed the way ``calculate_liquidation_amounts`` does."""
    c0 = before.holding(result.collateral_reserve_id)
    c1 = after.holding(result.collateral_reserve_id)
    shares = c0.supplied_shares - c1.supplied_shares
    bonus = result.bonus_bps
    fee = mul_div_up(
        shares, c0.liquidation_fee * (bonus - PERCENTAGE_FACTOR), bonus * PERCENTAGE_FACTOR
    )
    return c0.hub.remove_by_shares(fee) if fee else 0


def _v4_event(block: int, k: int, before: V4Position, after: V4Position, result) -> dict:
    c = before.holding(result.collateral_reserve_id)
    fee = to_value(_v4_fee_assets(before, after, result), c.decimals, c.price)
    return {
        "block": block,
        "k": k,
        "collateral": result.collateral_symbol,
        "debt": result.debt_symbol,
        "debt_repaid_usd": usd(result.debt_value),
        "collateral_seized_usd": usd(result.collateral_value),
        "bonus_usd": usd(result.collateral_value - result.debt_value),
        "protocol_fee_usd": usd(fee),
        "hf_before": _hf(result.health_factor_before),
        "hf_after": None if result.health_factor_after is None else _hf(result.health_factor_after),
        "bad_debt": result.bad_debt,
        "unpaid_usd": usd(result.unpaid_value),
    }


def _v4_values(pos: V4Position, addrs: Mapping[int, str | None]) -> dict[str, float]:
    """Today's USD value per asset (collateral plus debt), keyed by address or ``symbol:X``."""
    out: dict[str, float] = {}
    for h in pos.holdings:
        v = 0
        if h.is_collateral and h.supplied_shares > 0:
            v += to_value(h.collateral_assets, h.decimals, h.price)
        if h.is_borrowing:
            v += to_value(h.debt_ray(), h.decimals, h.price) // RAY
        if v:
            key = addrs.get(h.reserve_id) or f"symbol:{h.symbol}"
            out[key] = out.get(key, 0.0) + usd(v)
    return out


def run_v4(
    position: V4Position,
    path: PricePath,
    *,
    max_liq_per_point: int = MAX_LIQ_PER_POINT,
    underlying: Mapping[int, str] | None = None,
) -> StressRun:
    """Walk ``path`` with a V4 position under its own spoke's rules (section 5.4).

    ``underlying`` maps reserve id to the token address used as key in ``path``; without it the
    path is matched by symbol (flag ``matched_by_symbol``).
    """
    addrs = _v4_addresses(position, path, underlying)
    p_now = {h.reserve_id: h.price for h in position.holdings}
    run = StressRun(rules="v4", spoke=position.spoke)
    if underlying is None:
        run.flags.append("matched_by_symbol")
    premium = position.risk_premium > 0 or any(
        h.premium_shares > 0 or h.premium_offset_ray != 0 for h in position.holdings
    )
    pos = position
    for i, block in enumerate(path.blocks):
        pos = replace(
            pos,
            holdings=tuple(
                replace(h, price=_price_at(p_now[h.reserve_id], path, addrs[h.reserve_id], i))
                for h in pos.holdings
            ),
            chain=None,
        )
        run.hf_series.append((block, _hf(account(pos).health_factor)))
        for k in range(1, max_liq_per_point + 1):
            acct = account(pos)
            if not acct.has_debt or acct.health_factor >= WAD:
                break
            try:
                result, after = liquidate_and_apply(pos)
            except NotLiquidatable as exc:
                run.stop_reasons.append({"block": block, "reason": exc.reason})
                break
            run.events.append(_v4_event(block, k, pos, after, result))
            premium = premium or result.premium_unverified
            pos = after
        else:
            if account(pos).has_debt and account(pos).health_factor < WAD:
                run.stop_reasons.append({"block": block, "reason": "max_liq_per_point"})
    if premium:
        run.flags.append("premium_unverified")
    if any(e["bad_debt"] for e in run.events):
        run.flags.append("bad_debt")
    run.final = pos
    return _finish(run, _v4_values(position, addrs), path)


# --------------------------------------------------------------------------
# V3 sample position (its own rules, through ``v3_rules``; no V4 maths here)
# --------------------------------------------------------------------------


def _base_usd(base: int) -> float:
    return base / 10**8


def _v3_pair(pos: PositionState) -> tuple[str, str] | None:
    """Biggest collateral and biggest debt by value: the pair a liquidator picks (assumption 4)."""
    cols = [
        r
        for r in pos.collaterals
        if v3.a_token_balance(r) > 0 and v3.effective_liquidation_threshold(pos, r) > 0
    ]
    debts = [r for r in pos.debts if v3.variable_debt_balance(r) > 0]
    if not cols or not debts:
        return None
    c = max(cols, key=v3.collateral_in_base)
    d = max(debts, key=v3.debt_in_base)
    return c.asset, d.asset


def _v3_step(pos: PositionState, block: int, k: int) -> tuple[dict, PositionState]:
    """One V3 ``liquidationCall`` with ask = uint256.max; raises ``NotLiquidatable`` if it would not run."""
    pair = _v3_pair(pos)
    if pair is None:
        raise NotLiquidatable("no_pair", "no collateral or no borrowed reserve")
    acct = v3.calculate_account_data(pos)
    out = v3.simulate_liquidation(pos, pair[0], pair[1], v3.MAX_UINT256, acct)
    if out.forced_full_by_dust:
        raise NotLiquidatable("must_not_leave_dust", "; ".join(out.notes))
    if out.debt_to_liquidate == 0:
        raise NotLiquidatable("zero_ask", "nothing to repay")
    c, d = pos.reserve(out.collateral_asset), pos.reserve(out.debt_asset)
    unpaid = v3.written_off_debt_base(pos, out)
    after = v3.apply_liquidation(pos, out)
    hf_after = v3.calculate_account_data(after).health_factor
    repaid = out.debt_to_liquidate * d.price // d.asset_unit
    seized = out.collateral_seized * c.price // c.asset_unit
    event = {
        "block": block,
        "k": k,
        "collateral": c.symbol,
        "debt": d.symbol,
        "debt_repaid_usd": _base_usd(repaid),
        "collateral_seized_usd": _base_usd(seized),
        "bonus_usd": _base_usd(seized - repaid),
        "protocol_fee_usd": _base_usd(out.protocol_fee * c.price // c.asset_unit),
        "hf_before": _hf(acct.health_factor),
        "hf_after": _hf(hf_after),
        "bad_debt": v3.leaves_no_collateral(pos, out) and unpaid > 0,
        "unpaid_usd": _base_usd(unpaid),
        "close_factor_capped": out.close_factor_capped,
    }
    return event, after


def run_v3(
    position_v3: PositionState, path: PricePath, *, max_liq_per_point: int = MAX_LIQ_PER_POINT
) -> StressRun:
    """Same walk as :func:`run_v4` for a sample position under V3 rules (``v3_rules``)."""
    p_now = {r.asset: r.price for r in position_v3.reserves}
    run = StressRun(rules="v3", spoke=position_v3.market)
    pos = position_v3
    for i, block in enumerate(path.blocks):
        pos = replace(
            pos,
            reserves=tuple(
                replace(r, price=_price_at(p_now[r.asset], path, r.asset, i)) for r in pos.reserves
            ),
        )
        run.hf_series.append((block, _hf(v3.calculate_account_data(pos).health_factor)))
        for k in range(1, max_liq_per_point + 1):
            if not v3.is_liquidatable(v3.calculate_account_data(pos)):
                break
            try:
                event, pos = _v3_step(pos, block, k)
            except NotLiquidatable as exc:
                run.stop_reasons.append({"block": block, "reason": exc.reason})
                break
            run.events.append(event)
        else:
            if v3.is_liquidatable(v3.calculate_account_data(pos)):
                run.stop_reasons.append({"block": block, "reason": "max_liq_per_point"})
    if any(e["bad_debt"] for e in run.events):
        run.flags.append("bad_debt")
    run.final = pos
    values: dict[str, float] = {}
    for r in position_v3.reserves:
        v = (v3.collateral_in_base(r) if r.used_as_collateral else 0) + (
            v3.debt_in_base(r) if r.is_borrowed else 0
        )
        if v:
            values[r.asset] = values.get(r.asset, 0.0) + _base_usd(v)
    return _finish(run, values, path)


# --------------------------------------------------------------------------
# "If this wallet sat in spoke X" (assumed, parameters pinned at block 26,170,919)
# --------------------------------------------------------------------------


def with_spoke_config(
    pos: V4Position, cfg: V4LiquidationConfig, collateral_factor_source: str = "own"
) -> V4Position:
    """The wallet's balances under another spoke's liquidation parameters.

    Spoke-wide values (target HF, HF for max bonus, bonus factor) and, for every collateral
    reserve, the max bonus and fee come from ``cfg``. The collateral factor stays the wallet's
    own (``"own"``, so only the liquidation policy changes) or is taken from ``cfg``
    (``"preset"``). Raises :class:`InfeasibleConfig` if a resulting pair is illegal in V4.
    """
    if collateral_factor_source not in ("own", "preset"):
        raise ValueError(f"unknown collateral_factor_source: {collateral_factor_source}")
    holdings = []
    for h in pos.holdings:
        if h.is_collateral and h.collateral_factor > 0:
            cf = h.collateral_factor if collateral_factor_source == "own" else cfg.collateral_factor
            replace(cfg, collateral_factor=cf)  # validates bonus * CF < 100%
            h = replace(
                h,
                collateral_factor=cf,
                max_liquidation_bonus=cfg.max_liquidation_bonus,
                liquidation_fee=cfg.liquidation_fee,
            )
        holdings.append(h)
    return replace(
        pos,
        spoke=cfg.label,
        holdings=tuple(holdings),
        target_health_factor=cfg.target_health_factor,
        health_factor_for_max_bonus=cfg.health_factor_for_max_bonus,
        liquidation_bonus_factor=cfg.liquidation_bonus_factor,
        chain=None,
    )


def compare_spokes(
    position: V4Position,
    path: PricePath,
    spokes: Sequence[V4LiquidationConfig] = LIVE_SPOKE_CONFIGS,
    *,
    collateral_factor_source: str = "own",
    max_liq_per_point: int = MAX_LIQ_PER_POINT,
    underlying: Mapping[int, str] | None = None,
) -> list[StressRun]:
    """One :func:`run_v4` per spoke configuration, every run flagged ``assumed``.

    Several measures side by side; no run is called better or worse. A configuration V4 would
    reject for this wallet gives an empty run flagged ``infeasible`` (counted, not dropped).
    """
    runs = []
    for cfg in spokes:
        try:
            moved = with_spoke_config(position, cfg, collateral_factor_source)
        except InfeasibleConfig as exc:
            run = StressRun(rules="v4", spoke=cfg.label, flags=["assumed", "infeasible"])
            run.stop_reasons.append({"block": None, "reason": f"infeasible: {exc}"})
            runs.append(run)
            continue
        run = run_v4(moved, path, max_liq_per_point=max_liq_per_point, underlying=underlying)
        run.flags.insert(0, "assumed")
        runs.append(run)
    return runs
