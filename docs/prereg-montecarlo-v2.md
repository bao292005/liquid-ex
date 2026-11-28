# Prereg Monte Carlo v2 (thiết kế đã duyệt 2026-11-21; CHỐT khi thêm sha256 dữ liệu, trước lần chạy đầu)

> Chủ dự án duyệt 2026-11-21: bước 0 đọc nguồn oracle qua RPC; cửa sổ phục hồi impact 25 block (§3d); tỷ giá nhóm C
> gán ở điểm lưới (§3b); baseline chạy trên đường giá sự kiện, kèm baseline v1 để tham khảo (§1).

> Nghiên cứu MỚI, kế thừa `docs/prereg-montecarlo.md` (gọi tắt "v1"). Chốt TRƯỚC mọi lần chạy v2. Không phải tư vấn
> đầu tư. Mọi điều không nói ở đây giữ nguyên chữ v1 (kể cả "Lệch prereg" và "Làm rõ" của v1).

## §0 Lý do v2
- v1 hiệu chỉnh oct2025 (2026-11-20, commit ca22655) **KHÔNG ĐẠT**: tổ hợp tốt nhất k=1, G+π=0, λ=2 cho N 554 vs 916
  (−39.5%), user ≥1 lần 72.7% < 75%; L 0.762 kém baseline §8 (L 0.500). Đã dừng theo §7 v1, CHƯA chạy kiểm định jan2026.
- Ba nguyên nhân đã nêu trước khi chạy (v1 "Làm rõ" (5), `docs/sim-dieu-tra-{pool,dongbang,xbam}.md`):
  1. **Lệnh "tất cả hoặc không"**: lệnh g×max lớn có impact biên > bonus → bị từ chối nguyên lệnh, giá hồi, vị thế
     "thoát" (cơ chế (e), 68–93% XB âm); liquidator thật chia nhỏ (vd 0x3ee3…: 16 lệnh $35k–$2.4M).
  2. **Lưới 25 block**: thật thanh lý 1–2 block sau cập nhật oracle ở HF 0.95–1; mô hình chờ tới điểm lưới khi HF đã
     < 0.95 → close factor 50%→100% (nhóm T: 135 user, XB sim $1.64M vs $0.40M).
  3. **Đóng băng vị thế**: không xử lý trong v2 (§9, quyết định D).
- v2 sửa đúng (1) và (2), không gì khác. Mục tiêu: kiểm xem hai sửa này có đưa mô hình qua §7 hay không.

## §1 Giữ nguyên từ v1 (trỏ mục v1)
- Câu hỏi Q1–Q4 (§1); metric §5 (XB, XC, n, xb, CVaR 99%, lãi liquidator, nợ xấu (a)/(b1)/(b2)/dust); đường tối thiểu
  §5 giữ nguyên định nghĩa (mỗi lần trả `minimum_liquidation(S)`, cùng quy tắc nhận lệnh/impact như đường luật).
- Dữ liệu §2: hiệu chỉnh oct2025, kiểm định jan2026, cùng cửa sổ block; tập vị thế = snapshot đã có
  (`data/sim_snapshots_{oct2025,jan2026}.json`: 619 / 2621 ok), không dựng lại.
- §4 price impact: 11 cặp, pool đã chọn (`data/sim_uni_chosen.json`), công thức, unfilled = mất trắng, BAL/CRV độ bền;
  cbBTC không route (Lệch v1 2026-11-20), báo cáo kèm bản §4 gốc. Quy tắc nhận lệnh biên (Làm rõ v1 2026-11-20) giữ,
  chỉ thay "lệnh cố định" bằng "lệnh tự thu nhỏ" (§2).
- §7: 4 mục tiêu (N 916/4,520; XB $3.88M/$13.85M; nợ trả $122.3M/$302.5M; user ≥1 lần ≥ 75%), sai số ±25/35/30%,
  hàm `L = |ln(N_sim/N_obs)| + |ln(XB_sim/XB_obs)|`, quy tắc ĐẠT/THUA; G = 0, π = G+π như kết quả v1.
- §8 baseline (`stress.run_v3`, g=1, k=0, không impact): **chạy trên ĐƯỜNG GIÁ SỰ KIỆN v2** (cùng dãy thời điểm E với
  mô hình v2) – đây là baseline dùng cho quy tắc "có giá trị thêm" §8 v1, để cải thiện (nếu có) đến từ liquidator chứ
  không từ đổi đồng hồ. Báo cáo KÈM baseline v1 lưới 25 block (L 0.500 oct2025) chỉ để tham khảo (chủ dự án quyết
  2026-11-21); §9 tiêu chí kết luận, CI, Sobol, ngưỡng; tối đa 20 lệnh/vị thế/thời điểm; seed 20261117.
- Không nới ngưỡng nào.

## §2 Sửa 1 – cỡ lệnh tự thu nhỏ (thay §3 v1 "debt_to_cover = g × max")
- Tại một thời điểm, với vị thế i (cặp tài sản theo quy tắc `run_v3`), X = g × `max_liquidatable_debt` (close factor
  50%/100% như v1). Lãi của lệnh cỡ x ∈ (0, X]: `π(x) = bonus(x) − [C(V + v(x)) − C(V)] − G`, C = chi phí impact tổng
  mọi tài sản (như `_Accept`, `run_path.py:236`), V = lượng đã nhận trong cửa sổ phục hồi (§3d). Liquidator chọn
  **x\* = max { x ≤ X : π(x) ≥ π }**; không có x nào → từ chối (giữ HF < 1, xét lại ở thời điểm sau, ghi "từ chối").
- Thuật toán (cố định): (i) thử x = X, đạt → nhận. (ii) Không đạt: thử lưới thô x_j = X·j/16, j = 15…1; lấy j lớn
  nhất đạt; không có → từ chối. (iii) Chia đôi trên [x_j, x_{j+1}] **24 vòng** (độ chính xác X/16/2²⁴ ≈ 4e-9·X).
  Bonus tuyến tính, C lồi theo lượng bán (Uniswap) nên π(x) lõm → tập đạt là một khoảng; lưới thô chỉ để tìm điểm
  đạt, khoảng đạt hẹp hơn X/16 có thể bị bỏ sót – ghi là hạn chế, báo cáo số lệnh từ chối.
- Quy tắc bụi (`MustNotLeaveDust`): nếu x\* để lại nợ hoặc thế chấp dưới ngưỡng bụi của luật V3 thì giảm x tới mức lớn
  nhất còn hợp lệ (để lại đúng ngưỡng); nếu thế không đạt π(x) ≥ π → từ chối, ghi nhóm "dust" như v1.
- Sau mỗi lệnh nhận: áp `apply_liquidation`, tính lại HF; nếu còn < 1 thì lệnh kế (tối đa 20/vị thế/thời điểm), thứ tự
  nhận giữa các vị thế giữ như v1 (bonus/seized giảm dần, vòng 2 sau mọi vòng 1).
- Không impact và G+π = 0: π(x) ≥ 0 với mọi x → x\* = X, trùng v1 (dùng trong cổng §6).
- Đường tối thiểu: giữ định nghĩa v1 (lượng = `minimum_liquidation`, KHÔNG tự thu nhỏ); bị từ chối thì xét lại sau.

## §3 Sửa 2 – thời gian theo sự kiện oracle (thay lưới 25 block)
**a. Bước thời gian.** Tập E = các block mà giá AaveOracle của ít nhất một **tài sản liên quan** (có trong ≥ 1 vị
thế snapshot của đợt, thế chấp hoặc nợ; oct: 39 tài sản) đổi do một sự kiện ở §3b. Giá tại e ∈ E = giá cuối block e.
Trễ k tính bằng **block**: HF < 1 tại e → liquidator xét ở block e + k với giá cuối block e + k (giá sự kiện cuối ≤ e+k),
chỉ thanh lý nếu HF vẫn < 1; k đếm lại từ đầu nếu HF còn < 1 sau thanh lý (Làm rõ v1). Thời điểm đánh giá = E ∪ (E + k).
**b. Nguồn giá** (getSourceOfAsset tại block 26,170,919 có trong cache; tại cửa sổ phải đọc lại – bước 0, §8).
Trên oct2025 (`/tmp/diag_v2_steps.py`): số điểm lưới đổi giá / 858.
| Nhóm | Tài sản liên quan (ví dụ) | Giá = | Sự kiện tạo bước |
|---|---|---|---|
| A feed trực tiếp | AAVE 135, LINK 152, UNI 155, CRV 139, LDO, 1INCH, ENS, BAL, stablecoin USDC 5/USDT 6/DAI 73/EURC… | answer Chainlink | `AnswerUpdated` của aggregator sau proxy |
| B tích hai feed | WBTC 128 (WBTC/BTC × BTC/USD); feed ETH-denominated × ETH/USD (nếu bước 0 thấy) | tích, làm tròn như adapter | `AnswerUpdated` của MỌI aggregator thành phần |
| C tỷ giá × feed gốc (CAPO/LST) | wstETH 180, weETH 198, tETH 181, cbETH, rETH, ETHx, rsETH, ezETH; cbBTC/tBTC/LBTC/eBTC 126 (= BTC/USD qua adapter) | tỷ giá × feed gốc (WETH 178) | `AnswerUpdated` của feed gốc; tỷ giá xem dưới |
| D tăng liên tục | sUSDe, osETH (đổi ở 858/858 điểm), PT-* | tỷ giá tăng theo block | KHÔNG tạo bước |
| E hằng | GHO (0/858) | 1 USD | không |
- **Tỷ giá nhóm C** (đổi theo báo cáo của giao thức, không có event Chainlink): lấy từ đường v1 `r_t = P_a/P_gốc` tại
  điểm lưới; giữa hai điểm lưới coi là hằng; bước nhảy (oct: 3 lần/3 ngày với wstETH/rETH/cbETH/ETHx, ≤ 3.4e-4; ezETH
  110 lần ~1.1e-5) gán vào **điểm lưới đầu tiên thấy nó** (sai lệch ≤ 25 block, ≤ 3.4e-4 giá). Không dùng event
  rebase riêng từng giao thức (nhiều hợp đồng, chưa kiểm chứng) – ghi hạn chế.
- **Nhóm D**: giá tại block bất kỳ = nội suy tuyến tính theo block giữa hai điểm lưới v1 (tăng ~1e-6/25 block).
- Sự kiện Chainlink: OCR1/OCR2 phát `AnswerUpdated(int256 indexed current, uint256 indexed roundId, uint256 updatedAt)`
  (topic0 0x0559884f…) cùng `NewTransmission`; dùng `AnswerUpdated` làm nguồn chính, `NewTransmission` (2 phiên bản)
  chỉ để đối chiếu. Đổi aggregator sau proxy trong cửa sổ: bước 0 đọc `aggregator()` ở đầu và cuối cửa sổ, lấy cả hai.
  Đổi nguồn AaveOracle trong cửa sổ: `AssetSourceUpdated` (lấy trong cùng SQL).
- SQL: `data/sql/sim_oracle_updates.sql` (Jarvis chạy, dry-run trước). CTE `feeds` = danh sách aggregator từ bước 0;
  để rỗng = lấy mọi aggregator (cùng dung lượng quét, nhiều dòng hơn) rồi ghép tài sản offline theo §3c.
**c. Kiểm chứng đường giá sự kiện** (trước cổng §6 và trước hiệu chỉnh; so với đường v1, KHÔNG so cohort):
- Tại mọi điểm lưới 25 block b và mọi tài sản liên quan: P_sự kiện(b) (giá theo sự kiện cuối ≤ b) so với P_v1(b).
- Nhóm A, B: |chênh| ≤ 1 đơn vị gốc (1e-8 USD) ở **100%** cặp (tài sản, b). Nhóm C: phần feed gốc phải đạt như A;
  phần tỷ giá lấy từ đường v1 nên tự khớp (vòng tròn) – báo cáo số bước nhảy. Nhóm D/E: tự khớp, chỉ báo cáo.
- Thêm: mọi điểm lưới mà giá v1 đổi phải có ≥ 1 sự kiện trong (b−25, b] của tài sản đó (đủ sự kiện).
- Không đạt → sửa DỮ LIỆU (thiếu aggregator/phase, sai công thức adapter) rồi kiểm lại; đây không phải chỉnh mô hình
  vì chỉ so với giá oracle đã đo. Tài sản vẫn không đạt → dùng nội suy lưới như nhóm D, không tạo bước, báo cáo tỷ lệ
  giá trị vị thế bị ảnh hưởng; > 5% tổng nợ D0 ở một đợt → dừng, hỏi chủ dự án.
**d. Impact theo thời gian sự kiện**: trạng thái pool tại thời điểm block b = sau swap cuối có block < b (trước mọi tx
của b, bảo thủ cho k = 0) – dùng lại `data/sim_uni_swaps.csv`, không cần dữ liệu mới; hồ sơ tick mỗi giờ như v1.
Giả định phục hồi 5 phút của v1 cụ thể hoá: V (§2) = tổng lượng đã bán của tài sản trong **25 block gần nhất**
(trượt), để chia lệnh qua nhiều block liên tiếp không né được impact.
**e. Quy đổi tham số đếm theo "bước" của v1 sang block** (1 bước v1 = 25 block, giữ cùng thời lượng): tự cứu r ∈
{25, 75, 150} block; Sobol k ∈ [0, 300] block; làm mới mask HF < 1.10 mỗi 300 block; chân trời H = 21,600 block.

## §4 Monte Carlo trên chuỗi sự kiện (thay §6 v1 về đơn vị, giữ phương pháp)
- Đơn vị lấy mẫu = **sự kiện** j của chuỗi thật một đợt: (Δb_j = block_j − block_{j−1}, vector log-return mọi tài sản
  liên quan từ j−1 tới j). Nhóm C/D mang sẵn phần tỷ giá trong return. Giữ khoảng cách block thật giữa các cập nhật.
- **Stationary block bootstrap** (Politis–Romano) theo THỜI GIAN: độ dài khối ~ hình học với trung bình **300 block
  (1 giờ)**; một khối = chuỗi sự kiện liên tiếp bắt đầu ở sự kiện ngẫu nhiên, kéo dài tới khi Σ Δb ≥ độ dài khối đã
  rút (cắt ở sự kiện cuối không vượt). Nối khối tới khi Σ Δb ≥ H = 21,600 block; block tổng hợp = tổng dồn Δb.
  Khối không vắt qua chỗ nối hai đợt (Làm rõ v1). Độ bền §9(b): trung bình 150 và 600 block.
- α nhân log-return, λ nhân thanh khoản như v1. Thanh khoản Uniswap của kịch bản: trạng thái pool theo block gốc
  của sự kiện được rút (như v1 dùng điểm lưới gốc). N = 2000, seed (20261117, s), common random numbers như v1.
- Tài sản không có giá ở một đợt: return = 0, báo cáo tỷ lệ giá trị (như v1).

## §5 Lưới hiệu chỉnh v2 (một lần, oct2025, đường giá sự kiện thật, g = 1, p = 0, α = 1)
- k ∈ {0, 1, 2, 5, 10} block × G+π ∈ {0, 0.5, 2.5, 5} USD × λ ∈ {0.5, 1, 2} = **60 tổ hợp**. G+π và λ giữ đúng lưới v1
  (không mở rộng λ dù v1 chạm biên λ=2 – mở rộng theo kết quả v1 là chọn theo số liệu). G = 0, π = G+π.
- Chọn tổ hợp L nhỏ nhất (đồng hạng: k nhỏ hơn, rồi G+π nhỏ hơn, rồi λ gần 1). ĐẠT hiệu chỉnh = tổ hợp đó đạt cả 4
  mục tiêu §7 oct2025; không đạt → §7 dưới. ĐẠT → khoá tham số, chạy kiểm định jan2026 đúng một lần, rồi Q1–Q3.
- Báo cáo kèm toàn bảng 60 tổ hợp, baseline §8, và phân rã v1 (Làm rõ v1 (1)–(4)): XB âm, nhóm "từ chối – thoát",
  số lệnh tự thu nhỏ (x\* < X), phân phối x\*/X, nợ treo, dust.

## §6 Cổng engine (trước hiệu chỉnh)
- Cổng §6b v1 vẫn mang nhãn **"KHÔNG ĐẠT, đã giải thích"** (1/619 vị thế lệch HF 2.34e-6), áp cho mọi báo cáo v2.
- **Cổng v2** (bắt buộc, không đạt → không chạy, sửa mã v2): engine v2 với g=1, k=0, không impact, G+π = 0, không tự
  cứu, trên **đường giá sự kiện oct2025** vs `stress.run_v3` (engine wei, không sửa) chạy trên CÙNG dãy thời điểm E.
  Tiêu chí §6b đã lệch: số vụ lệch ≤ 1%, tổng XB và tổng nợ trả lệch ≤ 1%, HF lệch ≤ 1e-6 tương đối ở các bước có nợ
  ≥ $1 VÀ thế chấp ≥ $100; báo cáo cả theo chữ gốc §6b. Vị thế 0xd429…0958 lệch như v1 → ghi chung nhãn trên.
- Unit test bắt buộc: x\* ≤ X và π(x\*) ≥ π; π(min(X, x\* + X·2⁻²⁸)) < π khi x\* < X; không impact → x\* = X.

## §7 Quy tắc dừng
- v2 hiệu chỉnh **đúng MỘT lần** trên lưới §5. KHÔNG ĐẠT → dừng, viết báo cáo kết quả âm (kèm bảng 60 tổ hợp và so
  v1), KHÔNG thêm sửa đổi rồi chạy lại trên prereg này; mọi hướng tiếp theo là prereg mới.
- Lỗi mã phát hiện SAU khi chạy: sửa được nếu lỗi là sai khác với chữ prereg (có test tái hiện), chạy lại, báo cáo
  CẢ hai kết quả và ghi "Lệch prereg"; không được coi "lỗi" một hành vi đúng chữ prereg mà cho số xấu.
- Kiểm định THUA: như v1 (Q1–Q3 vẫn chạy, nhãn "mô hình chưa đạt kiểm định", chỉ chiều/thứ hạng).

## §8 Ước lượng tính toán và dữ liệu
- **Bước 0 (RPC, Jarvis, cache SQLite)**: tại đầu và cuối mỗi cửa sổ: `getSourceOfAsset` cho 60 tài sản; đi cây nguồn
  (adapter → feed gốc/tỷ giá → proxy → `aggregator()`); ước ≤ 60 × 6 × 2 × 2 ≈ 1,500 `eth_call`. Ra danh sách
  (tài sản, nhóm A–E, công thức, aggregator) → điền CTE `feeds`.
- **BigQuery** (`data/sql/sim_oracle_updates.sql`): `crypto_ethereum.logs`, 2 cửa sổ như v1 (lọc partition
  `block_timestamp` + block + topic0 + address). Dung lượng quét: đo sau bằng dry-run, chưa ước lượng.
- **Số bước sự kiện** (ước, oct): ≥ 673 (điểm lưới có ≥ 1 tài sản không-liên-tục đổi giá / 858); trên thực tế nhiều
  cập nhật trong 25 block lúc sập → ước 1,500–4,000 block sự kiện, thời điểm đánh giá ≤ 2× (E ∪ E+k). jan2026 chưa
  ước (không xem dữ liệu jan). Chi phí ≈ (số thời điểm / 859) × thời gian v1 × hệ số chia đôi (≤ 1 + 39/lệnh bị
  thiếu lãi); đo trên 1 tổ hợp trước, báo cáo; quá ngân sách → giảm theo thứ tự §9 v1, không đổi metric/ngưỡng.

## §9 Hạn chế và minh bạch
- Vẫn: vị thế đóng băng từ block đầu (không phát lại vay/trả của người vay – ứng viên cho bước sau, cần prereg mới);
  survivorship; một liquidator đại diện, không cạnh tranh/gas auction; G/π giả định; impact chỉ Uniswap, không phản
  hồi vào oracle; chỉ V3 Core; cbBTC không route.
- Mới: tỷ giá nhóm C gán ở điểm lưới (≤ 25 block, ≤ 3.4e-4); nhóm D nội suy; nguồn SVR/OEV (nếu bước 0 thấy) có thể
  làm giá oracle đổi cùng tx thanh lý – kiểm §3c phát hiện, không mô hình riêng; chia đôi có thể bỏ sót khoảng đạt
  hẹp < X/16; trạng thái pool lấy trước block (bỏ qua swap cùng block).
- **Minh bạch**: trước khi soạn v2, Jarvis/chủ dự án đã thấy (i) số tổng hợp jan2026 ở thiết lập baseline v1
  (2026-11-20: không impact 4,271 vụ, XB $0.73M; có impact XB âm, nợ treo $212–348M), (ii) toàn bộ kết quả v1 trên
  oct2025 (§7 v1, 3 báo cáo điều tra). Không tham số v2 nào (lưới k, cỡ chia đôi, cửa sổ phục hồi 25 block, nhóm
  nguồn giá) chọn theo các số đó; lưới G+π, λ, mục tiêu, sai số chép nguyên v1. Bản nháp này soạn mà không đọc kết
  quả/cohort jan2026 (chỉ danh sách tài sản trong `price_paths/jan2026.json`).

## §10 Không được đổi sau khi chốt
Mọi mục §11 v1; thêm: thuật toán §2 (lưới 16, 24 vòng, quy tắc bụi); định nghĩa E, nhóm A–E, quy tắc tỷ giá C/D,
tiêu chí kiểm chứng §3c; cửa sổ phục hồi 25 block; quy đổi §3e; bootstrap §4; lưới 60 tổ hợp và quy tắc đồng hạng §5;
cổng §6; quy tắc dừng §7. Chốt bằng commit hash file này + sha256 file dữ liệu (snapshot, `sim_oracle_updates` đầu ra,
`sim_uni_*`) trước lần chạy đầu. Thay đổi sau đó ghi "Lệch prereg v2" (ngày, lý do), báo cáo cả bản theo chữ gốc.

## Làm rõ v2 (chi tiết dữ liệu đầu vào, trước mọi lần chạy mô phỏng v2)
- 2026-11-28 – bước 0 (commit 34441d9): cây nguồn giá 55/60 tài sản; 32 aggregator (26 OCR2, 5 SVR DualAggregator: ETH,
  BTC, AAVE, LINK, USDC); giá tính lại khớp getAssetPrice tại block đầu (diff = 0). BigQuery 21.37 GB → 20,358 log
  (`data/sim_oracle_updates.csv`).
- 2026-11-28 – **§3a, giá "trông thấy" với SVR**: round SVR (có SecondaryRoundIdUpdated cùng tx) có hiệu lực ngay; round
  primary có hiệu lực ở block sớm nhất giữa (a) block có SecondaryRoundIdUpdated của round đó và (b) block đầu tiên có
  timestamp − t_primary > 60 s. Suy từ dữ liệu (cutoff 60/61 s → 0 lệch; bỏ quy tắc → A/B chỉ khớp 97.75% oct). Đây là
  định nghĩa đường giá, không phải tham số hiệu chỉnh.
- 2026-11-28 – §3b: bước nhảy tỷ giá nhóm C tại điểm lưới CÓ tạo block trong E. sDAI xếp nhóm **D** (tỷ giá đổi gần như
  mọi điểm lưới, ~5e-6/lần – hành vi tăng liên tục; nợ D0 = 0%). Đổi nguồn (AssetSourceUpdated: MKR, USDtb ở jan) có hiệu
  lực từ chính block đó (giá cuối block). Tài sản đổi nguồn nhưng không có trong đường v1 (0x3de0…, 0xaebf…) bị bỏ.
- 2026-11-28 – **Kiểm chứng §3c: ĐẠT cả hai đợt**, mọi nhóm A–E 0 cặp lệch > 1e-8 (oct 47,254 cặp; jan 103,080 cặp),
  0 điểm lưới v1 đổi giá mà thiếu sự kiện; không tài sản nào phải nội suy lưới. |E| = 1,860 block (oct, 39 tài sản liên
  quan), 4,392 (jan, 46); khoảng cách trung vị 5 block. Đầu ra `data/sim_event_path_{oct2025,jan2026}.npz`.
- 2026-11-28 – **cổng §6 v2** (mã commit 4257586, `scripts/sim_gate_v2.py`, `data/sim_gate_v2_oct2025.json`). Chủ dự án
  duyệt: (1) cổng so engine-với-engine chạy với `dust_shrink=False`, vì engine wei không có luật thu nhỏ vì bụi §2 (gặp
  MustNotLeaveDust là dừng) – luật này kiểm bằng unit test và báo riêng (oct: 23 lệnh, 21 vị thế); mô phỏng hiệu
  chỉnh/kiểm định/Q1–Q3 vẫn BẬT luật bụi như §2. Kết quả chạy có luật bụi (số vụ lệch 1.94%) ghi kèm để minh bạch.
  (2) Kết quả cổng (dust_shrink=False, oct2025, 1,861 block E): số vụ 0/619 lệch (1,024 = 1,024) ĐẠT; nợ trả lệch 7.9e-12,
  bonus 2.4e-9 ĐẠT; HF theo tiêu chí lệch: 1/619 vị thế (0x5847…F62A, nợ ~$90 sau lần thanh lý thứ 4) lệch 1.44e-6 > 1e-6
  → **"KHÔNG ĐẠT, đã giải thích"** (dưới cận lượng tử hoá wei 6.2e-5; cùng loại v1), KHÔNG nới ngưỡng; HF theo chữ §6b
  gốc: max 1.13e-3 ở 5 vị thế bụi. Vẫn chạy hiệu chỉnh, mọi báo cáo mang nhãn này.
- 2026-11-28 – thời điểm đánh giá: E ∪ {e + k, e + 2k, … khi đếm lại sau thanh lý} ∪ {b + r của tự cứu}; với k = 0, lệnh
  bị từ chối xét lại ở sự kiện kế tiếp (hết hạn cửa sổ phục hồi 25 block không tạo thời điểm mới). Trạng thái pool tại
  block b = sau swap cuối có block < b; cửa sổ V gồm block hiện tại; đường tối thiểu dùng cửa sổ V riêng.

## CHỐT v2 (2026-11-28) – sha256 dữ liệu đầu vào trước lần chạy hiệu chỉnh đầu tiên
```
b828dc4d67848701c97badd5c967ad22bc08d5093dd6eed745f4570936559455  data/sim_snapshots_oct2025.json
9840487dee4b79359f5cc57a11fb9a1ecb2d99aff9333ff05b308e235c7e84cb  data/sim_snapshots_jan2026.json
d3330b6cc249cc315db5ca98fc12169017cb1f70be222647a99c45c75ab5f398  data/sim_oracle_sources.json
381922790d383ccd7c7cea0d8bc7ac3632a89d6faeccb8bc2ccf179c8cda9a21  data/sim_oracle_updates.csv
dea1a69ab6c35fc2e576e690a42a3b0e61bd3e7f467af714661f577e9796b5aa  data/sim_event_path_oct2025.npz
f3f6f6092fa731e173a51aa2349fb76607ddefdc899ab40f77c8689ae78a74a4  data/sim_event_path_jan2026.npz
18b6bd67607c56df94b84a8c51b6083c1b2fb28c377269655f04bc4fc6d869e4  data/sim_uni_pools.json
862249bc8afd6162c4652a1e9f2fe68f384060d949035e153085364efc13b133  data/sim_uni_chosen.json
4be94cdf925fb2b945f99065dc9df5ae2573dd9bf633764536346bfdfbaba68d  data/sim_uni_init.json
c3dae1cfffc21f0329cc365633c6a6a6fcc629c5624d449ea52d4ce7fc7c8571  data/sim_uni_swaps.csv
2f9eadb5336b614b60811fd82d1ae79d79bbd4dd7dacd80e104cf21d06326dc1  data/sim_uni_state_oct2025.npz
730ba1dc073aac377a7635d6e081ed3f87f1a82293bf7fca9171492658cb6686  data/sim_uni_state_jan2026.npz
fbd1c15a5dde586cc362a95d2b153c656914534cb50b4a6df9bcd961b61edc2e  data/sim_uni_ticks_oct2025.npz
dfe021f1a70a45f0b83e17fe85fe1b1b0bb2bffdc73ef5a0629fe0e59027a88b  data/sim_uni_ticks_jan2026.npz
9afd982cf7cce7e1f9bf87cb4f7ccdbfbfbd7b1de1fdfb408022704eea9650f1  data/price_paths/oct2025.json
96a16444d4cfce682403f78fb8244d56719d7d63ace10a9af79bd008a56c0aab  data/price_paths/jan2026.json
b5af0c28dba12328dd7bed33b4432c7c486a4e455d396baa1e3591bd923fe6ac  data/cohort_cascade_oct2025_final.jsonl
8733e0d0d16ce924b8559c1d3b318d1827a3fbc28d6b62cdf2cf99ba5ea1a855  data/cohort_cascade_jan2026_final.jsonl
```
Từ đây mọi thay đổi ghi "Lệch prereg v2". Hiệu chỉnh §5 chạy ĐÚNG MỘT LẦN.

## Làm rõ sau chốt (trước lần chạy hiệu chỉnh, không phụ thuộc kết quả)
- 2026-11-28 – script `scripts/sim_calibrate_v2.py` (thử --smoke trên 40 vị thế, file riêng, không phải kết quả).
  (1) XB của baseline v2 = Σ bonus engine wei − Σ bonus đường tối thiểu của run_path_v2 (không impact, k = 0) trên cùng
  E, vì engine wei không có đường tối thiểu. (2) Đồng hạng "λ gần 1" = |λ − 1| nhỏ hơn (λ = 0.5 thắng λ = 2 – bảo thủ).
  (3) Nợ treo b2 = vị thế HF < 1 cuối kịch bản không thuộc b1 hay dust. (4) Baseline v1 lấy lại từ
  `data/sim_calib_oct2025.json` (L 0.500), không chạy lại.

## KẾT QUẢ HIỆU CHỈNH v2 (oct2025, 2026-11-28, chạy MỘT lần, commit 2cbc13f) – KHÔNG ĐẠT → DỪNG theo §7
`data/sim_calib_v2_oct2025.json` (gitignored), log 60 tổ hợp, sha256 dữ liệu khớp mục CHỐT.
| | N (916) | XB ($3.88M) | Nợ trả ($122.3M) | User ≥1 lần (≥75%, mẫu 629) | L |
|---|---|---|---|---|---|
| Chọn: k=5 block, G+π=0.5, λ=2 | 605 (−34% ✗) | $2.63M (−32% ✓) | $95.0M (−22% ✓) | 75.2% ✓ | 0.804 |
| Baseline §8 v2 (wei, đường sự kiện) | 1,024 (+12% ✓) | $5.31M (+37% ✗) | $281.4M (+130% ✗) | 95.1% ✓ | **0.425** |
| Baseline v1 lưới 25 block (tham khảo) | 947 | $6.19M | $298.7M | 94.8% | 0.500 |
| Chọn + cbBTC theo §4 gốc | 604 | $2.41M | $76.5M | 74.2% | 0.894 |
- Hiệu chỉnh KHÔNG ĐẠT: 3/4 tiêu chí đạt, trượt số vụ N. Có giá trị thêm so với baseline v2: KHÔNG (0.804 > 0.425).
  Theo §7: dừng; không chạy kiểm định jan2026, không Q1–Q3; viết báo cáo kết quả âm. Nhãn cổng: "KHÔNG ĐẠT, đã giải thích".
- Quan sát (mô tả, không phải kết luận đã kiểm): ở MỌI 60 tổ hợp N nằm trong 548–616, không tổ hợp nào gần 916, và không
  đổi nhiều theo k, G+π, λ → khoảng thiếu ~1/3 số vụ là do cấu trúc mô hình, không do tham số. So với v1 (N 554, L 0.762):
  v2 cải thiện nhẹ N và tiêu chí user, nhưng L vẫn kém baseline. Ứng viên giải thích (CHƯA kiểm, cần nghiên cứu mới):
  (i) liquidator thật chia một vị thế thành nhiều lệnh nhỏ vì cạnh tranh/gas – mô hình một liquidator lấy lượng lớn nhất
  có lãi nên ra ít vụ hơn; (ii) vị thế đóng băng (không phát lại vay/trả); (iii) N đếm số vụ nên nhạy với cách chia lệnh
  hơn là với lượng bị thanh lý.
