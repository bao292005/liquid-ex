"""Liên kết chat → trang (F4): máy chủ tự dựng, LLM không bao giờ viết URL.

Đầu vào là danh sách ``tool_calls`` của :class:`~liqex.copilot.agent.AgentResult` (``{name, args, ok, ...}``).
Chỉ lời gọi thành công mới sinh link, và mọi giá trị đưa vào ``params`` được kiểm lại bằng regex/danh sách trắng
(``args`` ghi trong log là bản LLM gửi, chưa chuẩn hóa). Kết quả là ``{label, path, params}``; web dựng nút bằng
``href(path, params)``. Chỉ đưa vào các tham số mà trang ĐÃ đọc: ``/simulate`` đọc ``address``, ``spoke``;
``/case`` đọc ``tx``, ``user``, ``log``.

Thêm trang mới (``/stress``, ``/xray``, ``/sandbox``): viết một hàm ``(args, lang) -> list[Link]`` rồi
``@register("tên_tool")``; ``path`` phải nằm trong ``ALLOWED_PATHS``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from liqex.chain.abi import to_checksum
from liqex.config.addresses import V4_SPOKES_BY_NAME
from liqex.copilot import stress_service

Link = dict[str, Any]
Builder = Callable[[dict[str, Any], str], list[Link]]

# Lát 1: /simulate, /case; Lát 2: /stress (``address``, ``scenario``). /xray, /sandbox mở khi trang đọc được tham số.
ALLOWED_PATHS = frozenset({"/simulate", "/case", "/stress"})

_ADDR_RE = re.compile(r"0x[0-9a-fA-F]{40}")
_TX_RE = re.compile(r"0x[0-9a-fA-F]{64}")

BUILDERS: dict[str, Builder] = {}


def register(tool_name: str) -> Callable[[Builder], Builder]:
    """Đăng ký hàm dựng link cho một tool."""

    def deco(fn: Builder) -> Builder:
        BUILDERS[tool_name] = fn
        return fn

    return deco


def _address(v: Any) -> str | None:
    if isinstance(v, str) and _ADDR_RE.fullmatch(v.strip()):
        return to_checksum(v.strip())
    return None


def _tx(v: Any) -> str | None:
    if isinstance(v, str) and _TX_RE.fullmatch(v.strip()):
        return v.strip().lower()
    return None


def _spoke(v: Any) -> str | None:
    return v if isinstance(v, str) and v in V4_SPOKES_BY_NAME else None


def _log_index(v: Any) -> str | None:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        return None
    return str(v)


def _text(lang: str, vi: str, en: str) -> str:
    return en if lang == "en" else vi


def _simulate_link(args: dict[str, Any], lang: str) -> list[Link]:
    address = _address(args.get("address"))
    if address is None:
        return []
    params = {"address": address}
    spoke = _spoke(args.get("spoke"))
    if spoke is not None:
        params["spoke"] = spoke
    label = _text(lang, "Mở trong Mô phỏng V4", "Open in V4 Simulator")
    return [{"label": label, "path": "/simulate", "params": params}]


for _tool in ("get_positions", "liquidation_distance", "rescue_options", "simulate_price_change"):
    register(_tool)(_simulate_link)


@register("explain_liquidation")
def _case_link(args: dict[str, Any], lang: str) -> list[Link]:
    tx = _tx(args.get("tx"))
    if tx is None:
        return []
    params = {"tx": tx}
    user = _address(args.get("user"))
    if user is not None:
        params["user"] = user
    log = _log_index(args.get("log_index"))
    if log is not None:
        params["log"] = log
    return [
        {
            "label": _text(lang, "Mở vụ thanh lý", "Open the liquidation"),
            "path": "/case",
            "params": params,
        }
    ]


@register("stress_test")
def _stress_link(args: dict[str, Any], lang: str) -> list[Link]:
    address = _address(args.get("address"))
    scenario = args.get("scenario")
    if address is None or scenario not in stress_service.SCENARIOS:
        return []
    params = {"address": address, "scenario": scenario}
    label = _text(lang, "Mở trong Stress test", "Open in Stress test")
    return [{"label": label, "path": "/stress", "params": params}]


def build_links(tool_calls: list[dict[str, Any]], lang: str = "vi") -> list[Link]:
    """Link cho các tool call thành công, theo thứ tự gọi, bỏ trùng (cùng path + params)."""
    lang = "en" if lang == "en" else "vi"
    out: list[Link] = []
    seen: set[tuple[str, tuple[tuple[str, str], ...]]] = set()
    for c in tool_calls:
        builder = BUILDERS.get(c.get("name"))
        args = c.get("args")
        if builder is None or not c.get("ok") or not isinstance(args, dict):
            continue
        for link in builder(args, lang):
            if link["path"] not in ALLOWED_PATHS:
                continue
            key = (link["path"], tuple(sorted(link["params"].items())))
            if key not in seen:
                seen.add(key)
                out.append(link)
    return out
