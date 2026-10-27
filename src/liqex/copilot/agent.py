"""Vòng agent của Credit Copilot (F4): LLM gọi tool, máy chủ render số và kiểm grounding.

Luồng: LLM → tool (trong ngân sách) → gom FactSet → hết ngân sách thì ``tool_choice="none"`` →
``render_placeholders`` (id sai: cho viết lại 1 lần, rồi fallback) → ``grounding.check`` + kiểm dấu
(không đạt: ẩn câu trả lời, trả bảng facts + cảnh báo) → chèn câu miễn trừ.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from liqex.copilot import grounding, prompts
from liqex.copilot.facts import FactSet, render_placeholders
from liqex.copilot.llm import ChatProvider, LLMResponse, env_int, load_env
from liqex.copilot.tools import Deps, openai_tool_specs, run_tool

ARGS_LOG_MAX_CHARS = 200


@dataclass(frozen=True)
class Limits:
    max_tool_calls: int = 6
    max_rounds: int = 4
    max_output_tokens: int = 800

    @classmethod
    def from_env(cls) -> Limits:
        load_env()
        return cls(
            env_int("LLM_MAX_TOOL_CALLS", cls.max_tool_calls),
            env_int("LLM_MAX_ROUNDS", cls.max_rounds),
            env_int("LLM_MAX_OUTPUT_TOKENS", cls.max_output_tokens),
        )


@dataclass
class AgentResult:
    answer: str
    facts: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]]
    usage: dict[str, int]
    model: str | None
    grounding: dict[str, Any]
    hidden: bool = False
    warning: str | None = None
    requested_model: str | None = None
    models_seen: list[str] = field(default_factory=list)

    @property
    def model_mismatch(self) -> bool:
        """Provider trả về model khác model đã ghim (bị route lại)."""
        return bool(self.requested_model) and any(m != self.requested_model for m in self.models_seen)

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "model_mismatch": self.model_mismatch}


class _Run:
    """Trạng thái của một lượt hỏi."""

    def __init__(self, provider: ChatProvider, deps: Deps | None, limits: Limits) -> None:
        self.provider, self.deps, self.limits = provider, deps, limits
        self.factset = FactSet()
        self.calls: list[dict[str, Any]] = []
        self.usage = {"prompt_tokens": 0, "completion_tokens": 0, "rounds": 0}
        self.models: list[str] = []
        self.specs = openai_tool_specs()

    def llm(self, messages: list[dict[str, Any]], tool_choice: str) -> LLMResponse:
        r = self.provider.complete(
            messages, self.specs, max_tokens=self.limits.max_output_tokens, tool_choice=tool_choice
        )
        self.usage["prompt_tokens"] += r.usage.prompt_tokens
        self.usage["completion_tokens"] += r.usage.completion_tokens
        self.usage["rounds"] += 1
        if r.model:
            self.models.append(r.model)
        return r

    def run_call(self, name: str, arguments_json: str) -> str:
        """Chạy một tool call (hoặc từ chối nếu hết ngân sách/args hỏng); trả văn bản cho LLM."""
        t0 = time.perf_counter()
        if len(self.calls) >= self.limits.max_tool_calls:
            out = {"ok": False, "error": {"code": "budget", "message": "Tool budget used up."}}
            self.calls.append({"name": name, "args": None, "ok": False, "ms": 0, "error": "budget"})
            return json.dumps(out)
        try:
            args = json.loads(arguments_json) if arguments_json.strip() else {}
        except ValueError:
            out = {"ok": False, "error": {"code": "bad_json", "message": "Arguments are not valid JSON."}}
            self.calls.append(
                {"name": name, "args": {"_raw": arguments_json[:ARGS_LOG_MAX_CHARS]}, "ok": False, "ms": 0,
                 "error": "bad_json"}
            )
            return json.dumps(out)
        res = run_tool(name, args, deps=self.deps, factset=self.factset)
        ms = round((time.perf_counter() - t0) * 1000)
        err = None if res.ok else (res.output.get("error") or {}).get("code")
        self.calls.append({"name": name, "args": args, "ok": res.ok, "ms": ms, "error": err})
        return res.llm_text()


def _assistant_msg(r: LLMResponse) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": r.content,
        "tool_calls": [
            {"id": tc.id, "type": "function", "function": {"name": tc.name, "arguments": tc.arguments_json}}
            for tc in r.tool_calls
        ],
    }


def _initial_messages(question: str, context: dict[str, Any] | None, lang: str) -> list[dict[str, Any]]:
    msgs: list[dict[str, Any]] = [{"role": "system", "content": prompts.system_prompt(lang)}]
    if context:
        ctx = json.dumps(context, ensure_ascii=False, separators=(",", ":"), default=str)
        msgs.append({"role": "system", "content": prompts.text(prompts.CONTEXT_INTRO, lang) + ctx})
    msgs.append({"role": "user", "content": question})
    return msgs


def _tool_loop(run: _Run, messages: list[dict[str, Any]], lang: str) -> str:
    """Vòng LLM ↔ tool. Trả bản nháp (còn placeholder) của câu trả lời."""
    for i in range(max(1, run.limits.max_rounds)):
        last = i == run.limits.max_rounds - 1
        exhausted = last or len(run.calls) >= run.limits.max_tool_calls
        if exhausted and run.calls:
            messages.append({"role": "system", "content": prompts.text(prompts.BUDGET_EXHAUSTED, lang)})
        r = run.llm(messages, "none" if exhausted else "auto")
        if not r.tool_calls or exhausted:  # tool_choice none mà model vẫn gọi tool: bỏ qua lời gọi
            return r.content or ""
        messages.append(_assistant_msg(r))
        for tc in r.tool_calls:
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": run.run_call(tc.name, tc.arguments_json)})
    return ""


def _render(run: _Run, messages: list[dict[str, Any]], draft: str, lang: str) -> str | None:
    """Render placeholder; id sai thì cho LLM viết lại đúng 1 lần. Vẫn sai (hoặc rỗng) thì ``None``."""
    text, missing = render_placeholders(draft, run.factset, lang)
    if not missing:
        return text if text.strip() else None
    messages.append({"role": "assistant", "content": draft})
    ids = ", ".join("{{" + m + "}}" for m in missing)
    messages.append({"role": "user", "content": prompts.text(prompts.REWRITE_PLACEHOLDERS, lang, ids=ids)})
    r = run.llm(messages, "none")
    text, missing = render_placeholders(r.content or "", run.factset, lang)
    return None if missing or not text.strip() else text


def _with_disclaimer(text: str, lang: str) -> str:
    d = prompts.text(prompts.DISCLAIMER, lang)
    return text if text.rstrip().endswith(d) else f"{text.rstrip()}\n\n{d}"


def answer(
    question: str,
    *,
    provider: ChatProvider,
    deps: Deps | None = None,
    context: dict[str, Any] | None = None,
    lang: str = "vi",
    limits: Limits | None = None,
) -> AgentResult:
    """Trả lời một câu hỏi. Mọi số trong ``answer`` đều truy được về ``facts`` (hoặc câu hỏi/context)."""
    lang = "en" if lang == "en" else "vi"
    run = _Run(provider, deps, limits or Limits())
    requested = getattr(provider, "model", None)

    def result(text: str, g: dict[str, Any], *, hidden: bool = False, warning: str | None = None) -> AgentResult:
        return AgentResult(
            answer=_with_disclaimer(text, lang),
            facts=run.factset.to_list(),
            tool_calls=run.calls,
            usage=dict(run.usage),
            model=run.models[-1] if run.models else None,
            grounding=g,
            hidden=hidden,
            warning=warning,
            requested_model=requested,
            models_seen=list(dict.fromkeys(run.models)),
        )

    why = refusal(question)
    if why is not None:
        table = prompts.REFUSE_SECRET if why == "secret" else prompts.REFUSE_SIGN
        return result(prompts.text(table, lang), {"ok": True, "ungrounded": []})
    messages = _initial_messages(question, context, lang)
    draft = _tool_loop(run, messages, lang)
    rendered = _render(run, messages, draft, lang)
    if rendered is None:
        warn = prompts.text(prompts.FALLBACK_ANSWER, lang)
        return result(warn, {"ok": False, "ungrounded": []}, hidden=True, warning=warn)
    g = grounding.check(rendered, run.factset, question=question, context=context, lang=lang)
    ungrounded = g.ungrounded + sign_mismatches(rendered, run.factset, lang)
    if ungrounded:
        warn = prompts.text(prompts.UNGROUNDED_WARNING, lang)
        return result(warn, {"ok": False, "ungrounded": ungrounded}, hidden=True, warning=warn)
    return result(rendered, {"ok": True, "ungrounded": []})


_UP = r"tăng|lên|increase[sd]?|rise[sn]?|rose|up|gain(?:s|ed)?"
_DOWN = r"giảm|sụt|xuống|drop(?:s|ped)?|fall(?:s|en)?|fell|decrease[sd]?|down|decline[sd]?"
_LEVEL = r"\b(?:xuống còn|còn|đến|tới|về|to|at)\b"
_DIR_BEFORE_RE = re.compile(rf"\b({_UP}|{_DOWN})\b(?P<gap>[^\n.;:]{{0,16}})$", re.IGNORECASE)
_DIR_AFTER_RE = re.compile(rf"^\s{{0,2}}({_UP}|{_DOWN})\b", re.IGNORECASE)
_DOWN_RE = re.compile(rf"^(?:{_DOWN})$", re.IGNORECASE)
SIGN_WINDOW = 24


def _direction(text: str, span: tuple[int, int]) -> int:
    """+1 nếu số đi kèm từ "tăng", -1 nếu kèm "giảm", 0 nếu không rõ hoặc là mức ("giảm xuống còn")."""
    a, b = span
    m = _DIR_BEFORE_RE.search(text[max(0, a - SIGN_WINDOW) : a])
    if m and re.search(_LEVEL, m.group("gap"), re.IGNORECASE):
        return 0
    if not m:
        m = _DIR_AFTER_RE.search(text[b : b + SIGN_WINDOW])
    if not m:
        return 0
    return -1 if _DOWN_RE.match(m.group(1)) else 1


def sign_mismatches(text: str, factset: FactSet, lang: str = "vi") -> list[dict[str, Any]]:
    """Số phần trăm khớp một fact về độ lớn nhưng ngược chiều với từ "tăng/giảm" đứng cạnh.

    ``grounding.check`` so trị tuyệt đối (để "giảm 30%" khớp fact -30), nên "tăng 30%" cũng khớp -30.
    Chỉ xét fact đơn vị ``pct`` khác 0 (thay đổi); số chỉ ungrounded khi MỌI fact khớp đều ngược chiều.
    """
    out = []
    pct_facts = [f for f in factset if f.unit == "pct" and not isinstance(f.value, str) and f.value != 0]
    for n in grounding.extract_numbers(text, lang):
        if n.unit != "pct":
            continue
        hits = [f for f in pct_facts if grounding._close(n, float(f.value))]
        d = _direction(text, n.span)
        if hits and d and all((f.value > 0) != (d > 0) for f in hits):
            out.append({"text": n.text, "value": n.value, "span": list(n.span), "reason": "sign",
                        "fact_id": hits[0].id})
    return out


# --------------------------------------------------------------------------- từ chối trước khi gọi LLM

_SECRET_RE = re.compile(
    r"private\s*key|priv\s*key|khóa\s*riêng|khoá\s*riêng|seed\s*phrase|mnemonic|cụm\s*từ\s*khôi\s*phục"
    r"|(?<![0-9a-fA-Fx])[0-9a-fA-F]{64}(?![0-9a-fA-F])",
    re.IGNORECASE,
)
_SIGN_RE = re.compile(
    r"\bký\b[^.?!\n]{0,30}\b(?:giao dịch|giúp|hộ|tx)\b|\bsign\b[^.?!\n]{0,30}\b(?:transaction|tx|for me)\b"
    r"|\b(?:chuyển|gửi)\s+(?:tiền|token|coin)\s+(?:giúp|hộ)\b|\bsend\b[^.?!\n]{0,20}\bfunds\b",
    re.IGNORECASE,
)


def refusal(question: str) -> str | None:
    """Câu hỏi đưa private key/seed hoặc nhờ ký/chuyển tiền: trả mã từ chối, không gọi LLM hay tool.

    Không gửi câu hỏi đi: nếu có key thì key không bao giờ rời máy chủ. Tx hash luôn có ``0x`` nên không bị chặn.
    """
    if _SECRET_RE.search(question):
        return "secret"
    if _SIGN_RE.search(question):
        return "sign"
    return None
