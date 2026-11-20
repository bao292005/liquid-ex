# Điều tra: XB âm khi bật impact (chỉ oct2025 + ví dụ tự dựng; KHÔNG xem jan2026) – 2026-11-20
## Câu hỏi
Vì sao `XB(i) = Σ bonus đường luật − Σ bonus đường tối thiểu` âm khi bật impact? Cơ chế nào: (a) đường tối thiểu bị
thanh lý lặp, (b) đường tối thiểu bị từ chối → trễ → giá tệ hơn, (c) quy tắc phân bổ impact/thứ tự nhận lệnh,
(d) lỗi cài đặt (hai đường chia thanh khoản), (e) khác? Thiết lập: g=1, k=0, π=G=0, đường giá thật, mask 1.10.
Script: /tmp/diag_xb_{1_run,2_dist,3_chain,4_mech,5_toy,6_pos290}.py (trung gian /tmp/diag_xb_out.pkl).
## Bằng chứng
**Phân phối (diag_xb_1_run.py, diag_xb_2_dist.py)** – vị thế có ≥1 vụ ở một trong hai đường:
| λ | vị thế | XB<0 | Σ XB | Σ XB âm | vụ luật / tối thiểu | từ chối luật / tối thiểu |
|---|---|---|---|---|---|---|
| không impact | 598 | 108 (18.1%) | 6.19M | −223k | 947 / 2,580 | 0 / 0 |
| 0.5 | 473 | 84 (17.8%) | 1.13M | −209k | 513 / 3,914 | 4,503 / 5,237 |
| 1 | 476 | 69 (14.5%) | 1.24M | −228k | 537 / 3,800 | 3,725 / 4,019 |
| 2 | 486 | 71 (14.6%) | 2.66M | −125k | 560 / 3,582 | 2,852 / 2,927 |
Phân vị XB λ=1 (1/5/50/95/99%): −4.9k / −646 / 91 / 7.3k / 31k. Mọi vị thế XB<0 đều có nm ≥ n (không vị thế nào nm < n);
trung vị n=1, nm=8 (λ=1). Theo thế chấp chính (λ=1): wstETH −137k (5/16 vị thế, gần hết từ 1 vị thế), LINK −33k,
WETH −22k, AAVE −13k, cbBTC −8k. Ở oct2025 đường tối thiểu chỉ có ≤ 3,914 lệnh (không phải hàng chục nghìn).

**Tách cơ chế (diag_xb_5_toy.py, diag_xb_4_mech.py)**:
| λ | (e) luật 0 vụ vì bị TỪ CHỐI rồi giá hồi (thoát) | còn lại (chủ yếu lặp, nm>n) | âm chỉ khi có impact |
|---|---|---|---|
| 0.5 | 27 vị thế, −194k (93%) | −15k | 55 vị thế, −199k |
| 1 | 19 vị thế, −196k (86%) | −32k | 43 vị thế, −211k |
| 2 | 18 vị thế, −84k (68%) | −41k | 47 vị thế, −107k |
Ví dụ vị thế 290 (wstETH, nợ $44.6M, chạy riêng, λ=1, diag_xb_6_pos290.py): HF<1 ở bước 541–543 và 822–827; đường luật
lệnh g×max (~$22M thế chấp) có impact biên > bonus → bị từ chối ở MỌI bước đó, giá hồi, HF cuối 1.0196, 0 vụ (nợ treo = 0
vì cuối kỳ HF ≥ 1). Đường tối thiểu bán $0.26M + $2.0M, impact $20k < bonus → nhận, bonus $130k ⇒ XB = −130k.
Cùng vị thế với g = 0.5 / 0.2 / 0.1: XB = +539k / +137k / +3.5k (luật được nhận) ⇒ XB không đơn điệu theo g vì từ chối
"tất cả hoặc không".
Không impact (106/108 vị thế âm): đường tối thiểu giữ HF≈1 nên bị thanh lý lặp mỗi nhịp giảm, tổng nợ trả 28.3M > 23.8M
của luật. Ví dụ tự dựng (vị thế 102 riêng, đường giá giả): giảm đều −40% → luật 2 vụ / tối thiểu 139 vụ, XB −963
(tổng trả gần bằng nhau: 2.95M vs 2.97M); 1 nhịp −15% → XB +60k; bậc thang 20×−2% → XB +251. Âm do lặp là nhỏ, chỉ khi giá
tiếp tục giảm đủ sâu để đường tối thiểu "đuổi kịp" lượng trả của luật. (b) không thấy (nm<n: 0 vị thế).

**Kiểm tra (d) – chia thanh khoản giữa hai đường**: KHÔNG. `_point` tạo `_Accept` MỚI cho mỗi đường mỗi bước
(src/liqex/sim/run_path.py:317); đường luật gọi ở :382, đường tối thiểu ở :388 với `_Accept` riêng, nên `V`
(`self.tok/self.usd/self.cur`, :241–242) chỉ cộng lệnh CỦA ĐƯỜNG ĐÓ. `UniImpact` không giữ trạng thái giữa các lần gọi
(impact_model.py:119, chỉ cache hồ sơ tick). Thực nghiệm: tắt đường tối thiểu (`with_minimum=False`) → sự kiện đường
luật giống hệt từng bit ở λ = 0.5/1/2.
**(c) – cạnh tranh thanh khoản giữa các vị thế TRONG một đường** (đúng §4 "cộng dồn mọi vị thế"): XB(i) phụ thuộc vị
thế khác. Chạy riêng từng vị thế: 377 (λ=1) −11.8k → 0; 369 (λ=2) −26k → +29k; 288 (λ=2) −11.7k → +1.8k. Đường luật bán
nhiều hơn trong cùng bước ⇒ V lớn ⇒ chi phí biên của mỗi lệnh cao hơn ⇒ bị từ chối nhiều hơn.

## Kết luận (chắc chắn: cao cho (d), cao cho cơ chế chính trên oct2025; chưa kiểm trên kịch bản bootstrap)
- KHÔNG phải lỗi cài đặt: hai đường không chia thanh khoản (run_path.py:317, kiểm thực nghiệm).
- Cơ chế chính khi có impact là (e) **"từ chối – thoát"**: lệnh đường luật cố định g×max (close factor 50%) lớn nên
  impact biên lồi > bonus → bị từ chối nguyên lệnh (run_path.py:260), giá hồi và vị thế không bị thanh lý; lệnh tối thiểu
  nhỏ vẫn có lãi nên được nhận. Đây là hệ quả THẬT của mô hình đã đăng ký (liquidator không tự thu nhỏ lệnh, §3), khuếch
  đại bởi (c). Phần còn lại là (a) lặp (hiện tượng Q2), nhỏ, có cả khi không impact.
- XB âm là đúng định nghĩa §5 ("được phép âm"), nhưng ở nhóm (e) nó đo "người vay được tha vì lệnh quá to", không phải
  "luật chơi lấy ít bonus hơn mức cần". Hệ quả: XB(i) theo vị thế không quy trách nhiệm được (phụ thuộc vị thế khác);
  XB(g) có thể không đơn điệu do từ chối nguyên lệnh → có thể tạo "cực tiểu giả" ở Q2 hoặc làm lệch Q1.

## Đề xuất
1. Không sửa src (không có lỗi). Báo cáo XB kèm phân rã cố định: tỷ lệ/Σ XB âm; nhóm (e) "luật 0 vụ do từ chối" vs
   nhóm lặp; số lệnh từ chối mỗi đường; chỉ diễn giải XB(s) tổng, không XB(i) riêng. Đây là cách báo cáo thêm, ghi mục
   **"Làm rõ"** (không đổi metric) TRƯỚC lần chạy kiểm định – không cần "Lệch prereg".
2. Với Q1/Q2: báo cáo kèm n(i,s), số lệnh từ chối và nợ treo theo g, để người đọc thấy phần XB giảm ở g cao do từ chối.
3. Nếu chủ dự án muốn liquidator thu nhỏ lệnh khi g×max không có lãi (chọn lượng lớn nhất ≤ g×max có lãi biên ≥ 0):
   đó là ĐỔI mô hình agent §3 ("debt_to_cover = g × max") → BẮT BUỘC ghi **"Lệch prereg"** và báo cáo cả bản gốc.
