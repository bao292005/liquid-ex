# Vị thế vay phổ biến sẽ ra sao nếu gặp lại đợt sập 10/2025 và 01–02/2026? (bản nháp)

> Bản NHÁP để chủ dự án duyệt và tự đăng. Mọi số liệu trong bài lấy nguyên từ
> `uv run python scripts/stress_archetypes.py` (đường giá có sẵn trong `data/price_paths/`, không gọi mạng).
> Vị thế dưới đây là vị thế **dựng tay**, không phải ví của ai.

## 1. Câu hỏi

Một người thế chấp ETH vay USDC ở HF 1,2 / 1,5 / 2,0, hay giữ wstETH vay WETH, hay thế chấp WBTC vay USDC:
nếu gặp lại hình dạng giá của đợt sập 10/2025 và đợt 01–02/2026, họ có bị thanh lý không, mất bao nhiêu, và kết quả
khác nhau thế nào giữa luật thanh lý của Aave V3 và luật của từng spoke Aave V4?

Bài này không trả lời "V4 tốt hơn hay kém hơn V3". Nó đặt số đo cạnh nhau, kèm giả định, để người đọc tự đánh giá.

## 2. Phương pháp (ngắn)

- **Đường giá thật**: giá oracle của Aave V3 Core đọc tại từng block, lưới 25 block (khoảng 5 phút), giá cuối block.
  Đợt 10/2025: block 23,536,461–23,557,920 (859 điểm). Đợt 01–02/2026: block 24,351,128–24,394,065 (1.718 điểm).
  Đường giá đã đối chiếu với `getAssetPrice` trên chain (5/5 khớp).
- **Lặp lại hình dạng, không lặp lại giá tuyệt đối**: tại mỗi điểm, giá của tài sản = giá hiện tại của vị thế mẫu × m_t,
  với m_t = P_t / P_0 là tỉ lệ giá oracle so với điểm đầu cửa sổ.
- **Engine đã kiểm chứng** trên thanh lý thật: V3 khớp 200/200 ca, V4 khớp 235/235 ca (từng wei). Lưu ý: kiểm chứng này
  là trên sự kiện thanh lý có thật; vòng lặp stress test và đường giá lặp lại chưa được back-test (xem mục 6).
- **Vòng lặp**: ở mỗi điểm lưới, khi HF < 1 thì thanh lý theo luật của vị thế (tối đa 20 lần mỗi điểm), rồi chỉ mang
  số dư (không mang giá bị sốc) sang điểm sau.
- **Các cột**: "Mẫu" là vị thế chạy theo luật của chính nó (V4 theo tham số spoke ghim, V3 theo luật V3 Core).
  "Giả định" là chạy cùng vị thế như thể nó nằm ở spoke X, với tham số spoke X ghim tại block 26,170,919.
- Thước đo: bị thanh lý hay không, block và thời điểm lần đầu (tính từ đầu cửa sổ, 12 giây/block), số lần, nợ bị trả,
  thưởng mất (đã gồm phí giao thức) và phí giao thức báo riêng, HF thấp nhất, HF sau lần thanh lý cuối, tỉ lệ giá trị
  không có đường giá.

## 3. Vị thế mẫu

| Mã | Vị thế | Ghi chú |
|---|---|---|
| eth_usdc_hf12 / hf15 / hf20 | 10 WETH (giá minh họa 2.000 USD) thế chấp, vay USDC, HF ban đầu 1,2 / 1,5 / 2,0 | Hệ số thế chấp 83% (Main/WETH); có dạng V3 (ngưỡng thanh lý 83%, thưởng 5%) |
| wsteth_weth_hf12 | 100 wstETH thế chấp, vay WETH, HF ban đầu 1,2 | Hệ số thế chấp 95,5% (LidoE/wstETH); không có dạng V3 trong script |
| wbtc_usdc_hf15 | 1 WBTC (giá minh họa 100.000 USD) thế chấp, vay USDC, HF ban đầu 1,5 | Hệ số thế chấp WBTC 78% (Main); không có dạng V3 trong script |

Spoke chỉ được đưa vào "Giả định" nếu niêm yết cả tài sản thế chấp lẫn tài sản vay (theo `data/v4_params.json`):
vị thế ETH/USDC và WBTC/USDC chạy ở BlueChip và Main (LidoE không niêm yết USDC); vị thế wstETH/WETH chạy ở cả
BlueChip, Main và LidoE.

## 4. Kết quả

Đường giá của hai đợt (từ chính file đường giá): WETH chạm đáy −23,67% (block 23,549,986) ở đợt 10/2025 và −32,56%
(block 24,394,053) ở đợt 01–02/2026; WBTC đáy −13,58% và −25,61%. USDC gần như phẳng. Không có tài sản nào của các vị
thế mẫu thiếu đường giá (cột "% giá trị thiếu đường giá" bằng 0,00 ở mọi dòng).

### 4.1 Vị thế mẫu duy nhất bị thanh lý: 10 WETH / USDC, HF ban đầu 1,2

Đợt 10/2025 (lần đầu ở block 23,549,961, +45:00 từ đầu cửa sổ; mọi luật cùng bị chạm ngưỡng ở cùng điểm lưới,
HF thấp nhất trước khi thanh lý là 0,9927):

| Luật / spoke | Nhãn | Số lần | Nợ bị trả (USD) | Thưởng mất, đã gồm phí (USD) | Phí giao thức (USD) | HF sau lần thanh lý cuối |
|---|---|---|---|---|---|---|
| V3 Core | Mẫu (luật V3 Core) | 1 | 6,917.29 | 345.86 | 34.59 | 1.1139 |
| BlueChip/WETH @26170919 | Giả định | 1 | 8,073.58 | 324.56 | 32.46 | 1.1740 |
| Main/WETH @26170919 | Giả định | 1 | 9,289.89 | 467.28 | 46.73 | 1.2400 |

Đợt 01–02/2026 (lần đầu ở block 24,365,203, +46:55; HF thấp nhất 0,9929 với V3 và Main, 0,9899 với BlueChip):

| Luật / spoke | Nhãn | Số lần | Nợ bị trả (USD) | Thưởng mất, đã gồm phí (USD) | Phí giao thức (USD) | HF sau lần thanh lý cuối |
|---|---|---|---|---|---|---|
| V3 Core | Mẫu (luật V3 Core) | 2 | 10,375.43 | 518.77 | 51.88 | 1.1240 |
| BlueChip/WETH @26170919 | Giả định | 2 | 11,484.31 | 462.01 | 46.20 | 1.1740 |
| Main/WETH @26170919 | Giả định | 1 | 9,278.74 | 465.79 | 46.58 | 1.2400 |

Dòng "Sample/Main" (luật spoke gốc của vị thế mẫu) trùng từng con số với dòng Main/WETH nên không lặp lại ở đây;
bản đầy đủ nằm trong `data/stress_archetypes.json`.

### 4.2 Các vị thế mẫu không bị thanh lý

Ở mọi luật và mọi spoke chạy được, các vị thế dưới đây không bị thanh lý lần nào (0 lần, nợ bị trả 0, thưởng mất 0);
HF thấp nhất trong cửa sổ là con số duy nhất cho mọi dòng của vị thế đó:

| Vị thế | HF ban đầu | HF thấp nhất, đợt 10/2025 | HF thấp nhất, đợt 01–02/2026 |
|---|---|---|---|
| 10 WETH / USDC | 1,5 | 1.1449 | 1.0115 |
| 10 WETH / USDC | 2,0 | 1.5264 | 1.3486 |
| 100 wstETH / WETH | 1,2 | 1.2000 | 1.2000 |
| 1 WBTC / USDC | 1,5 | 1.2962 | 1.1157 |

Riêng cột "Giả định" của wstETH / WETH: spoke Main/WETH không áp dụng được cho vị thế này, vì thưởng tối đa
10555 bps nhân hệ số thế chấp 9550 bps ra 1,0080, vượt 100% (V4 không cho phép cấu hình đó). Dòng này được báo là
"không áp dụng được", không bị bỏ.

## 5. Phát hiện chính (chỉ những gì số liệu cho thấy)

1. **Ngưỡng HF ban đầu quyết định có bị thanh lý hay không.** Trong 5 vị thế mẫu và 2 kịch bản, chỉ vị thế ETH/USDC
   HF 1,2 bị thanh lý (ở cả hai đợt). Vị thế cùng cặp ở HF 1,5 xuống HF 1,0115 trong đợt 01–02/2026, tức là sát ngưỡng
   nhưng không bị thanh lý trên lưới giá 25 block này.
2. **Cặp tương quan gần như không đổi HF.** wstETH / WETH ở HF 1,2 giữ HF thấp nhất 1,2000 ở cả hai đợt (với đường giá
   này, tỉ lệ wstETH/WETH hầu như không đổi); vì vậy nó không bị thanh lý. Kết quả này dựa trên việc oracle V4 đi
   cùng tỉ lệ với oracle V3 (xem giả định).
3. **Cùng một điểm bị chạm ngưỡng, nhưng mức xử lý khác nhau.** Ở vị thế bị thanh lý, mọi luật bị chạm ở cùng block.
   Khác biệt nằm ở sau đó: V3 trả 50% nợ tối đa mỗi lần (HF sau đó 1,1139 ở 10/2025), còn V4 trả đủ để đưa HF về
   target của spoke (1,1740 ở BlueChip, 1,2400 ở Main). Vì vậy số nợ bị trả không so sánh trực tiếp được giữa các cột.
4. **Dấu của "thưởng mất" đổi theo spoke và theo đợt.** Ở đợt 10/2025: BlueChip (324.56) thấp hơn V3 (345.86), Main
   (467.28) cao hơn V3. Ở đợt 01–02/2026: V3 (518.77) cao hơn cả BlueChip (462.01) và Main (465.79). Số lần thanh lý
   cũng khác (V3 và BlueChip 2 lần, Main 1 lần). Không có luật nào luôn nằm trên hoặc luôn nằm dưới ở mọi thước đo.
5. **Phí giao thức** chiếm 10,0% thưởng mất ở mọi dòng của bảng 4.1 (ví dụ 46.73 / 467.28); phần này không đi vào
   tay liquidator.

Số mẫu rất nhỏ (5 vị thế dựng tay, 2 đợt). Đây là minh họa cho cách đọc kết quả, không phải thống kê về người vay thật.
Các bảng giữ nguyên định dạng số của script (dấu chấm thập phân).

## 6. Giả định và giới hạn

1. **Người vay không phản ứng**: không nạp thêm, không trả bớt, không đóng vị thế trong cả đợt sập.
2. **Không tính lãi** trong cửa sổ.
3. **Giá cuối block, lưới thưa**: thanh lý xảy ra ở điểm lưới đầu tiên có HF < 1 theo giá cuối block (khoảng 5 phút một
   điểm). Biến động trong một block hoặc giữa hai điểm không thấy; vị thế sát ngưỡng (như HF 1,0115 ở trên) có thể
   khác trong thực tế.
4. **Liquidator** luôn yêu cầu số tiền tối đa (`uint256.max`) và chọn cặp tài sản lớn nhất. Cách này khớp 65/235 ca
   thật, tức là không phải cách liquidator nào cũng làm. Tối đa 20 lần thanh lý mỗi điểm lưới.
5. **Lặp lại hình dạng giá**, không lặp lại giá tuyệt đối; tài sản không có đường giá giữ nguyên giá (ở bài này
   mọi tài sản đều có đường giá, 0,00% thiếu).
6. **Cột "Giả định" dùng tham số ghim tại block 26,170,919 của cặp WETH/wstETH** (thưởng tối đa, phí, target HF,
   hệ số thưởng) và áp cho **mọi** tài sản thế chấp của vị thế, kể cả WBTC; hệ số thế chấp giữ của chính vị thế.
   Tham số thật của từng tài sản ở từng spoke có thể khác, và governance có thể đổi tham số sau block đó.
7. **Không tính** cap cung/vay, thanh khoản, gas, SVR.
8. **Oracle V4 đi cùng tỉ lệ với oracle V3 Core**. Sự cố oracle riêng (như CAPO) có thể làm hai bên lệch nhau.
9. **Dạng V3 chỉ có cho ETH/USDC** (ngưỡng thanh lý 83% và thưởng 5% của WETH ở V3 Core đã kiểm chứng; phí giao thức 10% là giả định của mẫu);
   wstETH/WETH (eMode) và WBTC/USDC
   chưa có tham số V3 đã kiểm chứng trong dự án nên không chạy ở V3, thay vì đoán.
10. **Vị thế mẫu dựng tay** với giá minh họa (WETH 2.000 USD, wstETH 2.400 USD, WBTC 100.000 USD); chỉ tỉ lệ giá
    của đường giá thật được dùng. Premium/risk premium của V4 không có trong mẫu.
11. **Độ tin cậy**: engine khớp wei với thanh lý thật (V3 200/200, V4 235/235), nhưng toàn bộ kịch bản "chạy lại
    hình dạng giá lên vị thế hiện tại" chưa được back-test với các ví thật trong hai đợt sập.

## 7. Miễn trừ

Đây là thông tin giáo dục và nghiên cứu, không phải tư vấn đầu tư, tài chính hay giao dịch. Kết quả là mô phỏng dựa
trên giả định ở mục 6, không dự báo giá và không đảm bảo điều gì về vị thế thật của bất kỳ ai.

## 8. Ba câu hỏi mở cho cộng đồng

1. Những vị thế nào (cặp tài sản, HF ban đầu) là phổ biến nhất mà bạn thấy ở người vay thật, để bổ sung vào bộ mẫu?
2. Thước đo nào bạn muốn thấy bên cạnh số lần thanh lý, nợ bị trả và thưởng mất (ví dụ HF sau thanh lý, tổng chi phí
   so với tiền nạp thêm để tránh thanh lý)?
3. Bạn có muốn tự chạy vị thế của mình qua các đợt sập này không, và bạn cần điều gì để tin kết quả (đối chiếu on-chain,
   mã nguồn mở, so sánh với thanh lý thật)?

---

## English summary (for the Aave forum / X)

We replayed the *shape* of two real crashes (Oct 2025 and Jan–Feb 2026, Aave V3 Core oracle prices on a 25-block grid,
ratios applied to today's prices) on five hand-built, common positions: ETH/USDC at HF 1.2, 1.5 and 2.0, wstETH/WETH
at 1.2, and WBTC/USDC at 1.5. Each was run under V3 liquidation rules (ETH/USDC only) and under the pinned V4 spoke
parameters (block 26,170,919; labelled as an assumption). Only ETH/USDC at HF 1.2 was liquidated, in both crashes.
Once triggered, outcomes differ by rule: V3 repays at most 50% per call, V4 repays enough to reach the spoke's target
HF (1.174 BlueChip, 1.24 Main). The bonus lost vs V3 changes sign by spoke and by crash, so we draw no better/worse
conclusion. Assumptions: no borrower reaction, no interest, end-of-block prices, max-ask liquidator on the largest pair,
no caps/liquidity/gas/SVR, V4 oracle moves with V3. Educational, not investment advice. We would like feedback on
which positions and metrics matter to you.
