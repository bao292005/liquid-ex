"""``POST /api/chat`` của Credit Copilot (F4): một lượt hỏi → agent (LLM + tool) → câu trả lời có kiểm chứng.

Ràng buộc an toàn (kế hoạch mục 7): chỉ nhận request từ localhost (API không xác thực, mỗi lượt tốn token và quota
RPC của chủ máy); ``context`` kiểm bằng chính validator của tools.py trước khi dùng; trần token theo ngày UTC đếm
trong tiến trình; lỗi provider luôn báo chung chung (không lộ key/URL/model nội bộ). Link do máy chủ dựng
(:mod:`liqex.copilot.links`), LLM không viết URL.

Agent hiện nhận MỘT câu hỏi (``answer(question, ...)``), nên route dùng tin nhắn ``user`` cuối cùng; các tin trước
được kiểm giới hạn nhưng chưa được đưa vào prompt.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from liqex.api.service import ApiError
from liqex.copilot import agent, prompts
from liqex.copilot import tools as T
from liqex.copilot.links import build_links
from liqex.copilot.llm import ChatProvider, LLMError, OpenAICompatible, env_int, load_env

log = logging.getLogger("liqex.api.copilot")
router = APIRouter()

MAX_MESSAGES = 20
MAX_MESSAGE_CHARS = 2000
DEFAULT_DAILY_TOKEN_CAP = 200_000
LOCAL_HOSTS = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1"})
CONTEXT_SOURCES = frozenset({"simulate", "stress", "xray", "sandbox", "case"})

NOT_CONFIGURED = "Copilot chưa sẵn sàng: thiếu cấu hình LLM. Chạy scripts/llm_probe.py để kiểm tra rồi ghim model vào LLM_MODEL."
LLM_DOWN = "Dịch vụ LLM tạm thời không trả lời. Hãy thử lại sau ít phút."


# -- trần token theo ngày -------------------------------------------------


class DailyTokenBudget:
    """Đếm token đã dùng trong ngày UTC (trong tiến trình; khởi động lại thì về 0)."""

    def __init__(self, now: Callable[[], datetime] | None = None) -> None:
        self._now = now or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        self._day = self._now().date()
        self._used = 0

    def _roll(self) -> None:
        today = self._now().date()
        if today != self._day:
            self._day, self._used = today, 0

    @property
    def used(self) -> int:
        with self._lock:
            self._roll()
            return self._used

    def exhausted(self, cap: int) -> bool:
        """``cap <= 0`` tắt chat; ngược lại hết khi đã dùng từ ``cap`` token trở lên."""
        return cap <= 0 or self.used >= cap

    def add(self, usage: dict[str, int]) -> None:
        tokens = int(usage.get("prompt_tokens", 0)) + int(usage.get("completion_tokens", 0))
        with self._lock:
            self._roll()
            self._used += max(0, tokens)


BUDGET = DailyTokenBudget()


def daily_cap() -> int:
    load_env()
    return env_int("LLM_DAILY_TOKEN_CAP", DEFAULT_DAILY_TOKEN_CAP)


# -- phụ thuộc (test ghi đè bằng app.dependency_overrides) ----------------

_provider: ChatProvider | None = None
_provider_lock = threading.Lock()


def get_provider() -> ChatProvider:
    """Tạo provider lười, dùng lại cho các request sau. Mọi lỗi cấu hình → 503 chung chung."""
    global _provider
    with _provider_lock:
        if _provider is None:
            try:
                _provider = OpenAICompatible()
            except LLMError as exc:
                log.warning("LLM not configured: %s", exc)  # thông điệp LLMError không chứa key
                raise ApiError(503, "llm_not_configured", NOT_CONFIGURED) from None
        return _provider


def get_deps() -> T.Deps | None:
    return None  # tool tự dùng RPC dùng chung (service.get_rpc)


def get_limits() -> agent.Limits:
    return agent.Limits.from_env()


def require_local(request: Request) -> None:
    host = request.client.host if request.client else None
    if host not in LOCAL_HOSTS:
        raise ApiError(
            403, "forbidden", "Chat Copilot chỉ nhận yêu cầu từ chính máy chủ này (localhost)."
        )


# -- context có cấu trúc --------------------------------------------------

_ALIASES = {"log": "log_index", "target": "target_hf"}
_FIELDS = frozenset(
    {
        "address",
        "spoke",
        "block",
        "tx",
        "user",
        "log_index",
        "moves",
        "target_hf",
        "scenario",
        "sample",
        "from",
    }
)


def _bad_context(message: str) -> ApiError:
    return ApiError(422, "invalid_context", f"context không hợp lệ: {message}")


def _check(field: str, fn: Callable[..., Any], *args: Any) -> Any:
    try:
        return fn(*args)
    except T.ToolError as exc:
        raise _bad_context(f"{field}: {exc.message}") from None


def validate_context(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    """Kiểm ``context`` bằng validator của tools.py; trả dict chuẩn (khóa như args của tool) hoặc ``None``.

    Chỉ nhận tham số cấu trúc (không nhận số kết quả như HF/USD từ trang). ``log``/``target`` là tên ngắn của
    ``log_index``/``target_hf``.
    """
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise _bad_context("phải là một đối tượng.")
    src: dict[str, Any] = {}
    for key, value in raw.items():
        name = _ALIASES.get(key, key)
        if name not in _FIELDS:
            raise _bad_context("có trường không được hỗ trợ.")
        if name in src:
            raise _bad_context(f"{name} được gửi hai lần.")
        if value is not None:
            src[name] = value
    out: dict[str, Any] = {}
    checks: dict[str, Callable[[Any], Any]] = {
        "address": T.validate_address,
        "user": lambda v: T.validate_address(v, "user"),
        "spoke": T.validate_spoke,
        "block": T.validate_block,
        "tx": T.validate_tx,
        "log_index": lambda v: T.validate_log_index(v, "log"),
        "target_hf": lambda v: T.validate_target_hf(v, "target"),
        "scenario": T.validate_scenario,
        "sample": T.validate_sample,
        "moves": T.validate_moves,
    }
    for name, fn in checks.items():
        if name in src:
            out[name] = _check(name, fn, src[name])
    if "from" in src:
        if src["from"] not in CONTEXT_SOURCES:
            raise _bad_context("from: nguồn không hợp lệ.")
        out["from"] = src["from"]
    return out or None


# -- endpoint -------------------------------------------------------------


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)


class ChatBody(BaseModel):
    messages: list[Message] = Field(min_length=1, max_length=MAX_MESSAGES)
    context: dict[str, Any] | None = None
    lang: Literal["vi", "en"] = "vi"


def provider_factory() -> Callable[[], ChatProvider]:
    """Dependency trả hàm tạo provider (gọi muộn, sau khi context và trần token đã qua kiểm)."""
    return get_provider


@router.post("/api/chat", dependencies=[Depends(require_local)])
def chat(
    body: ChatBody,
    make_provider: Annotated[Callable[[], ChatProvider], Depends(provider_factory)],
    deps: Annotated[T.Deps | None, Depends(get_deps)],
    limits: Annotated[agent.Limits, Depends(get_limits)],
) -> dict[str, Any]:
    last = body.messages[-1]
    if last.role != "user":
        raise ApiError(422, "invalid_request", "Tin nhắn cuối cùng phải là của người dùng.")
    context = validate_context(body.context)
    if BUDGET.exhausted(daily_cap()):
        raise ApiError(
            429,
            "daily_token_cap",
            "Đã hết hạn mức token trong ngày của Copilot. Hãy thử lại vào ngày mai (giờ UTC) hoặc nâng LLM_DAILY_TOKEN_CAP.",
        )
    provider = make_provider()
    try:
        res = agent.answer(
            last.content,
            provider=provider,
            deps=deps,
            context=context,
            lang=body.lang,
            limits=limits,
        )
    except LLMError as exc:
        log.warning("LLM error: %s", type(exc).__name__)
        raise ApiError(503, "llm_unavailable", LLM_DOWN) from None
    BUDGET.add(res.usage)
    return {
        "answer": res.answer,
        "facts": res.facts,
        "links": build_links(res.tool_calls, body.lang),
        "tool_calls": res.tool_calls,
        "usage": res.usage,
        "model": res.model,
        "grounding": res.grounding,
        "hidden": res.hidden,
        "warning": res.warning,
        "disclaimer": prompts.text(prompts.DISCLAIMER, body.lang),
    }
