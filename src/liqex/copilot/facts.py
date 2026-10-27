"""Fact: một con số có nguồn gốc. LLM không tự viết số, chỉ viết ``{{f3}}``; máy chủ thay bằng số thật.

Module này thuần (không gọi mạng). Định dạng số khớp ``web/src/format.ts``
(vi: dấu chấm hàng nghìn, dấu phẩy thập phân; en: ngược lại).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Any

UNITS = frozenset({"hf", "usd", "pct", "token", "block", "count", "bps", "date"})
KINDS = frozenset({"observed", "derived", "assumed"})
LANGS = frozenset({"vi", "en"})
TOOL_OUTPUT_MAX_CHARS = 6000

_ID_RE = re.compile(r"f[1-9][0-9]*")
_SYMBOL_RE = re.compile(r"[A-Za-z0-9._+-]{1,16}")
_ADDR_PREFIX_RE = re.compile(r"0[xX][0-9a-fA-F]{4}")
_PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")


# --------------------------------------------------------------------------- Fact


@dataclass(frozen=True)
class Source:
    """Con số này lấy từ đâu: tool nào, hợp đồng nào, hàm nào."""

    tool: str
    contract: str | None = None
    method: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.tool, str) or not self.tool:
            raise ValueError("source.tool phải là chuỗi không rỗng")
        for name in ("contract", "method"):
            v = getattr(self, name)
            if v is not None and not isinstance(v, str):
                raise ValueError(f"source.{name} phải là chuỗi hoặc None")


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _to_datetime(v: Any) -> datetime:
    """ISO-8601 (chuỗi) hoặc epoch giây (số) -> datetime UTC. Lỗi thì ValueError."""
    if isinstance(v, str):
        d = datetime.fromisoformat(v.strip())
        return d.replace(tzinfo=UTC) if d.tzinfo is None else d.astimezone(UTC)
    if _is_number(v):
        try:
            return datetime.fromtimestamp(v, tz=UTC)
        except (OverflowError, OSError) as e:
            raise ValueError(f"epoch ngoài phạm vi: {v!r}") from e
    raise ValueError(f"không đọc được ngày: {v!r}")


@dataclass(frozen=True)
class Fact:
    """Một sự thật có số: id ổn định, nhãn, giá trị, đơn vị, loại và nguồn."""

    id: str
    label: str
    value: float | str
    unit: str
    kind: str
    source: Source

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _ID_RE.fullmatch(self.id):
            raise ValueError(f"id không hợp lệ: {self.id!r} (cần dạng f1, f2, ...)")
        if not isinstance(self.label, str) or not self.label.strip():
            raise ValueError("label phải là chuỗi không rỗng")
        if self.unit not in UNITS:
            raise ValueError(f"unit không hợp lệ: {self.unit!r}")
        if self.kind not in KINDS:
            raise ValueError(f"kind không hợp lệ: {self.kind!r}")
        if not isinstance(self.source, Source):
            raise TypeError("source phải là Source")
        if self.unit == "date":
            try:
                _to_datetime(self.value)
            except (ValueError, TypeError) as e:
                raise ValueError(f"giá trị ngày không hợp lệ: {self.value!r}") from e
        elif not _is_number(self.value):
            raise ValueError(f"giá trị phải là số hữu hạn (unit={self.unit}): {self.value!r}")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- FactSet


class FactSet:
    """Sổ đăng ký fact của một lượt hỏi. Cấp id f1, f2, ... theo thứ tự thêm vào."""

    def __init__(self) -> None:
        self._facts: dict[str, Fact] = {}

    def add(
        self,
        label: str,
        value: float | str,
        unit: str,
        kind: str,
        source: Source | dict[str, Any],
    ) -> Fact:
        """Tạo Fact mới với id kế tiếp và lưu lại. Dữ liệu sai thì ValueError, không cấp id."""
        src = source if isinstance(source, Source) else Source(**source)
        fact = Fact(f"f{len(self._facts) + 1}", label, value, unit, kind, src)
        self._facts[fact.id] = fact
        return fact

    def get(self, fact_id: str) -> Fact | None:
        return self._facts.get(fact_id)

    def __contains__(self, fact_id: object) -> bool:
        return fact_id in self._facts

    def __len__(self) -> int:
        return len(self._facts)

    def __iter__(self) -> Iterator[Fact]:
        return iter(self._facts.values())

    def to_list(self) -> list[dict[str, Any]]:
        """Dạng đầy đủ (kèm source) để trả cho UI."""
        return [f.to_dict() for f in self]

    def to_llm_json(self) -> str:
        """JSON gọn cho LLM: chỉ id, nhãn, giá trị, đơn vị, loại (không kèm source)."""
        rows = [{"id": f.id, "label": f.label, "value": f.value, "unit": f.unit, "kind": f.kind} for f in self]
        return json.dumps(rows, ensure_ascii=False, separators=(",", ":"))


# --------------------------------------------------------------------------- symbol


def sanitize_symbol(symbol: Any, address: Any) -> str:
    """Chống prompt injection qua tên token.

    Chỉ nhận ``[A-Za-z0-9._+-]`` dài tối đa 16 ký tự. Sai thì trả ``?`` + 6 ký tự đầu của địa chỉ
    (vd. ``?0xA0b8``); địa chỉ cũng hỏng thì chỉ trả ``?``.
    """
    if isinstance(symbol, str) and _SYMBOL_RE.fullmatch(symbol):
        return symbol
    if isinstance(address, str) and _ADDR_PREFIX_RE.fullmatch(address[:6]):
        return "?" + address[:6]
    return "?"


# --------------------------------------------------------------------------- format


def _group(v: float,digits: int, lang: str) -> str:
    """Làm tròn nửa-lên theo giá trị chính xác của số (như Intl.NumberFormat) rồi thêm dấu nhóm."""
    with localcontext() as ctx:
        ctx.prec = 400
        d = Decimal(v).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
        body = format(abs(d), f",.{digits}f")
    if lang == "vi":
        body = body.translate({ord(","): ".", ord("."): ","})
    return ("-" if d.is_signed() else "") + body


def _token_digits(v: float) -> int:
    a = abs(v)
    return 2 if a >= 1000 else 4 if a >= 1 else 5 if a >= 0.01 else 6


def format_value(fact: Fact, lang: str = "vi") -> str:
    """Số đã định dạng theo đơn vị và ngôn ngữ, khớp ``format.ts`` (hf 5 số lẻ, usd/pct 2, token tự co giãn)."""
    if lang not in LANGS:
        raise ValueError(f"lang phải là vi hoặc en: {lang!r}")
    v, unit = fact.value, fact.unit
    if unit == "date":
        d = _to_datetime(v)
        if lang == "vi":
            return f"{d:%d/%m/%Y · %H:%M} UTC"
        return f"{d:%Y-%m-%d %H:%M} UTC"
    assert not isinstance(v, str)
    if unit == "hf":
        return _group(v, 5, lang)
    if unit == "usd":
        return "$" + _group(v, 2, lang)
    if unit == "pct":
        return _group(v, 2, lang) + "%"
    if unit == "token":
        return _group(v, _token_digits(v), lang)
    if unit == "bps":
        return _group(v, 0 if float(v).is_integer() else 2, lang) + " bps"
    return _group(v, 0, lang)  # block, count


# --------------------------------------------------------------------------- placeholder


def render_placeholders(text: str, factset: FactSet, lang: str = "vi") -> tuple[str, list[str]]:
    """Thay ``{{f3}}`` bằng số đã định dạng. Trả (văn bản, danh sách id không tồn tại).

    Placeholder sai id được giữ nguyên trong văn bản để người gọi quyết định (cho LLM viết lại 1 lần).
    """
    missing: list[str] = []

    def sub(m: re.Match[str]) -> str:
        fact = factset.get(m.group(1))
        if fact is None:
            if m.group(1) not in missing:
                missing.append(m.group(1))
            return m.group(0)
        return format_value(fact, lang)

    return _PLACEHOLDER_RE.sub(sub, text), missing


# --------------------------------------------------------------------------- truncate


def _dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str)


def _walk(node: Any) -> Iterator[Any]:
    yield node
    for child in node.values() if isinstance(node, dict) else node if isinstance(node, list) else ():
        yield from _walk(child)


def truncate_tool_output(obj: Any, max_chars: int = TOOL_OUTPUT_MAX_CHARS) -> str:
    """JSON gọn, luôn hợp lệ và không dài quá ``max_chars``.

    Vượt giới hạn thì bỏ dần phần tử cuối của danh sách dài nhất (rồi cắt chuỗi dài nhất)
    và đặt ``"truncated": true`` ở gốc nếu gốc là dict.
    """
    s = _dumps(obj)
    if len(s) <= max_chars:
        return s
    data = json.loads(s)  # bản sao sâu, chỉ chứa kiểu JSON
    if isinstance(data, dict):
        data["truncated"] = True
    while True:
        s = _dumps(data)
        if len(s) <= max_chars:
            return s
        lists = [n for n in _walk(data) if isinstance(n, list) and n]
        if lists:
            max(lists, key=lambda n: len(_dumps(n))).pop()
            continue
        holders = [
            (n, k)
            for n in _walk(data)
            if isinstance(n, dict)
            for k, v in n.items()
            if isinstance(v, str) and len(v) > 16
        ]
        if not holders:
            return _dumps({"truncated": True})[:max_chars]
        n, k = max(holders, key=lambda h: len(h[0][h[1]]))
        n[k] = n[k][: len(n[k]) // 2]
