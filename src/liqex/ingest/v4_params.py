"""Read live Aave V4 liquidation parameters from the deployed spokes.

The counterfactual cannot run on guessed parameters. Every spoke publishes its own
``LiquidationConfig`` (target health factor, bonus floor factor, HF at which the
bonus maxes out) and each reserve inside it publishes a ``DynamicReserveConfig``
(collateral factor, max bonus, protocol fee). Those are the numbers that decide
whether V4 would have helped or hurt a given borrower, so they are read from chain
and pinned to a block.

Getters used (``ISpoke.sol``):

* ``getLiquidationConfig() -> (uint128,uint64,uint16)``
* ``getReserveCount() -> uint256``
* ``getReserve(uint256) -> (address,address,uint16,uint8,uint24,uint8,uint32)``
* ``getDynamicReserveConfig(uint256,uint32) -> (uint16,uint32,uint16)``

``Reserve.dynamicConfigKey`` names the *current* config version, so the dynamic
config is read at the key the reserve itself reports rather than at key 0.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from eth_abi.exceptions import DecodingError

from liqex.chain.abi import decode_result, encode_call, to_checksum
from liqex.chain.rpc import ArchiveRpc, RpcError
from liqex.config.addresses import V4_HUBS, V4_SPOKES, V4Spoke
from liqex.engine.v4_rules import V4LiquidationConfig, max_feasible_bonus

_LIQUIDATION_CONFIG = "getLiquidationConfig()"
_RESERVE_COUNT = "getReserveCount()"
_RESERVE = "getReserve(uint256)"
_DYNAMIC_CONFIG = "getDynamicReserveConfig(uint256,uint32)"
_SYMBOL = "symbol()"
_DECIMALS = "decimals()"

_HUB_BY_ADDRESS = {v.lower(): k for k, v in V4_HUBS.items()}


@dataclass(frozen=True)
class V4ReserveParams:
    spoke: str
    reserve_id: int
    underlying: str
    symbol: str
    decimals: int
    hub: str
    asset_id: int
    collateral_risk: int
    dynamic_config_key: int
    collateral_factor: int
    max_liquidation_bonus: int
    liquidation_fee: int

    @property
    def is_collateral(self) -> bool:
        return self.collateral_factor > 0

    @property
    def max_bonus_pct(self) -> float:
        return (self.max_liquidation_bonus - 10_000) / 100


@dataclass(frozen=True)
class V4SpokeParams:
    spoke: str
    address: str
    target_health_factor: int
    health_factor_for_max_bonus: int
    liquidation_bonus_factor: int
    reserves: tuple[V4ReserveParams, ...]

    def liquidation_config(self, reserve: V4ReserveParams) -> V4LiquidationConfig:
        """Assemble the engine config for one collateral reserve in this spoke."""
        return V4LiquidationConfig(
            target_health_factor=self.target_health_factor,
            health_factor_for_max_bonus=self.health_factor_for_max_bonus,
            liquidation_bonus_factor=self.liquidation_bonus_factor,
            max_liquidation_bonus=reserve.max_liquidation_bonus,
            collateral_factor=reserve.collateral_factor,
            liquidation_fee=reserve.liquidation_fee,
            label=f"{self.spoke}/{reserve.symbol}",
        )


def _read_spoke_config(rpc: ArchiveRpc, address: str, block: int) -> tuple[int, int, int]:
    raw = rpc.call(address, encode_call(_LIQUIDATION_CONFIG), block)
    thf, hf_max_bonus, bonus_factor = decode_result(["uint128", "uint64", "uint16"], raw)
    return thf, hf_max_bonus, bonus_factor


def _read_reserve(rpc: ArchiveRpc, address: str, reserve_id: int, block: int):
    raw = rpc.call(address, encode_call(_RESERVE, (reserve_id,)), block)
    # Reserve { underlying, hub, assetId, decimals, collateralRisk, flags, dynamicConfigKey }
    # ReserveFlags is a user-defined value type wrapping uint8.
    return decode_result(
        ["address", "address", "uint16", "uint8", "uint24", "uint8", "uint32"], raw
    )


def _read_dynamic_config(
    rpc: ArchiveRpc, address: str, reserve_id: int, key: int, block: int
) -> tuple[int, int, int]:
    raw = rpc.call(address, encode_call(_DYNAMIC_CONFIG, (reserve_id, key)), block)
    return decode_result(["uint16", "uint32", "uint16"], raw)


def read_erc20_metadata(rpc: ArchiveRpc, asset: str, block: int) -> tuple[str, int]:
    """Best-effort symbol and decimals.

    Metadata is cosmetic here, and some tokens return ``bytes32`` symbols or omit
    the getter entirely, so a failed read degrades rather than aborting a spoke
    dump. ``Reserve.decimals`` from the spoke is the authoritative value.
    """
    try:
        raw = rpc.call(asset, encode_call(_SYMBOL), block)
    except RpcError:
        symbol = "?"
    else:
        try:
            symbol = decode_result(["string"], raw)[0]
        except (DecodingError, ValueError):
            # Pre-standard tokens (e.g. MKR) return a null-padded bytes32.
            try:
                symbol = decode_result(["bytes32"], raw)[0].rstrip(b"\0").decode() or "?"
            except (DecodingError, ValueError):
                symbol = "?"
    try:
        raw = rpc.call(asset, encode_call(_DECIMALS), block)
        decimals = decode_result(["uint8"], raw)[0]
    except (RpcError, DecodingError, ValueError):
        decimals = 0
    return symbol, decimals


def read_spoke_params(rpc: ArchiveRpc, spoke: V4Spoke, block: int) -> V4SpokeParams:
    thf, hf_max_bonus, bonus_factor = _read_spoke_config(rpc, spoke.spoke, block)

    count = decode_result(["uint256"], rpc.call(spoke.spoke, encode_call(_RESERVE_COUNT), block))[0]

    reserves: list[V4ReserveParams] = []
    for reserve_id in range(count):
        underlying, hub, asset_id, decimals, collateral_risk, _flags, key = _read_reserve(
            rpc, spoke.spoke, reserve_id, block
        )
        collateral_factor, max_bonus, fee = _read_dynamic_config(
            rpc, spoke.spoke, reserve_id, key, block
        )
        symbol, token_decimals = read_erc20_metadata(rpc, to_checksum(underlying), block)
        reserves.append(
            V4ReserveParams(
                spoke=spoke.name,
                reserve_id=reserve_id,
                underlying=to_checksum(underlying),
                symbol=symbol,
                decimals=decimals or token_decimals,
                hub=_HUB_BY_ADDRESS.get(hub.lower(), to_checksum(hub)),
                asset_id=asset_id,
                collateral_risk=collateral_risk,
                dynamic_config_key=key,
                collateral_factor=collateral_factor,
                max_liquidation_bonus=max_bonus,
                liquidation_fee=fee,
            )
        )

    return V4SpokeParams(
        spoke=spoke.name,
        address=to_checksum(spoke.spoke),
        target_health_factor=thf,
        health_factor_for_max_bonus=hf_max_bonus,
        liquidation_bonus_factor=bonus_factor,
        reserves=tuple(reserves),
    )


def read_all_spokes(
    rpc: ArchiveRpc, block: int, spokes=V4_SPOKES
) -> tuple[list[V4SpokeParams], list[tuple[str, str]]]:
    """Read every spoke. Returns ``(params, failures)``; a dead spoke is not fatal."""
    out: list[V4SpokeParams] = []
    failures: list[tuple[str, str]] = []
    for spoke in spokes:
        try:
            out.append(read_spoke_params(rpc, spoke, block))
        except Exception as exc:  # noqa: BLE001 - a spoke may not be live at this block
            failures.append((spoke.name, f"{type(exc).__name__}: {exc}"))
    return out, failures


def dump_json(params: list[V4SpokeParams], block: int, path: Path) -> None:
    payload = {
        "block": block,
        "chain": "ethereum",
        "spokes": [
            {
                **{k: v for k, v in asdict(p).items() if k != "reserves"},
                "reserves": [asdict(r) for r in p.reserves],
            }
            for p in params
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2))


def feasibility_report(params: list[V4SpokeParams]) -> list[str]:
    """Flag reserves whose live config sits near V4's own legality boundary.

    ``maxLiquidationBonus * collateralFactor < 1`` is enforced on-chain, so every
    live reserve must pass. Reporting the headroom shows how much of the bonus
    range governance can actually reach for a given collateral factor - the
    constraint behind finding F3.
    """
    lines: list[str] = []
    for p in params:
        for r in p.reserves:
            if not r.is_collateral:
                continue
            ceiling = max_feasible_bonus(r.collateral_factor)
            headroom = ceiling - r.max_liquidation_bonus
            lines.append(
                f"{p.spoke:<18} {r.symbol:<22} CF={r.collateral_factor:>5} "
                f"maxBonus={r.max_liquidation_bonus:>6} ({r.max_bonus_pct:>5.2f}%) "
                f"ceiling={ceiling:>6} headroom={headroom:>6}"
            )
    return lines
