"""Test nhỏ cho bản học tập mesa_capo (offline, không mạng)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mesa_capo"))

import capo_mesa as c


def test_dung_lai_22_vi_the_khop_hf_that():
    import json

    rows = json.loads(c.DATA.read_text())
    vts = c.nap_vi_the()
    assert len(vts) == 22
    gia_oracle = c.RATE_THAT * (1 + c.EPS_SU_CO)
    for r, vt in zip(rows, vts, strict=True):
        b = c.Borrower.__new__(c.Borrower)  # chỉ dùng công thức HF, không cần model
        b.coll, b.debt, b.lt = vt["coll_wsteth"], vt["debt_weth"], vt["lt"]
        assert abs(c.Borrower.hf(b, gia_oracle) / r["hf_as_priced"] - 1) < 1e-6
        assert abs(c.Borrower.hf(b, c.RATE_THAT) / r["hf_corrected"] - 1) < 5e-4


def test_eps_0_khong_co_vu_oan():
    m = c.chay(eps=0.0, seed=1)
    assert m.so_vu == 0 and m.so_vu_oan == 0 and m.bonus_mat_usd == 0.0


def test_eps_su_co_22_vu_oan():
    for eps in (-0.0285, c.EPS_SU_CO):
        m = c.chay(eps=eps, seed=1)
        assert m.so_vu_oan == 22
        assert sum(b.bi_oan for b in m.borrowers) == 22
        assert all(b.hf_oracle >= 1.0 for b in m.borrowers)  # thanh lý xong thì hết "thanh lý được"
    assert abs(m.no_tra_usd / 21.0e6 - 1) < 0.01 and abs(m.bonus_mat_usd / 210e3 - 1) < 0.01


def test_seed_co_dinh_tai_lap():
    a = c.chay(seed=7).datacollector.get_model_vars_dataframe()
    b = c.chay(seed=7).datacollector.get_model_vars_dataframe()
    assert a.equals(b)
    log_a = [(x["block"], x["user"]) for x in c.chay(seed=7).log]
    log_b = [(x["block"], x["user"]) for x in c.chay(seed=7).log]
    assert log_a == log_b


def test_close_factor_linh_hoat_A_dua_hf_ve_dung_muc_tieu():
    """Quy tắc A (bỏ luật 100% của Aave): mỗi vị thế bị thanh lý đúng 1 lần, HF oracle sau = HF mục tiêu.
    (Khi GIỮ luật, vị thế < 2.000 USD bị trả 100% nợ nên HF thành vô cùng – đúng luật Aave.)"""
    import capo_closefactor_linhhoat as lh

    vts = c.nap_vi_the()
    m = lh.chay_lh(("A", 1.01), False, c.EPS_SU_CO, vts, seed=0)
    assert m.so_vu == 22 and m.so_vu_oan == 22
    for b in m.borrowers:
        assert abs(b.hf_oracle - 1.01) < 1e-9
