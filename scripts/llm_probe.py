"""Thăm dò model LLM ứng viên qua OrcaRouter để chọn LLM_MODEL (kế hoạch mục 9.2, Q5).

    uv run python scripts/llm_probe.py --dry-run   # không gọi mạng: in cấu hình (đã che key) và các bước sẽ làm
    uv run python scripts/llm_probe.py             # CHỦ DỰ ÁN tự chạy: gọi GET /models và thử từng ứng viên

Không đoán ID: chỉ thử id có trong GET /models chứa một chuỗi của LLM_CANDIDATES (không phân biệt hoa thường).
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from dataclasses import dataclass, field
from typing import Any

from liqex.copilot.llm import (
    FORBIDDEN_MODELS,
    LLMError,
    OpenAICompatible,
    host_of,
    load_env,
    mask_key,
)
from liqex.copilot.tools import TOOLS, ToolError, openai_tool_specs

MAX_IDS_PER_CANDIDATE = 3
PROBE_MAX_TOKENS = 300
WALLET = "0x" + "11" * 20

# (tên, câu hỏi, tool_choice, tool mong đợi; None = không được gọi tool)
CASES: list[tuple[str, str, Any, str | None]] = [
    ("tool_params", "What are the Aave V4 liquidation parameters of the Main spoke? Use a tool.", "auto",
     "get_spoke_params"),
    ("tool_wallet", f"Show the Aave V4 positions of wallet {WALLET}. Use a tool.", "auto", "get_positions"),
    ("choice_none", "What are the Aave V4 liquidation parameters of the Main spoke?", "none", None),
    ("forced", "Tell me about Aave.", {"type": "function", "function": {"name": "get_research_findings"}},
     "get_research_findings"),
    ("parallel", f"Show the V4 positions of {WALLET} AND the V4 parameters of the Main spoke. Use tools.", "auto",
     None),
]


@dataclass
class Config:
    base_url: str | None
    api_key: str | None
    model: str
    candidates: list[str]
    price_in: float | None
    price_out: float | None


def _price(name: str) -> float | None:
    raw = (os.environ.get(name) or "").strip()
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


def read_config() -> Config:
    load_env()
    cands = [c.strip() for c in (os.environ.get("LLM_CANDIDATES") or "glm-5,glm-4.1").split(",") if c.strip()]
    return Config(
        base_url=os.environ.get("LLM_BASE_URL") or None,
        api_key=os.environ.get("LLM_API_KEY") or None,
        model=(os.environ.get("LLM_MODEL") or "").strip(),
        candidates=cands,
        price_in=_price("LLM_PRICE_INPUT_PER_MTOK"),
        price_out=_price("LLM_PRICE_OUTPUT_PER_MTOK"),
    )


def dry_run(cfg: Config) -> int:
    print("== llm_probe --dry-run (không gọi mạng) ==")
    print(f"LLM_BASE_URL host : {host_of(cfg.base_url)}")
    print(f"LLM_API_KEY       : {mask_key(cfg.api_key)}")
    print(f"LLM_MODEL         : {cfg.model or '(trống: sẽ ghim sau khi probe + eval)'}")
    if cfg.model in FORBIDDEN_MODELS:
        print(f"  CẢNH BÁO: không dùng {cfg.model}")
    print(f"LLM_CANDIDATES    : {', '.join(cfg.candidates)}")
    print(f"Giá /MTok in/out  : {cfg.price_in}/{cfg.price_out} (trống thì chỉ báo token)")
    print(f"Tool gửi kèm      : {len(openai_tool_specs())} ({', '.join(TOOLS)})")
    print("\nSẽ làm khi chạy thật:")
    print("  1. GET {LLM_BASE_URL}/models, lọc id chứa một ứng viên (không phân biệt hoa thường).")
    print(f"     Không khớp ứng viên nào: in danh sách model có sẵn rồi dừng. Tối đa {MAX_IDS_PER_CANDIDATE} id/ứng viên.")
    print("  2. Với mỗi id, chạy các ca:")
    for name, q, choice, want in CASES:
        c = choice if isinstance(choice, str) else f"function:{choice['function']['name']}"
        print(f"     - {name:12s} tool_choice={c:30s} mong đợi={want or ('không tool' if name == 'choice_none' else 'ghi nhận')}")
    print("  3. Kiểm args là JSON hợp lệ và qua validate của tool; in bảng so sánh.")
    return 0


@dataclass
class Row:
    model_id: str
    seen_models: set[str] = field(default_factory=set)
    right_tool: int = 0
    tool_cases: int = 0
    schema_errors: int = 0
    calls_checked: int = 0
    none_ok: bool | None = None
    forced_ok: bool | None = None
    parallel_calls: int | None = None
    errors: int = 0
    latencies: list[float] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0


def match_candidates(ids: list[str], candidates: list[str]) -> dict[str, list[str]]:
    """id có chứa chuỗi ứng viên (không phân biệt hoa thường). Không bao giờ đoán id."""
    return {c: sorted(i for i in ids if c.lower() in i.lower()) for c in candidates}


def schema_ok(name: str, arguments_json: str) -> bool:
    try:
        args = json.loads(arguments_json or "{}")
        TOOLS[name].validate(args if isinstance(args, dict) else {"_": args})
    except (ValueError, KeyError, ToolError, TypeError):
        return False
    return True


def probe_model(cfg: Config, model_id: str) -> Row:
    row = Row(model_id)
    p = OpenAICompatible(base_url=cfg.base_url, api_key=cfg.api_key, model=model_id)
    specs = openai_tool_specs()
    for name, question, choice, want in CASES:
        msgs = [{"role": "system", "content": "You answer questions about Aave using the provided tools."},
                {"role": "user", "content": question}]
        t0 = time.perf_counter()
        try:
            r = p.complete(msgs, specs, max_tokens=PROBE_MAX_TOKENS, tool_choice=choice)
        except LLMError as exc:
            row.errors += 1
            print(f"  {model_id} / {name}: {exc}")
            continue
        row.latencies.append(time.perf_counter() - t0)
        row.prompt_tokens += r.usage.prompt_tokens
        row.completion_tokens += r.usage.completion_tokens
        if r.model:
            row.seen_models.add(r.model)
        for tc in r.tool_calls:
            if tc.name in TOOLS:
                row.calls_checked += 1
                row.schema_errors += not schema_ok(tc.name, tc.arguments_json)
        if name == "choice_none":
            row.none_ok = not r.tool_calls
        elif name == "parallel":
            row.parallel_calls = len(r.tool_calls)
        else:
            ok = bool(r.tool_calls) and r.tool_calls[0].name == want
            if name == "forced":
                row.forced_ok = ok
            else:
                row.tool_cases += 1
                row.right_tool += ok
    return row


def _cost(cfg: Config, row: Row) -> str:
    if cfg.price_in is None or cfg.price_out is None:
        return "-"
    return f"${row.prompt_tokens * cfg.price_in / 1e6 + row.completion_tokens * cfg.price_out / 1e6:.4f}"


def print_table(cfg: Config, rows: list[Row]) -> None:
    head = ["model id", "response.model", "đúng tool", "lỗi schema", "none", "ép tool", "song song",
            "trễ tv/max (s)", "tok in/out", "chi phí", "lỗi"]
    print(" | ".join(head))
    for r in rows:
        lat = f"{statistics.median(r.latencies):.1f}/{max(r.latencies):.1f}" if r.latencies else "-"
        print(" | ".join([
            r.model_id, ",".join(sorted(r.seen_models)) or "-", f"{r.right_tool}/{r.tool_cases}",
            f"{r.schema_errors}/{r.calls_checked}", str(r.none_ok), str(r.forced_ok), str(r.parallel_calls),
            lat, f"{r.prompt_tokens}/{r.completion_tokens}", _cost(cfg, r), str(r.errors),
        ]))


def list_models(cfg: Config) -> list[str]:
    from openai import OpenAI, OpenAIError

    try:
        page = OpenAI(base_url=cfg.base_url, api_key=cfg.api_key, max_retries=1, timeout=30).models.list()
        return sorted(m.id for m in page.data)
    except OpenAIError as exc:
        raise LLMError(f"GET /models thất bại ({type(exc).__name__}) tại {host_of(cfg.base_url)}.") from None


def live(cfg: Config) -> int:
    if not cfg.api_key:
        print("LLM_API_KEY đang trống.")
        return 2
    try:
        ids = list_models(cfg)
    except LLMError as exc:
        print(exc)
        return 2
    matches = match_candidates(ids, cfg.candidates)
    for c, found in matches.items():
        print(f"Ứng viên {c!r}: {', '.join(found) if found else 'KHÔNG có id nào khớp, bỏ qua (không đoán)'}")
    targets = [i for found in matches.values() for i in found[:MAX_IDS_PER_CANDIDATE] if i not in FORBIDDEN_MODELS]
    if not targets:
        print(f"\nKhông có ứng viên nào. {len(ids)} model có sẵn:")
        for i in ids:
            print(f"  {i}")
        return 1
    rows = [probe_model(cfg, m) for m in dict.fromkeys(targets)]
    print()
    print_table(cfg, rows)
    print("\nChọn model bằng eval_copilot.py --live --model <id> rồi ghim vào LLM_MODEL.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="không gọi mạng; in cấu hình và kế hoạch")
    a = ap.parse_args(argv)
    cfg = read_config()
    if a.dry_run:
        return dry_run(cfg)
    return live(cfg)


if __name__ == "__main__":
    sys.exit(main())
