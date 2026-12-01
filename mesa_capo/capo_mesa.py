"""
MESA CAPO — Thanh lý OAN do oracle CAPO của wstETH (sự cố 10/03/2026), mô phỏng đa tác nhân.
Mục tiêu: cho thấy một oracle báo giá wstETH THẤP hơn tỷ giá thật 2,84% khiến những vị thế
còn khoẻ (hf_true >= 1) bị coi là "thanh lý được" (hf_oracle < 1) và bị bot thanh lý OAN.
Đây là bản HỌC TẬP (số thực float, KHÔNG khớp tới wei như engine liqud-ex).

Tác nhân:
  - Borrower   : vay WETH, thế chấp wstETH. Có hf_true (giá thật) và hf_oracle (giá oracle).
  - Liquidator : mỗi block chọn ngẫu nhiên vài Borrower có hf_oracle < 1, trả nợ theo
                 close factor (50%, hoặc 100% nếu HF < 0,95), nhận bonus bằng thế chấp.
  - Oracle     : KHÔNG phải tác nhân (như CPMMPool): giá = tỷ giá thật x (1 + eps(block)).
Mỗi bước (step) của mô hình = 1 block Ethereum.

Yêu cầu (Requirements): mesa>=3, matplotlib, pandas (xem mesa_capo/requirements.txt hoặc extra mesa trong pyproject.toml)
Dữ liệu thật: data/capo_mar2026.json (22 vụ). Chạy: uv run python mesa_capo/capo_mesa.py
"""
import json
from pathlib import Path

import matplotlib
import mesa

matplotlib.use("Agg")                       # vẽ ra file, không cần cửa sổ
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "capo_mar2026.json"

# ---- Hằng số, kèm NGUỒN ----------------------------------------------------------------
# Cửa sổ sự cố (PROGRESS.md "Kết quả CAPO"): oracle 1,19395 vs thật 1,22885 trong block
# 24.626.631 -> 24.627.823, hồi lại trước 24.628.121.
BLOCK_BAT_DAU, BLOCK_KET_THUC = 24_626_631, 24_627_823
RATE_THAT = 1.22885                          # getStETHByWstETH(1e18)
EPS_SU_CO = 1.19395 / RATE_THAT - 1          # = -0,0284 (capo.py làm tròn xuống thành -285 bps)
ETH_USD = 2062.71                            # = repaid_usd / debtToCover vụ đầu (13,004M / 6304,57 WETH)
# Thông số Aave V3 Core, block 24.626.859-860 (đọc từ cache RPC của repo):
#   eMode 1 (ETH-correlated): LTV 93%, LT 95%, bonus 1% (getEModeCategoryData(1) = 9300/9500/10100).
LT_EMODE, BONUS_EMODE = 0.95, 0.01
#   wstETH ngoài eMode: LT 81% (kiến thức Aave, CHƯA đối chiếu cache), bonus 6% (khớp dữ liệu).
LT_THUONG, BONUS_THUONG = 0.81, 0.06
CLOSE_FACTOR, HF_100 = 0.5, 0.95             # v3_rules: CF mặc định 50%, 100% khi HF <= 0,95
NGUONG_USD = 2000.0                          # v3_rules: MIN_BASE_MAX_CLOSE_FACTOR_THRESHOLD ($2.000)


def dung_lai_vi_the(row):
    """Dựng (thế chấp, nợ, LT, bonus) trước thanh lý từ 1 dòng dữ liệu. Công thức:
      1) bonus_thật = bonus_usd/repaid_usd: 1% -> người vay ở eMode (LT 95%); 6% -> ngoài eMode (LT 81%).
      2) Nợ D: nếu repaid >= $2.000 thì CF 50% => D = 2 x repaid (nếu D = repaid thì vi phạm CF 50%);
         repaid < $2.000: nợ nhỏ hơn ngưỡng => CF 100% => D = repaid. (Hai vụ $1.099 và $1.329
         nhập nhằng — có thể là 50% — chọn 100%; lệch tổng < 0,02%.)
      3) Thế chấp wstETH (theo giá ORACLE): C = hf_as_priced x D / LT   (HF = C x LT / D).
      4) Thế chấp theo giá THẬT: C_thật = C / (1 + EPS). Giả định 100% thế chấp là wstETH:
         hf_corrected/hf_as_priced = 1,0292 ở cả 22 vụ, đúng bằng 1/(1+EPS) => hợp lý.
    Sai số: hf_oracle khớp hf_as_priced tuyệt đối (dựng ngược từ nó); hf_true lệch hf_corrected
    tối đa ~2,7e-4 tương đối (engine thật dùng số nguyên/làm tròn). CHÚ Ý: tổng nợ trả và bonus
    của demo khớp dữ liệu phần lớn là do TA DỰNG vị thế từ chính repaid_usd => kiểm tra nhất quán,
    KHÔNG phải kiểm chứng độc lập; thông tin độc lập thật sự là: ai bị coi thanh lý được (hf)."""
    bonus = round(row["bonus_usd"] / row["repaid_usd"], 2)
    emode = bonus < 0.03
    lt = LT_EMODE if emode else LT_THUONG
    repaid = row["repaid_usd"]
    debt_usd = 2 * repaid if repaid >= NGUONG_USD else repaid
    coll_oracle_usd = row["hf_as_priced"] * debt_usd / lt
    coll_true_usd = coll_oracle_usd / (1 + EPS_SU_CO)
    return {
        "user": row["user"], "block_that": row["block"], "lt": lt, "bonus": bonus,
        "debt_weth": debt_usd / ETH_USD,
        "coll_wsteth": coll_true_usd / (ETH_USD * RATE_THAT),
    }


def nap_vi_the():
    """Đọc 22 vụ thật và dựng 22 vị thế (danh sách dict)."""
    return [dung_lai_vi_the(r) for r in json.loads(DATA.read_text())]


class Oracle:
    """Giá wstETH (theo ETH) = tỷ giá thật x (1 + eps) trong cửa sổ sự cố, ngoài cửa sổ = tỷ giá thật."""
    def __init__(self, eps=EPS_SU_CO, b0=BLOCK_BAT_DAU, b1=BLOCK_KET_THUC):
        self.eps, self.b0, self.b1 = eps, b0, b1
        self.block = b0 - 1

    def gia_oracle(self, block=None):
        b = self.block if block is None else block
        return RATE_THAT * (1 + (self.eps if self.b0 <= b <= self.b1 else 0.0))


class Borrower(mesa.Agent):
    """Người vay: thế chấp wstETH, nợ WETH. Thụ động (không có step) — chỉ bị thanh lý."""
    def __init__(self, model, vt):
        super().__init__(model)
        self.user, self.lt, self.bonus = vt["user"], vt["lt"], vt["bonus"]
        self.coll, self.debt = vt["coll_wsteth"], vt["debt_weth"]   # wstETH, WETH (số thực)
        self.bi_thanh_ly = False
        self.bi_oan = False          # bị thanh lý khi hf_true >= 1 (đáng lẽ an toàn)
        self.bonus_mat = 0.0         # USD thế chấp thêm bị lấy do bonus, cộng dồn
        self.hf_true_luc_bi_thanh_ly = None

    def hf(self, gia):
        """HF = thế chấp x giá(WETH) x LT / nợ(WETH)."""
        return self.coll * gia * self.lt / self.debt if self.debt > 1e-12 else float("inf")

    @property
    def hf_oracle(self):
        return self.hf(self.model.oracle.gia_oracle())

    @property
    def hf_true(self):
        return self.hf(RATE_THAT)


class Liquidator(mesa.Agent):
    """Bot thanh lý: mỗi block xử lý tối đa `capacity` vị thế có hf_oracle < 1 (chọn ngẫu nhiên)."""
    def __init__(self, model, capacity):
        super().__init__(model)
        self.capacity = capacity
        self.so_vu = 0

    def step(self):
        m = self.model
        muc_tieu = [b for b in m.borrowers if b.hf_oracle < 1.0]
        m.rng.shuffle(muc_tieu)                      # bot thấy mục tiêu theo thứ tự ngẫu nhiên
        for b in muc_tieu[: self.capacity]:
            if b.hf_oracle < 1.0:                    # kiểm lại: bot khác có thể vừa thanh lý
                m.thanh_ly(b, self)


class CapoModel(mesa.Model):
    def __init__(self, positions=None, eps=EPS_SU_CO, n_liquidators=3, capacity=6,
                 start_block=24_626_860, seed=1):
        super().__init__(rng=seed)
        self.oracle = Oracle(eps=eps)
        self.oracle.block = start_block - 1
        self.so_vu = self.so_vu_oan = 0
        self.no_tra_usd = self.bonus_mat_usd = 0.0
        self.log = []                                # nhật ký từng vụ (block, user, oan, ...)
        self.borrowers = [Borrower(self, vt) for vt in (positions or nap_vi_the())]
        for _ in range(n_liquidators):
            Liquidator(self, capacity)
        self.datacollector = mesa.DataCollector(
            model_reporters={
                "block": lambda m: m.oracle.block,
                "so_vu": lambda m: m.so_vu,
                "so_vu_oan": lambda m: m.so_vu_oan,
                "no_tra_usd": lambda m: m.no_tra_usd,
                "bonus_mat_usd": lambda m: m.bonus_mat_usd,
                "so_hf_oracle_lt1": lambda m: sum(b.hf_oracle < 1 for b in m.borrowers),
            },
            agenttype_reporters={Borrower: {
                "hf_oracle": "hf_oracle", "hf_true": "hf_true",
                "bi_thanh_ly": "bi_thanh_ly", "bi_oan": "bi_oan", "bonus_mat": "bonus_mat"}},
        )

    def thanh_ly(self, b, liq):
        """Một vụ thanh lý theo luật V3 rút gọn (float). Trả nợ theo close factor, nhận bonus."""
        gia = self.oracle.gia_oracle()
        hf_o, hf_t = b.hf(gia), b.hf(RATE_THAT)
        nho = b.debt * ETH_USD < NGUONG_USD or b.coll * gia * ETH_USD < NGUONG_USD
        cf = 1.0 if (hf_o <= HF_100 or nho) else CLOSE_FACTOR
        tra = b.debt * cf                                    # WETH
        thu = tra * (1 + b.bonus) / gia                      # wstETH thu về (tra x (1+bonus) / giá)
        if thu > b.coll:                                     # thế chấp không đủ -> lấy hết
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

    def step(self):
        self.oracle.block += 1                               # 1 bước = 1 block
        # agents_by_type: chỉ Liquidator hành động (Borrower thụ động); shuffle_do = thứ tự ngẫu nhiên
        self.agents_by_type[Liquidator].shuffle_do("step")
        self.datacollector.collect(self)


def chay(eps=EPS_SU_CO, seed=1, so_block=8, **kw):
    """Chạy mô hình `so_block` block (860..867 = đủ phủ 22 vụ thật) rồi trả về model."""
    model = CapoModel(eps=eps, seed=seed, **kw)
    for _ in range(so_block):
        model.step()
    return model


def demo():
    thuc = json.loads(DATA.read_text())
    model = chay(seed=1)
    df = model.datacollector.get_model_vars_dataframe()

    t_vu = len(thuc)
    t_no = sum(r["repaid_usd"] for r in thuc)
    t_bonus = sum(r["bonus_usd"] for r in thuc)
    print("=" * 66)
    print("MESA CAPO: thanh lý OAN do oracle wstETH lệch %.2f%% (10/03/2026)" % (EPS_SU_CO * 100))
    print("=" * 66)
    print(f"{'Chỉ số':<28} | {'Mô hình':>14} | {'Thật (22 vụ)':>14}")
    print("-" * 66)
    print(f"{'Số vụ thanh lý':<28} | {model.so_vu:>14d} | {t_vu:>14d}")
    print(f"{'  trong đó oan (hf_true>=1)':<28} | {model.so_vu_oan:>14d} | {sum(r['wrongful'] for r in thuc):>14d}")
    print(f"{'Nợ bị trả (USD)':<28} | {model.no_tra_usd:>14,.0f} | {t_no:>14,.0f}")
    print(f"{'Bonus người vay mất (USD)':<28} | {model.bonus_mat_usd:>14,.0f} | {t_bonus:>14,.0f}")
    print("-" * 66)
    print("Số vụ theo block (mô hình / thật) — thời điểm bot hành động KHÔNG được mô hình hoá:")
    for b in range(df["block"].min(), df["block"].max() + 1):
        mo = df.loc[df["block"] == b, "so_vu"].iloc[0] - (df.loc[df["block"] == b - 1, "so_vu"].iloc[0] if b > df["block"].min() else 0)
        th = sum(r["block"] == b for r in thuc)
        print(f"  block {b}: {mo:>2d} / {th:>2d}")
    print("\n  => Oracle thấp hơn thật 2,84% đủ biến 22 vị thế khoẻ (HF thật 1,002-1,029) thành")
    print("     'thanh lý được' (HF oracle 0,973-0,9995); thanh lý xong thì HF oracle > 1 nên dừng.")
    print("  (Bản học tập: float, vị thế dựng ngược từ dữ liệu; không phải tư vấn đầu tư.)")

    # ---- hình: (1) HF thật vs HF oracle trước thanh lý, (2) nợ trả tích luỹ theo block
    hf_t = [r["hf_corrected"] for r in thuc]
    hf_o = [r["hf_as_priced"] for r in thuc]
    _fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    ax[0].scatter(hf_t, hf_o, s=22)
    ax[0].axhline(1, color="r", ls="--", lw=1, label="HF = 1 (ngưỡng thanh lý)")
    ax[0].axvline(1, color="gray", ls=":", lw=1)
    ax[0].set_xlabel("HF theo giá THẬT (>= 1: an toàn)"); ax[0].set_ylabel("HF theo giá ORACLE")
    ax[0].set_title("22 vị thế: an toàn thật, nhưng oracle báo < 1"); ax[0].legend(fontsize=8)
    ax[0].grid(alpha=0.3)
    ax[1].step(df["block"], df["no_tra_usd"] / 1e6, where="post", label="Mô hình")
    cum, xs = 0.0, sorted({r["block"] for r in thuc})
    ys = []
    for b in xs:
        cum += sum(r["repaid_usd"] for r in thuc if r["block"] == b)
        ys.append(cum / 1e6)
    ax[1].step(xs, ys, where="post", ls="--", label="Thật")
    ax[1].set_xlabel("Block"); ax[1].set_ylabel("Nợ bị trả tích luỹ (triệu USD)")
    ax[1].set_title("Nợ bị trả: mô hình vs thật"); ax[1].legend(fontsize=8); ax[1].grid(alpha=0.3)
    plt.tight_layout()
    out = Path(__file__).with_name("capo_mesa.png")
    plt.savefig(out, dpi=120)
    print(f"\n[Đã lưu hình: {out.name}]")


if __name__ == "__main__":
    demo()
