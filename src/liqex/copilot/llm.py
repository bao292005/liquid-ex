"""Provider LLM cho Credit Copilot: giao diện chung, client OpenAI-compatible (OrcaRouter) và FakeLLM cho test.

Đọc cấu hình từ biến môi trường (``LLM_BASE_URL``, ``LLM_API_KEY``, ``LLM_MODEL``...), nạp ``.env`` qua
python-dotenv. Không bao giờ in key; lỗi provider được báo chung chung (không lộ key hay URL đầy đủ).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from openai import OpenAIError

log = logging.getLogger("liqex.copilot.llm")

ROOT = Path(__file__).resolve().parents[3]
FORBIDDEN_MODELS = frozenset({"orcarouter/auto"})


class LLMError(Exception):
    """Lỗi phía provider hoặc cấu hình; thông điệp an toàn để hiện cho người dùng."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments_json: str


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class LLMResponse:
    content: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    model: str | None = None


class ChatProvider(Protocol):
    model: str

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        *,
        max_tokens: int,
        tool_choice: str = "auto",
    ) -> LLMResponse: ...


# --------------------------------------------------------------------------- cấu hình


def load_env() -> None:
    """Nạp ``.env`` ở gốc repo (không ghi đè biến đã có)."""
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)


def env_int(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


def mask_key(key: str | None) -> str:
    """Che key: chỉ giữ tiền tố ngắn để nhận dạng."""
    if not key:
        return "(trống)"
    return key[:6] + "…" + f"({len(key)} ký tự)"


def host_of(url: str | None) -> str:
    """Chỉ lấy host của URL (không path, không query) để in/báo lỗi."""
    if not url:
        return "(trống)"
    from urllib.parse import urlsplit

    return urlsplit(url).hostname or "(không đọc được)"


# --------------------------------------------------------------------------- OpenAI-compatible


class OpenAICompatible:
    """Client chat completions qua SDK ``openai`` với ``base_url`` tùy chọn (OrcaRouter)."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float = 60.0,
        client: Any = None,
    ) -> None:
        load_env()
        self.base_url = base_url or os.environ.get("LLM_BASE_URL") or None
        api_key = api_key or os.environ.get("LLM_API_KEY") or None
        self.model = (model or os.environ.get("LLM_MODEL") or "").strip()
        if not self.model:
            raise LLMError("LLM_MODEL đang trống: chạy scripts/llm_probe.py để chọn model rồi ghim vào LLM_MODEL.")
        if self.model in FORBIDDEN_MODELS:
            raise LLMError(f"Không dùng {self.model}: ghim một model cụ thể vào LLM_MODEL.")
        if client is None:
            if not api_key:
                raise LLMError("LLM_API_KEY đang trống.")
            from openai import OpenAI

            client = OpenAI(base_url=self.base_url, api_key=api_key, timeout=timeout, max_retries=1)
        self._client = client

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        *,
        max_tokens: int,
        tool_choice: str = "auto",
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {"model": self.model, "messages": messages, "max_tokens": max_tokens}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = tool_choice
        try:
            resp = self._client.chat.completions.create(**kwargs)
        except OpenAIError as exc:  # không đưa str(exc) ra ngoài: có thể chứa URL/thông tin nhạy cảm
            log.warning("LLM call failed: %s", type(exc).__name__)
            raise LLMError(f"Dịch vụ LLM tạm thời không trả lời ({type(exc).__name__}).") from None
        return parse_completion(resp)


def parse_completion(resp: Any) -> LLMResponse:
    """ChatCompletion của SDK -> LLMResponse. Bỏ qua tool call không phải dạng function."""
    choices = getattr(resp, "choices", None) or []
    msg = choices[0].message if choices else None
    calls = []
    for tc in (getattr(msg, "tool_calls", None) or []):
        fn = getattr(tc, "function", None)
        if fn is None:
            continue
        calls.append(ToolCall(id=str(tc.id), name=str(fn.name), arguments_json=fn.arguments or ""))
    u = getattr(resp, "usage", None)
    usage = Usage(int(getattr(u, "prompt_tokens", 0) or 0), int(getattr(u, "completion_tokens", 0) or 0))
    return LLMResponse(getattr(msg, "content", None), calls, usage, getattr(resp, "model", None))


# --------------------------------------------------------------------------- FakeLLM


class FakeLLM:
    """Provider theo kịch bản: trả lần lượt các phản hồi định sẵn và ghi lại mọi lời gọi."""

    def __init__(self, script: Sequence[LLMResponse], model: str = "fake-model") -> None:
        self.script = list(script)
        self.model = model
        self.calls: list[dict[str, Any]] = []

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        *,
        max_tokens: int,
        tool_choice: str = "auto",
    ) -> LLMResponse:
        self.calls.append(
            {"messages": [dict(m) for m in messages], "tools": tools, "max_tokens": max_tokens, "tool_choice": tool_choice}
        )
        if not self.script:
            raise LLMError("FakeLLM: hết kịch bản.")
        r = self.script.pop(0)
        if r.model is None:
            r = LLMResponse(r.content, r.tool_calls, r.usage, self.model)
        return r


def reply(content: str, *, model: str | None = None, prompt: int = 10, completion: int = 5) -> LLMResponse:
    """Tiện cho test: phản hồi chỉ có văn bản."""
    return LLMResponse(content, [], Usage(prompt, completion), model)


def call(name: str, arguments_json: str, *, id: str = "c1", prompt: int = 10, completion: int = 5) -> LLMResponse:
    """Tiện cho test: phản hồi chỉ có một tool call."""
    return LLMResponse(None, [ToolCall(id, name, arguments_json)], Usage(prompt, completion), None)
