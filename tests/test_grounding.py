"""Test cho liqex.copilot.grounding: mọi số trong câu trả lời phải có căn cứ."""

from __future__ import annotations

import pytest

from liqex.copilot.facts import FactSet, Source, render_placeholders
from liqex.copilot.grounding import check, extract_numbers

SRC = Source(tool="t")


def fs(*items):
    s = FactSet()
    for value, unit in items:
        s.add("nhãn", value, unit, "observed", SRC)
    return s


def values(text, lang="vi"):
    return [n.value for n in extract_numbers(text, lang)]


# --------------------------------------------------------------------------- extract


def test_extract_vi_grouped_and_decimal():
    assert values("Nợ $62.304,77 và HF 1,2345") == [62304.77, 1.2345]


def test_extract_en_grouped_and_decimal():
    assert values("Debt $62,304.77 and HF 1.2345", "en") == [62304.77, 1.2345]


def test_extract_ambiguous_dot_follows_lang():
    assert values("1.234", "vi") == [1234.0]
    assert values("1.234", "en") == [1.234]


def test_extract_foreign_decimal_when_not_a_group():
    assert values("HF 1.2345", "vi") == [1.2345]
    assert values("HF 1,2345", "en") == [1.2345]


def test_extract_units_and_sign():
    ns = extract_numbers("giảm -30% còn $1.000", "vi")
    assert [(n.value, n.unit) for n in ns] == [(-30.0, "pct"), (1000.0, "usd")]


def test_extract_span_points_at_text():
    text = "HF là 1,05."
    (n,) = extract_numbers(text, "vi")
    assert text[n.span[0] : n.span[1]] == n.text == "1,05"
    assert n.decimals == 2


def test_extract_no_numbers():
    assert extract_numbers("Không có con số nào ở đây.", "vi") == []


def test_extract_bad_lang():
    with pytest.raises(ValueError):
        extract_numbers("1", "fr")


# --------------------------------------------------------------------------- check facts


def test_exact_fact_formatted_vi():
    r = check("Nợ là $2.966,89.", fs((2966.89, "usd")), lang="vi")
    assert r.ok and r.matched[0]["fact_id"] == "f1"


def test_exact_fact_formatted_en():
    assert check("Debt is $2,966.89.", fs((2966.89, "usd")), lang="en").ok


def test_wrong_number_ungrounded():
    r = check("HF là 1,25", fs((1.23456, "hf")), lang="vi")
    assert not r.ok
    assert r.ungrounded == [{"text": "1,25", "value": 1.25, "span": [6, 10]}]


def test_rounding_fewer_digits_ok():
    assert check("HF là 1,23", fs((1.23456, "hf")), lang="vi").ok
    assert check("HF là 1,2346", fs((1.23456, "hf")), lang="vi").ok


def test_rounding_wrong_direction_rejected():
    assert not check("HF là 1,2345", fs((1.23456, "hf")), lang="vi").ok  # đúng phải là 1,2346


def test_pct_fraction_equivalence():
    assert check("giảm 30%", fs((0.3, "count")), lang="vi").ok
    assert check("tỷ lệ 0,3", fs((30.0, "pct")), lang="vi").ok


def test_negative_matches_decrease():
    assert check("ETH giảm 30%", fs((-30.0, "pct")), lang="vi").ok


def test_no_numbers_ok():
    r = check("Vị thế an toàn.", FactSet(), lang="vi")
    assert r.ok and r.matched == [] and r.ungrounded == []


def test_one_sig_digit_rounding_rejected():
    assert not check("HF khoảng 2", fs((1.6, "hf")), lang="vi").ok
    assert check("HF khoảng 1,6", fs((1.6, "hf")), lang="vi").ok


@pytest.mark.parametrize("lang", ["vi", "en"])
@pytest.mark.parametrize(
    ("value", "unit"),
    [(-0.0714, "pct"), (0.05, "pct"), (0.3, "pct"), (-0.0714, "hf"), (0.3, "usd"), (0.004, "token")],
)
def test_server_rendered_small_number_is_grounded(lang, value, unit):
    """Số do ``render_placeholders`` in ra luôn có căn cứ, kể cả khi chỉ có 1 chữ số có nghĩa."""
    facts = fs((value, unit))
    text, missing = render_placeholders("Thay đổi {{f1}} so với trước.", facts, lang)
    assert not missing
    r = check(text, facts, lang=lang)
    assert r.ok, (text, r.ungrounded)
    assert r.matched and r.matched[0]["fact_id"] == "f1"


def test_rendered_small_number_matches_unsigned_text():
    assert check("Giảm 0,07%", fs((-0.0714, "pct")), lang="vi").ok
    assert check("Down 0.07%", fs((-0.0714, "pct")), lang="en").ok


def test_exact_render_does_not_reopen_one_digit_rounding():
    facts = fs((1.97, "hf"), (-0.0714, "pct"))
    assert not check("HF khoảng 2", facts, lang="vi").ok
    assert not check("Giảm 0,1%", facts, lang="vi").ok
    assert not check("Giảm 0,08%", facts, lang="vi").ok


def test_mixed_numbers_reports_only_bad_one():
    r = check("Nợ $2.966,89, HF 1,05 và mất $500", fs((2966.89, "usd"), (1.05, "hf")), lang="vi")
    assert not r.ok
    assert [u["text"] for u in r.ungrounded] == ["$500"]
    assert [m["fact_id"] for m in r.matched] == ["f1", "f2"]


def test_currency_fact_vs_wrong_cents():
    assert not check("$2.966,80", fs((2966.89, "usd")), lang="vi").ok


# --------------------------------------------------------------------------- suffix


def test_extract_multiplier_and_bps():
    ns = extract_numbers("đòn bẩy 3,5x, 2× và 50 bps", "vi")
    assert [(n.value, n.unit) for n in ns] == [(3.5, "mult"), (2.0, "mult"), (50.0, "bps")]


def test_extract_abbreviations():
    assert values("$1.2M and 3K", "en") == [1_200_000.0, 3000.0]
    assert values("1,2 triệu và 2 tỷ", "vi") == [1_200_000.0, 2_000_000_000.0]


def test_abbreviation_rounding_against_fact():
    assert check("debt of $1.2M", fs((1_234_567.0, "usd")), lang="en").ok
    assert not check("debt of $1.3M", fs((1_234_567.0, "usd")), lang="en").ok


def test_bps_fact():
    assert check("thưởng 444 bps", fs((444, "bps")), lang="vi").ok


def test_word_after_number_not_a_suffix():
    assert values("1 Morpho", "en") == [1.0]


# --------------------------------------------------------------------------- question / context


def test_number_from_question_ok():
    assert check("Nếu ETH giảm 30% thì HF còn 1,05", fs((1.05, "hf")), question="ETH giảm 30% thì sao?").ok


def test_number_not_in_question_rejected():
    assert not check("Nếu ETH giảm 40%", FactSet(), question="ETH giảm 30% thì sao?").ok


def test_question_parsed_with_lang():
    assert check("target HF 1.3", FactSet(), question="what about target 1.3?", lang="en").ok


def test_context_pct_and_target():
    ctx = {"from": "simulate", "moves": [{"reserve_id": 0, "pct": -30}], "target_hf": 1.3}
    r = check("Giá giảm 30%, mục tiêu HF 1,3", FactSet(), context=ctx, lang="vi")
    assert r.ok and {m["source"] for m in r.matched} == {"context"}


def test_context_other_numbers_not_trusted():
    ctx = {"from": "simulate", "spoke": 7, "block": 23_000_000, "hf": 1.05}
    assert not check("HF 1,05 tại block 23.000.000", FactSet(), context=ctx, lang="vi").ok


def test_context_pct_as_fraction():
    assert check("giảm 0,3", FactSet(), context={"moves": [{"pct": -30}]}, lang="vi").ok


# --------------------------------------------------------------------------- whitelist


def test_whitelist_versions_and_years():
    assert check("So sánh V3 và V4 trong năm 2025 và 2026", FactSet(), lang="vi").ok


def test_whitelist_ordinals():
    assert check("Bước 1: trả nợ. Bước 2: thêm thế chấp.", FactSet(), lang="vi").ok
    assert check("1. Trả nợ\n2) Thêm thế chấp", FactSet(), lang="vi").ok
    assert not check("Bước 7 là bán", FactSet(), lang="vi").ok
    assert not check("Có 3 tài sản", FactSet(), lang="vi").ok


def test_whitelist_spoke_13_only_as_spoke():
    assert check("Ví ở spoke 13", FactSet(), lang="vi").ok
    assert not check("Có 13 lần thanh lý", FactSet(), lang="vi").ok


def test_whitelist_dates_and_times():
    assert check("Ngày 10/03/2026 · 14:05 UTC và 2025-10-10", FactSet(), lang="vi").ok


def test_year_with_decimal_not_whitelisted():
    assert not check("2025,5", FactSet(), lang="vi").ok


# --------------------------------------------------------------------------- hex / address


def test_address_and_hash_not_numbers():
    text = "Ví 0xdcb1f9dff7860a9f4df3f3eb944a9a74c6fb42b6, tx 0x938df4dd…"
    assert extract_numbers(text, "vi") == []
    assert check(text, FactSet(), lang="vi").ok


def test_bare_hex_and_url_not_numbers():
    assert values("hash 938df4dd1234 xem https://etherscan.io/tx/0x12ab34") == []


def test_placeholder_and_fact_ids_not_numbers():
    assert values("Giá trị {{f3}} theo f12") == []


def test_span_correct_after_masking():
    text = "Ví 0xabc123 có HF 9,99"
    (n,) = extract_numbers(text, "vi")
    assert text[n.span[0] : n.span[1]] == "9,99"


def test_to_dict_shape():
    d = check("HF 2,5", FactSet(), lang="vi").to_dict()
    assert d == {"ok": False, "ungrounded": [{"text": "2,5", "value": 2.5, "span": [3, 6]}], "matched": []}
