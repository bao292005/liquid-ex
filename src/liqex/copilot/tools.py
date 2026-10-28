"""Tool registry for the Credit Copilot (Slice 1): existing read-only functions wrapped for an LLM.

Rules every tool follows (see ``docs/ke-hoach-credit-copilot-gd1.md`` section 3):

* Input is validated by plain code BEFORE anything touches the chain. A bad call returns
  ``{"ok": false, "error": {...}}`` and no RPC is made.
* Output is ``{ok, block, facts, notes, limits}``. Every number the LLM may quote is a
  :class:`~liqex.copilot.facts.Fact` (the LLM writes ``{{f3}}``, the server renders the number).
  ``notes`` and ``limits`` are text only and deliberately carry no digits.
* Token symbols pass through :func:`~liqex.copilot.facts.sanitize_symbol`.
* The text handed back to the model is cut at ``TOOL_OUTPUT_MAX_CHARS``.

Kinds: ``observed`` = read from chain (or a stored chain snapshot); ``derived`` = engine arithmetic over
observed data; ``assumed`` = a hypothetical the user or the tool chose (a price move, a target HF).

Everything that can touch the outside world is injected through :class:`Deps`, so tests use a fake RPC.
"""

from __future__ import annotations

import json
import logging
import math
import numbers
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

from liqex.api import service
from liqex.chain.abi import to_checksum
from liqex.chain.rpc import RpcError
from liqex.config.addresses import V3_CORE, V4_SPOKES_BY_NAME
from liqex.copilot import stress_service
from liqex.copilot.facts import (
    TOOL_OUTPUT_MAX_CHARS,
    FactSet,
    Source,
    sanitize_symbol,
    truncate_tool_output,
)
from liqex.engine.v4_account import (
    V4Position,
    account,
    fall_to_liquidation,
    repay_for_target,
    rise_to_liquidation,
    top_up_for_target,
)
from liqex.forensics import cohort_stats
from liqex.ingest.v4_position import read_v4_position, read_v4_wallet

log = logging.getLogger("liqex.copilot.tools")

MOVE_PCT_RANGE = (-95.0, 500.0)
TARGET_HF_RANGE = (1.0, 3.0)
MAX_MOVES = 8
MAX_HOLDINGS_SHOWN = 6
MAX_RESCUE_SHOWN = 4
MAX_RESEARCH_ROWS = 6
RESEARCH_TOPICS = ("v3_excess", "v4_vs_v3", "rescue_cost", "capo")

_ADDR_RE = re.compile(r"0x[0-9a-fA-F]{40}")
_TX_RE = re.compile(r"0x[0-9a-fA-F]{64}")
_SYMBOL_ARG_RE = re.compile(r"[A-Za-z0-9._+-]{1,16}")

COHORT_FILES = (
    ("oct2025", "cohort_cascade_oct2025_final.jsonl", "Oct 2025 cascade"),
    ("jan2026", "cohort_cascade_jan2026_final.jsonl", "Jan-Feb 2026 cascade"),
    ("dec2025", "cohort_control_dec2025_final.jsonl", "Dec 2025 quiet period"),
)
RESCUE_FILES = (
    ("oct2025", "rescue_cascade_oct2025.jsonl", "Oct 2025 cascade"),
    ("jan2026", "rescue_cascade_jan2026.jsonl", "Jan-Feb 2026 cascade"),
    ("dec2025", "rescue_control_dec2025.jsonl", "Dec 2025 quiet period"),
)
V4_PARAMS_FILE = "v4_params.json"
V4_REAL_FILE = "v4_real_analysis.json"
CAPO_FILE = "capo_mar2026.json"


# --------------------------------------------------------------------------
# Dependencies and results
# --------------------------------------------------------------------------


@dataclass
class Deps:
    """Everything a tool may touch. Tests pass fakes; production leaves the defaults."""

    rpc: Any = None
    """Archive RPC client. ``None`` means the shared client from :func:`service.get_rpc`, made lazily."""
    data_dir: Path = service.DATA
    read_position: Callable[..., Any] | None = None
    """``(rpc, V4Spoke, address, block) -> V4Position | None``; default ``read_v4_position``."""
    read_wallet: Callable[..., Any] | None = None
    """``(rpc, address, block) -> list[V4Position]``; default ``read_v4_wallet``."""
    case_detail: Callable[..., Any] | None = None
    """``(tx, user, log_index) -> dict``; default ``service.case_detail``."""
    price_path_dir: Path | None = None
    """Folder of ``{scenario}.json`` price paths for the stress test; ``None`` means ``data/price_paths``."""

    def get_rpc(self) -> Any:
        return self.rpc if self.rpc is not None else service.get_rpc()


@dataclass(frozen=True)
class ToolResult:
    """What :func:`run_tool` returns: the standard output dict and the FactSet it registered into."""

    output: dict[str, Any]
    factset: FactSet

    @property
    def ok(self) -> bool:
        return bool(self.output.get("ok"))

    def llm_text(self, max_chars: int = TOOL_OUTPUT_MAX_CHARS) -> str:
        """Compact JSON for the model (facts without ``source``), never longer than ``max_chars``."""
        slim = dict(self.output)
        slim["facts"] = [
            {k: f[k] for k in ("id", "label", "value", "unit", "kind")}
            for f in self.output.get("facts", [])
        ]
        return truncate_tool_output(slim, max_chars)


class ToolError(Exception):
    """A refusal with a stable machine code; the message is safe to show to the model and the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class _Out:
    """Collects facts, notes and limits while a tool runs; nothing is registered unless it succeeds."""

    def __init__(self, tool: str) -> None:
        self.tool = tool
        self.items: list[tuple[str, float | str, str, str, Source]] = []
        self.notes: list[str] = []
        self.limits: list[str] = []

    def fact(
        self,
        label: str,
        value: Any,
        unit: str,
        kind: str,
        *,
        contract: str | None = None,
        method: str | None = None,
    ) -> None:
        v: float | str | None
        if unit == "date":
            v = value if isinstance(value, str) else None
        else:
            v = _num(value)
        if v is None:  # a missing number (e.g. no debt, so no HF) is simply not a fact
            return
        self.items.append((label, v, unit, kind, Source(self.tool, contract, method)))

    def note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    def limit(self, text: str) -> None:
        if text not in self.limits:
            self.limits.append(text)


def _num(v: Any) -> int | float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, numbers.Integral):
        return int(v)
    if isinstance(v, numbers.Real):
        f = float(v)
        return f if math.isfinite(f) else None
    return None


# --------------------------------------------------------------------------
# Input validation (plain code, no chain access)
# --------------------------------------------------------------------------


def _fail(message: str, code: str = "bad_args") -> ToolError:
    return ToolError(code, message)


def _keys(args: dict, required: set[str], optional: set[str]) -> None:
    unknown = set(args) - required - optional
    if unknown:
        raise _fail(f"Unknown argument(s): {', '.join(sorted(map(str, unknown)))[:80]}.")
    missing = required - set(args)
    if missing:
        raise _fail(f"Missing required argument(s): {', '.join(sorted(missing))}.")


def _address(v: Any, name: str = "address") -> str:
    if not isinstance(v, str) or not _ADDR_RE.fullmatch(v.strip()):
        raise _fail(f"{name} must be 0x followed by 40 hex characters.", "bad_address")
    return to_checksum(v.strip())


def _tx(v: Any) -> str:
    if not isinstance(v, str) or not _TX_RE.fullmatch(v.strip()):
        raise _fail("tx must be 0x followed by 64 hex characters.", "bad_tx")
    return v.strip().lower()


def _block(v: Any) -> int | None:
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, int) or v < 1:
        raise _fail("block must be a positive integer or omitted.", "bad_block")
    return v


def _number(v: Any, name: str, lo: float, hi: float, code: str) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
        raise _fail(f"{name} must be a finite number.", code)
    if not lo <= v <= hi:
        raise _fail(f"{name} must be between {lo:g} and {hi:g}.", code)
    return float(v)


def _spoke(v: Any) -> str:
    if not isinstance(v, str) or v not in V4_SPOKES_BY_NAME:
        raise _fail("spoke must be one of the listed V4 spokes.", "bad_spoke")
    return v


def _int_ge0(v: Any, name: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise _fail(f"{name} must be a non-negative integer.")
    return v


def _validate_positions(args: dict) -> dict:
    _keys(args, {"address"}, {"block"})
    return {"address": _address(args["address"]), "block": _block(args.get("block"))}


def _validate_wallet_spoke(args: dict, *extra_required: str, extra_optional: set[str] | None = None) -> dict:
    _keys(args, {"address", "spoke", *extra_required}, {"block", *(extra_optional or set())})
    return {
        "address": _address(args["address"]),
        "spoke": _spoke(args["spoke"]),
        "block": _block(args.get("block")),
    }


def _validate_simulate(args: dict) -> dict:
    clean = _validate_wallet_spoke(args, "moves")
    moves = args["moves"]
    if not isinstance(moves, list) or not 1 <= len(moves) <= MAX_MOVES:
        raise _fail(f"moves must be a list of 1 to {MAX_MOVES} items.", "bad_moves")
    out = []
    for m in moves:
        if not isinstance(m, dict):
            raise _fail("each move must be an object.", "bad_moves")
        _keys(m, {"pct"}, {"symbol", "reserve_id"})
        if ("symbol" in m) == ("reserve_id" in m):
            raise _fail("each move needs exactly one of symbol or reserve_id.", "bad_moves")
        pct = _number(m["pct"], "pct", *MOVE_PCT_RANGE, "bad_pct")
        if "symbol" in m:
            s = m["symbol"]
            if not isinstance(s, str) or not _SYMBOL_ARG_RE.fullmatch(s):
                raise _fail("symbol must be 1-16 characters from A-Z a-z 0-9 . _ + -.", "bad_moves")
            out.append({"symbol": s, "pct": pct})
        else:
            out.append({"reserve_id": _int_ge0(m["reserve_id"], "reserve_id"), "pct": pct})
    clean["moves"] = out
    return clean


def _validate_rescue(args: dict) -> dict:
    clean = _validate_wallet_spoke(args, "target_hf")
    clean["target_hf"] = _number(args["target_hf"], "target_hf", *TARGET_HF_RANGE, "bad_target")
    return clean


def _validate_explain(args: dict) -> dict:
    _keys(args, {"tx"}, {"user", "log_index"})
    user = args.get("user")
    log_index = args.get("log_index")
    return {
        "tx": _tx(args["tx"]),
        "user": None if user is None else _address(user, "user"),
        "log_index": None if log_index is None else _int_ge0(log_index, "log_index"),
    }


def _validate_spoke_params(args: dict) -> dict:
    _keys(args, set(), {"spoke"})
    return {"spoke": None if args.get("spoke") is None else _spoke(args["spoke"])}


def _scenario_id(v: Any) -> str:
    if not isinstance(v, str) or v not in stress_service.SCENARIOS:
        raise _fail(f"scenario must be one of: {', '.join(stress_service.SCENARIOS)}.", "bad_scenario")
    return v


def _sample_id(v: Any) -> str:
    if not isinstance(v, str) or v not in stress_service.SAMPLE_IDS:
        raise _fail(f"sample must be one of: {', '.join(stress_service.SAMPLE_IDS)}.", "bad_sample")
    return v


def _flag(v: Any, name: str) -> bool:
    if not isinstance(v, bool):
        raise _fail(f"{name} must be true or false.")
    return v


def _validate_stress(args: dict) -> dict:
    """The ``stress_test`` tool: a real wallet only."""
    _keys(args, {"address", "scenario"}, {"compare_spokes"})
    return {
        "address": _address(args["address"]),
        "scenario": _scenario_id(args["scenario"]),
        "compare_spokes": _flag(args.get("compare_spokes", False), "compare_spokes"),
    }


def validate_stress_request(args: dict) -> dict:
    """The ``POST /api/stress`` body: a wallet or a built-in sample, plus optional spoke and comparison."""
    if not isinstance(args, dict):
        raise _fail("The request body must be a JSON object.")
    args = {k: v for k, v in args.items() if v is not None}
    _keys(args, {"scenario"}, {"address", "sample", "spoke", "compare_spokes"})
    if ("address" in args) == ("sample" in args):
        raise _fail("Provide exactly one of address or sample.")
    sample = _sample_id(args["sample"]) if "sample" in args else None
    if "spoke" in args and sample is not None:
        raise _fail("spoke applies to a wallet, not to a sample.")
    return {
        "address": _address(args["address"]) if "address" in args else None,
        "sample": sample,
        "scenario": _scenario_id(args["scenario"]),
        "spoke": _spoke(args["spoke"]) if "spoke" in args else None,
        "compare_spokes": _flag(args.get("compare_spokes", False), "compare_spokes"),
    }


def _validate_research(args: dict) -> dict:
    _keys(args, {"topic"}, set())
    if args["topic"] not in RESEARCH_TOPICS:
        raise _fail(f"topic must be one of: {', '.join(RESEARCH_TOPICS)}.", "bad_topic")
    return {"topic": args["topic"]}


# --------------------------------------------------------------------------
# Shared helpers for V4 tools
# --------------------------------------------------------------------------


def _sym(h: Any) -> str:
    """A token symbol that is safe to put in a label; unusable ones become ``reserve<id>``."""
    s = sanitize_symbol(h.symbol, None)
    return s if s != "?" else f"reserve{h.reserve_id}"


def _src(pos_or_name: V4Position | str, method: str) -> dict[str, Any]:
    name = pos_or_name if isinstance(pos_or_name, str) else pos_or_name.spoke
    spoke = V4_SPOKES_BY_NAME.get(name)
    return {"contract": spoke.spoke if spoke else None, "method": method}


def _block_of(args: dict, deps: Deps) -> int:
    if args["block"] is not None:
        return args["block"]
    return int(deps.get_rpc().block_number())


def _load_position(args: dict, deps: Deps, out: _Out) -> tuple[V4Position, int]:
    """Read one verified V4 position. Anything the engine cannot vouch for is refused."""
    rpc = deps.get_rpc()
    block = args["block"] if args["block"] is not None else int(rpc.block_number())
    reader = deps.read_position or read_v4_position
    pos = service.limited(reader)(rpc, V4_SPOKES_BY_NAME[args["spoke"]], args["address"], block)
    if pos is None:
        raise ToolError("no_position", "The wallet has no position in this spoke at this block.")
    if not service.is_verified(pos):
        raise ToolError(
            "unverified",
            "The engine's numbers differ from what the spoke itself reports for this wallet, so they are not used.",
        )
    out.fact("Block the state was read at", block, "block", "observed", **_src(args["spoke"], "eth_call"))
    return pos, block


def _scenario_limits(out: _Out) -> None:
    out.limit("Aave V4 only: V3 positions, V3 Prime and EtherFi markets and other protocols are not read.")
    out.limit("No supply or borrow caps, wallet token balances, interest accrual or gas are modelled.")


# --------------------------------------------------------------------------
# Tool 1: get_positions
# --------------------------------------------------------------------------


def _run_get_positions(args: dict, deps: Deps, out: _Out) -> int:
    rpc = deps.get_rpc()
    block = _block_of(args, deps)
    reader = deps.read_wallet or read_v4_wallet
    positions = service.limited(reader)(rpc, args["address"], block)
    out.fact("Block the state was read at", block, "block", "observed", method="eth_call")
    _scenario_limits(out)
    if not positions:
        out.note("The wallet has no Aave V4 position in any spoke at this block.")
        return block
    if any(service.has_premium(p) for p in positions):
        out.limit("Debt with a risk premium is not validated against the chain by this engine.")
    for pos in positions:
        _position_facts(pos, out)
    return block


def _position_facts(pos: V4Position, out: _Out) -> None:
    name = pos.spoke
    acct = account(pos)
    verified = service.is_verified(pos)
    kind = "observed" if verified else "derived"
    if not verified:
        out.note(f"{name}: the engine's numbers differ from the spoke's own report; treat them as unverified.")
    health = _src(pos, "getUserAccountData")
    if acct.has_debt:
        out.fact(f"{name}: health factor", service.hf_float(acct.health_factor), "hf", kind, **health)
    else:
        out.note(f"{name}: the wallet has no debt here, so there is no health factor.")
    out.fact(f"{name}: collateral value", service.usd26(acct.collateral_value), "usd", kind, **health)
    out.fact(f"{name}: debt value", service.usd26(acct.debt_value_ray // 10**27), "usd", kind, **health)
    out.fact(
        f"{name}: target health factor restored by a liquidation",
        service.hf_float(pos.target_health_factor),
        "hf",
        "observed",
        **_src(pos, "getLiquidationConfig"),
    )
    derived = _src(pos, "v4_account.fall_to_liquidation")
    _distance_fact(out, f"{name}: collateral price fall to liquidation", fall_to_liquidation(pos), **derived)
    for h in pos.debts:
        if h.debt_ray() > 0:
            d = rise_to_liquidation(pos, {h.reserve_id})
            if d.status == "safe":
                out.fact(
                    f"{name}: {_sym(h)} price rise to liquidation",
                    d.change_pct,
                    "pct",
                    "derived",
                    **_src(pos, "v4_account.rise_to_liquidation"),
                )
    rows = sorted(service.funded_rows(pos), key=lambda r: -r["usd"])
    for r in rows[:MAX_HOLDINGS_SHOWN]:
        sym = sanitize_symbol(r["symbol"], None)
        sym = sym if sym != "?" else f"reserve{r['reserve_id']}"
        role = "collateral" if r["role"] == "collateral" else "debt"
        k = "observed" if role == "collateral" else "derived"
        out.fact(f"{name}: {sym} {role} amount", r["amount"], "token", k, **_src(pos, "getUserPosition"))
        out.fact(f"{name}: {sym} {role} value", r["usd"], "usd", "derived", **derived)
        out.fact(f"{name}: {sym} oracle price", r["price_usd"], "usd", "observed", **_src(pos, "getAssetPrice"))
    if len(rows) > MAX_HOLDINGS_SHOWN:
        out.note(f"{name}: only the largest holdings are listed.")


def _distance_fact(out: _Out, label: str, d: Any, *, contract: str | None, method: str) -> None:
    if d.status == "safe":
        out.fact(label, d.change_pct, "pct", "derived", contract=contract, method=method)
    elif d.status == "liquidatable":
        out.note(f"{label}: the position is already liquidatable (health factor below one).")
    elif d.status == "unreachable":
        out.note(f"{label}: no move in the searched range triggers liquidation.")
    elif d.status == "no_debt":
        out.note(f"{label}: there is no debt, so nothing can be liquidated.")


# --------------------------------------------------------------------------
# Tool 2: simulate_price_change
# --------------------------------------------------------------------------


def _resolve_moves(pos: V4Position, moves: list[dict]) -> dict[int, float]:
    rows = service.funded_rows(pos)
    by_id = {r["reserve_id"]: r for r in rows}
    by_symbol: dict[str, set[int]] = {}
    for r in rows:
        s = sanitize_symbol(r["symbol"], None)
        if s != "?":
            by_symbol.setdefault(s, set()).add(r["reserve_id"])
    resolved: dict[int, float] = {}
    for m in moves:
        if "symbol" in m:
            ids = by_symbol.get(m["symbol"], set())
            if not ids:
                have = ", ".join(sorted(by_symbol)) or "none"
                raise ToolError("bad_reserve", f"No asset with that symbol in this position. Available: {have}.")
            if len(ids) > 1:
                raise ToolError("ambiguous_symbol", "Several reserves share that symbol; use reserve_id.")
            rid = next(iter(ids))
        else:
            rid = m["reserve_id"]
            if rid not in by_id:
                raise ToolError("bad_reserve", "That reserve has no balance in this position.")
        if rid in resolved:
            raise ToolError("bad_moves", "The same asset appears in more than one move.")
        resolved[rid] = m["pct"]
    return resolved


def _run_simulate(args: dict, deps: Deps, out: _Out) -> int:
    pos, block = _load_position(args, deps, out)
    moves = _resolve_moves(pos, args["moves"])
    name = pos.spoke
    for rid, pct in moves.items():
        out.fact(f"{name}: assumed price change of {_sym(pos.holding(rid))}", pct, "pct", "assumed")
    view = service.simulate_view(pos, moves, 1.0)
    out.fact(
        f"{name}: health factor now", view["hf_now"], "hf", "observed", **_src(pos, "getUserAccountData")
    )
    derived = _src(pos, "v4_account.simulate_liquidation")
    out.fact(f"{name}: health factor after the price change", view["hf_scenario"], "hf", "derived", **derived)
    if view["liquidatable"]:
        out.note("Under this scenario the position IS liquidatable (health factor below one).")
        _liquidation_facts(out, name, view["liquidation"], derived)
    else:
        out.note("Under this scenario the position is NOT liquidatable.")
    out.limit("The liquidator is assumed to take the largest collateral and largest debt with an unbounded ask.")
    out.limit("Only the listed assets change price; every other price stays as read at the block.")
    _scenario_limits(out)
    if service.has_premium(pos):
        out.limit("Debt with a risk premium is not validated against the chain by this engine.")
    return block


def _liquidation_facts(out: _Out, name: str, liq: dict | None, src: dict[str, Any]) -> None:
    if not liq:
        out.note("No liquidation outcome could be computed for this scenario.")
        return
    if "error" in liq:
        out.note("The liquidation simulation failed for this scenario.")
        return
    c = sanitize_symbol(liq["collateral_symbol"], None)
    d = sanitize_symbol(liq["debt_symbol"], None)
    p = f"{name}: simulated liquidation"
    out.fact(f"{p}, {d} debt repaid", liq["debt_repaid"], "token", "derived", **src)
    out.fact(f"{p}, {c} collateral removed", liq["collateral_removed"], "token", "derived", **src)
    out.fact(f"{p}, collateral value taken", liq["collateral_usd"], "usd", "derived", **src)
    out.fact(f"{p}, liquidator bonus", liq["bonus_pct"], "pct", "derived", **src)
    out.fact(f"{p}, health factor afterwards", liq["hf_after"], "hf", "derived", **src)
    if liq["fully_closed"]:
        out.note("The liquidation would repay all of the debt.")
    if liq["bad_debt"]:
        out.note("The last collateral is exhausted and some debt stays unpaid (bad debt, booked as a deficit).")
        out.fact(f"{p}, unpaid debt", liq["unpaid_usd"], "usd", "derived", **src)


# --------------------------------------------------------------------------
# Tool 3: liquidation_distance
# --------------------------------------------------------------------------


def _run_distance(args: dict, deps: Deps, out: _Out) -> int:
    pos, block = _load_position(args, deps, out)
    name = pos.spoke
    acct = account(pos)
    out.fact(
        f"{name}: health factor now",
        service.hf_float(acct.health_factor),
        "hf",
        "observed",
        **_src(pos, "getUserAccountData"),
    )
    fall_src = _src(pos, "v4_account.fall_to_liquidation")
    rise_src = _src(pos, "v4_account.rise_to_liquidation")
    if not acct.has_debt:
        out.note(f"{name}: there is no debt, so nothing can be liquidated.")
    else:
        active = [h for h in pos.collaterals if h.collateral_factor > 0 and h.supplied_shares > 0]
        _distance_fact(out, f"{name}: all collateral falling together", fall_to_liquidation(pos), **fall_src)
        if len(active) > 1:
            for h in active:
                d = fall_to_liquidation(pos, {h.reserve_id})
                _distance_fact(out, f"{name}: {_sym(h)} collateral alone falling", d, **fall_src)
        for h in pos.debts:
            if h.debt_ray() > 0:
                d = rise_to_liquidation(pos, {h.reserve_id})
                _distance_fact(out, f"{name}: {_sym(h)} debt price rising", d, **rise_src)
    out.note("A negative change is a fall from the current price; a positive change is a rise.")
    out.limit("Distances hold the prices of all other assets fixed and ignore interest accrual.")
    _scenario_limits(out)
    return block


# --------------------------------------------------------------------------
# Tool 4: rescue_options
# --------------------------------------------------------------------------


def _run_rescue(args: dict, deps: Deps, out: _Out) -> int:
    pos, block = _load_position(args, deps, out)
    name = pos.spoke
    target_hf = args["target_hf"]
    target = round(target_hf * 100) * 10**16
    acct = account(pos)
    out.fact(f"{name}: assumed target health factor", target_hf, "hf", "assumed")
    out.fact(
        f"{name}: health factor now",
        service.hf_float(acct.health_factor),
        "hf",
        "observed",
        **_src(pos, "getUserAccountData"),
    )
    src = _src(pos, "v4_account.top_up_for_target / repay_for_target")
    if not acct.has_debt:
        out.note(f"{name}: there is no debt, so no rescue is needed.")
    elif acct.health_factor >= target:
        out.note(f"{name}: the health factor is already at or above the target, so no rescue is needed.")
    else:
        options = []
        for h in pos.collaterals:
            if h.collateral_factor > 0 and h.collateral_assets > 0:
                options.append(("top_up", h, top_up_for_target(pos, h.reserve_id, target)))
        for h in pos.debts:
            if h.debt_ray() > 0:
                options.append(("repay", h, repay_for_target(pos, h.reserve_id, target)))
        reachable = sorted((o for o in options if o[2].reachable), key=lambda o: o[2].amount_value)
        for kind, h, r in reachable[:MAX_RESCUE_SHOWN]:
            verb = "extra collateral to supply" if kind == "top_up" else "debt to repay"
            sym = _sym(h)
            out.fact(f"{name}: least {sym} {verb}", r.amount / h.unit, "token", "derived", **src)
            out.fact(f"{name}: value of the least {sym} {verb}", service.usd26(r.amount_value), "usd", "derived", **src)
            out.fact(f"{name}: health factor after the least {sym} {verb}", service.hf_float(r.hf_after), "hf", "derived", **src)
        for kind, h, r in options:
            if not r.reachable:
                verb = "supplying" if kind == "top_up" else "repaying"
                out.note(f"{name}: {verb} {_sym(h)} alone cannot reach the target ({r.note}).")
        if len(reachable) > MAX_RESCUE_SHOWN:
            out.note("Only the cheapest options are listed.")
        if not reachable:
            out.note(f"{name}: no single supply or repayment reaches the target.")
    out.note("A top-up is capital the borrower keeps owning; it is not a cost to compare with a liquidation bonus.")
    out.limit("Amounts are the least needed in this exact state; prices and interest keep moving.")
    _scenario_limits(out)
    return block


# --------------------------------------------------------------------------
# Tool 5: explain_liquidation
# --------------------------------------------------------------------------


def _run_explain(args: dict, deps: Deps, out: _Out) -> int | None:
    fn = deps.case_detail or service.case_detail
    view = fn(args["tx"], args["user"], args["log_index"])
    pool = V3_CORE.pool
    ev = {"contract": pool, "method": "LiquidationCall event"}
    eng = {"contract": pool, "method": "v3_rules waterfall (checked against the event)"}
    block = view.get("block")
    out.fact("Block of the liquidation", block, "block", "observed", **ev)
    out.fact("Time of the liquidation", view.get("time"), "date", "observed", **ev)
    c = sanitize_symbol((view.get("collateral") or {}).get("symbol"), None)
    d = sanitize_symbol((view.get("debt") or {}).get("symbol"), None)
    out.fact(f"{c} collateral amount liquidated", (view.get("collateral") or {}).get("amount"), "token", "observed", **ev)
    out.fact(f"{d} debt amount repaid", (view.get("debt") or {}).get("amount"), "token", "derived", **eng)
    pos = view.get("position") or {}
    out.fact("Borrower collateral value before the liquidation", pos.get("collateral_usd"), "usd", "derived", **eng)
    out.fact("Borrower debt value before the liquidation", pos.get("debt_usd"), "usd", "derived", **eng)
    hf = view.get("hf") or {}
    acct = {"contract": pool, "method": "getUserAccountData"}
    out.fact("Health factor at the end of the previous block", hf.get("previous_block"), "hf", "observed", **acct)
    out.fact("Health factor at the liquidation transaction", hf.get("at_tx"), "hf", "derived", **eng)
    out.fact("Health factor right after the actual liquidation", hf.get("after_actual"), "hf", "derived", **eng)
    out.fact("Health factor after the least liquidation that restores health", hf.get("after_minimum"), "hf", "derived", **eng)
    w = view.get("waterfall") or {}
    out.fact("Debt value repaid", w.get("debt_repaid_usd"), "usd", "derived", **eng)
    out.fact("Collateral value seized", w.get("seized_usd"), "usd", "derived", **eng)
    out.fact("Liquidation bonus value", w.get("bonus_usd"), "usd", "derived", **eng)
    x = view.get("excess") or {}
    out.fact("Excess bonus compared with the least liquidation", x.get("excess_bonus_usd"), "usd", "derived", **eng)
    ratio = x.get("ratio")
    out.fact(
        "Debt repaid as a percent of the least amount that restores health",
        None if ratio is None else ratio * 100,
        "pct",
        "derived",
        **eng,
    )
    capo = view.get("capo") or []
    if capo:
        anomalous = sum(1 for r in capo if r.get("anomalous"))
        wrongful = sum(1 for r in capo if r.get("wrongful"))
        src = {"contract": pool, "method": "forensics.capo.check_position"}
        out.fact("Assets whose oracle rate deviated from the true rate", anomalous, "count", "derived", **src)
        out.fact("Assets whose deviation made the liquidation wrongful", wrongful, "count", "derived", **src)
        if wrongful:
            out.note("Wrongful means the position would not have been liquidatable with the true exchange rate.")
    if view.get("oracle_moved_in_block"):
        out.note("The oracle moved inside the block: the position was healthy at the end of the previous block.")
    verification = view.get("verification") or {}
    if verification.get("available") and verification.get("ok"):
        out.note("The engine's waterfall matches the on-chain event and token transfers.")
    elif verification.get("available"):
        out.note("The engine and the on-chain transfers disagree; treat the amounts with caution.")
    else:
        out.note("The on-chain transfer check was unavailable.")
    out.limit("Aave V3 Core on Ethereum only; V3 Prime and EtherFi markets are not read.")
    out.limit("The least-liquidation comparison assumes a liquidator could have repaid the least amount that restores health.")
    return block if isinstance(block, int) else None


# --------------------------------------------------------------------------
# Tool 6: get_spoke_params
# --------------------------------------------------------------------------


def _read_json(path: Path, what: str) -> Any:
    if not path.exists():
        raise ToolError("data_missing", f"The data file for {what} is not available on this server.")
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise ToolError("data_corrupt", f"The data file for {what} could not be read.") from exc


def _run_spoke_params(args: dict, deps: Deps, out: _Out) -> int:
    payload = _read_json(deps.data_dir / V4_PARAMS_FILE, "V4 parameters")
    block = int(payload["block"])
    out.fact("Block the parameters were read at", block, "block", "observed", method="getLiquidationConfig")
    out.limit("A stored snapshot, not a live read: governance may have changed parameters since that block.")
    out.limit("Only parameters read from the chain are used; governance forum ranges describe nothing that shipped.")
    spokes = payload["spokes"]
    if args["spoke"] is None:
        for s in spokes:
            _spoke_header(out, s)
            bonuses = [(r["max_liquidation_bonus"] - 10_000) / 100 for r in s["reserves"] if r["collateral_factor"] > 0]
            if bonuses:
                out.fact(f"{s['spoke']}: highest maximum liquidation bonus", max(bonuses), "pct", "observed", **_psrc(s))
        out.note("Target health factor and bonus differ by spoke, so a V4 liquidation behaves differently in each spoke.")
        return block
    found = next((s for s in spokes if s["spoke"] == args["spoke"]), None)
    if found is None:
        raise ToolError("spoke_not_in_data", "That spoke is not in the stored parameter snapshot.")
    _spoke_header(out, found)
    out.fact(f"{found['spoke']}: liquidation bonus factor", found["liquidation_bonus_factor"], "bps", "observed", **_psrc(found))
    for r in found["reserves"]:
        if r["collateral_factor"] <= 0:
            continue
        sym = sanitize_symbol(r["symbol"], r["underlying"])
        p = f"{found['spoke']} {sym}"
        out.fact(f"{p}: collateral factor", r["collateral_factor"] / 100, "pct", "observed", **_psrc(found))
        out.fact(f"{p}: maximum liquidation bonus", (r["max_liquidation_bonus"] - 10_000) / 100, "pct", "observed", **_psrc(found))
        out.fact(f"{p}: liquidation fee", r["liquidation_fee"], "bps", "observed", **_psrc(found))
    return block


def _psrc(spoke: dict) -> dict[str, Any]:
    return {"contract": spoke.get("address"), "method": "getLiquidationConfig"}


def _spoke_header(out: _Out, s: dict) -> None:
    n = s["spoke"]
    out.fact(f"{n}: target health factor", s["target_health_factor"] / 1e18, "hf", "observed", **_psrc(s))
    out.fact(f"{n}: health factor at which the bonus is highest", s["health_factor_for_max_bonus"] / 1e18, "hf", "observed", **_psrc(s))


# --------------------------------------------------------------------------
# Tool 7: get_research_findings
# --------------------------------------------------------------------------


@lru_cache(maxsize=8)
def _load_cohort_cached(path: str, mtime_ns: int) -> cohort_stats.Cohort:
    return cohort_stats.load(Path(path))


def _load_cohort(path: Path) -> cohort_stats.Cohort:
    return _load_cohort_cached(str(path), path.stat().st_mtime_ns)


def _available(deps: Deps, files: tuple[tuple[str, str, str], ...], out: _Out) -> list[tuple[str, Path, str]]:
    found = []
    for window, name, label in files:
        path = deps.data_dir / name
        if path.exists():
            found.append((window, path, label))
        else:
            out.note(f"The data for {label} is not available on this server.")
    return found


def _run_research(args: dict, deps: Deps, out: _Out) -> int | None:
    {
        "v3_excess": _research_v3_excess,
        "v4_vs_v3": _research_v4_vs_v3,
        "rescue_cost": _research_rescue_cost,
        "capo": _research_capo,
    }[args["topic"]](deps, out)
    out.limit("Findings come from stored replays of past liquidations, not from live data.")
    return None


def _research_v3_excess(deps: Deps, out: _Out) -> None:
    found = _available(deps, COHORT_FILES, out)
    if not found:
        raise ToolError("data_missing", "No cohort data file is available on this server for this topic.")
    for _window, path, label in found:
        c = _load_cohort(path)
        if not len(c.positions):
            out.note(f"The data for {label} has no analysable liquidations.")
            continue
        s = cohort_stats.v3_summary(c)
        m = {"method": "cohort_stats.v3_summary"}
        out.fact(f"{label}: V3 liquidations analysed", s["analysed"], "count", "derived", **m)
        out.fact(f"{label}: total debt repaid", s["repaid_usd"], "usd", "derived", **m)
        out.fact(f"{label}: share repaying more than the least amount needed", 100 * s["over_share"], "pct", "derived", **m)
        out.fact(f"{label}: excess bonus paid by borrowers", s["excess_bonus_usd"], "usd", "derived", **m)
        out.fact(f"{label}: excess bonus as a percent of debt repaid", 100 * s["excess_bonus_rate"] if s["repaid_usd"] else None, "pct", "derived", **m)
    out.note("Over-liquidation means repaying more debt than the least amount that restores health; measured by replaying V3 liquidations.")


def _safe_label(label: Any) -> str:
    return "/".join(sanitize_symbol(part, None) for part in str(label).split("/"))


def _research_v4_vs_v3(deps: Deps, out: _Out) -> None:
    found = _available(deps, COHORT_FILES, out)
    cohorts = [_load_cohort(p) for _w, p, _l in found]
    cohorts = [c for c in cohorts if len(c.spokes)]
    real_path = deps.data_dir / V4_REAL_FILE
    if not cohorts and not real_path.exists():
        raise ToolError("data_missing", "No V4 comparison data file is available on this server.")
    if cohorts:
        merged = replace(
            cohorts[0],
            name="combined",
            positions=pd.concat([c.positions for c in cohorts], ignore_index=True),
            spokes=pd.concat([c.spokes for c in cohorts], ignore_index=True),
        )
        table = cohort_stats.spoke_table(merged).sort_values("n", ascending=False).head(MAX_RESEARCH_ROWS)
        m = {"method": "cohort_stats.spoke_table"}
        for label, row in table.iterrows():
            n = f"V4 {_safe_label(label)}"
            out.fact(f"{n}: V3 cases replayed", row["n"], "count", "derived", **m)
            out.fact(f"{n}: debt repaid under V4 as a percent of V3", 100 * row["repaid_x"], "pct", "derived", **m)
            out.fact(f"{n}: bonus as a percent of debt repaid under V3", row["rate_v3_pct"], "pct", "derived", **m)
            out.fact(f"{n}: bonus as a percent of debt repaid under V4", row["rate_v4_pct"], "pct", "derived", **m)
            out.fact(f"{n}: share of cases where the borrower loses more under V4", 100 * row["worse_share"], "pct", "derived", **m)
        lower = bool((table["rate_v4_pct"] < table["rate_v3_pct"]).any())
        higher = bool((table["rate_v4_pct"] > table["rate_v3_pct"]).any())
        if lower and higher:
            out.note("The direction differs by spoke: some have a lower V4 bonus rate than V3, others a higher one. Do not name a single winner.")
        out.note("V4 repays more debt per call than V3, so compare bonus rates, not absolute losses.")
        out.note("Each spoke is the counterfactual of the V3 case replayed under that spoke's parameters (an assumption, not a real V4 event).")
    if real_path.exists():
        s = cohort_stats.v4_real_summary(real_path)
        m = {"method": "cohort_stats.v4_real_summary"}
        out.fact("Real V4 liquidations analysed", s["n"], "count", "derived", **m)
        out.fact("Real V4: median bonus realised", s["bonus_median_pct"], "pct", "derived", **m)
        out.fact("Real V4: excess bonus as a percent of debt repaid", s["excess_pct"], "pct", "derived", **m)
        out.fact("Real V4: lower end of the confidence interval of that excess", s["excess_ci"][0], "pct", "derived", **m)
        out.fact("Real V4: upper end of the confidence interval of that excess", s["excess_ci"][1], "pct", "derived", **m)
        out.note("The real V4 sample is small and calm; read the confidence interval before drawing a direction.")
    else:
        out.note("The data for real V4 liquidations is not available on this server.")


def _research_rescue_cost(deps: Deps, out: _Out) -> None:
    found = _available(deps, RESCUE_FILES, out)
    if not found:
        raise ToolError("data_missing", "No rescue-cost data file is available on this server.")
    for _w, path, label in found:
        s = cohort_stats.rescue_summary(path)
        m = {"method": "cohort_stats.rescue_summary"}
        out.fact(f"{label}: liquidations analysed", s["analysed"], "count", "derived", **m)
        out.fact(f"{label}: liquidations a top-up could have avoided", s["kept"], "count", "derived", **m)
        out.fact(f"{label}: hopeless cases (top-up larger than the debt)", s["hopeless"], "count", "derived", **m)
        out.fact(f"{label}: median top-up as a percent of collateral", s["top_up_pct_median"], "pct", "derived", **m)
        out.fact(f"{label}: 90th percentile top-up as a percent of collateral", s["top_up_pct_p90"], "pct", "derived", **m)
        share = s["loss_exceeds_capital_share"]
        out.fact(f"{label}: share of cases where the bonus lost exceeds the top-up", None if share is None else 100 * share, "pct", "derived", **m)
        out.fact(f"{label}: total top-up capital", s["liquidity_usd"], "usd", "derived", **m)
        out.fact(f"{label}: total bonus lost", s["bonus_lost_usd"], "usd", "derived", **m)
    out.note("A top-up is capital the borrower keeps owning; the bonus is value lost. They are not a cost comparison.")


def _research_capo(deps: Deps, out: _Out) -> None:
    rows = _read_json(deps.data_dir / CAPO_FILE, "the March 2026 oracle incident")
    wrongful = [r for r in rows if r.get("wrongful")]
    m = {"method": CAPO_FILE}
    out.fact("Liquidations examined in the March 2026 wstETH oracle incident", len(rows), "count", "derived", **m)
    out.fact("Of these, liquidations that were wrongful", len(wrongful), "count", "derived", **m)
    out.fact("Debt repaid in the wrongful liquidations", sum(r["repaid_usd"] for r in wrongful), "usd", "derived", **m)
    out.fact("Bonus taken in the wrongful liquidations", sum(r["bonus_usd"] for r in wrongful), "usd", "derived", **m)
    out.note("Wrongful means the position would not have been liquidatable if priced at the true exchange rate rather than the oracle's.")


# --------------------------------------------------------------------------
# Tool 8: stress_test
# --------------------------------------------------------------------------


def _run_stress(args: dict, deps: Deps, out: _Out) -> int | None:
    try:
        view = stress_service.stress_view(
            args["address"], None, args["scenario"], compare_spokes=args["compare_spokes"], deps=deps
        )
    except stress_service.StressError as exc:
        raise ToolError(exc.code, exc.message) from exc
    block = view["block"]
    src = {"method": "stress.run_v4"}
    out.fact("Block the position was read at", block, "block", "observed", method="eth_call")
    scen = view["scenario"]
    out.fact(
        "Share of position value with no price history in the crash",
        scen["missing_value_pct"],
        "pct",
        "derived",
        **src,
    )
    for run in view["runs"]:
        kind = "assumed" if run["label_kind"] == "assumed" else "derived"
        name = run["spoke"].split("/")[0] if kind == "assumed" else run["spoke"]
        if kind == "assumed":
            name = f"{name} (if the wallet sat there)"
        t = run["totals"]
        if not t:  # a spoke configuration V4 would reject for this wallet
            out.note(f"{name}: this configuration is not feasible for this position.")
            continue
        out.fact(f"{name}: liquidations in the stress run", t["n_liquidations"], "count", kind, **src)
        out.fact(f"{name}: lowest health factor in the stress run", t["min_hf"], "hf", kind, **src)
        out.fact(f"{name}: first liquidation block", t["first_liquidation_block"], "block", kind, **src)
        out.fact(f"{name}: debt repaid by liquidations", t["debt_repaid_usd"], "usd", kind, **src)
        out.fact(f"{name}: bonus lost to liquidators, protocol fee included", t["bonus_lost_usd"], "usd", kind, **src)
        out.fact(f"{name}: part of that bonus paid to the protocol", t["protocol_fee_usd"], "usd", kind, **src)
    out.note("The stress run replays the shape of a past price crash on today's position; it is a hypothetical, not a forecast.")
    out.note("The comparison across spokes is an assumption: the wallet's balances under each spoke's pinned parameters.")
    if view["warn_missing"]:
        out.note("Much of the position uses assets with no price history in the crash, so the result may be optimistic.")
    if any(r["totals"] and r["totals"]["n_liquidations"] == 0 for r in view["runs"][:1]):
        out.note("The position was not liquidated in this run.")
    out.limit("The borrower is assumed to do nothing, no interest accrues, and the liquidator takes the largest pair.")
    out.limit("Assets without a price path keep today's price; the result is then optimistic.")
    out.limit("Bonus lost already includes the protocol fee; it is not a cost to compare with a top-up.")
    _scenario_limits(out)
    return block


# --------------------------------------------------------------------------
# Registry
# --------------------------------------------------------------------------

_ADDRESS_SCHEMA = {
    "type": "string",
    "pattern": "^0x[0-9a-fA-F]{40}$",
    "description": "Wallet address: 0x followed by 40 hex characters (ENS is not supported).",
}
_BLOCK_SCHEMA = {
    "type": "integer",
    "minimum": 1,
    "description": "Block to read. Omit on the first call, then reuse the block returned by earlier tools.",
}
_SPOKE_SCHEMA = {"type": "string", "enum": list(V4_SPOKES_BY_NAME), "description": "Aave V4 spoke name."}


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    properties: dict[str, Any]
    required: tuple[str, ...]
    validate: Callable[[dict], dict]
    run: Callable[[dict, Deps, _Out], int | None]

    def spec(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": self.properties,
                    "required": list(self.required),
                    "additionalProperties": False,
                },
            },
        }


_WALLET_SPOKE_PROPS = {"address": _ADDRESS_SCHEMA, "spoke": _SPOKE_SCHEMA, "block": _BLOCK_SCHEMA}

_MOVES_SCHEMA = {
    "type": "array",
    "minItems": 1,
    "maxItems": MAX_MOVES,
    "description": "Price moves to apply. Each item names the asset by symbol or reserve_id (not both).",
    "items": {
        "type": "object",
        "properties": {
            "symbol": {"type": "string", "pattern": "^[A-Za-z0-9._+-]{1,16}$"},
            "reserve_id": {"type": "integer", "minimum": 0},
            "pct": {
                "type": "number",
                "minimum": MOVE_PCT_RANGE[0],
                "maximum": MOVE_PCT_RANGE[1],
                "description": "Percent change of the price, e.g. -30 for a 30 percent fall.",
            },
        },
        "required": ["pct"],
        "additionalProperties": False,
    },
}

_TOOL_LIST = (
    Tool(
        "get_positions",
        "Read a wallet's Aave V4 positions across all spokes: health factor, collateral, debt, holdings and "
        "how far prices can move before liquidation. Aave V3 wallets are not supported.",
        {"address": _ADDRESS_SCHEMA, "block": _BLOCK_SCHEMA},
        ("address",),
        _validate_positions,
        _run_get_positions,
    ),
    Tool(
        "simulate_price_change",
        "Apply percent price changes to assets in one V4 position and report the new health factor and, if "
        "liquidatable, the simulated liquidation. Read-only what-if.",
        {**_WALLET_SPOKE_PROPS, "moves": _MOVES_SCHEMA},
        ("address", "spoke", "moves"),
        _validate_simulate,
        _run_simulate,
    ),
    Tool(
        "liquidation_distance",
        "How far collateral prices can fall (or debt prices rise) before one V4 position becomes liquidatable.",
        _WALLET_SPOKE_PROPS,
        ("address", "spoke"),
        lambda a: _validate_wallet_spoke(a),
        _run_distance,
    ),
    Tool(
        "rescue_options",
        "Least extra collateral to supply or debt to repay that lifts one V4 position to a target health factor.",
        {
            **_WALLET_SPOKE_PROPS,
            "target_hf": {
                "type": "number",
                "minimum": TARGET_HF_RANGE[0],
                "maximum": TARGET_HF_RANGE[1],
                "description": "Target health factor to reach.",
            },
        },
        ("address", "spoke", "target_hf"),
        _validate_rescue,
        _run_rescue,
    ),
    Tool(
        "explain_liquidation",
        "Explain one past Aave V3 Core liquidation by transaction hash: health factor, amounts, bonus, and "
        "how much more than the minimum was repaid. Costs many RPC calls: use at most once per question.",
        {
            "tx": {"type": "string", "pattern": "^0x[0-9a-fA-F]{64}$", "description": "Transaction hash."},
            "user": {**_ADDRESS_SCHEMA, "description": "Liquidated wallet; needed if the tx has several liquidations."},
            "log_index": {"type": "integer", "minimum": 0, "description": "Log index of the LiquidationCall event."},
        },
        ("tx",),
        _validate_explain,
        _run_explain,
    ),
    Tool(
        "get_spoke_params",
        "Aave V4 liquidation parameters (target health factor, bonus, collateral factors) from a stored "
        "snapshot of the chain. Omit spoke for an overview of all spokes.",
        {"spoke": _SPOKE_SCHEMA},
        (),
        _validate_spoke_params,
        _run_spoke_params,
    ),
    Tool(
        "get_research_findings",
        "Numbers from the project's research on past liquidations. Topics: v3_excess (V3 over-liquidation), "
        "v4_vs_v3 (counterfactual V4 vs V3 by spoke), rescue_cost (top-up that would have avoided it), "
        "capo (March 2026 oracle incident).",
        {"topic": {"type": "string", "enum": list(RESEARCH_TOPICS)}},
        ("topic",),
        _validate_research,
        _run_research,
    ),
    Tool(
        "stress_test",
        "Replay a past price crash (Oct 2025 or Jan-Feb 2026 cascade) on a wallet's current Aave V4 position and "
        "report liquidations, lowest health factor and bonus lost. Optional compare_spokes shows the same balances "
        "under other spokes' parameters (an assumption). Hypothetical, not a forecast.",
        {
            "address": _ADDRESS_SCHEMA,
            "scenario": {
                "type": "string",
                "enum": list(stress_service.SCENARIOS),
                "description": "Which past crash to replay.",
            },
            "compare_spokes": {"type": "boolean", "description": "Also run the balances under other spokes' parameters."},
        },
        ("address", "scenario"),
        _validate_stress,
        _run_stress,
    ),
)

TOOLS: dict[str, Tool] = {t.name: t for t in _TOOL_LIST}


def openai_tool_specs() -> list[dict[str, Any]]:
    """The tools in OpenAI function-calling format."""
    return [t.spec() for t in _TOOL_LIST]


def _error(factset: FactSet, code: str, message: str) -> ToolResult:
    return ToolResult({"ok": False, "error": {"code": code, "message": message}}, factset)


def run_tool(
    name: Any, args: Any, *, deps: Deps | None = None, factset: FactSet | None = None
) -> ToolResult:
    """Validate, run and standardise one tool call.

    Pass the same ``factset`` for every call of one question so fact ids keep counting (f1, f2, ...).
    An unknown tool or bad arguments return ``ok: false`` before any RPC is made. Nothing is registered
    in ``factset`` unless the tool succeeds.
    """
    deps = deps if deps is not None else Deps()
    factset = factset if factset is not None else FactSet()
    tool = TOOLS.get(name) if isinstance(name, str) else None
    if tool is None:
        return _error(factset, "unknown_tool", f"Unknown tool. Available tools: {', '.join(TOOLS)}.")
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return _error(factset, "bad_args", "Arguments must be a JSON object.")
    try:
        clean = tool.validate(args)
    except ToolError as exc:
        return _error(factset, exc.code, exc.message)

    out = _Out(tool.name)
    try:
        block = tool.run(clean, deps, out)
    except ToolError as exc:
        return _error(factset, exc.code, exc.message)
    except service.ApiError as exc:
        return _error(factset, exc.code, exc.message)
    except RpcError:
        log.exception("tool %s: chain read failed", tool.name)
        return _error(factset, "rpc_error", "Chain data is temporarily unavailable. Try again later.")
    except Exception:
        log.exception("tool %s failed", tool.name)
        return _error(factset, "internal", "The tool failed unexpectedly.")

    try:
        scratch = FactSet()
        for item in out.items:
            scratch.add(*item)
    except (ValueError, TypeError):
        log.exception("tool %s produced an invalid fact", tool.name)
        return _error(factset, "internal", "The tool produced an invalid result.")
    facts = [factset.add(*item).to_dict() for item in out.items]
    output = {"ok": True, "block": block, "facts": facts, "notes": out.notes, "limits": out.limits}
    return ToolResult(output, factset)


# --------------------------------------------------------------------------
# Public validators (the same checks the tools use; they raise ToolError)
# --------------------------------------------------------------------------


def validate_address(v: Any, name: str = "address") -> str:
    """A checksummed address from ``0x`` + 40 hex characters."""
    return _address(v, name)


def validate_tx(v: Any) -> str:
    """A lower-case transaction hash from ``0x`` + 64 hex characters."""
    return _tx(v)


def validate_spoke(v: Any) -> str:
    return _spoke(v)


def validate_block(v: Any) -> int | None:
    return _block(v)


def validate_log_index(v: Any, name: str = "log_index") -> int:
    return _int_ge0(v, name)


def validate_pct(v: Any, name: str = "pct") -> float:
    """A percent price change within ``MOVE_PCT_RANGE``."""
    return _number(v, name, *MOVE_PCT_RANGE, "bad_pct")


def validate_target_hf(v: Any, name: str = "target_hf") -> float:
    """A target health factor within ``TARGET_HF_RANGE``."""
    return _number(v, name, *TARGET_HF_RANGE, "bad_target")


def validate_scenario(v: Any) -> str:
    return _scenario_id(v)


def validate_sample(v: Any) -> str:
    """A built-in stress sample id."""
    return _sample_id(v)


def validate_simulate_args(args: dict) -> dict:
    """The full ``simulate_price_change`` argument check (address, spoke, block, moves)."""
    return _validate_simulate(args)


def validate_moves(moves: Any) -> list[dict]:
    """Only the ``moves`` list of ``simulate_price_change``, checked by the same code as the tool."""
    stub = {"address": "0x" + "0" * 40, "spoke": next(iter(V4_SPOKES_BY_NAME)), "moves": moves}
    return _validate_simulate(stub)["moves"]


__all__ = [
    "TOOLS",
    "Deps",
    "ToolError",
    "ToolResult",
    "openai_tool_specs",
    "run_tool",
    "validate_address",
    "validate_block",
    "validate_log_index",
    "validate_moves",
    "validate_pct",
    "validate_sample",
    "validate_scenario",
    "validate_simulate_args",
    "validate_spoke",
    "validate_stress_request",
    "validate_target_hf",
    "validate_tx",
]
