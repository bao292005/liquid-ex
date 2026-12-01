# App "Thanh lý vừa đủ" – Aave V3 on-chain (MVP Streamlit)

File: `mesa_capo/app_thanh_ly_vua_du.py`. Bản **học tập**, chỉ **đọc** chuỗi (không gửi giao dịch).
**Không phải tư vấn đầu tư.**

## App làm gì
Nhập một ví + block → app đọc vị thế THẬT của ví trên Aave V3 Core (Ethereum) rồi:

1. **Vị thế**: Health Factor (HF) theo oracle, tổng thế chấp, tổng nợ, E-Mode.
2. **Kiểm oracle (CAPO)**: với tài sản sinh lãi (wstETH…), so giá oracle với tỷ giá thật của token
   → mức lệch, HF theo oracle, HF theo giá thật. Nếu HF oracle < 1 ≤ HF thật → cảnh báo **thanh lý OAN**.
3. **So sánh 2 cách thanh lý** (1 lần gọi `liquidationCall`):
   - **Luật hiện tại**: close factor 50% (100% nếu HF ≤ 0,95 hoặc vị thế < 2.000 USD).
   - **Vừa đủ**: trả lượng nợ **nhỏ nhất** đưa HF về mức mục tiêu (mặc định 1,001), bỏ qua close factor.
   - Mỗi cách hiển thị: nợ bị trả, tài sản bị lấy, bonus (theo giá oracle), **thiệt hại theo giá thật**,
     HF sau thanh lý; cuối cùng là % thiệt hại giảm.

Phép tính dùng engine của repo (`liqex.engine.v3_rules`, `liqex.engine.min_necessary`) – làm tròn
giống hợp đồng Aave, **khớp tới wei** (khác mô hình Mesa dùng số thực).

## Cách chạy
```bash
cd ~/liqud-ex
uv sync --extra dev --extra mesa          # lần đầu
uv run streamlit run mesa_capo/app_thanh_ly_vua_du.py
```
Cần `ALCHEMY_RPC_URL` (RPC **archive** – đọc được block cũ) trong file `.env`. App không hiển thị URL/key.

### Hai ô block – vì sao cần tách
| Ô | Ý nghĩa | Ví dụ CAPO |
|---|---|---|
| Block trạng thái ví | số dư thế chấp/nợ **trước** khi bị thanh lý | block thanh lý − 1 |
| Block giá oracle | giá mà bot nhìn thấy khi gửi lệnh thanh lý | block thanh lý |

Trong sự cố, oracle chỉ lệch ở **block thanh lý**: nếu đọc giá ở block trước đó, oracle chưa lệch
và HF vẫn ≥ 1 (xem ví đối chứng bên dưới). Bật "Dùng block mới nhất" thì cả hai = block hiện tại.

## Ví mẫu

### Tiêu chuẩn chọn ví mẫu
1. **Là ví bị thanh lý thật** trong sự cố CAPO 10/03/2026 – lấy từ `data/capo_mar2026.json`
   (22 vụ, tất cả `wrongful = True`: HF theo oracle < 1 nhưng HF theo tỷ giá thật ≥ 1).
2. **Block chuẩn**: trạng thái = block thanh lý − 1, giá = block thanh lý.
3. **Đã kiểm chứng**: cột "luật hiện tại" của app tái hiện **số nợ bị trả thật** của vụ đó và báo
   oracle lệch −2,85% → app đọc chuỗi đúng. 21/22 ví khớp tới USD; riêng ví 1 app cho mức **tối đa**
   luật cho phép (6.327,6 WETH) còn bot thật chỉ trả 6.304,6 WETH (ít hơn 0,36% – bot tự chọn số lượng,
   calldata của bot là dạng nén nên chưa giải mã được). Chạy thử 01/12/2026.
4. **Phủ nhiều trường hợp**: ví lớn/nhỏ, HF tụt nông/sâu, có/không E-Mode, nợ WETH/cbETH,
   cộng **1 ví đối chứng** (cùng ví nhưng giá chưa lệch → không thể bị thanh lý).

### Bảng ví mẫu (HF mục tiêu 1,001)
| # | Ví | Block trạng thái | Block giá | Đặc điểm | HF oracle → thật | Nợ bị trả: hiện tại → vừa đủ | Thiệt hại thật: hiện tại → vừa đủ |
|---|---|---|---|---|---|---|---|
| 1 | `0x4f962bb0ea0785c539f8ab52a17f1f873ddc355f` | 24626859 | 24626860 | Ví lớn nhất, **mặc định của app** | 0,9944 → 1,0235 | $13,05M → $4,15M | $515,9K → $164,2K (**−68%**) |
| 2 | `0x4bacce55f0991cfc4d919f7f50edb8be028e37df` | 24626860 | 24626861 | Ví lớn thứ 2 | 0,9934 → 1,0224 | $4,58M → $1,68M | $180,8K → $66,5K (−63%) |
| 3 | `0xf82d8c60402200114e2d5a8bdc40b1ef8f8ab0de` | 24626860 | 24626861 | HF tụt **sâu** hơn → giảm ít hơn | 0,9883 → 1,0169 | $2,82M → $1,73M | $111,4K → $68,2K (−39%) |
| 4 | `0x6cc243d26eb6b79b70d94af4fd6f145b297e728b` | 24626860 | 24626861 | Ví cỡ vừa, HF tụt nông | 0,9948 → 1,0239 | $587K → $175K | $23,2K → $6,9K (−70%) |
| 5 | `0x3aac936216a43d4195791819ecc4975ba8fb6c72` | 24626860 | 24626861 | **Không E-Mode**, HF thấp nhất trong 22 vụ | 0,9732 → 1,0017 | $89 → $17 | $8 → $2 |
| 6 | `0xf07e4924115e2b786a797b2b9545472324ee5b05` | 24626864 | 24626865 | Nợ **cbETH** (không phải WETH) | 0,9918 → 1,0207 | $8 → $1 | ~$1 → ~$0 |
| 7 | `0x4f962bb0ea0785c539f8ab52a17f1f873ddc355f` | 24626859 | **24626859** | **Đối chứng**: giá chưa lệch | 1,0235 (lệch −0,01%) | không thể thanh lý | – |

Cách dùng: dán ví vào ô "Địa chỉ ví", sửa hai ô block theo bảng. Ví 5–6 rất nhỏ (vài USD) – dùng để
xem app xử lý trường hợp khác (không E-Mode, nợ khác WETH), không để so số tiền.

### Đọc kết quả thế nào
- **Ví 1 vs ví 3**: HF tụt càng sâu thì "vừa đủ" càng phải trả nhiều nợ để kéo HF về 1,001
  → mức giảm thiệt hại nhỏ hơn (68% so với 39%).
- **"Thiệt hại thật" ≈ 4× "bonus"**: bonus tính theo giá oracle (đã bị định giá thấp); thiệt hại thật
  còn gồm phần wstETH bị lấy theo giá rẻ hơn tỷ giá thật 2,85%.
- % giảm ở đây là **từng ví, 1 lần thanh lý**. Con số −63% trong báo cáo (mục 4.2) là **tổng 22 ví**
  trong mô hình Mesa → hai con số đo khác nhau, đừng ghép làm một.

## Giới hạn
- "Vừa đủ" để vị thế **sát ngưỡng** (HF 1,001): giá giảm thêm chút là bị thanh lý lại. App chỉ đo
  phía LỢI khi oracle sai, **chưa** đo rủi ro nợ xấu khi giá sập thật.
- Chỉ xét 1 cặp (thế chấp, nợ) mỗi lần – mặc định cặp lớn nhất; ví nhiều tài sản có thể cần nhiều lần gọi.
- "Giá thật" chỉ có với tài sản sinh lãi có trong danh sách kiểm của `liqex.forensics.capo`;
  tài sản khác lấy giá thật = giá oracle (thiệt hại = bonus).
- Chỉ hỗ trợ thị trường Aave V3 **Core** trên Ethereum.
