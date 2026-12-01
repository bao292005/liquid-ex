"""
MVP STREAMLIT — "THANH LÝ VỪA ĐỦ" TRÊN DỮ LIỆU ON-CHAIN (Aave V3 Core, Ethereum).

Nhập ví + block → đọc vị thế thật qua RPC → so 2 cách thanh lý:
  - Luật hiện tại của Aave V3 (close factor 50%, 100% khi HF ≤ 0,95 / vị thế nhỏ).
  - "Vừa đủ": trả lượng nợ NHỎ NHẤT đưa HF về mức mục tiêu (engine `minimum_liquidation`, tính đúng tới wei).
Nếu tài sản là token sinh lãi (wstETH...) thì kiểm thêm oracle CAPO so với tỷ giá thật → thiệt hại theo giá thật.

Chỉ ĐỌC chuỗi (eth_call), không gửi giao dịch. Cần ALCHEMY_RPC_URL (archive) trong .env.
Bản học tập. Không phải tư vấn đầu tư.
Cách chạy: uv run streamlit run mesa_capo/app_thanh_ly_vua_du.py
"""
import streamlit as st
from dotenv import load_dotenv

from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V3_CORE
from liqex.engine import v3_rules as v3
from liqex.engine.min_necessary import minimum_liquidation
from liqex.forensics.capo import check_position
from liqex.ingest.v3_position import read_position, read_reserve_registry

WAD = 10**18
BASE = 10**8                       # giá trong Aave V3 tính bằng USD, 8 chữ số thập phân
VI_MAU = "0x4f962bb0ea0785c539f8ab52a17f1f873ddc355f"   # 1 ví bị thanh lý oan trong sự cố CAPO
BLOCK_MAU = 24_626_859             # 1 block trước vụ thanh lý đầu tiên (24.626.860)

load_dotenv()


@st.cache_resource
def rpc():
    return ArchiveRpc()            # đọc URL từ biến môi trường; KHÔNG hiển thị URL/key


@st.cache_data(show_spinner="Đang đọc vị thế on-chain...")
def doc_vi_the(user, block, block_gia):
    registry = read_reserve_registry(rpc(), V3_CORE, block_gia)
    pos = read_position(rpc(), V3_CORE, registry, user, block, env_block=block_gia)
    return pos, check_position(rpc(), V3_CORE, pos)


def usd(amount, reserve, price=None):
    """Số token (đơn vị nhỏ nhất) → USD theo giá oracle (hoặc giá truyền vào)."""
    return amount * (price or reserve.price) / reserve.asset_unit / BASE


def tom_tat(pos, outcome, coll, debt, gia_that):
    """Một phương án thanh lý → các con số hiển thị."""
    lay = outcome.collateral_to_liquidator + outcome.protocol_fee   # tài sản người vay bị lấy
    tra = usd(outcome.debt_to_liquidate, debt)
    sau = v3.calculate_account_data(v3.apply_liquidation(pos, outcome)).health_factor
    return {"tra": tra, "lay": lay / coll.asset_unit, "bonus": usd(lay, coll) - tra,
            "mat": usd(lay, coll, gia_that) - tra, "hf_sau": sau / WAD}


def tien(x):
    """USD gọn: $13,05M / $516K / $812."""
    if abs(x) >= 1e6:
        return f"${x / 1e6:,.2f}M"
    return f"${x / 1e3:,.1f}K" if abs(x) >= 1e3 else f"${x:,.0f}"


def the_phuong_an(cot, tieu_de, k, coll):
    """Một thẻ (khung viền) hiển thị kết quả của 1 phương án thanh lý."""
    with cot.container(border=True):
        st.markdown(f"#### {tieu_de}")
        a, b = st.columns(2)
        a.metric("Nợ bị trả", tien(k["tra"]))
        b.metric(f"{coll.symbol} bị lấy", f"{k['lay']:,.2f}")
        a.metric("Bonus (giá oracle)", tien(k["bonus"]))
        b.metric("Thiệt hại (giá thật)", tien(k["mat"]))
        st.metric("HF sau thanh lý", f"{k['hf_sau']:.4f}")


# ---------------- GIAO DIỆN ----------------
st.set_page_config(page_title="Thanh lý vừa đủ", layout="wide")

with st.sidebar:                                   # mọi ô nhập gom ở thanh bên → vùng chính không bị xô lệch
    st.header("Đầu vào")
    user = st.text_input("Địa chỉ ví", VI_MAU).strip()
    dung_moi_nhat = st.toggle("Dùng block mới nhất", value=False)
    block = int(st.number_input("Block trạng thái ví", value=BLOCK_MAU, step=1, disabled=dung_moi_nhat))
    block_gia = int(st.number_input("Block giá oracle", value=BLOCK_MAU + 1, step=1, disabled=dung_moi_nhat,
                                    help="Bot thanh lý ở block sau → đọc giá oracle ở block đó."))
    T = st.number_input("HF mục tiêu", value=1.001, min_value=1.0, max_value=1.2, step=0.001, format="%.3f")
    st.divider()
    st.caption(f"Ví mẫu = ví lớn nhất bị thanh lý oan trong sự cố CAPO 10/03/2026 "
               f"(trạng thái block {BLOCK_MAU:,}, giá block {BLOCK_MAU + 1:,}).")
    st.caption("Chỉ đọc chuỗi. Bản học tập – không phải tư vấn đầu tư.")

if dung_moi_nhat:
    block = block_gia = rpc().block_number()

st.title("Thanh lý \"vừa đủ\" – Aave V3 on-chain")

if not (user.startswith("0x") and len(user) == 42):
    st.info("Nhập địa chỉ ví hợp lệ (0x + 40 ký tự hex) ở thanh bên.")
    st.stop()

pos, bao_cao_oracle = doc_vi_the(user.lower(), block, block_gia)
acc = v3.calculate_account_data(pos)
hf = acc.health_factor / WAD

# 1) Vị thế
st.subheader("1. Vị thế")
with st.container(border=True):
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Health Factor (oracle)", f"{hf:.4f}" if hf < 1e6 else "∞")
    m2.metric("Thế chấp", tien(acc.total_collateral_base / BASE))
    m3.metric("Nợ", tien(acc.total_debt_base / BASE))
    m4.metric("E-Mode", pos.emode.label or "không")
    st.caption(f"Trạng thái block {block:,} · giá oracle block {block_gia:,}")

the_chap = [r for r in pos.reserves if r.used_as_collateral and v3.a_token_balance(r) > 0]
no = [r for r in pos.reserves if r.is_borrowed and v3.variable_debt_balance(r) > 0]
if not the_chap or not no:
    st.info("Ví không có cả thế chấp lẫn nợ ở block này.")
    st.stop()

# 2) Kiểm oracle CAPO: tài sản sinh lãi có bị định giá thấp hơn tỷ giá thật không?
st.subheader("2. Kiểm oracle (CAPO)")
gia_that = {}
if not bao_cao_oracle:
    st.caption("Ví không giữ tài sản sinh lãi nào được kiểm → 'giá thật' = giá oracle (thiệt hại = bonus).")
for r in bao_cao_oracle:
    ck = r.check
    for res in pos.reserves:
        if res.symbol == ck.symbol:
            gia_that[res.asset] = res.price * ck.true_ratio // ck.oracle_ratio
    with st.container(border=True):
        o1, o2, o3 = st.columns(3)
        o1.metric(f"Oracle {ck.symbol} lệch", f"{ck.deviation_bps / 100:+.2f}%")
        o2.metric("HF theo oracle", f"{r.hf_as_priced / WAD:.4f}")
        o3.metric("HF theo giá thật", f"{r.hf_corrected / WAD:.4f}")
        if r.wrongful:
            st.error("Thanh lý lúc này là thanh lý OAN: theo giá thật vị thế vẫn an toàn (HF ≥ 1).")

# 3) So sánh 2 cách thanh lý
st.subheader("3. So sánh 2 cách thanh lý (1 lần gọi liquidationCall)")
lon_nhat = lambda ds, f: max(range(len(ds)), key=lambda i: usd(f(ds[i]), ds[i]))
k1, k2 = st.columns(2)
coll = k1.selectbox("Tài sản thế chấp bị lấy", the_chap, index=lon_nhat(the_chap, v3.a_token_balance),
                    format_func=lambda r: r.symbol)
debt = k2.selectbox("Khoản nợ được trả", no, index=lon_nhat(no, v3.variable_debt_balance),
                    format_func=lambda r: r.symbol)

if hf >= 1:
    st.success(f"HF = {hf:.4f} ≥ 1: vị thế chưa thể bị thanh lý với giá ở block {block_gia:,}.")
    st.stop()

g = gia_that.get(coll.asset)
hien_tai = tom_tat(pos, v3.simulate_liquidation(pos, coll.asset, debt.asset, 2**256 - 1, acc), coll, debt, g)
vd = minimum_liquidation(pos, coll.asset, debt.asset, int(T * WAD), acc)
vua_du = tom_tat(pos, vd.outcome, coll, debt, g)

p1, p2 = st.columns(2)
the_phuong_an(p1, "Luật hiện tại (close factor Aave)", hien_tai, coll)
the_phuong_an(p2, f"Vừa đủ (HF mục tiêu {T:.3f})", vua_du, coll)

if hien_tai["mat"] > 0:
    with st.container(border=True):
        r1, r2 = st.columns(2)
        r1.metric("Thiệt hại của người vay giảm", f"{1 - vua_du['mat'] / hien_tai['mat']:.1%}")
        r2.metric("Số tiền người vay giữ lại", tien(hien_tai["mat"] - vua_du["mat"]))
if not vd.reachable:
    st.warning("Thanh lý hết cặp tài sản này vẫn không đạt HF mục tiêu (cần nhiều cặp/nhiều lần).")
st.caption("Lưu ý: 'vừa đủ' bỏ qua close factor; vị thế sau đó sát ngưỡng → giá giảm tiếp sẽ bị thanh lý lại. "
           "Chưa đo rủi ro nợ xấu khi giá sập thật.")

