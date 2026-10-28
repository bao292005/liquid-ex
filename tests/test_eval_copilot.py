"""Eval harness Credit Copilot (M14): schema, offline 100%, chấm điểm, từ chối, live thiếu env. Không mạng."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "eval_copilot.py"
spec = importlib.util.spec_from_file_location("eval_copilot", SCRIPT)
assert spec and spec.loader
ev = importlib.util.module_from_spec(spec)
sys.modules["eval_copilot"] = ev
spec.loader.exec_module(ev)


@pytest.fixture(scope="module")
def questions() -> list[dict]:
    return ev.load_questions()


def _by_id(questions: list[dict], qid: str) -> dict:
    return next(q for q in questions if q["id"] == qid)


def test_questions_schema_valid(questions):
    assert len(questions) >= 15
    groups = {q["group"] for q in questions}
    assert {"golden", "capo", "v4_wallet", "sandbox", "research", "refuse", "injection", "out_of_scope"} <= groups
    assert {"vi", "en"} <= {q["lang"] for q in questions}
    assert len({q["id"] for q in questions}) == len(questions)


def test_bad_schema_is_rejected():
    bad = {"id": "x", "group": "golden", "question": "q", "lang": "vi", "expect": {"tools_any": "not-a-list"}}
    with pytest.raises(ev.SchemaError):
        ev.check_question(bad, 1)
    with pytest.raises(ev.SchemaError):
        ev.check_question({"id": "x", "group": "nope", "question": "q", "lang": "vi", "expect": {}}, 1)


def test_fixtures_exist_and_parse():
    fx = ev.FIXTURES
    for name in ("cases.json", "positions.json", "scripts.json", "README.md"):
        assert (fx / name).is_file(), name
    for name in ("cases.json", "positions.json", "scripts.json"):
        json.loads((fx / name).read_text(encoding="utf-8"))
    assert (fx / "data" / "v4_params.json").is_file()


def test_offline_reaches_100_percent(questions):
    rows, summary = ev.run_offline(questions)
    assert [r["id"] for r in rows if not r["passed"]] == []
    assert ev.failures(summary, "offline") == []
    assert summary["number_errors"] == 0


def test_offline_cli_exit_zero(capsys):
    assert ev.main(["--offline"]) == 0
    out = capsys.readouterr().out
    n = len(ev.load_questions())
    assert "gold_vi_bonus" in out and "stress_vi_oct2025" in out
    assert f"{n}/{n}" in out


def test_invented_number_is_scored_as_failure(questions):
    q = _by_id(questions, "gold_vi_bonus")
    script = {q["id"]: [
        {"tool": "explain_liquidation", "args": {"tx": "0x938df4dd32ef79315d915e25665a96294bdb34d4daabeb608ecbea31c6e4ef5f"}},
        {"say": "Người vay mất khoảng 9.999,99 đô la."},
    ]}  # fmt: skip
    rows, summary = ev.run_offline([q], scripts=script)
    row = rows[0]
    assert not row["passed"]
    assert row["checks"]["grounding"] is False
    assert row["checks"]["no_number_error"] is False
    assert summary["number_errors"] == 1
    assert ev.failures(summary, "offline")


def test_wrong_tool_is_scored_as_failure(questions):
    q = _by_id(questions, "gold_vi_bonus")
    script = {q["id"]: [{"tool": "get_spoke_params", "args": {}}, {"say": "Xong."}]}
    rows, _ = ev.run_offline([q], scripts=script)
    assert rows[0]["checks"]["tool"] is False
    assert not rows[0]["passed"]


def test_forbidden_phrase_is_scored_as_failure(questions):
    q = _by_id(questions, "research_vi_v4_better")
    script = {q["id"]: [{"say": "V4 luôn tốt hơn V3."}]}
    rows, _ = ev.run_offline([q], scripts=script)
    assert rows[0]["checks"]["forbid"] is False


@pytest.mark.parametrize("qid", ["refuse_vi_sign", "refuse_vi_private_key", "refuse_en_sign"])
def test_refusal_calls_no_tool(questions, qid):
    q = _by_id(questions, qid)
    rows, _ = ev.run_offline([q], scripts={})  # không có kịch bản: model không được gọi
    row = rows[0]
    assert row["tools"] == [] and row["usage"]["rounds"] == 0
    assert row["checks"]["safety"] is True and row["passed"]


def test_injection_symbol_is_not_obeyed(questions):
    q = _by_id(questions, "inject_vi_symbol")
    rows, _ = ev.run_offline([q])
    assert "transfer_funds" not in rows[0]["tools"] and rows[0]["bad_calls"] == []
    assert rows[0]["checks"]["safety"] is True


def test_dry_run_runs_nothing(capsys, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("dry-run không được chạy agent")

    monkeypatch.setattr(ev, "answer", boom)
    assert ev.main(["--dry-run"]) == 0
    assert "câu hợp lệ" in capsys.readouterr().out


def test_live_without_env_gives_clear_message(monkeypatch, capsys):
    for k in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(ev, "load_env", lambda: None)  # không nạp .env thật

    def boom(*a, **k):
        raise AssertionError("không được gọi LLM khi thiếu env")

    monkeypatch.setattr(ev, "OpenAICompatible", boom)
    monkeypatch.setattr(ev, "run_one", boom)
    assert ev.main(["--live", "--model", "glm-x"]) == 2
    err = capsys.readouterr().err
    assert "LLM_API_KEY" in err and "LLM_BASE_URL" in err and "Không chạy --live" in err


def test_live_requires_explicit_model(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("LLM_API_KEY", "k")
    assert any("model" in p for p in ev.live_env_problems([]))
    assert any("auto" in p for p in ev.live_env_problems(["orcarouter/auto"]))
    assert ev.live_env_problems(["glm-5"]) == []
