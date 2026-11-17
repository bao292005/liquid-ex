# Khảo sát khả thi mô phỏng Monte Carlo (bước 1, chỉ đọc code/dữ liệu, 2026-11-17)

Phương pháp: đọc `src/liqex`, `scripts`, `data`, không gọi RPC. Chỗ nào chưa kiểm chứng ghi rõ "chưa kiểm".

## 1. Tập vị thế thật: CHƯA có snapshot trước sập
- Chỉ có **sự kiện thanh lý đã xảy ra**, không có snapshot toàn bộ người vay.
- `data/v3core_{cascade_oct2025,control_dec2025,cascade_jan2026,capo_mar2026}.json`: danh sách event
  `{block, log_index, tx, user, coll, debt, d2c, seized, recv}` (địa chỉ tài sản, không có số dư người vay).
- `data/cohort_*_final.jsonl`: oct2025 916 dòng, jan2026 4520, control dec2025 54. Trường: tx, user, block,
  log_index, coll, debt (ký hiệu), emode, hf_pre, hf_after_v3/min, v3_debt_repaid_base, v3_seized_base,
  v3_bonus_bps, min_reachable, over_ratio, excess_collateral_base, excess_bonus_base, v4[], repeat_in_block.
  Đây là **kết quả đã tính**, không chứa số dư thế chấp/nợ theo từng tài sản nên không chạy lại được.
- Số dư chỉ dựng lại qua RPC: `forensics.reconstruct.reconstruct` (pre-tx, giá từ trace) hoặc
  `ingest.v3_position.read_position` (v3_position.py:131, tại block bất kỳ). Kết quả nằm trong
  `data/cache.sqlite` (chưa kiểm nội dung; theo thiết kế chỉ phủ người dùng đã bị thanh lý).
- Hệ quả: tập mẫu thiên lệch (survivorship), chỉ gồm người đã bị thanh lý, thiếu người vay sống sót. Không đo
  được "vùng đệm HF an toàn" (Q4) nếu thiếu nhóm sống sót.

## 2. Đường giá oracle thật
- `data/price_paths/oct2025.json` (block 23,536,461 → 23,557,920, 859 điểm) và `jan2026.json`
  (24,351,128 → 24,394,065, khoảng 1718 điểm, tính từ cửa sổ, chưa đếm file).
- Bước 25 block (~5 phút, ~3 và ~6 ngày). Giá oracle V3 Core, 8 chữ số thập phân, chuỗi số nguyên.
- 55 tài sản (V3 Core). Tài sản niêm yết sau ngày bắt đầu không có (`price_path.py` docstring).
- Không có `dec2025` hay `mar2026`. Loader: `ingest/price_path.py` (`load`, `ratios`), chạy offline.
- Giới hạn: chỉ giá cuối block ở lưới 5 phút, bỏ sót biến động trong lưới.

## 3. Engine nhận (vị thế, giá, luật), offline
- Pure Python, không RPC (docstring `engine/stress.py:3`; chỉ `read_*`/`build_path` ở `ingest` mới cần RPC).
- V3: `v3_rules.calculate_account_data` :94 (HF), `max_liquidatable_debt` :142 (close factor 50%),
  `available_collateral_to_liquidate` :184 (bonus, phí), `simulate_liquidation` :259, `apply_liquidation` :340.
  Nhập: `PositionState` (`engine/types.py:66`) với `ReserveState.price` thay được.
- V4: `v4_account.account` :127, `liquidate_and_apply` :452 trên `V4Position` (:95).
- Chạy cả đường giá: `stress.run_v3` :265 và `stress.run_v4` :152 (giá = giá hiện tại × P_t/P_t0, thanh lý
  tối đa 20 lần/điểm). Trả `StressRun` với events (bonus_usd, debt_repaid_usd, hf_after), `hf_series`, `totals`.
- Thiếu: `run_v3` luôn dùng `simulate_liquidation(..., MAX_UINT256)` (tham lam 100%, cặp tài sản lớn nhất);
  **chưa có** tham số tham lam, độ trễ, ngưỡng lãi, tự cứu, price impact. Phải viết trong `sim/`.

## 4. Excess / over-liquidation
- Định nghĩa ở `forensics/attribution.py:125` (`build_excess`) cho **một sự kiện thanh lý**:
  `excess_debt = max(debt_to_cover − min_debt, 0)`; `excess_collateral = max(seized − min_seized, 0)` (định giá
  theo giá lúc thanh lý); `excess_bonus_base = max(bonus_thực − bonus_của_mức_tối_thiểu, 0)`;
  `over_ratio = debt_to_cover / min_debt` (:147).
- Mức tối thiểu: `min_necessary.minimum_liquidation` :84, đưa HF về 1.0 bỏ qua close factor; công thức đóng
  `v = (k·TD − WT)/(k − b·L)` tại :43, chỉnh bằng bisection theo luật hợp đồng.
- `stress.py` KHÔNG tính excess; chỉ có `bonus_lost_usd` (:75). Cần hàm gộp excess theo chuỗi nhiều lần
  thanh lý cho Q2 (excess hiện tính từng sự kiện, từ pre-state). V4 có `forensics/v4_excess.py` (chưa đọc kỹ).

## 5. Price impact / độ sâu DEX: **không có**
- Không có từ khoá slippage/price impact/Uniswap trong `src`, `scripts`, `data` (grep). Không có dữ liệu pool.
- `engine` coi liquidator bán được ở đúng giá oracle, không trượt giá.

## 6. Kết luận: thiếu gì để chạy offline
| Thiếu | Cách lấy | Số lệnh RPC (ước lượng, chưa đo) |
|---|---|---|
| A. Snapshot người vay trước sập (cả người sống sót) | Quét event `Borrow` của V3 Core để lấy tập địa chỉ, rồi `read_position` tại block đầu cửa sổ, lưu ra file | getLogs: cửa sổ oct 21,460 block ≈ 215 lệnh (dRPC ~100 block/lệnh), 2146 (Alchemy 10 block); thêm lookback 30 ngày ≈ 2160. Mỗi người ≈ 10–40 `eth_call`; 5k người ≈ 50k–200k lệnh, tham số reserve dùng chung nên cache giảm nhiều |
| B. Giá cho tài sản đủ phủ | Có sẵn 55 tài sản, kiểm `map_position_assets` tỷ lệ giá trị thiếu | 0 |
| C. Nguồn price impact | Cần dữ liệu độ sâu (Uniswap v3 liquidity theo block) hoặc giả định hàm lõm có tham số (đề xuất: giả định, ghi vào prereg) | Chain: nhiều `eth_call` slot0/liquidity; miễn phí hơn nếu dùng giả định |
| D. Mã agent (tham lam, trễ, ngưỡng lãi, tự cứu), bộ sinh sốc, tính excess theo chuỗi | Viết trong `src/liqex/sim/` | 0 |
| E. Giá trị thật đối chiếu (số vụ, tổng excess) | Có sẵn `cohort_*_final.jsonl` cho oct2025 và jan2026 | 0 |

- Giá, engine, mục tiêu đo (E) sẵn sàng offline. Điểm nghẽn là A (snapshot) và C (price impact).
- Cách rẻ hơn cho A nếu hạn chế RPC: dựng snapshot cho đúng những user trong cohort (916 + 4520 dòng) tại
  block đầu cửa sổ. Rẻ, nhưng giữ thiên lệch survivorship, phải ghi vào prereg như hạn chế.
- Chưa kiểm: số user phân biệt trong cohort, nội dung `cache.sqlite`, `rescue_*.jsonl`, `v4_excess.py`.
