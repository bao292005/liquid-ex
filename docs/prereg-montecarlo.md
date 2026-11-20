# Prereg Monte Carlo: độ nhạy over-liquidation (bản đầy đủ, 2026-11-17)

> Chốt TRƯỚC mọi lần chạy mô phỏng. Nguồn: `docs/ke-hoach-mo-phong.md`, `docs/sim-khao-sat.md`.
> Không phải tư vấn đầu tư. Số tiền: USD theo giá oracle V3 (đơn vị gốc 1e-8 USD trong cohort).

## §1 Câu hỏi
- **Q1** Giảm độ tham lam liquidator 100% → 30% (luật V3) thì tổng excess giảm bao nhiêu (%)?
- **Q2** Excess theo độ tham lam đơn điệu giảm, hay có cực tiểu ở giữa (tham lam thấp → HF vẫn < 1 →
  bị thanh lý nhiều lần, mỗi lần ăn bonus)?
- **Q3** Xếp hạng yếu tố (§3, §4, độ mạnh sốc) theo chỉ số Sobol bậc 1 và tổng.
- **Q4 (CHỈ THĂM DÒ, không kết luận)** Vùng đệm HF ban đầu nào giữ vị thế an toàn ở 99% kịch bản. Tập mẫu chỉ gồm
  người đã bị thanh lý (survivorship) nên không ước lượng được tỷ lệ an toàn trên toàn bộ người vay; chỉ báo cáo mô tả.

## §2 Dữ liệu
| Đợt | Vai trò | Cohort (dòng / user phân biệt) | Block sự kiện | Đường giá (lưới 25 block) |
|---|---|---|---|---|
| 10/2025 | hiệu chỉnh | `cohort_cascade_oct2025_final.jsonl` 916 / 629 | 23,538,995–23,557,306 | `price_paths/oct2025.json` 23,536,461–23,557,920, 859 điểm, 55 tài sản |
| 01–02/2026 | kiểm định | `cohort_cascade_jan2026_final.jsonl` 4520 / 2641 | 24,351,924–24,394,054 | `price_paths/jan2026.json` 24,351,128–24,394,065, 1718 điểm, 60 tài sản |
| 12/2025 | không dùng (54 dòng, không có đường giá) | `cohort_control_dec2025_final.jsonl` | — | — |
- **Tập vị thế**: mỗi user phân biệt của một đợt, dựng lại bằng `ingest.v3_position.read_position`
  (`v3_position.py:131`) tại **block đầu đường giá** (oct 23,536,461; jan 24,351,128), lưu ra file, sau đó mọi
  bước chạy offline. 165 user có mặt ở cả hai đợt: dựng riêng cho từng đợt, đếm là vị thế khác nhau.
- **Mục tiêu đối chiếu**: số vụ, `v3_debt_repaid_base`, `excess_*_base`, `over_ratio` trong cohort (đã tính, 0 dòng lỗi).
- **Đặc điểm tập**: thế chấp chủ yếu WETH (oct 30%, jan 49% số dòng), WBTC, LINK, BAL (jan 453), UNI, AAVE,
  wstETH, cbBTC; nợ chủ yếu USDC/USDT. HF ngay trước thanh lý: trung vị 0.985 (oct), 0.997 (jan).
  E-mode: 10 (oct) / 45 (jan) dòng. Thanh lý lặp cùng block: 45 / 222 dòng.
- **Hạn chế dữ liệu** (chi tiết ở Phần 2): survivorship; chỉ giá cuối block lưới 5 phút; tài sản niêm yết sau
  block đầu không có giá → vị thế chứa tài sản đó ghi tỷ lệ giá trị thiếu, loại nếu > 5% giá trị (ngưỡng chốt ở đây);
  user có thể chưa mở vị thế ở block đầu → loại, đếm và báo cáo; chỉ V3 Core.

## §3 Mô hình agent (bước thời gian = 1 điểm lưới 25 block)
Mỗi bước: giá = giá block đầu × hệ số kịch bản; HF bằng `v3_rules.calculate_account_data` (`v3_rules.py:94`).
Mã mới ở `src/liqex/sim/`, KHÔNG sửa engine. Kiểm tra bắt buộc: g=1, k=0, π=0, không impact, không tự cứu phải cho
kết quả trùng `stress.run_v3` (`stress.py:265`) trên cùng đường giá.
- **Liquidator** (một tác nhân đại diện, không mô hình cạnh tranh; cặp tài sản theo quy tắc của `run_v3`):
  - Tham lam g ∈ [0.05, 1]: `debt_to_cover = g × max_liquidatable_debt` (`v3_rules.py:142`, close factor 50%/100%).
    Chọn tỷ lệ theo mức tối đa (không nội suy từ mức tối thiểu) để g thấp có thể để HF < 1 → kiểm được Q2.
    Lưới quét Q1–Q2: g ∈ {0.1, 0.2, …, 1.0}.
  - Độ trễ k ∈ {0, 1, 2, 3, 6, 12} bước (0–60 phút): HF < 1 ở bước t → xét lại ở t+k với giá t+k, chỉ thanh lý
    nếu HF vẫn < 1.
  - Ngưỡng lãi π: lãi = bonus (`simulate_liquidation`, `v3_rules.py:259`) − chi phí trượt giá (§4) − gas G;
    chỉ thanh lý khi lãi ≥ π. Áp kết quả bằng `apply_liquidation` (`v3_rules.py:340`); tối đa 20 lần/vị thế/bước.
    Repo KHÔNG có dữ liệu gas (cohort không có trường gas; `cache.sqlite` chỉ có eth_call/logs). Neo bằng bonus thật
    nhỏ nhất liquidator đã chấp nhận: phân vị 1% / 5% bonus mỗi vụ = $2.56 / $16.35 (10/2025), $0.50 / $4.14 (01/2026).
    Giả định: G ∈ [0, 5] USD, π ∈ [0, 20] USD; mặc định "giống thực tế" G + π = 0.5 USD (≤ phân vị 1% cả hai đợt).
    Có thể thay bằng gas thật (receipt_gas_used × receipt_effective_gas_price, BigQuery `transactions`) nếu Jarvis lấy.
  - Excess từng lần: so với `min_necessary.minimum_liquidation` (`min_necessary.py:84`) từ trạng thái ngay trước lần đó.
- **Người vay**: lần đầu HF < 1.05, với xác suất p (độc lập theo vị thế × kịch bản) tự cứu sau r bước bằng nạp
  thế chấp đưa HF về 1.10. Phần nạp là vốn người vay giữ, KHÔNG tính là chi phí. p ∈ [0, 0.5], r ∈ {1, 3, 6}.
- **Vùng đệm (Q4, thăm dò)**: co nợ ban đầu theo tỷ lệ để HF₀ ∈ {1.1, 1.2, 1.3, 1.5}.
- V4 (`v4_account.account` :127, `liquidate_and_apply` :452) chỉ là tuỳ chọn luật chơi, ngoài Q1–Q4.

## §4 Price impact từ Uniswap v3 (dữ liệu thật)
- **Pool**: mỗi cặp bán thế chấp chính: WETH/USDC, WETH/USDT, WBTC/WETH, cbBTC/USDC, wstETH/WETH, weETH/WETH,
  LINK/WETH, UNI/WETH, AAVE/WETH, CRV/WETH, BAL/WETH. Địa chỉ lấy bằng `UniswapV3Factory.getPool` cho 4 bậc phí
  (0.01/0.05/0.3/1%), KHÔNG ghi tay; mỗi cặp chốt 1 pool có thanh khoản in-range lớn nhất tại block đầu đợt 10/2025.
  Tài sản khác: không có impact, báo cáo tỷ lệ giá trị bị bỏ qua.
- **Giá + L mỗi điểm lưới** (BigQuery, Jarvis chạy): event `Swap(sender, recipient, amount0, amount1, sqrtPriceX96,
  liquidity, tick)` của 11 pool trong `bigquery-public-data.crypto_ethereum.logs`, lọc theo địa chỉ pool + topic0 +
  khoảng block của hai đợt. Tại điểm lưới b: lấy swap cuối cùng có (block, log_index) ≤ b; không có swap mới thì giữ
  giá trị cũ, ghi "tuổi" (số block từ swap cuối) để báo cáo. Dung lượng quét: đo sau bằng dry-run, chưa ước lượng.
- **Hồ sơ tick mỗi 12 bước (1 giờ)** (RPC, Multicall3 gộp mọi pool trong 1 lệnh): vòng 1 `tickBitmap` các word ±10%
  quanh giá, vòng 2 `ticks(i).liquidityNet` các tick đã khởi tạo. Giữa hai lần đo: giữ `liquidityNet`, lấy L + giá
  in-range từ Swap.
- **Công thức** (trong một khoảng tick, bán Δx token0, phí f): Δx' = Δx(1−f); √P' = L·√P / (L + Δx'·√P);
  nhận Δy = L(√P − √P'); impact = 1 − Δy / (Δx·P). Bán token1: √P' = √P + Δy'/L, đối xứng. Vượt biên tick: cộng
  `liquidityNet`, lặp tiếp như vòng swap. Đường 2 chặng (vd LINK→WETH→USDC): nhân (1 − impact) từng chặng.
- **Áp dụng**: lượng bán = tổng thế chấp bị tịch thu của tài sản đó trong cùng bước (mọi vị thế cộng dồn); chi phí
  chỉ trừ vào lãi liquidator, KHÔNG phản hồi vào giá oracle (vòng phản hồi để sau, kế hoạch §11.3); bước kế tiếp
  dùng thanh khoản đo thật (giả định phục hồi trong 5 phút).
- **Ước lượng RPC** (archive `eth_call` qua Multicall3, repo chưa có, phải viết): hồ sơ tick 215 mốc giờ
  (≈ 2,577 điểm lưới / 12) × 2 vòng ≈ **430 lệnh**; getPool 1 lệnh gộp. Cache SQLite theo (pool, block) cố định.
- **BAL/CRV**: thanh khoản chính ở Balancer/Curve → Uniswap phóng đại impact. GIỮ trong phân tích chính; chạy thêm
  bản độ bền bỏ mọi vị thế có BAL hoặc CRV (thế chấp hay nợ); báo cáo cả hai, ghi rõ nếu kết luận đổi chiều (§9).
- **Hạn chế khác**: bỏ qua aggregator, CEX, MEV/backrun; mint/burn không kèm swap chỉ thấy ở mốc giờ kế tiếp;
  giá pool ≠ giá oracle (ghi chênh lệch mỗi bước).

# PHẦN 2

## §5 Metric
- **Đường tối thiểu đối chứng**: với mỗi (vị thế i, kịch bản s, cấu hình θ) chạy song song một đường "tối thiểu":
  cùng giá, cùng số ngẫu nhiên (tự cứu), cùng k/π/G, nhưng mỗi lần thanh lý chỉ trả `minimum_liquidation(S)` của
  trạng thái S ngay trước lần đó (đưa HF về 1.0).
- **Excess chuỗi** (mọi lần thanh lý j của i trong s, cả nhiều lần trong một bước; giá trị USD tại giá lúc thanh lý):
  - `XB(i,s) = Σ_j bonus_j − Σ_m bonus^min_m` (bonus = thế chấp tịch thu − nợ trả): **metric chính**, là tổn thất
    thật của người vay. Được phép âm; báo cáo tỷ lệ âm.
  - `XC(i,s) = Σ_j seized_j − Σ_m seized^min_m`: thế chấp bị bán quá mức cần (phụ, khớp `excess_collateral_base`).
  - `n(i,s)`: số lần thanh lý (cho Q2).
- **Tổng theo kịch bản**: `XB(s) = Σ_i XB(i,s)` (USD) và `xb(s) = XB(s) / D0` với D0 = tổng nợ ban đầu của tập vị thế
  (bps). Q1–Q3 dùng `xb` (so sánh được giữa hai đợt).
- **CVaR 99%**: trung bình của 1% kịch bản có `xb(s)` lớn nhất (N = 2000 → 20 kịch bản tệ nhất).
- **Lãi liquidator**: `Σ_j (bonus_j − impact_j − G)`, USD.
- **Nợ xấu**: (a) deficit khi hết thế chấp (`apply_liquidation` mặc định đốt nợ); (b) "nợ treo": nợ của vị thế
  HF < 1 cuối kịch bản mà không ai thanh lý vì lãi < π. Báo cáo riêng (a), (b).

## §6 Bộ sinh kịch bản sốc
- Đầu vào: log-return mỗi bước 25 block của **mọi tài sản cùng lúc** (giữ tương quan) từ `price_paths/*.json`
  qua `price_path.ratios` (`price_path.py:247`). Tài sản thiếu ở một đợt: return = 0, báo cáo tỷ lệ giá trị.
- Phương pháp: **stationary block bootstrap** (Politis–Romano), độ dài khối trung bình 12 bước (1 giờ); chân trời
  H = 864 bước (3 ngày). Hai yếu tố thị trường:
  - Độ mạnh α ∈ [0.5, 2]: nhân mọi log-return với α.
  - Độ sâu λ ∈ [0.5, 2]: nhân thanh khoản Uniswap đo được (§4) với λ.
- Nguồn return: trong hiệu chỉnh chỉ dùng 10/2025; sau khi kiểm định xong (§7) mới dùng gộp 10/2025 + 01/2026.
- N = 2000 kịch bản/cấu hình; seed gốc **20261117** (numpy `default_rng`); kịch bản s dùng seed (20261117, s), giống
  nhau ở mọi cấu hình (common random numbers). Tập vị thế cho Q1–Q3: hợp 629 + 2641 snapshot, mỗi snapshot dùng giá
  block đầu của đợt mình.

## §6b Engine nhanh (chủ dự án chốt 2026-11-17)
- Engine khớp wei quá chậm cho §6/§9 (~1e12 bước-vị thế). Viết **engine nhanh** numpy float64, vector hoá theo vị thế,
  ở `src/liqex/sim/`; chỉ tính chi tiết ở bước có vị thế HF < 1.10 (bỏ qua vị thế xa ngưỡng).
- **Cổng bắt buộc trước mọi lần chạy**: trên thiết lập §8 (g=1, k=0, không impact, đường giá thật, cả hai đợt), engine
  nhanh so với engine wei: số vụ lệch ≤ 1%, tổng XB và tổng nợ đã trả lệch ≤ 1%, HF từng vị thế từng bước lệch ≤ 1e-6
  tương đối. Không đạt → không chạy, sửa engine nhanh. Sau khi đạt, mọi §7–§9 dùng engine nhanh.

## §7 Hiệu chỉnh (10/2025) / kiểm định (01–02/2026)
- Thiết lập "giống thực tế": luật V3, g = 1, p = 0, **đường giá thật** (không bootstrap), α = 1.
- Tham số hiệu chỉnh trên 10/2025 (lưới 48 tổ hợp): k ∈ {0, 1, 2, 3}, G + π ∈ {0, 0.5, 2.5, 5} USD, λ ∈ {0.5, 1, 2}.
  Chọn tổ hợp nhỏ nhất `L = |ln(N_sim/N_obs)| + |ln(XB_sim/XB_obs)|`. p, r KHÔNG hiệu chỉnh (không có dữ liệu hành vi;
  `rescue_*.jsonl` là lượng nạp tối thiểu giả định, không phải hành vi thật) → chỉ quét trong Q3.
- Mục tiêu đối chiếu (từ cohort; XB_obs = Σ `excess_bonus_base`):
  | Mục tiêu | 10/2025 | 01–02/2026 | Sai số chấp nhận |
  |---|---|---|---|
  | Số vụ thanh lý N | 916 | 4,520 | ±25% |
  | Excess bonus XB | $3.88M | $13.85M | ±35% |
  | Tổng nợ đã trả | $122.3M | $302.5M | ±30% |
  | Tỷ lệ user thật bị thanh lý ≥ 1 lần trong mô phỏng | 100% | 100% | ≥ 75% |
- **ĐẠT** kiểm định = cả 4 mục tiêu 01–02/2026 trong sai số với tham số đã khoá từ 10/2025, không chỉnh lại.
  Nếu hiệu chỉnh 10/2025 tự nó không đạt: dừng, báo cáo, không sang kiểm định. Nếu kiểm định THUA: vẫn chạy Q1–Q3
  nhưng gắn nhãn "mô hình chưa đạt kiểm định", chỉ báo cáo chiều/thứ hạng, không báo con số tuyệt đối.

## §8 Baseline
- `stress.run_v3` (`stress.py:265`) trên đường giá thật: g = 1, k = 0, không impact, không ngưỡng lãi, không tự cứu.
- Chấm bằng cùng mục tiêu §7. Mô hình agent chỉ được coi là "có giá trị thêm" nếu L(01–02/2026) < L của baseline;
  không thì ghi rõ agent/impact không cải thiện khớp dữ liệu.

## §9 Tiêu chí kết luận (các yếu tố khác giữ ở giá trị đã hiệu chỉnh trừ khi ghi khác)
- Khoảng tin cậy: 95%, bootstrap ghép cặp theo kịch bản (cùng s ở hai cấu hình), 10,000 lần lấy lại.
- **Q1**: Δ = 1 − mean xb(g=0.3) / mean xb(g=1). "Giảm" nếu cận dưới CI > 0; "tăng" nếu cận trên < 0; còn lại
  "không kết luận". Báo cáo kèm CVaR 99% ở hai mức g.
- **Q2**: đường mean xb(g), g ∈ {0.1, …, 1.0}. "Có cực tiểu ở giữa" chỉ khi g* = argmin ∈ [0.2, 0.9] VÀ cả
  xb(0.1) − xb(g*) lẫn xb(1.0) − xb(g*) có cận dưới CI > 0 VÀ mỗi hiệu ≥ 5% của xb(1.0). Không thì "đơn điệu /
  không phân biệt được". Báo cáo kèm mean n(i,s) theo g.
- **Q3**: Sobol (Saltelli, SALib – chủ dự án đã duyệt cài 2026-11-17), **6 yếu tố**: g [0.05, 1], k [0, 12],
  c = G + π [0, 25] USD, p [0, 0.5], α [0.5, 2], λ [0.5, 2]; r cố định 3 bước. **Mẫu 300 vị thế** phân tầng theo
  (đợt × tài sản thế chấp chính), seed 20261117. N_base = 512 → 4,096 cấu hình × 50 kịch bản; đầu ra mean xb.
  Q1–Q2 vẫn dùng toàn bộ vị thế.
  "Quan trọng": S_T ≥ 0.10 và cận dưới CI (bootstrap SALib 1,000) ≥ 0.05. "Không đáng kể": cận trên CI < 0.05.
  CI chồng nhau → đồng hạng. Kiểm hội tụ: N_base = 1024 cho cùng thứ hạng top 3.
- **Q4**: chỉ bảng mô tả tỷ lệ kịch bản không bị thanh lý theo HF₀; không nêu ngưỡng "an toàn".
- **Độ bền** (chạy lại Q1–Q3): (a) bỏ vị thế có BAL/CRV; (b) độ dài khối 6 và 24 bước; (c) nguồn return chỉ 10/2025.
  "Đổi chiều" = Q1 đổi nhãn, Q2 đổi nhãn, hoặc Q3 đổi yếu tố hạng 1 → ghi rõ, kết luận chính gắn "không bền".
- Ngân sách tính toán: nếu quá chậm, giảm theo thứ tự 50 → 20 kịch bản/cấu hình Sobol, N_base 512 → 256,
  N 2000 → 1000; ghi lại. KHÔNG đổi metric hay ngưỡng.

## §10 Hạn chế
- Survivorship: chỉ người đã bị thanh lý → Q4 không kết luận; Q1–Q3 chỉ nói về nhóm này.
- Vị thế đóng băng từ block đầu (không vay/trả thêm ngoài tự cứu); thực tế người dùng thay đổi vị thế trong đợt.
- Một liquidator đại diện, không cạnh tranh, không đấu giá gas; G/π là giả định, không đo.
- Price impact chỉ Uniswap v3, không phản hồi vào giá oracle; p, r không có dữ liệu để hiệu chỉnh.
- Chỉ 2 đợt sập, lưới 5 phút, chỉ V3 Core; bootstrap giả định return của 2 đợt đại diện cho các đợt sập khác.

## §11 Không được đổi sau khi chốt
Câu hỏi Q1–Q4; định nghĩa metric §5; cổng engine nhanh §6b; seed, N, H, độ dài khối; lưới hiệu chỉnh, mục tiêu và sai số §7; quy tắc
ĐẠT/THUA; khoảng yếu tố và ngưỡng §9; file dữ liệu và block §2; quy tắc độ bền BAL/CRV. Chốt bằng commit hash của
file này + sha256 các file dữ liệu trước lần chạy đầu. Mọi thay đổi sau đó ghi mục "Lệch prereg" (ngày, lý do) và
báo cáo cả kết quả theo prereg gốc.

## Lệch prereg
- **2026-11-17 – cổng §6b, tiêu chí HF.** Kết quả theo chữ gốc (oct2025, 619 vị thế): số vụ 0/619 lệch, nợ trả lệch
  3.7e-12, bonus lệch 1.8e-9 (đạt); HF lệch tối đa 3.17e-5 ở 3/619 vị thế → **KHÔNG ĐẠT theo chữ gốc**. Cả 3 là vị
  thế bụi (thế chấp còn ~$65 hoặc nợ $0.0003), lệch do engine wei làm tròn theo đơn vị nhỏ nhất (sat WBTC, 1e-8 USD).
  Chủ dự án quyết định: tiêu chí HF chỉ xét các bước có nợ ≥ $1 VÀ thế chấp ≥ $100 (ngưỡng 1e-6 giữ nguyên). Báo cáo
  cuối ghi CẢ kết quả theo chữ gốc và theo tiêu chí này. Các tiêu chí khác của §6b không đổi.
- **2026-11-18 – kết quả cổng HF sau lệch (oct2025).** Vẫn KHÔNG ĐẠT: 1/619 vị thế (0xd429…0958, 8 tài sản, nợ GHO
  ~$196) lệch HF 2.34e-6 > 1e-6, gần như hằng số sau lần thanh lý cuối; nghi do wei làm tròn sat WBTC (cận lượng tử
  hoá 2.3e-5), chưa tách riêng nguồn. Chủ dự án quyết định: **KHÔNG nới tiêu chí thêm**; ghi cổng HF là "KHÔNG ĐẠT,
  đã giải thích", vẫn chạy §7–§9 bằng engine nhanh; mọi báo cáo kết quả mang nhãn này. Số vụ, nợ trả, bonus đạt (lệch
  ≤ 2e-9).

- **2026-11-20 – cbBTC không có đường bán (§4).** Điều tra trên oct2025 (`docs/sim-dieu-tra-pool.md`): 99.99% nợ treo
  ($33.1M) do cbBTC – CẢ HAI pool cbBTC/USDC v3 đều mỏng (~$14k/bước), trong khi liquidator thật đã bán $14.6M cbBTC
  qua nơi khác. Chủ dự án quyết định: cbBTC xử lý như tài sản không có route (impact 0, cộng vào "giá trị bỏ qua"),
  danh sách cặp còn lại giữ nguyên. Báo cáo cuối ghi CẢ kết quả theo §4 gốc (cbBTC qua cbBTC/USDC). Quyết định này dựa
  trên dữ liệu đầu vào (thanh khoản pool) và cơ chế, không dựa trên khớp cohort. Lưu ý minh bạch: trước quyết định này
  Jarvis/chủ dự án đã thấy số liệu mô tả tổng hợp của jan2026 ở thiết lập baseline (số vụ, XB, nợ treo – báo cáo
  2026-11-20); không có tham số nào được chọn theo số đó.

## Làm rõ chi tiết triển khai
- 2026-11-20 – báo cáo (không đổi metric, theo `docs/sim-dieu-tra-{xbam,dongbang}.md`): (1) mọi bảng XB kèm phân rã:
  tỷ lệ và tổng XB âm, nhóm "đường luật 0 vụ do từ chối nguyên lệnh" vs nhóm lặp, số lệnh bị từ chối mỗi đường, nợ treo
  theo g; chỉ diễn giải XB(s) tổng, không XB(i) riêng. (2) Nợ treo: vị thế mà lệnh không chạy vì quy tắc bụi
  (MustNotLeaveDust) tách nhóm riêng "dust", không tính vào b1. (3) Thống kê impact/unfilled tính cả lệnh BỊ TỪ CHỐI
  (theo tài sản), không chỉ lệnh đã nhận. (4) Ghi rõ XB_obs (cohort, theo vụ, ≥ 0) khác bản chất XB §5 (chuỗi, được âm);
  vẫn dùng đúng §7 như đã chốt. (5) Hạn chế đã biết trước kiểm định: lưới 25 block làm HF rơi < 0.95 → close factor
  100%; liquidator thật chia nhỏ lệnh; vị thế đóng băng. (KHÔNG đổi câu hỏi/metric/ngưỡng; ghi trước mọi lần chạy kết quả)
- 2026-11-17 – quy tắc agent: trễ k đếm lại từ đầu nếu HF vẫn < 1 sau một lần thanh lý; đường tối thiểu kích hoạt khi
  HF < 1 − 1e-9 (tránh lặp vô hạn do float); tự cứu nạp vào tài sản thế chấp lớn nhất, xảy ra trước thanh lý trong
  cùng bước; mask HF < 1.10 làm mới HF toàn bộ mỗi 12 bước (kết quả trùng tuyệt đối bản không mask).
- 2026-11-17 – bootstrap (§6): khi gộp nguồn return hai đợt, mỗi khối lấy trọn trong MỘT đợt, không vắt qua chỗ nối.
- 2026-11-17 – nợ treo (§5b): tính mọi vị thế HF < 1 cuối kịch bản chưa được thanh lý, tách 2 nhóm: (b1) vì lãi < π,
  (b2) đang chờ trễ k.
- 2026-11-17 – tập vị thế (§2): user có vị thế nhưng không nợ ở block đầu (`no_debt`) bị loại cùng `no_position`;
  đếm và báo cáo. Đợt 10/2025: 619 ok, 6 no_position, 4 no_debt, 0 excluded_price, 0 lỗi.
- 2026-11-18 – price impact (§4): trạng thái ban đầu của pool đọc slot0/liquidity tại block đầu cửa sổ (RPC); hồ sơ
  tick đọc qua Multicall3 (thực tế 1,483 RPC, cao hơn ước lượng ~430 vì phải chia lô). Kiểm chứng trên 454 Swap thật:
  sai số amount ra trung vị ~0bp, p95 0.31bp; đuôi lớn do hồ sơ cũ trong giờ (mint/burn) – ghi là hạn chế. Lượng bán
  vượt vùng hồ sơ ±10% hoặc hết thanh khoản đã biết ("unfilled"): **coi như mất trắng** (impact = 100% trên phần đó,
  bảo thủ cho lãi liquidator); báo cáo tỷ lệ giá trị unfilled. Pool chọn đúng quy tắc §4 (L in-range lớn nhất):
  WETH/USDC ra pool 0.3%; pool cbBTC đã chọn gần như không hoạt động ở đợt 01–02/2026 – ghi vào báo cáo, không đổi.
- 2026-11-20 – quy tắc nhận lệnh khi có impact (§3/§4): trong mỗi bước, các lệnh thanh lý ứng viên xếp theo
  bonus/seized giảm dần; nhận lần lượt từng lệnh nếu chi phí impact BIÊN của nó (impact(V + v) − impact(V), V = lượng
  đã nhận cùng tài sản) ≤ bonus − G − π của lệnh đó; lệnh bị từ chối giữ HF < 1 và được xét lại ở bước sau. Lý do: bản
  lặp điểm bất động trước hội tụ về "từ chối hết" (318/363 bước oct2025) – không phải hành vi hợp lý của liquidator.
  Báo cáo số lệnh bị từ chối mỗi bước. Snapshot jan2026: 2621 ok, 15 no_position, 5 no_debt, 0 lỗi (16 lỗi mạng đã
  chạy lại).
- 2026-11-17 – unit test engine nhanh so engine wei so theo USD (1e-6 tương đối + 2 đơn vị nhỏ nhất × 1/(1−b·L)) do
  wei lượng tử hoá; cổng §6b vẫn giữ nguyên chữ.

## KẾT QUẢ HIỆU CHỈNH §7 (oct2025, 2026-11-20) – KHÔNG ĐẠT → DỪNG theo §7
Script `scripts/sim_calibrate.py`, kết quả `data/sim_calib_oct2025.json` (gitignored), prereg ở commit ca22655.
Thiết lập: luật V3, g=1, p=0, đường giá thật, α=1, cbBTC không route (Lệch prereg 2026-11-20); π = G+π, G = 0 (prereg
không nói cách chia; quy tắc nhận lệnh chỉ phụ thuộc tổng).
| | N (916) | XB ($3.88M) | Nợ trả ($122.3M) | User ≥1 lần (≥75%) | L |
|---|---|---|---|---|---|
| Chọn: k=1, G+π=0, λ=2 | 554 (−39.5% ✗) | $2.99M (−22.8% ✓) | $98.4M (−19.5% ✓) | 72.7% ✗ | 0.762 |
| Baseline §8 | 947 (+3.4% ✓) | $6.19M (+59% ✗) | $298.7M (+144% ✗) | 94.8% ✓ | 0.500 |
| Chọn, cbBTC theo §4 gốc | 542 | $2.78M | $79.5M | 71.1% | 0.860 |
- Hiệu chỉnh KHÔNG ĐẠT (2/4 tiêu chí trượt). Theo §7: **dừng, không chạy kiểm định 01–02/2026, không chạy Q1–Q3.**
- Baseline có L thấp hơn mọi tổ hợp agent+impact → trên oct2025 mô hình agent/impact KHÔNG khớp dữ liệu tốt hơn baseline.
- Tổ hợp tốt nhất nằm ở biên λ=2 của lưới. Nguyên nhân khả dĩ (đã nêu trước khi chạy, xem "Làm rõ" (5) và
  docs/sim-dieu-tra-*.md): lưới 25 block, liquidator "tất cả hoặc không" trong khi thật chia nhỏ lệnh, vị thế đóng băng.
- Kèm nhãn: cổng §6b HF "KHÔNG ĐẠT, đã giải thích". Mọi hướng sửa mô hình là nghiên cứu MỚI (prereg v2), không phải
  sửa bản này.
