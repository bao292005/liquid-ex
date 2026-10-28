"""Grounding: mọi số còn lại trong câu trả lời của LLM phải có căn cứ (lớp 2 của F4).

Module thuần (không gọi mạng). Một số có căn cứ khi: bằng một fact (trong dung sai làm tròn),
hoặc có trong câu hỏi / ``context`` có cấu trúc, hoặc thuộc danh sách trắng nhỏ.
Địa chỉ, tx hash, URL và placeholder ``{{f3}}`` không bao giờ được coi là số.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from liqex.copilot.facts import LANGS, FactSet, format_value

REL_EPS = 1e-9
"""Sai số dấu phẩy động khi so hai float; không phải dung sai làm tròn."""

ROUNDING_HALF_STEP = 0.5
"""Số viết với d chữ số lẻ là bản làm tròn của x khi |số − x| ≤ 0,5·10^-d (nửa-lên như format_value)."""

MIN_SIG_DIGITS_ROUNDED = 2
"""Số đã làm tròn (không bằng đúng fact) phải có ≥2 chữ số có nghĩa; nếu không "2" sẽ khớp mọi HF từ 1,5 tới 2,5."""

CONTEXT_NUMERIC_KEYS = {"pct": "pct", "target_hf": "hf"}
"""Chỉ input người dùng tự chọn trên trang mới là số hợp lệ (F4: không nhận số kết quả từ trình duyệt)."""

WHITELIST_YEARS = frozenset({2025, 2026})
ORDINAL_MAX = 5
SPOKE_IDS = frozenset({13})

_MULT = {"k": 1e3, "K": 1e3, "nghìn": 1e3, "M": 1e6, "triệu": 1e6, "B": 1e9, "tỷ": 1e9}
_UNIT = {"%": "pct", "x": "mult", "×": "mult", "bps": "bps"}
_SUFFIX = r"%|×|x(?!\w)|bps(?!\w)|[kKMB](?!\w)|nghìn(?!\w)|triệu(?!\w)|tỷ(?!\w)"

_MASK_RE = re.compile(
    r"https?://\S+"
    r"|\{\{[^}]*\}\}"
    r"|0[xX][0-9a-fA-F]+"
    r"|\b(?=[0-9a-fA-F]*[a-fA-F])(?=[0-9a-fA-F]*\d)[0-9a-fA-F]{8,}\b"
)
_DATE_RE = re.compile(r"\b\d{1,2}/\d{1,2}/\d{4}\b|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}:\d{2}(?::\d{2})?\b")
_ORDINAL_BEFORE_RE = re.compile(r"(?:bước|step|mục|phần|lớp|cách|option|lựa chọn|#)\s*$", re.IGNORECASE)
_SPOKE_BEFORE_RE = re.compile(r"spoke\s*#?\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class Number:
    """Một số tìm thấy trong văn bản."""

    text: str
    value: float
    span: tuple[int, int]
    unit: str | None  # "usd" | "pct" | "mult" | "bps" | None
    decimals: int  # số chữ số lẻ đã viết
    scale: float = 1.0  # hậu tố nghìn/triệu/tỷ, K/M/B
    sig: int = 1  # số chữ số có nghĩa đã viết


@dataclass
class GroundingResult:
    ok: bool
    ungrounded: list[dict[str, Any]] = field(default_factory=list)
    matched: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _num_re(lang: str) -> re.Pattern[str]:
    g, d = (r"\.", ",") if lang == "vi" else (",", r"\.")
    body = (
        rf"\d{{1,3}}(?:{g}\d{{3}})+(?:{d}\d+)?"  # có nhóm nghìn
        rf"|\d+{d}\d+"  # thập phân đúng kiểu của lang
        rf"|\d+{g}\d+"  # thập phân kiểu ngôn ngữ kia (LLM hay viết lẫn), khi không thành nhóm nghìn
        r"|\d+"
    )
    return re.compile(
        rf"(?<![\w.,])(?P<sign>[-−])?(?:(?P<cur>\$)\s?)?(?P<body>{body})"
        rf"(?:\s?(?P<suf>{_SUFFIX})|(?!\w))"
    )


_RES = {lang: _num_re(lang) for lang in LANGS}


def _parse_body(body: str, lang: str) -> tuple[float, int, int]:
    """Chuỗi số -> (giá trị, số chữ số lẻ, số chữ số có nghĩa)."""
    g, d = (".", ",") if lang == "vi" else (",", ".")
    if re.fullmatch(rf"\d{{1,3}}(?:{re.escape(g)}\d{{3}})+(?:{re.escape(d)}\d+)?", body):
        body = body.replace(g, "").replace(d, ".")
    else:  # một dấu duy nhất, coi là dấu thập phân
        body = body.replace(",", ".")
    decimals = len(body.split(".")[1]) if "." in body else 0
    sig = len(body.replace(".", "").lstrip("0")) or 1
    return float(body), decimals, sig


def _mask(text: str, pattern: re.Pattern[str]) -> str:
    """Thay vùng khớp bằng khoảng trắng cùng độ dài để span vẫn đúng."""
    return pattern.sub(lambda m: " " * len(m.group(0)), text)


def extract_numbers(text: str, lang: str = "vi") -> list[Number]:
    """Tìm mọi số trong ``text`` theo quy ước của ``lang`` (vi: 62.304,77; en: 62,304.77).

    Bỏ qua địa chỉ/hash hex, URL và placeholder. Ngày/giờ vẫn được trả về (``check`` xếp vào danh sách trắng).
    """
    if lang not in LANGS:
        raise ValueError(f"lang phải là vi hoặc en: {lang!r}")
    out: list[Number] = []
    for m in _RES[lang].finditer(_mask(text, _MASK_RE)):
        value, decimals, sig = _parse_body(m.group("body"), lang)
        suf = m.group("suf")
        scale = _MULT.get(suf, 1.0) if suf else 1.0
        value *= scale
        if m.group("sign"):
            value = -value
        unit = "usd" if m.group("cur") else _UNIT.get(suf) if suf else None
        out.append(Number(text[m.start() : m.end()], value, m.span(), unit, decimals, scale, sig))
    return out


def _close(n: Number, ref: float) -> bool:
    """``n`` có phải bản làm tròn của ``ref`` (so trị tuyệt đối: "giảm 30%" ↔ -30) không."""
    diff = abs(abs(n.value) - abs(ref))
    eps = REL_EPS * max(1.0, abs(ref))
    if diff <= eps:
        return True
    tol = ROUNDING_HALF_STEP * 10.0 ** (-n.decimals) * n.scale
    return n.sig >= MIN_SIG_DIGITS_ROUNDED and diff <= tol + eps


def _candidates(n: Number, value: float, unit: str | None) -> list[float]:
    """Các dạng tương đương của một giá trị tham chiếu: 0,3 ↔ 30%."""
    out = [value]
    if n.unit == "pct" and unit != "pct":
        out.append(value * 100)
    if n.unit is None and unit == "pct":
        out.append(value / 100)
    return out


def _context_refs(node: Any, key: str | None = None) -> list[tuple[float, str | None]]:
    if isinstance(node, dict):
        return [r for k, v in node.items() for r in _context_refs(v, k)]
    if isinstance(node, list):
        return [r for v in node for r in _context_refs(v, key)]
    if key in CONTEXT_NUMERIC_KEYS and isinstance(node, (int, float)) and not isinstance(node, bool):
        return [(float(node), CONTEXT_NUMERIC_KEYS[key])]
    return []


def _whitelisted(n: Number, text: str, dates: list[tuple[int, int]]) -> bool:
    a, b = n.span
    if any(s <= a and b <= e for s, e in dates):
        return True
    if n.unit is not None or n.decimals or n.scale != 1.0 or n.value != int(n.value):
        return False
    v, before = int(n.value), text[max(0, a - 20) : a]
    if v in WHITELIST_YEARS:
        return True
    if v in SPOKE_IDS and _SPOKE_BEFORE_RE.search(before):
        return True
    if 1 <= v <= ORDINAL_MAX:
        line_start = text[:a].rsplit("\n", 1)[-1].strip() in ("", "-", "*")
        return bool(_ORDINAL_BEFORE_RE.search(before)) or (line_start and text[b : b + 1] in (".", ")"))
    return False


def _unsigned(text: str) -> str:
    return text.strip().lstrip("-−").strip()


def _rendered_texts(factset: FactSet, lang: str) -> dict[str, str]:
    """Chuỗi (bỏ dấu) mà ``format_value`` sinh ra cho từng fact số -> id.

    Số máy chủ tự in từ fact (vd. -0,0714 → "-0,07%") luôn có căn cứ dù chỉ có 1 chữ số có nghĩa; quy tắc
    ``MIN_SIG_DIGITS_ROUNDED`` chỉ áp cho số LLM tự làm tròn.
    """
    out: dict[str, str] = {}
    for f in factset:
        if isinstance(f.value, str) or f.unit == "date":
            continue
        out.setdefault(_unsigned(format_value(f, lang)), f.id)
    return out


def check(
    answer: str,
    factset: FactSet,
    *,
    question: str = "",
    context: dict[str, Any] | None = None,
    lang: str = "vi",
) -> GroundingResult:
    """Kiểm mọi số trong ``answer``. ``ok`` = không còn số nào thiếu căn cứ."""
    refs: list[tuple[float, str | None, str, str | None]] = [
        (float(f.value), f.unit, "fact", f.id) for f in factset if not isinstance(f.value, str)
    ]
    refs += [(q.value, q.unit, "question", None) for q in extract_numbers(question, lang)]
    refs += [(v, u, "context", None) for v, u in _context_refs(context or {})]
    rendered = _rendered_texts(factset, lang)
    dates = [m.span() for m in _DATE_RE.finditer(answer)]
    res = GroundingResult(ok=True)
    for n in extract_numbers(answer, lang):
        exact_id = rendered.get(_unsigned(n.text))
        hit = next((r for r in refs if any(_close(n, c) for c in _candidates(n, r[0], r[1]))), None)
        if hit is None and exact_id is not None:
            hit = (n.value, n.unit, "fact", exact_id)
        if hit is not None:
            res.matched.append({"text": n.text, "fact_id": hit[3], "source": hit[2]})
        elif _whitelisted(n, answer, dates):
            res.matched.append({"text": n.text, "fact_id": None, "source": "whitelist"})
        else:
            res.ungrounded.append({"text": n.text, "value": n.value, "span": list(n.span)})
    res.ok = not res.ungrounded
    return res
