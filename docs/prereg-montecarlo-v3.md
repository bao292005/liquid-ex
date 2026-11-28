# Prereg Monte Carlo v3 – thiết kế đã duyệt 2026-11-28 (CHỐT khi thêm sha256 dữ liệu bot, trước lần chạy đầu)

> **Chủ dự án duyệt §10 (2026-11-28):** (1) khung cạnh tranh dị biệt KHO/DEX + giới hạn vốn; (2) lưới **A – 12 tổ
> hợp** (không có s); (3) **R1**: ước lượng §3 chỉ từ nửa A (bit cuối keccak(user)), nửa B chỉ BÁO CÁO, không là điều
> kiện ĐẠT; (4) bên thua không trả phí; (5) liquidator = `tx.to`; (6) trễ = trung vị (tất định); (7) giữ 80%/tối đa 8
> loại và ngưỡng swap 50%.

> Nghiên cứu mới, kế thừa `docs/prereg-montecarlo.md` ("v1") và `docs/prereg-montecarlo-v2.md` ("v2"). Mọi điều
> không nói ở đây giữ nguyên chữ v2 (kể cả "Làm rõ v2", "Làm rõ sau chốt"). Không phải tư vấn đầu tư.
> **Đây là lần thiết kế thứ 3 trên CÙNG tập hiệu chỉnh oct2025** (§8 minh bạch).

## §0 Lý do v3
- v2 hiệu chỉnh oct2025 (commit 2cbc13f) **KHÔNG ĐẠT**: chọn k=5, G+π=0.5, λ=2 → N 605 vs 916 (−34%), L 0.804 >
  baseline §8 v2 0.425. Ở cả 60 tổ hợp N ∈ [548, 616] → thiếu ~1/3 số vụ do cấu trúc, không do tham số.
- **Giả thuyết v3**: mô hình có MỘT liquidator đại diện; thực tế nhiều liquidator cạnh tranh (đấu giá ưu tiên qua
  builder/MEV-Boost hoặc priority gas) với vốn, route và độ trễ khác nhau → vị thế bị nhiều bên thanh lý từng phần.
- **Mô tả cohort oct2025 thật** (`/tmp/diag_v3_cohort.py`, chỉ oct; số mô tả, không phải mục tiêu mới):
  | Đại lượng | Thật oct2025 | Sim v2 (60 tổ hợp, `sim_calib_v2_oct2025.json`) |
  |---|---|---|
  | vụ / tx / user / block | 916 / 733 / 629 / 261 | N 548–622 (JSON có k=2,0,0.5: 622; v2 ghi 548–616 – cần soát); user trúng 420–462 |
  | user bị 1 lần / ≥2 lần | 485 / 144 (431 vụ) | — |
  | (user, block) có ≥2 vụ | 36 cặp (45 vụ lặp); 28 cặp có ≥2 tx khác nhau | — |
  | (user, tx) có ≥2 vụ | 8 cặp | — |
  | khoảng block giữa 2 vụ liên tiếp cùng user (287) | 0: 45; 1–5: 73; 6–25: 78; >25: 91 | — |
  | HF trước < 0.95 (close factor 100%) | 272 / 916 | — |
  | HF sau thanh lý vẫn < 1 | 215 / 783 (có HF sau) | — |
  | lệnh tự thu nhỏ x\* < X | — | 11–26% lệnh |
  Baseline wei (không impact) trúng 598 user; v2 có impact chỉ 420–462 → **phần lớn khoảng thiếu là user mà
  liquidator đại diện TỪ CHỐI (impact Uniswap > bonus) chứ không phải thiếu chia nhỏ trong block**: nhiều liquidator
  cùng block giải thích tối đa ~45 vụ (5% N). Hệ quả cho thiết kế: cạnh tranh chỉ có thể lấp khoảng thiếu nếu các
  liquidator **khác nhau về chi phí/route** (vd có tồn kho, không bán qua pool Uniswap đã mô hình) và **giới hạn cỡ
  lệnh** làm vị thế còn HF < 1 qua nhiều block. Cạnh tranh giữa các bản sao giống hệt nhau gần như không đổi N
  (bên sau thấy cùng impact, thêm V cửa sổ phục hồi). Điểm này cần chủ dự án xác nhận (§10-1).

## §1 Giữ nguyên v2 (trỏ mục v2/v1)
Q1–Q4; metric §5 v1; dữ liệu (snapshot 619/2621, đường giá sự kiện `sim_event_path_*.npz`, Uniswap `sim_uni_*`,
cbBTC không route); §7 v1 (4 mục tiêu N 916/4,520, XB $3.88M/$13.85M, nợ trả $122.3M/$302.5M, user ≥ 75%; sai số
±25/35/30%; L); baseline §8 v2 (L 0.425 oct, đã có, không chạy lại); cổng §6 v2 và nhãn "KHÔNG ĐẠT, đã giải thích";
quy tắc bụi §2 v2 (BẬT khi hiệu chỉnh); thời gian sự kiện §3 v2 (E, quy tắc SVR 60 s, cửa sổ phục hồi 25 block,
quy đổi §3e); bootstrap §4 v2; tối đa 20 lệnh/vị thế/block; seed 20261117; đường tối thiểu v2 (một làn, không
cạnh tranh). Chỉ thay "một liquidator đại diện" bằng §2 dưới đây.

## §2 Mô hình cạnh tranh (thay liquidator đại diện của v2 §2)
**a. Loại liquidator.** j = 1..M, mỗi loại có bộ (d_j, R_j, I_j, θ_j) lấy từ dữ liệu (§3). Mọi loại theo dõi mọi vị
thế (không mô hình phạm vi tài sản riêng – §8). Thị phần mỗi loại KHÔNG là đầu vào; nó là kết quả, dùng để kiểm
ngoài mẫu (§3d).
**b. Trễ.** HF < 1 lần đầu tại block e → loại j xét ở block e + d_j (giá cuối block đó, như v2 §3a với k = d_j); sau
một lệnh mà HF còn < 1 thì d_j đếm lại cho mọi loại (như "Làm rõ v1"). Thời điểm đánh giá = E ∪ ⋃_j (E + d_j) ∪ lịch
đếm lại/tự cứu.
**c. Route và chi phí.** R_j ∈ {DEX, KHO}. DEX: bán tài sản thế chấp qua mô hình Uniswap v2 (`BlockUniImpact`, λ),
chi phí impact tính trên cửa sổ phục hồi V **dùng chung** cho mọi loại DEX (cùng pool). KHO: dùng tồn kho token nợ,
không bán qua pool đã mô hình → impact 0, không cộng vào V; bị giới hạn bởi I_j (USD nợ trả **mỗi block**, nạp lại
đầu block kế). DEX dùng flash loan nên không có giới hạn vốn ngoài impact (giả định; §3 kiểm tỷ lệ flash loan).
**d. Cỡ lệnh.** Loại j chọn x\*_j = max{x ≤ X_j : (1 − θ_j)·π(x) ≥ π}, X_j = min(X, I_j còn lại) (KHO) hoặc X (DEX),
π(x) = bonus − Δimpact − G như v2 §2, cùng thuật toán lưới 16 + chia đôi 24 vòng + quy tắc bụi. Mỗi loại ≤ c lệnh
/vị thế/block (c lấy từ dữ liệu, §3); tổng mọi loại ≤ 20.
**e. Thứ tự trong block (đấu giá ưu tiên).** Trong block b, các loại đến hạn với vị thế i xếp theo giá ưu tiên
b_j = θ_j·π_j(x\*_j) giảm dần (đồng hạng: d_j nhỏ hơn, rồi chỉ số j). Lệnh sau thấy trạng thái SAU lệnh trước (nợ,
thế chấp, HF, V) → nhiều loại có thể thanh lý cùng vị thế trong một block (khớp 28 cặp nhiều-tx thật). Giữa các vị
thế giữ thứ tự v2 (bonus/seized giảm dần). Loại tới lượt mà HF ≥ 1 hoặc không có x đạt → không làm gì, **không trả
phí** (bundle thua không lên chain – giả định MEV-Boost; Flashbots docs, chưa kiểm chi tiết). Cơ sở: đấu giá ưu
tiên giành cơ hội MEV (Daian et al. 2019, "Flash Boys 2.0", arXiv:1904.05234 – PGA); cạnh tranh thanh lý và thanh lý
từng phần trên Aave/Compound (Qin et al. 2021, "An Empirical Study of DeFi Liquidations", IMC 2021); dịch chuyển
sang builder/PBS (Heimbach et al. 2023, IMC – chưa kiểm nội dung cụ thể).
**f. Chi phí ưu tiên.** Trả θ_j·π_j(x\*_j) (cho builder/validator), trừ vào lãi liquidator; XB/XC/nợ xấu của người
vay KHÔNG đổi vì phí này (phí không đi tới người vay). Báo cáo thêm "lãi liquidator ròng" và "phí ưu tiên".
**g. Cơ chế TẠO chia nhỏ** (nêu rõ để kiểm được): (1) I_j của loại KHO chặn x < X → HF còn < 1 → loại khác cùng
block hoặc block sau thanh lý tiếp; (2) impact chung V làm x\* của loại DEX thứ hai nhỏ hơn bên đầu; (3) trễ d_j khác
nhau làm vị thế bị xét nhiều lần trong khi giá tiếp tục đổi. Không có cơ chế "chia vì sở thích".
**h. M = 1** với (d = k, DEX, I = ∞, θ = 0, c = 20) phải trùng `run_path_v2` (cổng §5).

## §3 Tham số lấy từ dữ liệu (không hiệu chỉnh) – `data/sql/sim_liquidators_oct2025.sql` (Jarvis chạy)
SQL (BigQuery, chỉ block 23,536,461–23,557,920, lọc partition `block_timestamp` 2025-10-08..16): truy vấn 1 = mỗi
`LiquidationCall` của Pool V3 Core: tx.from/tx.to, liquidator (trường sự kiện), transaction_index, gas, base fee,
priority fee, coinbase transfer (traces tới `blocks.miner`), số flash loan (Aave/Balancer/Morpho/Uni V3) và swap
(Uni V2/V3/V4, Balancer, Curve) trong cùng tx; truy vấn 2 = mọi tx tới hợp đồng bot (kể cả revert) theo block; truy
vấn 3 = vị trí tx cập nhật oracle trong block có thanh lý. Ghép cohort offline theo (tx, log_index); thiếu khớp > 1%
→ dừng, sửa dữ liệu.
**a. Định danh và M.** Liquidator = `tx.to` (hợp đồng bot); gộp các bot cùng `tx.from`-cụm nếu một EOA gọi nhiều bot.
Xếp theo số vụ; loại riêng cho các bot lớn nhất tới khi tích luỹ ≥ 80% số vụ (tối đa 8), phần còn lại gộp thành
một loại "đuôi" (tham số = trung vị gộp). M = số loại đó (+1).
**b. Đại lượng** (một số / loại, quy tắc cố định trước khi xem bảng SQL):
| Ký hiệu | Định nghĩa | Nguồn |
|---|---|---|
| d_j | trung vị (block thanh lý − block đầu tiên HF < 1 trên đường giá sự kiện, vị thế snapshot đóng băng), chỉ lần thanh lý ĐẦU của mỗi user; 0 nếu cùng block (sau tx oracle, truy vấn 3) | cohort + `sim_event_path_oct2025.npz` + SQL 3 |
| R_j | KHO nếu < 50% tx của loại có swap trong tx, ngược lại DEX | SQL 1 |
| I_j | KHO: max tổng nợ trả USD của loại trong một block; DEX: ∞ | cohort (repaid) + SQL 1 |
| θ_j | trung vị (priority fee + coinbase, quy USD theo giá WETH oracle tại block) / bonus gộp (seized − repaid, USD) | SQL 1 + cohort |
| c | số lệnh/vị thế/tx tối đa thường gặp: (user,tx) đơn lẻ 899/907 → c = 1 | cohort |
**c. Đo thêm, KHÔNG đưa vào mô hình** (báo cáo): G thật (base fee × gas USD), tỷ lệ flash loan theo loại, số revert
(SQL 2, cận dưới), phân phối x/X thật (cần nợ trước lệnh: `attribution.replay_actual` từ cache – chưa kiểm cache
đủ 916 vụ; thiếu → Jarvis chạy RPC).
**d. Kiểm ngoài mẫu từ chính dữ liệu hành vi** (mô tả, không là cổng ĐẠT): thị phần số vụ theo loại, tỷ lệ vụ lặp
cùng block (45/916), phân phối x/X – so mô hình với thật.
**e. Đếm tham số.** Từ dữ liệu, không hiệu chỉnh: M, {d_j, R_j, I_j, θ_j} (≤ 4 × 9), c. Trễ k của v2 BỎ khỏi lưới
(thay bằng d_j). Còn tự do: G+π và λ (như v2), tuỳ chọn s (§4).

## §4 Tham số tự do + lưới hiệu chỉnh (một lần, oct2025, đường giá sự kiện thật, g = 1, p = 0, α = 1)
- **Phương án A (đề xuất):** G+π ∈ {0, 0.5, 2.5, 5} × λ ∈ {0.5, 1, 2} = **12 tổ hợp** (giá trị chép nguyên v1/v2;
  G = 0, π = G+π). Ít tham số tự do hơn v2 (bỏ k).
- **Phương án B:** A × s ∈ {0.5, 0.75, 1, 1.5, 2} (nhân mọi I_j) = **60 tổ hợp** (trần v2). s cho phép bù sai số ước
  lượng vốn, nhưng là núm điều khiển trực tiếp số lệnh chia nhỏ → tăng rủi ro khớp-do-thiết-kế (§8).
- Chọn L nhỏ nhất; đồng hạng: G+π nhỏ hơn, rồi |λ − 1| nhỏ hơn (λ = 0.5 thắng 2), rồi |ln s| nhỏ hơn. ĐẠT hiệu chỉnh
  = tổ hợp đó đạt cả 4 mục tiêu §7 v1 **và** L < 0.425 (baseline §8 v2; "có giá trị thêm"). Báo cáo toàn bảng, mọi
  phân rã v2 §5, cộng: thị phần theo loại, vụ lặp cùng block, phí ưu tiên, lãi ròng, user trúng theo route.

## §5 Cổng (trước hiệu chỉnh; không đạt → không chạy, sửa mã v3)
- **Cổng v3-a (bắt buộc):** M = 1, (d = k, DEX, I = ∞, θ = 0, c = 20) với tham số v2 trên đường sự kiện oct2025 ở 3
  tổ hợp v2 {(k=0, 0, λ=1), (k=5, 0.5, λ=2) = tổ hợp chọn v2, (k=10, 5, λ=0.5)}: dãy sự kiện (block, vị thế, nợ trả,
  seized) **trùng từng dòng** với `run_path_v2`; tổng N, XB, nợ trả lệch ≤ 1e-9 tương đối. So với số đã lưu trong
  `sim_calib_v2_oct2025.json` (k=5 tổ hợp: N 605).
- **Cổng v3-b:** M = 1 KHO, I = ∞, θ = 0, c = 20, k = 0 → trùng `run_path_v2` không impact (đã qua cổng v2 so engine
  wei) – kiểm làn KHO không cộng V và impact 0.
- Unit test bắt buộc: (i) hai bản sao giống hệt (θ = 0): bản sau không hành động khi bản đầu để HF ≥ 1; (ii) thứ tự
  theo b_j giảm dần, lệnh sau thấy trạng thái sau lệnh trước (nợ, thế chấp, V); (iii) KHO không vượt I_j trong một
  block, nạp lại block sau; (iv) (1 − θ)·π(x\*) ≥ π và x\* ≤ X_j; (v) bên thua không trả phí; (vi) tổng ≤ 20 lệnh.
- Nhãn cổng §6 v2 "KHÔNG ĐẠT, đã giải thích" vẫn mang theo mọi báo cáo v3.

## §6 Quy tắc dừng (cứng)
- Hiệu chỉnh **ĐÚNG MỘT LẦN** trên oct2025 theo §4. ĐẠT → khoá mọi tham số, chạy kiểm định jan2026 đúng một lần
  (tham số §3 GIỮ giá trị oct, không ước lượng lại từ jan) → Q1–Q3 như v1.
- KHÔNG ĐẠT → viết **báo cáo kết quả âm CUỐI CÙNG cho cả v1–v3** (bảng v1, v2, v3, baseline); **không có v4 trên dữ
  liệu oct2025**. Mọi hướng sau (vd phát lại vay/trả – đóng băng vị thế) cần tập hiệu chỉnh khác, prereg mới.
- Lỗi mã sau khi chạy: như §7 v2 (chỉ sai khác với chữ prereg, có test tái hiện, báo cáo cả hai kết quả).
- Kiểm định jan2026 THUA: như v1 (Q1–Q3 vẫn chạy, nhãn "mô hình chưa đạt kiểm định", chỉ chiều/thứ hạng).

## §7 Tính toán và dữ liệu
- **BigQuery** (Jarvis, dry-run trước): 3 truy vấn trong `data/sql/sim_liquidators_oct2025.sql`; quét `logs` (2–3 lần
  cùng partition 9 ngày; v2 tương tự 21.37 GB), `transactions` và `traces` 9 ngày (traces lớn nhất – chưa ước lượng,
  đo bằng dry-run; quá ngân sách → bỏ truy vấn 2 trước, rồi thay coinbase bằng `eth_getBlockReceipts`+trace RPC trên
  733 tx, cache SQLite). Đầu ra → `data/sim_liquidators_oct2025.csv`, sha256 vào mục CHỐT.
- **Mô phỏng:** v2 một lần chạy 20–230 s/619 vị thế (phiên hiệu chỉnh 60 tổ hợp 1,453.8 s, đa tiến trình). v3: mỗi
  block mỗi vị thế tới hạn, loại đầu chạy chia đôi như v2; loại sau thường dừng ở kiểm HF (rẻ) trừ khi bên trước bị
  giới hạn I_j hay impact. Cận trên ≈ M × v2 → M ≤ 9: ≤ 35 phút/lần chạy; A (12 tổ hợp) ≤ 7 h một tiến trình
  (~2 h với 4), B (60) ≤ 35 h worst case. Thời điểm đánh giá tăng tới |E ∪ ⋃(E + d_j)| ≤ (M+1)·|E| (oct |E| = 1,861).
  Đo 1 tổ hợp trước, báo cáo; quá ngân sách → giảm theo thứ tự §9 v1, không đổi metric/ngưỡng/lưới.
- Ước lượng §3 offline (`scripts/sim_liquidators_v3.py`, viết sau khi duyệt), đầu ra `data/sim_liquidators_oct2025.json`
  (bảng loại, quy tắc §3a–b áp máy móc), commit trước hiệu chỉnh.

## §8 Hạn chế, minh bạch, rủi ro khớp-do-thiết-kế
- **Hạn chế:** mọi loại theo dõi mọi vị thế; trễ là trung vị (không phân phối, giữ mô phỏng tất định); KHO nạp lại
  mỗi block và bán ngoài mô hình (CEX/pool khác) không ảnh hưởng pool hay oracle; θ_j là tỷ lệ cố định; định danh theo
  `tx.to` có thể gộp/tách nhầm; d_j đo trên vị thế đóng băng (như v2); bên thua không trả phí (đúng với bundle, sai
  với PGA công khai); vẫn đóng băng vị thế, survivorship, chỉ V3 Core, cbBTC không route.
- **Minh bạch:** (i) lần thiết kế thứ 3 trên cùng tập hiệu chỉnh oct2025; (ii) đã biết toàn bộ kết quả v1, v2 trên oct
  (N là tiêu chí trượt cả hai lần, N sim 548–622); (iii) đã thấy số tổng hợp jan2026 ở baseline v1 (2026-11-20, v2
  §9); (iv) bản nháp này soạn sau khi đọc cohort oct2025 và `sim_calib_v2_oct2025.json` (bảng §0) – **lựa chọn đưa
  route KHO vào mô hình chịu ảnh hưởng trực tiếp từ quan sát "user trúng 420–462 vs 598 không impact"**; (v) không
  đọc dữ liệu/cohort/kết quả jan2026.
- **Rủi ro khớp-do-thiết-kế:** N đếm số vụ; c (từ số lệnh/tx), I_j (từ nợ trả mỗi block) và thị phần đều lấy từ chính
  916 vụ là thành phần của mục tiêu N, XB, nợ trả. Mô hình có thể "khớp N" vì đầu vào mang sẵn cấu trúc chia lệnh,
  không vì cơ chế đúng. Cách giảm (chủ dự án chọn, §10-3):
  - **R1 (đề xuất):** chia user theo bit cuối keccak(user) thành nửa A/B; ước lượng §3 CHỈ từ vụ của nửa A; báo cáo
    N, XB, nợ trả, user trúng trên nửa B so với thật nửa B (sai số §7 v1), ghi là kiểm ngoài mẫu.
  - **R2:** I_j từ đặc trưng không phải số lệnh: quy mô flash loan/tồn kho suy từ dòng ERC20 của bot trước cửa sổ (cần
    SQL thêm, chưa kiểm khả thi).
  - **R3:** I_j = ∞ cho mọi loại (chỉ dị biệt route + trễ + θ); không tham số nào lấy từ cỡ lệnh; báo cáo như độ bền.
  - Dù chọn gì: d_j và θ_j không đếm số vụ (thời điểm, tỷ lệ phí) nên rủi ro thấp hơn; R_j dùng có/không swap.

## §9 Không được đổi sau khi chốt
Mọi mục §10 v2; thêm: cơ chế §2 (thứ tự b_j, đồng hạng, bên thua không trả phí, KHO/DEX, V chung, c, trần 20); quy
tắc §3a–b (80%/8 loại, ngưỡng swap 50%, trung vị, I_j theo block, R1/R2/R3 đã chọn); lưới + đồng hạng §4; cổng §5;
quy tắc dừng §6. Chốt bằng commit hash file này + sha256 18 file v2 + `sim_liquidators_oct2025.{csv,json}` trước lần
chạy đầu. Thay đổi sau đó ghi "Lệch prereg v3" (ngày, lý do), báo cáo cả bản theo chữ gốc.

## §10 Điểm cần chủ dự án quyết
1. Chấp nhận khung "cạnh tranh dị biệt (route KHO/DEX + giới hạn vốn)" thay vì "nhiều bản sao cạnh tranh cùng chi
   phí"? Dữ liệu §0 cho thấy bản sao giống nhau gần như không thể lấp ~300 vụ thiếu (chia trong block ≤ 45 vụ).
2. Lưới A (12) hay B (60, thêm s)?
3. Giảm khớp-do-thiết-kế: R1 / R2 / R3? Nửa B của R1 có là điều kiện ĐẠT không (đề xuất: chỉ báo cáo)?
4. Bên thua trả phí? (bundle: không – đề xuất; PGA: trả G) – chỉ một cách, không thêm vào lưới.
5. Định danh liquidator: `tx.to` (đề xuất) hay trường `liquidator` của sự kiện hay `tx.from`?
6. Trễ: trung vị (tất định, đề xuất) hay phân phối thực nghiệm (cần R lần lặp seed, ×R thời gian)?
7. Mốc 80%/tối đa 8 loại, ngưỡng swap 50% cho KHO – giữ hay đổi (phải quyết trước khi xem đầu ra SQL).

## Làm rõ v3 (2026-11-28, sau ước lượng §3, TRƯỚC mọi mô phỏng v3)
- Dữ liệu bot (BigQuery 30.4 GB, chỉ oct2025): `data/sim_liq_q1_events.csv` (916/916 vụ khớp cohort theo (tx, log_index)),
  `sim_liq_q2_bots.csv`, `sim_liq_q3_oracle_pos.csv`. Ước lượng `scripts/sim_liquidators_v3.py` (commit a1f8d10) →
  `data/sim_liquidators_oct2025.json`. R1: keccak256(20 byte user), bit thấp nhất byte cuối 0 → A (315 user/468 vụ),
  1 → B (314/448). Cụm = thành phần liên thông (tx.to, tx.from) trên vụ nửa A; 7 cụm = 81.0% → M = 7 + đuôi = 8; c = 1.
- Kết quả ước lượng (nửa A): 7/8 loại DEX (tỷ lệ tx có swap 0.83–0.98), 1 loại KHO (0xf057…, 19 vụ, I = $1.51M/block);
  d_j ∈ {0, 0.5, 2, 3, 9.5, 10, 10.5, 753.5}; θ_j 0.39–1.41.
- Chủ dự án quyết, đúng chữ prereg (không chỉnh theo dữ liệu): (1) θ_j > 1 (0xad21…, θ = 1.407) GIỮ – loại đó không bao
  giờ ra lệnh; (2) d_j làm tròn LÊN số nguyên block (0.5 → 1, 9.5 → 10, 10.5 → 11, 753.5 → 754); (3) d = 753.5 của
  0x1f2f… GIỮ (nhiều khả năng do vị thế đóng băng – ghi hạn chế); (4) I_j ước lượng chỉ từ vụ nửa A (có thể thấp hơn
  thật) – giữ; (5) θ dùng bonus cả tx kể cả vụ nửa B trong cùng tx (43 tx) – giữ; (6) đuôi là một loại gộp.
- **DỰ ĐOÁN GHI TRƯỚC KHI CHẠY (Jarvis, 2026-11-28):** v3 **KHÔNG ĐẠT** hiệu chỉnh, N vẫn ≈ 550–650. Lý do: dữ liệu cho
  thấy gần như không có bot tồn kho (cơ chế chính v3 dựa vào); bot thật có bán qua DEX nhưng qua aggregator/nhiều pool
  – nghĩa là mô hình impact một-pool Uniswap v3 nhiều khả năng quá bi quan, không phải thiếu cạnh tranh. Phát hiện phụ:
  bot trả phí ưu tiên ≈ 39–141% bonus (đa số 63–75%) – tiêu tán lợi nhuận do cạnh tranh, quan sát trực tiếp.

## CHỐT v3 (2026-11-28) – sha256 thêm vào 18 file của mục "CHỐT v2" (v3 kiểm cả hai danh sách)
```
544701667274da785f01749e22012206bc50cbb0f94ac3411ad1e97c94020495  data/sim_liq_q1_events.csv
8b7e83dffc7ac9667144433cff735eb2446409c0a9ec5b63940e10325d361014  data/sim_liq_q2_bots.csv
1542539c765eaf857172969af4cc748335d0bfeb0b52cf5a6d7a78b6a13ad6a1  data/sim_liq_q3_oracle_pos.csv
164a0196553596e4c69347e9c90c222702e1b0307041250c3a9da0a06fa83327  data/sim_liquidators_oct2025.json
```
Từ đây mọi thay đổi ghi "Lệch prereg v3". Hiệu chỉnh §4 (12 tổ hợp) chạy ĐÚNG MỘT LẦN; trượt → báo cáo cuối v1–v3.

## Làm rõ sau chốt v3 (2026-11-28, trước lần chạy hiệu chỉnh; chọn cách đơn giản nhất đúng chữ)
- Cổng v3-a và v3-b ĐẠT (`scripts/sim_gate_v3.py`, `data/sim_gate_v3_oct2025.json`): M = 1 trùng từng dòng run_path_v2,
  tổ hợp k=5 ra N 605 như v2. (a) b_j tính trên trạng thái và V đầu block; (b) đường tối thiểu dùng k = min d_j của các
  loại ra lệnh được, có impact nếu có ≥ 1 loại DEX ra lệnh được; (c) loại không ra được lệnh ở một vị thế bỏ các lượt
  còn lại trong block đó; (d) sau một lệnh mà HF < 1 → đếm lại trễ cho mọi loại; loại đến hạn mà không chạy được → đếm
  lại riêng loại đó (như v2); (e) lượt KHO bị bỏ vì hết I_j đếm riêng (kho_cap_limited), không tính là từ chối.
- Quan sát smoke (40 vị thế, KHÔNG phải kết quả): loại KHO 0xf057… chiếm phần lớn số vụ vì d làm tròn lên 1 block
  (sớm hơn DEX nhanh nhất 2 block) và không chịu impact.
