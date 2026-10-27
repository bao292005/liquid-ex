"""Historical price paths for the stress test (plan section 5.2).

A *price path* is the Aave V3 Core oracle price of every listed reserve, sampled on a block
grid (``start, start+step, ...`` up to ``end``) across a past crash window. The stress test
does not replay those prices directly: it replays their *shape*, the ratio
``m_t = P_t / P_t0`` (section 5.1), applied to today's prices.

One ``getAssetsPrices(address[])`` call per grid block reads every asset at once, through
:meth:`ArchiveRpc.call`, so each read is cached permanently under ``(block, oracle, calldata)``.

File format (``data/price_paths/{scenario}.json``)::

    {scenario, start, end, step, oracle,
     assets: {address: {symbol, decimals, prices: [str, ...]}},
     source_block_registry}

Prices are decimal strings of the oracle's raw integer answer (V3 Core: USD with 8 decimals),
so nothing is lost to float rounding. ``decimals`` is the token's own decimals, kept so callers
can turn balances into values; it is not the price unit. ``prices[i]`` belongs to grid block
``start + i * step``; a path built with a limit (or interrupted) simply has fewer points.

Limits: one point per ``step`` blocks with end-of-block prices, so moves inside a block or
between grid points are not seen (F9). The asset list is the reserve registry at
``source_block_registry``; an asset listed later in the window is absent.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

from liqex.chain.abi import decode_single, encode_call, to_checksum
from liqex.config.addresses import V3_CORE
from liqex.ingest.wallet import PRESET_WINDOWS

PRICE_PATH_DIR = Path(__file__).resolve().parents[3] / "data" / "price_paths"
STEP = 25
"""Grid step in blocks (~5 minutes), settled as Q4 in the plan."""
ORACLE = V3_CORE.oracle
GET_ASSETS_PRICES = "getAssetsPrices(address[])"

_WINDOWS = {w.label: w for w in PRESET_WINDOWS}
SCENARIOS: dict[str, tuple[int, int]] = {
    "oct2025": (_WINDOWS["2025-10 cascade"].from_block, _WINDOWS["2025-10 cascade"].to_block),
    "jan2026": (
        _WINDOWS["2026-01/02 cascade"].from_block,
        _WINDOWS["2026-01/02 cascade"].to_block,
    ),
}
"""Scenario -> inclusive block window, reused from the cohort windows in :mod:`wallet`."""


@dataclass(frozen=True)
class AssetSpec:
    address: str
    symbol: str
    decimals: int


@dataclass
class AssetPath:
    symbol: str
    decimals: int
    prices: list[str] = field(default_factory=list)


@dataclass
class PricePath:
    scenario: str
    start: int
    end: int
    step: int
    oracle: str
    assets: dict[str, AssetPath]
    source_block_registry: int

    @property
    def n_points(self) -> int:
        return min((len(a.prices) for a in self.assets.values()), default=0)

    @property
    def blocks(self) -> list[int]:
        """Grid blocks that actually have prices."""
        return grid(self.start, self.end, self.step)[: self.n_points]

    @property
    def complete(self) -> bool:
        return self.n_points == len(grid(self.start, self.end, self.step))

    def asset(self, address: str) -> AssetPath | None:
        return _lookup(self.assets, address)

    def to_dict(self) -> dict:
        return {
            "scenario": self.scenario,
            "start": self.start,
            "end": self.end,
            "step": self.step,
            "oracle": self.oracle,
            "assets": {
                addr: {"symbol": a.symbol, "decimals": a.decimals, "prices": list(a.prices)}
                for addr, a in self.assets.items()
            },
            "source_block_registry": self.source_block_registry,
        }

    @classmethod
    def from_dict(cls, d: dict) -> PricePath:
        return cls(
            scenario=d["scenario"],
            start=int(d["start"]),
            end=int(d["end"]),
            step=int(d["step"]),
            oracle=d["oracle"],
            assets={
                addr: AssetPath(a["symbol"], int(a["decimals"]), [str(p) for p in a["prices"]])
                for addr, a in d["assets"].items()
            },
            source_block_registry=int(d["source_block_registry"]),
        )


def _lookup(assets: Mapping[str, AssetPath], address: str) -> AssetPath | None:
    if address in assets:
        return assets[address]
    low = address.lower()
    return next((a for k, a in assets.items() if k.lower() == low), None)


def grid(start: int, end: int, step: int = STEP) -> list[int]:
    """``start, start+step, ...`` while ``<= end`` (10/2025: 859 points at step 25)."""
    if step <= 0:
        raise ValueError("step must be positive")
    if end < start:
        return []
    return list(range(start, end + 1, step))


def read_prices(rpc, assets: list[str], block: int, oracle: str = ORACLE) -> list[int]:
    """Oracle prices of ``assets`` at ``block`` in one cached ``eth_call``."""
    raw = rpc.call(oracle, encode_call(GET_ASSETS_PRICES, (assets,)), block)
    prices = list(decode_single("uint256[]", raw))
    if len(prices) != len(assets):
        raise ValueError(f"oracle returned {len(prices)} prices for {len(assets)} assets")
    return prices


def list_assets(rpc, block: int) -> list[AssetSpec]:
    """Every V3 Core reserve listed at ``block`` with symbol and token decimals (needs RPC)."""
    from liqex.ingest.v3_position import read_reserve_registry
    from liqex.ingest.v4_params import read_erc20_metadata

    registry = read_reserve_registry(rpc, V3_CORE, block)
    specs = []
    for info in sorted(registry.values(), key=lambda r: r.reserve_id):
        _, decimals = read_erc20_metadata(rpc, info.asset, block)
        specs.append(AssetSpec(info.asset, info.symbol, decimals))
    return specs


def build_path(
    rpc,
    scenario: str,
    start: int,
    end: int,
    step: int = STEP,
    assets: Iterable[AssetSpec] = (),
    *,
    limit: int | None = None,
    partial: PricePath | None = None,
    checkpoint: Callable[[PricePath], None] | None = None,
    checkpoint_every: int = 50,
    source_block_registry: int | None = None,
) -> PricePath:
    """Read the oracle at each grid block from ``start`` to ``end``.

    ``limit`` stops after that many points in total (for trial runs). ``partial`` resumes an
    interrupted build: its asset list and existing points are kept and only the missing grid
    blocks are read. ``checkpoint`` is called with the path every ``checkpoint_every`` new
    points so the caller can persist progress.
    """
    if partial is not None:
        if (partial.scenario, partial.start, partial.end, partial.step) != (
            scenario,
            start,
            end,
            step,
        ):
            raise ValueError("partial path is for a different scenario/window/step")
        path = partial
        n = path.n_points
        for a in path.assets.values():  # drop a half-written point, if any
            del a.prices[n:]
    else:
        specs = list(assets)
        if not specs:
            raise ValueError("no assets to read")
        path = PricePath(
            scenario=scenario,
            start=start,
            end=end,
            step=step,
            oracle=ORACLE,
            assets={to_checksum(s.address): AssetPath(s.symbol, s.decimals) for s in specs},
            source_block_registry=start if source_block_registry is None else source_block_registry,
        )

    addresses = list(path.assets)
    blocks = grid(start, end, step)
    if limit is not None:
        blocks = blocks[: max(limit, 0)]
    todo = blocks[path.n_points :]
    for i, block in enumerate(todo, 1):
        for addr, price in zip(addresses, read_prices(rpc, addresses, block, path.oracle)):
            path.assets[addr].prices.append(str(price))
        if checkpoint is not None and i % checkpoint_every == 0:
            checkpoint(path)
    return path


def file_for(scenario: str, base: Path = PRICE_PATH_DIR, partial: bool = False) -> Path:
    return base / f"{scenario}{'.partial' if partial else ''}.json"


def save(path: PricePath, file: Path | None = None) -> Path:
    """Write atomically (temp file + rename), so an interrupt never leaves a torn file."""
    file = file or file_for(path.scenario)
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_suffix(file.suffix + ".tmp")
    tmp.write_text(json.dumps(path.to_dict(), indent=1))
    os.replace(tmp, file)
    return file


def load(scenario: str, base: Path = PRICE_PATH_DIR) -> PricePath:
    return load_file(file_for(scenario, base))


def load_file(file: Path) -> PricePath:
    return PricePath.from_dict(json.loads(Path(file).read_text()))


def ratios(path: PricePath, asset: str) -> list[float]:
    """``m_t = P_t / P_t0`` for each point; ``[]`` for an empty path.

    Raises ``KeyError`` if the asset has no path and ``ValueError`` if ``P_t0`` is zero.
    """
    a = path.asset(asset)
    if a is None:
        raise KeyError(f"no price path for {asset}")
    prices = [int(p) for p in a.prices[: path.n_points]]
    if not prices:
        return []
    if prices[0] == 0:
        raise ValueError(f"first price of {asset} is zero; ratio undefined")
    return [p / prices[0] for p in prices]


class AssetMapping(NamedTuple):
    assets_covered: list[str]
    assets_missing: list[str]
    missing_value_pct: float


def has_path(path: PricePath, asset: str) -> bool:
    a = path.asset(asset)
    return a is not None and path.n_points > 0 and int(a.prices[0]) > 0


def map_position_assets(position_assets: Mapping[str, float], path: PricePath) -> AssetMapping:
    """Split a position's assets into those with and without a price path (section 5.3).

    ``position_assets`` maps the underlying address to the asset's current USD value in the
    position (collateral and debt values, as the caller chooses). A V4 asset with the same
    underlying as a V3 Core reserve uses that reserve's path. Stablecoins use their real path.
    No proxy is invented: a missing asset keeps its price, and its value counts toward
    ``missing_value_pct`` (percent of total absolute value).
    """
    covered, missing = [], []
    total = missing_value = 0.0
    for addr, value in position_assets.items():
        v = abs(float(value))
        total += v
        if has_path(path, addr):
            covered.append(addr)
        else:
            missing.append(addr)
            missing_value += v
    pct = 100.0 * missing_value / total if total else 0.0
    return AssetMapping(covered, missing, pct)


def plan_calls(scenario: str, step: int = STEP, limit: int | None = None) -> int:
    """Number of grid points (= ``getAssetsPrices`` calls) a build would make."""
    start, end = SCENARIOS[scenario]
    n = len(grid(start, end, step))
    return n if limit is None else min(n, max(limit, 0))
