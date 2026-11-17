# Kế hoạch mô phỏng: phân tích độ nhạy over-liquidation

> Trạng thái: **đề xuất, chưa bắt đầu** (2026-11-17). Theo dõi tiến độ ở `~/jarvis/projects/liqud-ex/tasks.md`,
> mục "Nghiên cứu: Monte Carlo – phân tích độ nhạy over-liquidation".
> Tài liệu mang tính nghiên cứu/giáo dục, **không phải tư vấn đầu tư**.

## 1. Mô tả một câu
Dùng **Monte Carlo** (mô phỏng ngẫu nhiên lặp hàng nghìn lần) sinh **Price Shock Scenarios** (kịch bản sốc giá)
dựa trên đường giá oracle thật, rồi chạy chúng qua **tập vị thế thật** của người vay Aave bằng **Rule Engine**
(bộ máy tính toán theo luật) đã khớp wei. Liquidator và người vay là **Agent** (tác nhân) theo quy tắc đơn giản
có tham số chỉnh được: **độ tham lam**, **độ trễ**, ngưỡng lãi của liquidator; **xác suất tự cứu**, **vùng đệm HF**
của người vay; kèm **Price Impact** (tác động giá khi bán tài sản thế chấp trên DEX). Mục tiêu là
**Sensitivity Analysis** (phân tích độ nhạy): đo phân phối **over-liquidation** và **CVaR 99%** thay đổi thế nào
theo từng yếu tố, xếp hạng yếu tố bằng **Sobol Index**, và tìm vùng đệm HF giúp người vay an toàn.
Luật V3/V4 chỉ là một tuỳ chọn "luật chơi".

## 2. Bài toán gốc của liqud-ex
- liqud-ex **không** nói về "thanh lý nhầm": các vụ thanh lý đều hợp lệ (HF < 1 thật, đối chiếu `getUserAccountData`).
- Bài toán là **over-liquidation** (thanh lý quá tay): luật cho liquidator lấy nhiều hơn mức cần để đưa HF về ≥ 1.
  Ví dụ: chỉ cần trả 5% nợ là đủ, nhưng V3 cho lấy tới 50% nợ kèm bonus.
- Kết quả hiện có: V3 quá tay ở 90–98% số ca; tác động V4 đổi chiều theo spoke; dữ liệu V4 thật còn quá ít.

## 3. Vì sao đổi mục tiêu
- Ban đầu: "V4 có tốt hơn V3 không?" → luật V4 do Aave quyết, mình không tác động được.
- Mới: tập trung vào **những gì người chạy mô phỏng điều chỉnh được** → phân tích độ nhạy.
- Mô phỏng vì dữ liệu sập thật quá ít (2 đợt cascade) → tự sinh hàng nghìn đợt sập hợp lý.

## 4. Mục tiêu và phạm vi
| Mô phỏng nhằm | Mô phỏng KHÔNG nhằm |
|---|---|
| Đo over-liquidation thay đổi theo từng yếu tố | Dự đoán khi nào sập |
| Xếp hạng yếu tố quan trọng nhất | Dự báo giá |
| Tìm vùng đệm HF an toàn cho người vay | Khẳng định một người cụ thể sẽ bị thanh lý |

## 5. Phương pháp đã chọn: ABM + Monte Carlo trên dữ liệu on-chain
| Yêu cầu bài toán | Vì sao phương pháp này khớp |
|---|---|
| Đo **từng vị thế** (excess mỗi vụ) | Mỗi vị thế thật là một tác nhân |
| Vị thế **không đồng nhất** | Dùng nguyên tập vị thế thật, không gộp trung bình |
| Thiếu dữ liệu sập | Monte Carlo sinh hàng nghìn kịch bản |
| Cần **tail risk** | Có phân phối đầy đủ và CVaR |
| Tận dụng tài sản sẵn có | Engine khớp wei + dữ liệu cascade đã quét |

### Phương pháp không chọn
| Phương pháp | Lý do bỏ |
|---|---|
| System Dynamics (cadCAD/radCAD) | Gộp thành tổng → mất excess từng vị thế |
| Game Theory (Nashpy/Gambit) | Độ tham lam là **tham số người chạy đặt**, không cần tìm cân bằng (để dành cho ý tưởng liq-game) |
| Foundry Fork Test + Fuzzing | Kiểm chứng engine, không trả lời câu hỏi (engine đã khớp wei) |
| Formal Verification (Certora/Halmos/TLA+) | Chứng minh tính chất hợp đồng, không ước lượng tổn thất |

## 6. Các yếu tố điều chỉnh được
| Nhóm | Yếu tố | Ý nghĩa |
|---|---|---|
| Liquidator | Độ tham lam (0–100% mức tối đa luật cho) | Lấy hết hay chỉ lấy vừa đủ |
| | Độ trễ (block sau khi HF < 1) | Liquidator nhanh hay chậm |
| | Ngưỡng lãi tối thiểu | Vị thế nhỏ không đủ bù gas → bỏ qua |
| Người vay | Xác suất tự cứu | Nạp thêm thế chấp / trả bớt nợ kịp hay không |
| | Vùng đệm HF ban đầu | HF 1.1 khác HF 1.5 thế nào |
| Thị trường | Độ mạnh + tốc độ sốc | Giảm 20% trong 1 giờ khác trong 1 ngày |
| | Độ sâu DEX | Bán thế chấp làm giá tụt thêm bao nhiêu |
| Luật chơi (tuỳ chọn) | V3, V4 hoặc tự đặt bonus/close factor | Không phải câu hỏi chính |

## 7. Câu hỏi nghiên cứu (chốt trong prereg trước khi chạy)
- **Q1** Giảm tham lam 100% → 30% thì excess giảm bao nhiêu?
- **Q2** (không hiển nhiên) Tham lam thấp có thể để vị thế vẫn HF < 1 → bị thanh lý **nhiều lần**, mỗi lần ăn bonus.
  Có **điểm tối ưu ở giữa** không, hay excess giảm đơn điệu?
- **Q3** Xếp hạng yếu tố bằng **Sobol Index** (mỗi yếu tố giải thích bao nhiêu % biến động excess).
- **Q4** Vùng đệm HF bao nhiêu thì người vay an toàn trước 99% kịch bản? → đưa vào Credit Copilot.

## 8. Kiểm chứng mô hình
- Thiết lập "giống thực tế": luật V3, tham lam 100%.
- **Hiệu chỉnh** (price impact, cách sinh sốc) trên đợt **10/2025**.
- **Kiểm định** trên đợt **01–02/2026**: số vụ thanh lý và tổng excess phải nằm trong sai số chốt trước.
- **Baseline**: liqud-ex hiện tại (đường giá thật, không price impact).
- Kết quả THUA cũng ghi lại trung thực.

## 9. Đầu ra
- Biểu đồ excess theo từng yếu tố.
- Heatmap 2 yếu tố (vd tham lam × độ sốc).
- Bảng xếp hạng Sobol.
- Đánh đổi người vay ↔ lợi nhuận liquidator ↔ nợ xấu.

## 10. Triển khai kỹ thuật
- Python + numpy; SALib cho Sobol (**cần chủ dự án duyệt trước khi cài**). Mesa không bắt buộc.
- Thư mục `src/liqex/sim/`, gọi lại engine V3/V4 sẵn có.
- Các bước:
  - [ ] B1 viết `docs/prereg-montecarlo.md`
  - [ ] B2 cách sinh sốc + price impact
  - [ ] B3 agent liquidator/người vay có tham số
  - [ ] B4 hiệu chỉnh 10/2025 + kiểm định 01–02/2026
  - [ ] B5 quét Q1–Q2
  - [ ] B6 Sobol Q3 + vùng đệm Q4
  - [ ] B7 báo cáo + đưa Q4 vào Credit Copilot

## 11. Hướng phát triển sau (chỉ khi B7 xong)
1. **Tìm bộ tham số tốt hơn**: bonus/target HF/close factor nào cho excess thấp mà không sinh nợ xấu.
2. **ML + SHAP**: dùng kết quả mô phỏng làm nhãn, dự đoán vị thế nào dễ bị thanh lý quá tay, giải thích yếu tố
   → cảnh báo trong Credit Copilot. (Hợp mục tiêu AI/DS nhất.)
3. **Vòng phản hồi giá đầy đủ**: thanh lý → bán → giá giảm → thanh lý tiếp (giả thuyết cascade).
4. **Cạnh tranh liquidator** (liq-game): lý thuyết trò chơi, đấu giá phí ưu tiên.

## 12. Nếu triển khai trên blockchain
Mô phỏng luôn chạy **off-chain** (Monte Carlo on-chain quá tốn gas); chỉ kết quả/hành động lên chain.
```
[Dữ liệu on-chain] → [Mô phỏng off-chain] → [Kết quả: ngưỡng HF, tham số] → [Hợp đồng on-chain]
```
| Hướng | Cách làm | Lưu ý |
|---|---|---|
| 1. Bảo vệ người vay | Ngưỡng Q4 → **Liquidation Protection Contract** + **Keeper** (Chainlink Automation, Gelato) tự trả nợ/nạp thế chấp, có thể dùng **Flash Loan** | Đi ngược nguyên tắc "người dùng ký"; rủi ro bảo mật, bắt buộc audit |
| 2. Tham số cho giao thức | Kết quả Q1–Q3 → đề xuất qua diễn đàn/governance, Risk Oracle/Risk Steward | Không tác động trực tiếp được; thực tế là đăng nghiên cứu |
| 3. Liquidator "ít tham lam" | Bot off-chain + hợp đồng thực thi chỉ lấy vừa đủ | Không bền kinh tế: liquidator tham lam hơn sẽ thắng |

- Tăng tin cậy: đăng **hash** của dữ liệu/code/kết quả lên chain (rẻ); **ZK Proof** (zkVM) là nâng cao, chưa cần.
- Lộ trình đề xuất cho Hướng 1: (1) Copilot chỉ cảnh báo off-chain → (2) thử hợp đồng trên testnet/Foundry fork
  → (3) mainnet chỉ khi đã audit và chủ dự án quyết.

## 13. Rủi ro
- Ít đợt cascade để hiệu chỉnh → độ mạnh thống kê thấp (giống mps-bench).
- Hành vi tác nhân là giả định đơn giản → phải ghi rõ trong prereg.
- Kết quả phụ thuộc cách sinh sốc → kiểm tra độ ổn định khi đổi cách sinh.
