"""
MESA CAPO — CLOSE FACTOR LINH HOẠT: cho thanh lý "vừa đủ" theo từng vị thế thay vì cố định 50%
thì thiệt hại do thanh lý OAN có giảm không?

Mục tiêu: giữ nguyên 22 vị thế và độ lệch oracle, thay luật close factor cố định bằng hai quy tắc linh hoạt:
  - Quy tắc A (HF mục tiêu, gần ý tưởng "target health factor" của Aave V4): mỗi lần chỉ được trả lượng nợ x
    vừa đủ đưa HF theo oracle về mức mục tiêu T. Từ  HF' = (c − x(1+b)/p)·p·LT / (d − x) = T  suy ra
        x = (c·p·LT − T·d) / ((1+b)·LT − T)          (giới hạn 0 < x ≤ d)
  - Quy tắc B (theo mức tụt): close factor = min(1, k × (1 − HF)) – HF tụt càng sâu thì được trả càng nhiều.
Mỗi quy tắc chạy 2 cách: GIỮ luật Aave "100% khi HF ≤ 0,95 hoặc vị thế < 2.000 USD" và BỎ luật đó.
So với 2 mốc: close factor cố định 50% (luật hiện tại) và 10%.

Tác nhân: Borrower (22), Liquidator (3), Oracle – kế thừa CapoModel trong capo_mesa.py, chỉ thay hàm thanh_ly.
LƯU Ý: 22 ví đã bị thanh lý thật → số liệu là cận dưới; chỉ đo phía LỢI khi oracle sai, chưa đo phía hại khi giá
sập thật (thanh lý ít → vị thế sát ngưỡng → dễ bị thanh lý lại / nợ xấu). Bản học tập (float). Không phải tư vấn đầu tư.
Cách chạy: uv run python mesa_capo/capo_closefactor_linhhoat.py
"""
import sys
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capo_closefactor import chay_mot_cf, mat_that
from capo_mesa import EPS_SU_CO, ETH_USD, HF_100, NGUONG_USD, RATE_THAT, CapoModel, nap_vi_the

SEEDS = range(5)
T_LUOI = [1.001, 1.01, 1.02, 1.05]       # HF mục tiêu của quy tắc A
K_LUOI = [5, 10, 20]                       # hệ số k của quy tắc B


class LinhHoatModel(CapoModel):
    """CapoModel với close factor linh hoạt. quy_tac = ("A", T) hoặc ("B", k)."""

    def __init__(self, quy_tac=("A", 1.01), giu_luat_100=True, **kw):
        super().__init__(**kw)
        self.quy_tac = quy_tac
        self.giu_luat_100 = giu_luat_100

    def luong_no_tra(self, b, gia, hf_o):
        """Lượng nợ (WETH) được trả trong 1 lần thanh lý theo quy tắc linh hoạt."""
        nho = b.debt * ETH_USD < NGUONG_USD or b.coll * gia * ETH_USD < NGUONG_USD
        if self.giu_luat_100 and (hf_o <= HF_100 or nho):
            return b.debt                                          # luật Aave: trả 100%
        loai, tham_so = self.quy_tac
        if loai == "A":
            T = tham_so
            x = (b.coll * gia * b.lt - T * b.debt) / ((1 + b.bonus) * b.lt - T)
        else:
            x = b.debt * min(1.0, tham_so * (1.0 - hf_o))
        return min(max(x, 0.0), b.debt)

    def thanh_ly(self, b, liq):
        """Giống CapoModel.thanh_ly, chỉ khác cách tính lượng nợ trả."""
        gia = self.oracle.gia_oracle()
        hf_o, hf_t = b.hf(gia), b.hf(RATE_THAT)
        tra = self.luong_no_tra(b, gia, hf_o)
        if tra <= 0:
            return
        thu = tra * (1 + b.bonus) / gia
        if thu > b.coll:
            thu, tra = b.coll, b.coll * gia / (1 + b.bonus)
        b.coll -= thu
        b.debt -= tra
        bonus_usd = tra * b.bonus * ETH_USD
        oan = hf_t >= 1.0
        b.bi_thanh_ly, b.bi_oan = True, b.bi_oan or oan
        b.bonus_mat += bonus_usd
        self.so_vu += 1
        self.so_vu_oan += int(oan)
        self.no_tra_usd += tra * ETH_USD
        self.bonus_mat_usd += bonus_usd
        liq.so_vu += 1
        self.log.append({"block": self.oracle.block, "user": b.user, "oan": oan,
                         "hf_oracle": hf_o, "hf_true": hf_t, "tra_usd": tra * ETH_USD})


def chay_lh(quy_tac, giu_luat_100, eps, positions, seed):
    m = LinhHoatModel(quy_tac=quy_tac, giu_luat_100=giu_luat_100, eps=eps, seed=seed, positions=positions)
    for _ in range(8):
        m.step()
    return m


def ket_qua(m, positions):
    lap = sum(1 for n in Counter(r["user"] for r in m.log).values() if n >= 2)
    return {"vu": m.so_vu, "vi_oan": sum(b.bi_oan for b in m.borrowers), "vi_lap": lap,
            "no": m.no_tra_usd, "mat_that": mat_that(m, positions),
            "hf_sau_min": min(b.hf_oracle for b in m.borrowers if b.bi_thanh_ly),
            "con_lt1": sum(b.hf_oracle < 1 for b in m.borrowers)}   # còn HF<1 khi hết 8 block = chưa xong


def quet(eps, positions):
    """Trả danh sách (nhãn, kết quả seed 0, ổn định?) cho 2 mốc + mọi quy tắc linh hoạt."""
    hang = []
    for cf in (0.50, 0.10):
        k0 = chay_mot_cf(cf, positions, eps=eps)[0]
        hang.append((f"cố định {cf:.0%}", {**k0, "vi_lap": None, "hf_sau_min": None, "con_lt1": 0}, True))
    for giu in (True, False):
        nhan_luat = "giữ luật 100%" if giu else "bỏ luật 100%"
        cac_quy_tac = [("A", T) for T in T_LUOI] + [("B", k) for k in K_LUOI]
        for qt in cac_quy_tac:
            kq = [ket_qua(chay_lh(qt, giu, eps, positions, s), positions) for s in SEEDS]
            on_dinh = len({(k["vu"], round(k["mat_that"], 2)) for k in kq}) == 1
            ten = f"A: HF mục tiêu {qt[1]}" if qt[0] == "A" else f"B: k = {qt[1]}"
            hang.append((f"{ten} ({nhan_luat})", kq[0], on_dinh))
    return hang


def in_bang(eps, hang):
    print("=" * 115)
    print(f"CLOSE FACTOR LINH HOẠT (22 vị thế, 3 bot, 8 block, 5 seed, oracle lệch {eps * 100:.2f}%)")
    print("=" * 115)
    print(f"{'quy tắc':<38} | {'vụ':>4} | {'ví lặp':>6} | {'nợ bị trả (USD)':>16} | {'mất thật (USD)':>14} | "
          f"{'so với 50%':>10} | {'còn HF<1':>8} | ổn định?")
    print("-" * 115)
    goc = hang[0][1]["mat_that"]
    for ten, k, on in hang:
        lap = "-" if k["vi_lap"] is None else f"{k['vi_lap']:d}"
        print(f"{ten:<38} | {k['vu']:>4d} | {lap:>6} | {k['no']:>16,.0f} | {k['mat_that']:>14,.0f} | "
              f"{k['mat_that'] / goc:>10.1%} | {k['con_lt1']:>8d} | {'có' if on else 'KHÔNG'}")
    print("-" * 115)


def demo():
    positions = nap_vi_the()
    bang = {}
    for eps in (EPS_SU_CO, -0.04):
        bang[eps] = quet(eps, positions)
        in_bang(eps, bang[eps])
        print()
    print("  => Quy tắc A trả 'vừa đủ' để HF về mục tiêu: thiệt hại giảm mạnh so với 50% cố định, nhưng vị thế")
    print("     ở ngay sát ngưỡng sau thanh lý. Phía hại (giá sập thật → bị thanh lý lại, nợ xấu) CHƯA đo.")
    print("  => Quy tắc B KHÔNG hội tụ: k×(1−HF) nhỏ dần khi HF → 1 nên thanh lý lặp mãi, hết 8 block vẫn còn ví HF<1")
    print("     (cột 'còn HF<1'); thiệt hại 'thấp' của B là do bị cắt ngang, KHÔNG dùng để so sánh.")

    _fig, ax = plt.subplots(1, 2, figsize=(13, 4.8))
    for i, eps in enumerate((EPS_SU_CO, -0.04)):
        h = [x for x in bang[eps] if "bỏ luật" not in x[0]]
        nhan = [x[0].replace(" (giữ luật 100%)", "") + (" – CHƯA XONG" if x[1]["con_lt1"] else "") for x in h]
        ax[i].barh(nhan, [x[1]["mat_that"] / 1e3 for x in h],
                   color=["C3", "C0"] + ["C1"] * len(T_LUOI) + ["C2"] * len(K_LUOI))
        ax[i].invert_yaxis()
        ax[i].set_xlabel("Thiệt hại thật của người vay (nghìn USD)")
        ax[i].set_title(f"Oracle lệch {eps * 100:.2f}% (giữ luật 100% của Aave)")
        ax[i].grid(alpha=0.3, axis="x")
    plt.tight_layout()
    out = Path(__file__).with_name("capo_closefactor_linhhoat.png")
    plt.savefig(out, dpi=120)
    print(f"\n[Đã lưu hình: {out.name}]")


if __name__ == "__main__":
    demo()
