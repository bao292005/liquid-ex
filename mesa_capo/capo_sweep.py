"""
MESA CAPO — QUÉT độ lệch oracle: lệch bao nhiêu thì bắt đầu có thanh lý oan?
Mục tiêu: giữ nguyên 22 vị thế (dựng từ dữ liệu thật), chỉ đổi độ lệch oracle eps rồi đếm
số ví/số vụ thanh lý oan và bonus người vay mất. Giống dao_compare_rules.py: cùng "dân số"
(22 vị thế), đổi một luật/tham số, so sánh kết quả.

Tác nhân: Borrower (22 vị thế) và Liquidator (3 bot) như capo_mesa.py; Oracle lệch eps.
Mỗi eps chạy với nhiều seed (thứ tự bot thấy mục tiêu khác nhau) để thấy kết quả có ổn định không.

Yêu cầu (Requirements): mesa>=3, matplotlib, numpy, pandas (xem mesa_capo/requirements.txt hoặc extra mesa trong pyproject.toml)
Cách chạy: uv run python mesa_capo/capo_sweep.py
"""
import sys
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capo_closefactor import mat_that
from capo_mesa import EPS_SU_CO, chay, nap_vi_the

EPS_LUOI = [0.0, -0.005, -0.01, -0.02, EPS_SU_CO, -0.04, -0.06]   # độ lệch oracle (âm = oracle thấp hơn)
SEEDS = range(5)


def chay_mot_eps(eps, positions):
    kq = []
    for s in SEEDS:
        m = chay(eps=eps, seed=s, so_block=8, positions=positions)
        kq.append({
            "vu": m.so_vu,
            "vu_oan": m.so_vu_oan,
            "vi_oan": sum(b.bi_oan for b in m.borrowers),
            "bonus": m.bonus_mat_usd,
            "no": m.no_tra_usd,
            "mat_that": mat_that(m, positions),
        })
    return kq


def demo():
    positions = nap_vi_the()
    hang = []
    print("=" * 96)
    print("QUÉT ĐỘ LỆCH ORACLE (22 vị thế, 3 bot, 5 seed, 8 block)")
    print("=" * 96)
    print(f"{'eps':>8} | {'ví bị oan':>9} | {'vụ oan':>6} | {'nợ bị trả (USD)':>16} | {'bonus mất (USD)':>16} | {'mất thật (USD)':>16}")
    print("-" * 96)
    for eps in EPS_LUOI:
        kq = chay_mot_eps(eps, positions)
        # tổng (ví, nợ, bonus, mất thật) không phụ thuộc seed vì chỉ thứ tự thay đổi; kiểm tra điều đó
        ổn_định = len({(k["vi_oan"], round(k["bonus"], 6), round(k["mat_that"], 2)) for k in kq}) == 1
        k0 = kq[0]
        hang.append((eps, k0["vi_oan"], k0["vu_oan"], k0["bonus"], k0["no"], k0["mat_that"]))
        print(f"{eps*100:>7.2f}% | {k0['vi_oan']:>9d} | {k0['vu_oan']:>6d} | {k0['no']:>16,.0f} | "
              f"{k0['bonus']:>16,.0f} | {k0['mat_that']:>16,.0f}" + ("" if ổn_định else "  (khác nhau giữa các seed!)"))
    print("-" * 96)
    print("  => Vị thế mỏng nhất có HF thật 1,0017: oracle lệch chỉ ~0,2% là đã thanh lý oan 1 ví;")
    print("     lệch 2,84% (sự cố thật) -> cả 22 ví; lệch sâu hơn chỉ làm thanh lý nhiều lần/ví.")
    print("  (Chỉ 22 vị thế, đều là ví BỊ thanh lý thật => đường cong này là CẬN DƯỚI: chưa có")
    print("   các ví an toàn không bị thanh lý. Bản học tập, float.)")

    xs = np.array([-h[0] * 100 for h in hang])
    _fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    ax[0].plot(xs, [h[1] for h in hang], "o-")
    ax[0].set_xlabel("Oracle thấp hơn giá thật (%)"); ax[0].set_ylabel("Số ví bị thanh lý oan")
    ax[0].set_title("Độ lệch oracle -> số ví bị oan"); ax[0].grid(alpha=0.3)
    ax[1].plot(xs, [h[5] / 1e3 for h in hang], "o-", color="C1", label="Mất thật (giá thật)")
    ax[1].plot(xs, [h[3] / 1e3 for h in hang], "s--", color="C0", label="Bonus mất (giá oracle)")
    ax[1].set_xlabel("Oracle thấp hơn giá thật (%)"); ax[1].set_ylabel("Thiệt hại (nghìn USD)")
    ax[1].set_title("Độ lệch oracle -> thiệt hại người vay")
    ax[1].legend(fontsize=8); ax[1].grid(alpha=0.3)
    plt.tight_layout()
    out = Path(__file__).with_name("capo_sweep.png")
    plt.savefig(out, dpi=120)
    print(f"\n[Đã lưu hình: {out.name}]")


if __name__ == "__main__":
    demo()
