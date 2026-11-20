# Điều tra: nợ treo $33.1M khi bật impact (oct2025) – do chọn pool? (2026-11-20)

## Câu hỏi
oct2025 (giá thật, g=1, k=0, π=G=0) + impact: nợ treo $33.1M, không đổi theo λ ∈ {0.5,1,2}. Có phải quy tắc §4
chọn trúng pool chết (cbBTC) → unfilled mất trắng → không ai nhận lệnh? (jan2026: chỉ xem dữ liệu đầu vào Uniswap.)

## Bằng chứng
1. **Phân rã nợ treo** (`/tmp/diag_pool_hang.py`, λ=1, ghi lại mọi lệnh bị từ chối): $33,127,573 ở 5 vị thế.
   - pos 116 (0xee7c…2954): **$31.6M** (95%), thế chấp 100% cbBTC $38.6M, nợ USDC. Từ chối 325 lần (t=517→858).
     Lệnh cuối: bán cbBTC $16.99M, bonus $1.19M, chi phí impact khi bán riêng $16.98M, trong đó unfilled $16.98M.
   - pos 68 $1.05M, 274 $0.23M, 129 $0.23M: cùng kiểu (thế chấp được bán = cbBTC, unfilled ≈ cả lượng bán).
   - pos 516 $4.9k: KHÔNG phải impact. Bị từ chối (biên, t=541–543), sau đó mọi lệnh vướng `MustNotLeaveDust`
     (`liquidate_once` executed=False, dust=True) nên cờ `blocked` không bao giờ được xoá → bị đếm là "treo vì
     lãi < π" sai nhóm (`/tmp/diag_pool_516.py`).
   - Như vậy 4/5 vị thế, **$33.12M / $33.13M**, treo vì cbBTC. Lượng hấp thụ được của pool cbBTC/USDC chỉ ~$14k
     mỗi bước (λ=1); λ=2 → ~$28k, vẫn ≪ bonus/seized ~7% của $17M → λ không đổi được gì: giải thích tính bất biến.
2. **Hoạt động pool** (`/tmp/diag_pool_activity.py`, cả 2 đợt, chỉ dữ liệu đầu vào). Uniswap v3 chỉ có 2 pool
   cbBTC/USDC (0.05%, 0.3%):
   | đợt | pool | swap | KL USD | L trung vị | tuổi trung vị (block) |
   |---|---|---|---|---|---|
   | oct | 0.05% (đang chọn) | 747 | 0.72M | 2.1e10 | 25 |
   | oct | 0.3% | 133 | 0.03M | 5.5e9 | 162 |
   | jan | 0.05% (đang chọn) | 284 | 0.08M | 7.4e5 | 5,664 |
   | jan | 0.3% | 930 | 0.27M | 6.6e9 | 67 |
   Cả hai mỏng: tổng KL oct $0.76M, trong khi cohort oct có 24 vụ thật thế chấp cbBTC, tịch thu **$14.6M** (lớn nhất
   $4.2M; user pos 116 bị thanh lý thật 3 lần, trả $8.4M) → liquidator thật KHÔNG thoát cbBTC qua cbBTC/USDC v3. Các cặp khác: pool đang chọn đều là pool L trung vị
   lớn nhất ở oct; WETH/USDC 0.3% có ít swap hơn 0.05%/0.01% nhưng L lớn nhất. BAL/WETH 0.3% có 0 swap ở oct (5 ở
   jan) – cùng loại vấn đề, nhưng không gây treo ở oct.
3. **Phản thực tế chọn pool** (`/tmp/diag_pool_cf.py`, chỉ oct, λ=1). Pool chưa chọn KHÔNG có hồ sơ tick → dùng
   xấp xỉ "flat" (L in-range hằng trong ±1000 tick) và chỉ so flat với flat.
   | biến thể | vụ | user | XB | nợ trả | nợ treo (#) |
   |---|---|---|---|---|---|
   | base (hồ sơ thật) | 537 | 457 | $1.24M | $52.6M | $33.13M (5) |
   | base, cbBTC không route (skipped) | 550 | 468 | $1.43M | $71.6M | $4.9k (1) |
   | flat, pool hiện tại = (b) L trung vị lớn nhất | 543 | 457 | $1.42M | $56.4M | $33.13M (5) |
   | flat, (a) nhiều swap nhất | 520 | 440 | $0.25M | $30.4M | $57.5M (13) |
   (a) + cbBTC không route: nợ treo vẫn $24.4M (9). (b) trùng hoàn toàn pool hiện tại ở oct. (a) đổi WETH/USDC → 0.01%, WBTC/WETH → 0.05% (L nhỏ hơn 3–10 lần) nên
   nợ treo TĂNG; cbBTC vẫn là pool 0.05% dưới cả (a) lẫn (b).
4. Đo lường: `impact_totals()` chỉ cộng lệnh ĐÃ nhận (unfilled base: $8) → che mất ~$17M/bước unfilled cbBTC.

## Kết luận
- Nguyên nhân nợ treo: **đúng một phần giả thuyết**. Đúng: cbBTC + unfilled-mất-trắng chiếm 99.99% nợ treo, giải
  thích vì sao λ không ảnh hưởng. Sai ở chỗ "chọn nhầm bậc phí": đổi quy tắc chọn bậc phí (a hay b) không cứu được
  cbBTC vì CẢ HAI pool cbBTC/USDC v3 đều mỏng; vấn đề là **cặp/route** cbBTC/USDC chốt trong §4, không phải bậc phí.
  Mức chắc chắn: cao (cơ chế truy tới từng lệnh; cohort thật cho thấy $14.6M cbBTC đã được thanh lý qua nơi khác).
- Về cơ chế: quy tắc theo L in-range (b, hoặc L tại block đầu như hiện tại) hợp lý hơn "nhiều swap nhất" (a): độ sâu
  quyết định impact, số swap đo hoạt động (bot/arb nhỏ ở pool 0.01%) và làm nợ treo tăng. L trung vị cửa sổ bền hơn
  L một block (vd cbBTC 0.05% ở jan: L đầu 2.8e10, trung vị 7.4e5) nhưng không đổi lựa chọn ở oct.
- Phụ: pos 516 ($4.9k) bị xếp nhầm vào nợ treo (b1) do cờ `blocked` không xoá khi lệnh sau không chạy (dust).

## Đề xuất (không sửa src/ trong đợt này)
1. Route cbBTC: cho phép route qua pool sâu nhất của cbBTC với WBTC hoặc WETH (2 chặng như LINK), chọn theo L trong
   cửa sổ – cần dữ liệu Swap + hồ sơ tick mới (RPC/BigQuery, Jarvis chạy). Đây là đổi danh sách cặp §4 → **phải ghi
   "Lệch prereg"** và báo cáo cả kết quả theo §4 gốc (nợ treo $33.1M). Phương án tạm, cũng phải ghi Lệch prereg:
   coi cbBTC "không route" (skipped) và báo cáo tỷ lệ giá trị bỏ qua như tài sản khác.
2. Không đổi quy tắc chọn bậc phí dựa trên phản thực tế này; nếu muốn bền hơn, dùng L trung vị cửa sổ oct (không
   đổi lựa chọn nào ở oct → chỉ cần ghi "Làm rõ", không phải Lệch).
3. Ghi unfilled/impact của lệnh BỊ TỪ CHỐI (theo tài sản) vào báo cáo, không chỉ của lệnh đã nhận ("Làm rõ").
4. Sửa phân nhóm nợ treo: xoá `blocked`/tách nhóm "dust" khi lệnh không chạy ("Làm rõ"; §5b: treo = lãi < π).
5. Ghi hạn chế: liquidator thật chia nhỏ lệnh cbBTC (lớn nhất $4.2M), g=1 bán $17M một lệnh.
