# Điều tra: giả định "đóng băng vị thế ở block đầu" (chỉ oct2025, 2026-11-20)

## Câu hỏi
Oct2025 (g=1, k=0, không impact): mô hình 947 vụ / XB $6.19M / nợ trả $298.7M; thật 916 / $3.88M / $122.3M. Bao nhiêu
lệch do đóng băng vị thế, do lưới 25 block, cỡ lệnh liquidator, hay khác? KHÔNG đụng jan2026.

## Bằng chứng (script /tmp/diag_dong_*.py, dùng chung /tmp/diag_dong_common.py)
1. Nối theo user (`diag_dong_1_join.py`; 619 user snapshot ok, 10 user cohort ngoài snapshot: 37 vụ, XB $53k):
   | lớp | user | vụ sim/thật | nợ trả sim/thật | XB sim/thật |
   |---|---|---|---|---|
   | (a) cùng số vụ | 351 | 394/394 | $77.6M/$49.3M | $2.08M/$2.07M |
   | (b) sim nhiều hơn | 169 | 454/192 | $25.7M/$12.8M | $0.04M/$0.58M |
   | (c) thật nhiều hơn | 76 | 99/257 | $195.4M/$57.3M | $4.06M/$1.12M |
   | (d) chỉ thật | 23 | 0/36 | 0/$1.3M | 0/$0.06M |
   Không có user "chỉ sim". 3 user (c) wstETH (0x3ee3…, 0xa740…, 0x4d43…, nợ $31–65M): 46% Σ|lệch XB| $7.22M.
2. Trạng thái trước vụ thật đầu (`diag_dong_2_hfpre.py`): hf_pre thật nằm trong khoảng HF đóng băng của 2 điểm lưới
   kẹp block B−1 (±0.5%) ở 454/619 user; lệch > 3% ở 79, > 10% ở 23, > 30% ở 6 (cả 6 đều HF băng 1.4–2.8 → thật ~0.66–1.0:
   rõ ràng đã vay thêm/rút). 21 user có HF băng không bao giờ < 1 nhưng vẫn bị thanh lý thật. Cả 8 user lệch XB lớn
   nhất đều KHỚP (vị thế không đổi tới lúc bị thanh lý).
3. Chi tiết top user (`diag_dong_3_top.py`), ví dụ 0x3ee3…: thật 16 lệnh nhỏ ($35k–$2.4M, tổng $9.2M) trong
   B23549963–993, mỗi lệnh ít hơn mức tối thiểu (hf_after 0.973–0.995, XB cohort = 0). Sim: ở điểm lưới t540
   (B23549961) HF băng 1.017 > 1; thật bị thanh lý 2 block sau ở 0.973; điểm lưới kế t541 HF băng đã 0.938 < 0.95 →
   close factor 100% → trả toàn bộ $44.6M, bonus $2.68M (min $1.17M). 0xa740…, 0x4d43…: cùng kiểu (sim 1 lệnh 50%
   CF $32M/$15M; thật 8/4 lệnh nhỏ).
4. Tách theo nhóm nguyên nhân (`diag_dong_4_split.py`, quy tắc theo thứ tự):
   | nhóm | user | vụ sim/thật | XB sim | XB cohort | Σ|lệch| |
   |---|---|---|---|---|---|
   | F vị thế đã đổi (|ln hf_pre/HF băng| > 3%) | 79 | 115/107 | −$0.01M | $0.30M | $0.33M |
   | T CF 100% do lưới (sim HF<0.95, thật ≥0.95) | 135 | 192/212 | $1.64M | $0.40M | $1.84M |
   | G thật chia nhỏ lệnh (cùng trạng thái) | 47 | 61/149 | $2.53M | $0.90M | $3.19M |
   | khác | 358 | 579/411 | $2.03M | $2.23M | $1.86M |
   Lệch ròng +$2.31M đến hết từ G (+$1.63M) và T (+$1.24M); nhóm F lệch ngược chiều (−$0.31M).
5. Thời điểm (`diag_dong_7_late.py`): 235 vụ sim (190 user) xảy ra > 2 điểm lưới TRƯỚC vụ thật đầu: nợ $33.5M,
   góp XB +$1.54M; trong 190 user này 114 vẫn khớp HF băng ở vụ thật đầu (vị thế không đổi → thật là liquidator
   chậm/bỏ qua), 76 không khớp (ứng viên đóng băng). Vụ sim > 2 điểm SAU vụ thật cuối: 75 vụ, $2.4M, XB −$0.11M.
6. Sau vụ thật cuối (`diag_dong_6_after.py`, HF suy ra = hf_after × tỷ lệ HF băng; đúng cho vị thế 1 thế chấp/1 nợ):
   139 user (43 đơn giản) có HF suy ra < 1 thêm ≥ 3 điểm lưới mà không có vụ thật nào; nợ còn ước ~$64M (vd
   0xaaa4…: đơn giản, nợ còn ~$9.3M, HF suy ra xuống 0.93 trong 16 điểm). → người dùng đã trả nợ/nạp thêm, hoặc
   liquidator bỏ qua; offline không phân biệt được.
7. Độ nhạy g (`diag_dong_5_g.py`): g=1/0.5/0.25/0.1 → XB $6.19M/$1.56M/$0.99M/$0.25M, nợ trả $299M/$222M/$212M/$200M.
8. Metric: cohort `excess_bonus_base` không âm (686 > 0, 230 = 0); XB §5 là chuỗi, được âm (108 vị thế âm).

## Kết luận
- Đóng băng KHÔNG phải nguồn chính của XB dư. Bằng chứng trực tiếp (nhóm F + user chỉ thật + user ngoài snapshot)
  ≈ $0.4–0.5M trong Σ|lệch| $7.2M (~6%) và lệch NGƯỢC chiều (làm sim thấp hơn). Cộng cả cận trên từ vụ "trước"
  (76/190 user ≈ 40% × $1.54M ≈ $0.6M) thì đóng băng giải thích tối đa ~$1M, chiều không chắc. Chắc chắn: trung bình–cao.
- Nguồn chính của XB dư (+$2.3M): (i) liquidator thật chia nhỏ lệnh với vị thế lớn (g thực tế ≪ 1, nhất là wstETH);
  (ii) lưới 25 block: thật thanh lý 1–2 block sau cập nhật oracle ở HF 0.95–1, mô hình chờ tới điểm lưới khi HF đã
  < 0.95 → close factor nhảy 50%→100%. Chắc chắn: cao (top user khớp trạng thái tới từng lệnh).
- Đóng băng có thể quan trọng hơn cho NỢ TRẢ ($299M vs $122M) và nợ treo: 139 user còn HF suy ra < 1 sau vụ thật cuối
  mà không bị thanh lý thêm. Chắc chắn: thấp (không tách được tự cứu với liquidator bỏ qua khi không có log Repay/Supply).

## Đề xuất (KHÔNG sửa src/; mọi thay đổi mô hình/mục tiêu phải ghi "Lệch prereg" TRƯỚC khi chạy hiệu chỉnh)
1. Lưới: thanh lý tại block cập nhật oracle đầu tiên làm HF < 1 (cần giá theo block cập nhật oracle), không chỉnh
   để khớp số. Đổi bước thời gian §3 → cần Lệch prereg.
2. Cỡ lệnh: impact + nhận lệnh biên (Làm rõ 2026-11-20) là cơ chế đúng chỗ; kiểm trên 3 user wstETH (không đổi prereg).
3. Đóng băng: nếu muốn mô hình hoá, mở rộng người vay tự cứu (đã có p, r) để kích hoạt cả SAU mỗi lần thanh lý, không
   chỉ lần đầu HF < 1.05; p, r vẫn chỉ quét ở Q3 (không hiệu chỉnh) → là Lệch prereg §3. Muốn đo trực tiếp cần log
   Borrow/Repay/Supply/Withdraw của 629 user oct2025 (RPC, ngoài phạm vi điều tra này).
4. Metric: báo cáo §7 ghi rõ XB_obs (theo vụ, ≥ 0) ≠ XB §5 (chuỗi); đổi định nghĩa = Lệch prereg §7/§11.
