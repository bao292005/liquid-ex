"""Build stress-test price paths from the Aave V3 Core oracle (plan section 5.2).

Usage::

    uv run python scripts/build_price_paths.py --scenario all --dry-run
    uv run python scripts/build_price_paths.py --scenario oct2025 --limit 10
    uv run python scripts/build_price_paths.py --scenario all

Writes ``data/price_paths/{scenario}.json``. Progress is checkpointed to
``{scenario}.partial.json``; rerunning resumes from it (the asset list is taken from the
partial file, so no registry re-read is needed). A complete file is skipped unless ``--force``.

MUST VERIFY BEFORE A REAL BUILD: the plan marks ``getAssetsPrices(address[])`` on oracle
``0x54586bE62E3c3580375aE3723C145253060Ca0C2`` as "phải xác minh trước". Check once at the
scenario start block that it returns one price per asset and that each equals
``getAssetPrice(asset)`` (e.g. with ``--limit 1`` and ``cast call``) before running the full
build. The batch call reverts as a whole if any single asset has no price source.

``--dry-run`` makes no network call: it prints grid points, expected calls and the asset list
(from ``--assets`` if given; otherwise it says an RPC is needed to list them).
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from liqex.ingest import price_path as pp

ROOT = Path(__file__).resolve().parents[1]

# Registry read cost per reserve: getReserveData + symbol + decimals (getReservesList once).
_REGISTRY_CALLS_PER_ASSET = 3


def _parse_assets(text: str | None) -> list[pp.AssetSpec] | None:
    """``ADDR[:SYMBOL[:DECIMALS]],...`` -> specs (static list, no RPC)."""
    if not text:
        return None
    specs = []
    for item in text.split(","):
        parts = item.strip().split(":")
        addr = parts[0]
        symbol = parts[1] if len(parts) > 1 else "?"
        decimals = int(parts[2]) if len(parts) > 2 else 18
        specs.append(pp.AssetSpec(addr, symbol, decimals))
    return specs


def dry_run(scenarios: list[str], step: int, limit: int | None, assets, out=print) -> None:
    total = 0
    for name in scenarios:
        start, end = pp.SCENARIOS[name]
        n_grid = len(pp.grid(start, end, step))
        calls = pp.plan_calls(name, step, limit)
        total += calls
        out(
            f"[{name}] blocks {start:,}-{end:,} ({end - start + 1:,} blocks), step {step}: "
            f"{n_grid:,} grid points, {calls:,} getAssetsPrices calls"
            + (f" (--limit {limit})" if limit is not None else "")
        )
    out(f"Total getAssetsPrices calls: {total:,} (oracle {pp.ORACLE})")
    if assets:
        out(f"Assets ({len(assets)}, static list): " + ", ".join(a.symbol for a in assets))
    else:
        out(
            "Assets: cần RPC để liệt kê tài sản (V3 Core reserve registry); "
            f"+1 getReservesList and ~{_REGISTRY_CALLS_PER_ASSET} calls per reserve "
            "per scenario. Pass --assets to list them offline."
        )
    out("Dry run: no network call made.")


def build(
    name: str,
    rpc,
    step: int,
    limit: int | None,
    assets,
    base: Path,
    force: bool = False,
    out=print,
) -> Path | None:
    start, end = pp.SCENARIOS[name]
    final, part = pp.file_for(name, base), pp.file_for(name, base, partial=True)
    if final.exists() and not force:
        existing = pp.load_file(final)
        if existing.complete and existing.step == step:
            out(f"[{name}] already complete: {final}")
            return final

    partial = None
    if part.exists():
        partial = pp.load_file(part)
        if partial.step != step:
            out(f"[{name}] ignoring partial with step {partial.step} != {step}")
            partial = None
        else:
            out(f"[{name}] resuming from {partial.n_points} points")
    if partial is None and not assets:
        assets = pp.list_assets(rpc, start)
        out(f"[{name}] {len(assets)} assets from V3 Core registry at block {start}")

    def checkpoint(path: pp.PricePath) -> None:
        pp.save(path, part)
        out(f"[{name}] {path.n_points} points")

    opts = {"limit": limit, "partial": partial, "checkpoint": checkpoint}
    path = pp.build_path(rpc, name, start, end, step, assets or (), **opts)
    if path.complete:
        pp.save(path, final)
        part.unlink(missing_ok=True)
        out(f"[{name}] done: {path.n_points} points -> {final}")
        return final
    pp.save(path, part)
    out(f"[{name}] partial: {path.n_points} points -> {part} (rerun without --limit to finish)")
    return part


def _default_rpc():
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    from liqex.chain.rpc import ArchiveRpc

    return ArchiveRpc()


def main(argv: list[str] | None = None, rpc_factory: Callable = _default_rpc) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--scenario", choices=[*pp.SCENARIOS, "all"], required=True)
    ap.add_argument("--step", type=int, default=pp.STEP)
    ap.add_argument("--dry-run", action="store_true", help="print the plan, no network")
    ap.add_argument("--limit", type=int, help="only the first N grid points")
    ap.add_argument("--assets", help="static list ADDR[:SYMBOL[:DECIMALS]],... (skip registry)")
    ap.add_argument("--out", type=Path, default=pp.PRICE_PATH_DIR)
    ap.add_argument("--force", action="store_true", help="rebuild even if complete")
    args = ap.parse_args(argv)

    scenarios = list(pp.SCENARIOS) if args.scenario == "all" else [args.scenario]
    assets = _parse_assets(args.assets)
    if args.dry_run:
        dry_run(scenarios, args.step, args.limit, assets)
        return 0

    rpc = rpc_factory()
    for name in scenarios:
        build(name, rpc, args.step, args.limit, assets, args.out, args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
