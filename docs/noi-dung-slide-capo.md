# Nội dung slide – Mô phỏng thanh lý oan do Oracle CAPO (10/03/2026) của Aave

> Số liệu lấy từ `data/capo_mar2026.json`, `mesa_capo/capo_mesa.py`, `src/liqex/forensics/capo.py`, README.
> Không phải tư vấn đầu tư.

## Slide 1 – Bìa
Nhóm 4 · Mô phỏng thanh lý oan do Oracle CAPO (10/03/2026) của Aave · tên 3 thành viên.

## Slide 2 – Giới thiệu bài toán
- **Aave V3**: người vay gửi tài sản thế chấp, vay tài sản khác. Khi Health Factor (HF) < 1 thì bất kỳ ai cũng được
  thanh lý vị thế và nhận một khoản thưởng (liquidation bonus) trích từ thế chấp của người vay.
- **Sự cố 10/03/2026**: oracle báo giá wstETH **thấp hơn giá thật 2,84%** (đo được trong khoảng block 24.626.631 → 24.627.823, hồi lại trước 24.628.121; điểm bắt đầu lệch chính xác chưa xác định); 22 vụ thanh lý xảy ra trong 8 block 24.626.860 → 24.626.867.
- Hệ quả: **22 vị thế bị thanh lý oan** – theo giá oracle HF = 0,973–0,9995 (< 1), theo giá thật HF = 1,002–1,029 (an toàn).
  - Nợ bị trả: **21,0 triệu USD** (quy mô giao dịch, không phải lỗ ròng).
  - Bonus người vay mất (trả cho người thanh lý): **210 nghìn USD**.
- **Câu hỏi**: (1) phát hiện được các vụ thanh lý oan một cách đáng tin không? (2) mô phỏng lại sự cố bằng mô hình đa tác
  nhân; (3) oracle lệch bao nhiêu thì thiệt hại thế nào?
- Phân biệt: *thanh lý oan* = đáng lẽ không bị thanh lý; *thanh lý quá mức* = bị thanh lý nhiều hơn mức cần (bài toán khác).

## Slide 3 – CAPO là gì và vì sao gây thanh lý oan
- wstETH là token staking: giá = **tỷ giá (1 wstETH đổi bao nhiêu ETH) × giá ETH**. Tỷ giá tăng dần nhờ thưởng staking.
- **CAPO** (Correlated-Assets Price Oracle) đặt **trần cho tốc độ tăng của tỷ giá**, chống việc bơm tỷ giá để vay quá mức.
- Sự cố: tỷ giá oracle dùng **1,19395**, tỷ giá thật của token **1,22885** → giá oracle thấp hơn 2,84%.
- Chuỗi nhân quả: oracle báo thấp → giá trị thế chấp bị tính thấp → HF < 1 → bot thanh lý → người vay mất bonus.
- (Nguyên nhân kỹ thuật cụ thể của việc tỷ giá bị chặn sai: chưa phân tích trong đề tài.)

## Slide 4 – Phương pháp sử dụng
1. **Phát hiện (forensics, dữ liệu on-chain)**: với mỗi vụ thanh lý, đọc giá oracle và **tỷ giá thật từ chính hợp đồng
   token**; tính HF theo cả hai giá. Vụ có HF_oracle < 1 ≤ HF_thật là **thanh lý oan**.
2. **Mô phỏng đa tác nhân (ABM) bằng Mesa 3.x**: tái hiện sự cố theo từng block với 3 loại thành phần Oracle – Borrower –
   Liquidator; thu dữ liệu bằng `DataCollector`.
3. **Phân tích độ nhạy**: quét độ lệch oracle 0% → −6%, đo số ví bị oan và bonus người vay mất.
- Công cụ: Python, Mesa 3.5, pandas, matplotlib; engine luật Aave V3 tự viết (đã kiểm chứng với chain).

## Slide 5 – Cơ sở lý thuyết
- **Health Factor**: HF = Σ(thế chấp × giá × LT) / nợ. HF < 1 → được thanh lý. (LT = liquidation threshold.)
- **Luật thanh lý V3**: mỗi lần được trả tối đa **50% nợ** (close factor); **100%** nếu HF ≤ 0,95 hoặc vị thế nhỏ
  (< 2.000 USD). Người thanh lý nhận thế chấp trị giá **nợ trả × (1 + bonus)**.
- **Định nghĩa thanh lý oan**: HF tính theo giá oracle < 1 **và** HF tính theo giá thật ≥ 1.
- **Quy tắc phát hiện**: cảnh báo khi |tỷ giá oracle − tỷ giá thật| / tỷ giá thật > **0,10%** (thời bình độ lệch = 0).
- **Mô phỏng đa tác nhân (ABM)**: hệ thống gồm nhiều tác nhân tự quyết định theo luật đơn giản; hành vi tổng thể
  (số vụ, thiệt hại) **nổi lên** từ tương tác. Mesa: `Agent.step()`, `Model.step()`, `DataCollector`, bộ sinh số ngẫu
  nhiên có seed để tái lập kết quả.

## Slide 6 – Điều kiện ban đầu
- Thời điểm: trạng thái ngay trước vụ thanh lý đầu tiên, block **24.626.859**; chạy 8 bước = 8 block (24.626.860 → 24.626.867).
- **22 Borrower** dựng từ 22 vụ thật: mỗi vị thế thế chấp wstETH, nợ WETH.
  - Nợ ban đầu suy từ nợ đã trả và close factor; thế chấp: C = HF_oracle × nợ / LT.
  - Thế chấp theo giá thật = C / (1 + ε) → HF thật (sai số tái tạo ≤ 0,03%).
  - 19 vị thế ở **eMode** (nhóm tài sản tương quan ETH, bonus 1%), 3 vị thế thường (bonus 6%).
- **Oracle**: ngoài cửa sổ sự cố ε = 0; trong cửa sổ ε = −2,84%.
- **3 Liquidator**, ban đầu chưa thanh lý gì; mọi bộ đếm (số vụ, nợ trả, bonus mất) = 0.

## Slide 7 – Các tham số
| Tham số | Giá trị | Nguồn |
|---|---|---|
| Tỷ giá thật wstETH/stETH | 1,22885 | hợp đồng token |
| Tỷ giá oracle trong sự cố | 1,19395 → ε = −2,84% | oracle Aave |
| Giá ETH | 2.062,71 USD | suy từ vụ thật đầu tiên |
| eMode: LT / bonus | 95% / 1% | đọc từ chain (Aave V3 Core) |
| Ngoài eMode: LT / bonus | 81% / 6% | LT: tài liệu Aave (chưa đối chiếu chain) |
| Close factor | 50%; 100% khi HF ≤ 0,95 | luật Aave V3 |
| Ngưỡng vị thế nhỏ | 2.000 USD | luật Aave V3 |
| Số liquidator / sức xử lý | 3 bot / 6 vị thế mỗi block | giả định mô hình |
| Bước thời gian | 1 bước = 1 block | |
| Seed ngẫu nhiên | 1 (độ nhạy: 5 seed) | |
| Độ lệch oracle khi quét | 0; −0,5; −1; −2; −2,84; −4; −6% | thí nghiệm |

## Slide 8 – Kết quả: tái hiện sự cố
| | Mô hình | Thực tế |
|---|---|---|
| Vụ thanh lý oan | 22 | 22 |
| Nợ bị trả | 21,01 triệu USD | 21,01 triệu USD |
| Bonus người vay mất | 210.145 USD | 210.145 USD |
- Hình: 22 điểm có HF thật ≥ 1 nhưng HF oracle < 1; đường nợ trả tích luỹ mô hình vs thật theo block.
- **Thời điểm chưa khớp**: mô hình xử lý 18 vụ ngay block đầu (nợ trả 18,2 triệu), thực tế block đầu chỉ có 1 vụ
  (13,0 triệu USD) và các vụ rải trên 5 block.
- Bộ phát hiện: **22/22** vụ được nhận diện; **0 báo nhầm trên 134 lần kiểm** ở các giai đoạn khác.

## Slide 9 – Kết quả: độ nhạy theo độ lệch oracle
| Oracle thấp hơn giá thật | 0% | 0,5% | 1% | 2% | 2,84% | 4% | 6% |
|---|---|---|---|---|---|---|---|
| Số ví bị thanh lý oan | 0 | 2 | 4 | 8 | 22 | 22 | 22 |
| Bonus người vay mất (USD) | 0 | 6 | 6 | 28K | 210K | 224K | 400K |
- Thiệt hại tăng nhanh khi độ lệch vượt ~2% (nhiều vị thế đang ở sát ngưỡng HF ≈ 1,00–1,03).
- Từ 4% trở lên số ví không tăng vì mô hình **chỉ có 22 ví**; thiệt hại vẫn tăng do các ví này bị thanh lý thêm lần nữa
  (23 vụ ở −4%, 37 vụ ở −6%) → đây là **cận dưới** của thiệt hại thật.

## Slide 10 – Thảo luận
- **Khớp 22 vụ là kiểm tra nhất quán, chưa phải kiểm chứng độc lập**: 22 vị thế được dựng ngược từ chính 22 vụ thật.
  Muốn kiểm chứng độc lập phải nạp **mọi ví thế chấp wstETH** (kể cả ví không bị thanh lý) – cần ~213 GB BigQuery + ~2 giờ
  đọc chain, chưa làm.
- **Thời điểm**: mô hình chưa có độ trễ/cạnh tranh của bot thật nên thanh lý dồn vào block đầu.
- **Đơn giản hoá**: số thực (không khớp tới wei như engine chính), 1 tài sản, 1 sự cố; LT 81% của 3 vị thế ngoài eMode
  chưa đối chiếu chain.
- **Độ tin cậy của nền tảng**: engine luật Aave khớp chain 200/200 (V3), 235/235 (V4), HF V4 297/297.
- **AI hỗ trợ code – nhóm kiểm chứng**: bỏ số liệu mẫu không căn cứ (68,4%) dùng số đo thật (90–98%); sửa sai làm tròn so
  với bản mainnet; chia nhỏ việc khi AI bị timeout; mọi số có test và nguồn.
- (Phụ) Nghiên cứu lớn hơn về *thanh lý quá mức* bằng ABM + Monte Carlo (8 loại bot, dữ liệu 916 vụ 10/2025): hiệu chỉnh
  **chưa đạt** (v1, v2; v3 chưa xong) → chưa dùng để kết luận.

## Slide 11 – Kết luận
1. Sự cố CAPO 10/03/2026 gây **22 vụ thanh lý oan**, 21 triệu USD nợ bị trả, người vay mất **210 nghìn USD** bonus.
2. So giá oracle với tỷ giá thật của token phát hiện **đủ 22/22 vụ, 0 báo nhầm** trên 134 lần kiểm.
3. Mô hình Mesa Oracle–Borrower–Liquidator tái hiện đúng quy mô sự cố; chưa khớp thời điểm.
4. Độ nhạy: thiệt hại tăng mạnh khi oracle lệch > 2% – độ lệch nhỏ cũng đủ gây thanh lý oan cho vị thế sát ngưỡng.
5. Hướng tiếp: nạp toàn bộ ví wstETH để kiểm chứng độc lập; mô hình độ trễ bot; quét thêm tài sản và sự cố khác.

## Slide 12 – Thank you
