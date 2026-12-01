"""
MESA CAPO — QUÉT CLOSE FACTOR: nếu Aave cho thanh lý ít hơn mỗi lần thì thanh lý OAN gây thiệt hại bao nhiêu?
Mục tiêu: giữ nguyên 22 vị thế và độ lệch oracle của sự cố (−2,84%), chỉ đổi LUẬT close factor
(tối đa bao nhiêu % nợ được trả trong 1 lần thanh lý) rồi đo thiệt hại của người vay.
Giống dao_compare_rules.py trong MesaBasic: cùng "dân số", đổi một luật, so sánh kết quả.

Tác nhân: Borrower (22 vị thế), Liquidator (3 bot), Oracle lệch −2,84% – dùng lại mô hình trong capo_mesa.py.
Thiệt hại đo 2 cách:
  - bonus mất  : nợ trả × bonus, định giá theo giá ORACLE (con số trong dữ liệu gốc, $210K ở luật 50%).
  - mất thật   : giá trị THẬT của wstETH bị lấy − nợ được trả (định giá theo tỷ giá thật 1,22885).
Giữ nguyên luật Aave: 100% nợ nếu HF ≤ 0,95 hoặc vị thế < $2.000; chỉ đổi mức mặc định (50%).

LƯU Ý: chỉ có 22 ví (đã bị thanh lý thật) → số liệu là cận dưới; mô hình chỉ đo PHÍA LỢI của close factor
nhỏ (bớt thiệt hại khi oracle sai), CHƯA đo phía hại (thanh lý chậm khi giá sập thật → nợ xấu).
Bản học tập (float). Không phải tư vấn đầu tư.
Cách chạy: uv run python mesa_capo/capo_closefactor.py
"""
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capo_mesa as cm  # đổi cm.CLOSE_FACTOR (biến mà thanh_ly() đọc mỗi lần)
from capo_mesa import EPS_SU_CO, ETH_USD, RATE_THAT, chay, nap_vi_the

CF_LUOI = [0.05, 0.10, 0.20, 0.25, 0.30, 0.40, 0.50, 0.75, 1.00]   # quét chi tiết, giữ 0.50 làm mốc
SEEDS = range(5)                          # 5 thứ tự bot khác nhau để kiểm kết quả có ổn định không


def mat_that(m, positions):
    """Người vay mất theo GIÁ THẬT (USD) = giá trị thật wstETH bị lấy − nợ được trả.
    Dùng được positions[i] làm trạng thái ban đầu vì Borrower CHÉP số từ dict, không sửa dict."""
    tong = 0.0
    for b, p in zip(m.borrowers, positions):          # Borrower thứ i dựng từ positions[i]
        thu = p["coll_wsteth"] - b.coll               # wstETH bị lấy đi
        tra = p["debt_weth"] - b.debt                 # WETH nợ được trả
        tong += (thu * RATE_THAT - tra) * ETH_USD
    return tong


def chay_mot_cf(cf, positions, eps=EPS_SU_CO):
    """Chạy mô hình với close factor = cf cho mọi seed; trả danh sách kết quả từng seed."""
    goc = cm.CLOSE_FACTOR
    kq = []
    try:
        cm.CLOSE_FACTOR = cf                          # đổi luật
        for s in SEEDS:
            m = chay(eps=eps, seed=s, so_block=8, positions=positions)
            kq.append({
                "vu": m.so_vu,
                "vi_oan": sum(b.bi_oan for b in m.borrowers),
                "no": m.no_tra_usd,
                "bonus": m.bonus_mat_usd,
                "mat_that": mat_that(m, positions),
            })
    finally:
        cm.CLOSE_FACTOR = goc                         # LUÔN trả lại luật gốc (50%)
    return kq


def quet_closefactor(positions, eps=EPS_SU_CO):
    """Quét các mức close factor ở độ lệch oracle eps và in bảng kết quả."""
    hang = []
    print("=" * 84)
    print(f"QUÉT CLOSE FACTOR (22 vị thế, 3 bot, 5 seed, 8 block, oracle lệch {eps * 100:.2f}%)")
    print("=" * 84)
    print(f"{'CF':>5} | {'vụ':>4} | {'ví oan':>6} | {'nợ bị trả (USD)':>16} | {'bonus mất':>11} | "
          f"{'mất thật (USD)':>14} | ổn định?")
    print("-" * 84)
    for cf in CF_LUOI:
        kq = chay_mot_cf(cf, positions, eps=eps)
        on_dinh = len({(k["vu"], round(k["mat_that"], 2)) for k in kq}) == 1
        k0 = kq[0]
        hang.append((cf, k0))
        print(f"{cf:>5.0%} | {k0['vu']:>4d} | {k0['vi_oan']:>6d} | {k0['no']:>16,.0f} | {k0['bonus']:>11,.0f} | "
              f"{k0['mat_that']:>14,.0f} | {'có' if on_dinh else 'KHÔNG (khác giữa các seed)'}")
    print("-" * 84)
    goc = next(k for cf, k in hang if cf == 0.50)["mat_that"]
    for cf, k in hang:
        print(f"  CF {cf:>4.0%}: mất thật bằng {k['mat_that'] / goc:6.1%} so với luật hiện tại (50%)")
    return hang


def demo():
    positions = nap_vi_the()

    # Bảng 1: Quét với độ lệch oracle sự cố (-2,84%)
    hang_su_co = quet_closefactor(positions, eps=EPS_SU_CO)
    print("\n  => Nhận xét sự cố (-2,84%):")
    print("     - Từ 30% đến 100%: số vụ không đổi (22 vụ, mỗi ví bị 1 lần) -> thiệt hại tỷ lệ thuận với CF.")
    print("     - Dưới 30% (ví dụ 10%): thanh lý 1 lần không đủ đưa HF >= 1 -> bot phải thanh lý lặp lại")
    print("       (29 vụ) -> đường thiệt hại KHÔNG phải đường thẳng mà bị cong/gãy bậc.")
    print("     - Mặt trái CHƯA đo: khi giá sập THẬT, CF nhỏ thanh lý chậm -> giao thức có thể gánh nợ xấu.\n")

    # Bảng 2 (Việc 4): Quét với độ lệch oracle sâu hơn (-4,00%)
    hang_04 = quet_closefactor(positions, eps=-0.04)
    m10_su_co = next(k for cf, k in hang_su_co if cf == 0.10)["mat_that"]
    m50_su_co = next(k for cf, k in hang_su_co if cf == 0.50)["mat_that"]
    giam_su_co = 1.0 - m10_su_co / m50_su_co

    m10_04 = next(k for cf, k in hang_04 if cf == 0.10)["mat_that"]
    m50_04 = next(k for cf, k in hang_04 if cf == 0.50)["mat_that"]
    giam_04 = 1.0 - m10_04 / m50_04

    print("\n  => So sánh mức giảm thiệt hại của CF 10% so với 50%:")
    print(f"     - Ở eps = {EPS_SU_CO * 100:.2f}%: CF 10% giảm {giam_su_co:.1%} thiệt hại ({m50_su_co:,.0f} -> {m10_su_co:,.0f} USD).")
    print(f"     - Ở eps = -4.00%: CF 10% chỉ giảm {giam_04:.1%} thiệt hại ({m50_04:,.0f} -> {m10_04:,.0f} USD) — ÍT HƠN nhiều!")
    print("     Lý do: khi lệch sâu 4%, nhiều vị thế chạm HF <= 0,95 nên bị chuyển sang CF 100%, đồng thời CF nhỏ")
    print("     phải thanh lý lặp lại rất nhiều lần (50 vụ) mới đủ cứu HF, làm tổng nợ bị trả vẫn rất cao.")

    _fig, ax = plt.subplots(1, 2, figsize=(12, 4.5))
    nhan = [f"{cf:.0%}" for cf, _ in hang_su_co]
    ax[0].bar(nhan, [k["mat_that"] / 1e3 for _, k in hang_su_co], color="C1", label="mất thật (giá thật)")
    ax[0].bar(nhan, [k["bonus"] / 1e3 for _, k in hang_su_co], color="C0", width=0.4, label="bonus (giá oracle)")
    ax[0].set_xlabel("Close factor (tối đa % nợ mỗi lần thanh lý)")
    ax[0].set_ylabel("Người vay mất (nghìn USD)")
    ax[0].set_title(f"Close factor → thiệt hại (eps = {EPS_SU_CO * 100:.2f}%)")
    ax[0].legend(fontsize=8); ax[0].grid(alpha=0.3, axis="y")
    ax[1].bar(nhan, [k["vu"] for _, k in hang_su_co], color="C2")
    ax[1].set_xlabel("Close factor"); ax[1].set_ylabel("Số vụ thanh lý")
    ax[1].set_title(f"Close factor → số vụ thanh lý (eps = {EPS_SU_CO * 100:.2f}%)"); ax[1].grid(alpha=0.3, axis="y")
    plt.tight_layout()
    out = Path(__file__).with_name("capo_closefactor.png")
    plt.savefig(out, dpi=120)
    print(f"\n[Đã lưu hình: {out.name}]")


if __name__ == "__main__":
    demo()
