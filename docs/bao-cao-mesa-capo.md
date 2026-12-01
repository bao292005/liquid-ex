# BÁO CÁO BÀI TẬP LỚN – TIỀN SỐ VÀ CÔNG NGHỆ BLOCKCHAIN

**HỌC VIỆN CÔNG NGHỆ BƯU CHÍNH VIỄN THÔNG – KHOA TÀI CHÍNH KẾ TOÁN 1**

**ĐỀ TÀI: MÔ PHỎNG ĐA TÁC NHÂN VỤ THANH LÝ OAN DO ORACLE CAPO (10/03/2026) TRÊN AAVE V3 BẰNG MESA:
THIỆT HẠI CỦA NGƯỜI VAY VÀ ĐỘ NHẠY THEO ĐỘ LỆCH ORACLE, CLOSE FACTOR**

| | |
|---|---|
| Giảng viên | TS. Lâm Đức Dương |
| Lớp | 02 |
| Nhóm | 04 |
| Thành viên | Lê Thị Lan Anh – B23DCTC004 · Nguyễn Quốc Bảo – B23DCTC014 · Nguyễn Thị Thủy Tiên – B23DCTC100 |

Hà Nội – 12/2026

> Mã nguồn: thư mục `mesa_capo/` trong kho https://github.com/bao292005/liquid-ex. Mọi con số trong báo cáo chạy lại
> được bằng các lệnh ở mục 3.1. Báo cáo mang tính học thuật, không phải tư vấn đầu tư.

---

## DANH MỤC TỪ VIẾT TẮT

| STT | Từ viết tắt | Tên tiếng Anh | Ý nghĩa tiếng Việt |
|---|---|---|---|
| 1 | ABM | Agent-Based Modeling | Mô hình hóa dựa trên tác nhân |
| 2 | AI | Artificial Intelligence | Trí tuệ nhân tạo |
| 3 | CAPO | Correlated-Assets Price Oracle | Oracle giá cho tài sản tương quan, có trần tốc độ tăng tỷ giá |
| 4 | CF | Close Factor | Hệ số giới hạn thanh lý (tối đa % nợ được trả mỗi lần) |
| 5 | DeFi | Decentralized Finance | Tài chính phi tập trung |
| 6 | E-Mode | Efficiency Mode | Chế độ hiệu quả vốn cho tài sản tương quan |
| 7 | ETH | Ether | Đồng tiền gốc của Ethereum |
| 8 | HF | Health Factor | Hệ số an toàn của vị thế vay |
| 9 | LB | Liquidation Bonus | Phần thưởng thanh lý |
| 10 | LST | Liquid Staking Token | Token staking thanh khoản |
| 11 | LT | Liquidation Threshold | Ngưỡng thanh lý |
| 12 | RQ | Research Question | Câu hỏi nghiên cứu |
| 13 | USD | United States Dollar | Đô la Mỹ |
| 14 | WETH | Wrapped Ether | ETH dạng token ERC-20 |
| 15 | wstETH | Wrapped staked Ether | stETH (Lido) dạng gói, tỷ giá tăng dần theo thưởng staking |

---

## CHƯƠNG 1. GIỚI THIỆU VÀ MÔ TẢ BÀI TOÁN

### 1.1. Bối cảnh và lý do chọn đề tài

Aave là giao thức cho vay phi tập trung lớn nhất trên Ethereum. Người dùng gửi tài sản thế chấp để vay tài sản khác; khi
thế chấp không còn đủ bảo đảm khoản vay, bất kỳ ai cũng được thanh lý vị thế và nhận một khoản thưởng. Quyết định "vị thế
nào bị thanh lý" phụ thuộc hoàn toàn vào **giá do oracle cung cấp**. Nếu oracle báo sai, người vay đang an toàn vẫn có thể
bị thanh lý – gọi là **thanh lý oan**.

Ngày 10/03/2026, oracle của Aave V3 báo giá wstETH **thấp hơn giá thật 2,84%**, dẫn tới **22 vụ thanh lý oan**, tổng nợ bị
trả **21,01 triệu USD**. Đây là một sự cố có đủ dữ liệu trên chain để mô phỏng và đối chiếu.

Nhóm chọn đề tài mô phỏng đa tác nhân bằng thư viện **Mesa** để: (1) tái hiện sự cố; (2) đo thiệt hại thật của người vay;
(3) trả lời các câu hỏi "nếu… thì…" – oracle lệch nhiều hay ít hơn, hoặc Aave dùng luật thanh lý khác, thì thiệt hại thay
đổi thế nào.

### 1.2. Cơ chế cho vay, thanh lý trên Aave V3 và oracle CAPO

#### 1.2.1. Thế chấp, Health Factor và E-Mode

Mức an toàn của vị thế đo bằng Health Factor:

HF = Σ(giá trị thế chấp × LT) / tổng nợ

Giá trị thế chấp và nợ tính theo giá oracle. HF < 1 thì vị thế được phép bị thanh lý. Với các tài sản cùng "họ" ETH như
wstETH và WETH, chế độ **E-Mode** cho LT cao (95%) và thưởng thanh lý thấp (1%) vì giá của chúng đi cùng nhau.

#### 1.2.2. Luật thanh lý: close factor và bonus

Người thanh lý (thường là bot) trả một phần nợ thay người vay và nhận lại tài sản thế chấp trị giá **nợ trả × (1 + bonus)**.
Phần chênh là **bonus** – tiền công cho người thanh lý, do người vay trả. Ví dụ bonus 1%: bot trả 100 USD nợ, lấy về thế chấp
trị giá 101 USD.

Lượng nợ tối đa được trả mỗi lần do **close factor** quy định: mặc định **50%**; **100%** khi HF ≤ 0,95 hoặc vị thế nhỏ
(dưới 2.000 USD).

#### 1.2.3. Oracle CAPO và giá wstETH

wstETH là token staking: **giá wstETH = tỷ giá (1 wstETH đổi bao nhiêu ETH) × giá ETH**. Tỷ giá tăng dần nhờ thưởng staking.
Để chống việc bơm tỷ giá lên đột ngột rồi vay quá mức, Aave dùng **CAPO** – bộ chặn đặt **trần cho tốc độ tăng của tỷ giá**.
Nếu trần sai, oracle sẽ báo giá **thấp hơn thật**.

### 1.3. Sự cố oracle CAPO ngày 10/03/2026

- Tỷ giá oracle dùng **1,19395**, trong khi tỷ giá thật đọc từ hợp đồng token (`getStETHByWstETH`) là **1,22885** → oracle
  thấp hơn thật **2,84%**.
- Độ lệch đo được trong khoảng block 24.626.631 → 24.627.823, hồi lại trước block 24.628.121 (điểm bắt đầu lệch chính xác
  chưa xác định).
- 22 vụ thanh lý xảy ra trong 8 block 24.626.860 → 24.626.867, tất cả thế chấp wstETH, nợ WETH.
- Cả 22 vị thế có HF theo giá oracle 0,973–0,9995 (bị coi là thanh lý được) nhưng HF theo giá thật 1,002–1,029 (an toàn).
- Nợ bị trả 21,01 triệu USD; thưởng thanh lý người vay mất 210.145 USD.

Nguyên nhân kỹ thuật cụ thể khiến tỷ giá bị chặn sai nằm ngoài phạm vi đề tài.

### 1.4. Bài toán thanh lý oan

#### 1.4.1. Khái niệm

**Thanh lý oan** là vụ thanh lý mà HF theo giá oracle < 1 nhưng HF theo giá thật ≥ 1:

HF_oracle < 1 ≤ HF_thật

Khác với **thanh lý quá mức** – bị thanh lý nhiều hơn mức cần khi đáng bị thanh lý.

Khi giá oracle = giá thật × (1 + ε) (ε < 0 là oracle thấp hơn thật) thì HF_oracle = HF_thật × (1 + ε). Mọi vị thế có
HF_thật < 1/(1 + ε) đều trở thành "thanh lý được". Với ε = −2,84%, ngưỡng là HF_thật < 1,029.

#### 1.4.2. Tác động tới người vay, bot thanh lý và giao thức

- **Người vay:** mất tiền thưởng thanh lý, và mất thêm vì tài sản bị lấy theo giá oracle rẻ hơn thật.
- **Bot thanh lý:** thu về tài sản trị giá cao hơn số nợ đã trả. Phần người vay mất chính là lợi nhuận gộp của bot (bot còn
  trả phí gas, phí ưu tiên và chịu trượt giá khi bán – đề tài không mô hình hóa các khoản này).
- **Giao thức:** không mất tiền trực tiếp nhưng ảnh hưởng uy tín.

### 1.5. Mục tiêu và câu hỏi nghiên cứu

**Mục tiêu:** xây dựng mô hình đa tác nhân bằng Mesa tái hiện sự cố thanh lý oan do oracle CAPO, đo thiệt hại thật của
người vay và phân tích độ nhạy theo độ lệch oracle và close factor.

**Câu hỏi nghiên cứu:**
- **RQ1.** Mô hình đa tác nhân có tái hiện được sự cố (số vụ, quy mô, thời điểm) không?
- **RQ2.** Oracle lệch bao nhiêu thì thiệt hại của người vay thế nào?
- **RQ3.** Close factor ảnh hưởng thế nào tới thiệt hại do thanh lý oan?

### 1.6. Đối tượng và phạm vi nghiên cứu

- **Đối tượng:** 22 vụ thanh lý oan trên Aave V3 Core (Ethereum) ngày 10/03/2026.
- **Phạm vi:** một sự cố, một tài sản thế chấp (wstETH), một thị trường (Aave V3 Core); các thị trường Aave khác chưa quét.
- Mô phỏng ngoài chuỗi bằng Python/Mesa, tính bằng số thực; không triển khai hợp đồng thông minh.

---

## CHƯƠNG 2. PHƯƠNG PHÁP VÀ THIẾT KẾ MÔ HÌNH

### 2.1. Cơ sở lý thuyết

#### 2.1.1. Mô hình hóa dựa trên tác nhân (ABM) và thư viện Mesa

ABM mô tả hệ thống bằng nhiều tác nhân (agent), mỗi tác nhân hành động theo luật riêng qua từng bước thời gian; kết quả
tổng thể (số vụ thanh lý, thiệt hại) hình thành từ hoạt động và tương tác của các tác nhân.

Nhóm dùng **Mesa 3.x** (Python), theo cấu trúc của bộ ví dụ MesaBasic:
- `mesa.Agent`: lớp tác nhân, có hàm `step()` mô tả việc tác nhân làm trong một bước;
- `mesa.Model`: lớp mô hình, tạo các tác nhân và điều phối từng bước;
- `agents.shuffle_do("step")`: gọi `step()` của các tác nhân theo thứ tự ngẫu nhiên;
- `DataCollector`: ghi dữ liệu của mô hình và từng tác nhân sau mỗi bước;
- bộ sinh số ngẫu nhiên có **seed** cố định để chạy lại ra đúng kết quả.

#### 2.1.2. Phân tích độ nhạy theo một yếu tố

Giữ nguyên toàn bộ mô hình, chỉ thay đổi **một** tham số và quan sát đầu ra thay đổi thế nào. Đề tài áp dụng cho hai tham
số: độ lệch oracle ε và close factor. Mỗi mức tham số chạy với 5 seed để kiểm tra kết quả không phụ thuộc may rủi.

#### 2.1.3. Đo thiệt hại: thưởng thanh lý và thiệt hại thật

- **Thưởng thanh lý** (theo giá oracle) = nợ trả × bonus. Đây là con số có sẵn trong dữ liệu gốc.
- **Thiệt hại thật** = giá trị thật của tài sản thế chấp bị lấy (định giá theo tỷ giá thật 1,22885) − nợ được trả.

Với ε = −2,84% và bonus 1%: mỗi 100 USD nợ trả, người vay mất 1 USD bonus và thêm khoảng 2,95 USD vì tài sản bị lấy theo
giá rẻ hơn thật, tổng ≈ 3,95 USD. Giả định: giá trị thật của wstETH bằng tỷ giá trong hợp đồng token (chưa kiểm giá thị
trường đúng ngày).

### 2.2. Dữ liệu và điều kiện ban đầu

#### 2.2.1. Dữ liệu đầu vào (22 vụ thật)

File `data/capo_mar2026.json` gồm 22 vụ thanh lý đã xác minh trên chain (Aave V3 Core). Mỗi vụ có: mã giao dịch, địa chỉ
người vay, block, tài sản thế chấp/nợ, HF theo giá oracle, HF theo tỷ giá thật, độ lệch oracle (−285 bps), nợ trả, thế chấp
bị lấy, thưởng thanh lý. Dữ liệu này được tạo trước đó bằng công cụ phát hiện của kho mã (so giá oracle với tỷ giá thật của
token); đề tài dùng nó làm đầu vào, không xây dựng lại bộ phát hiện.

#### 2.2.2. Dựng lại vị thế vay từ dữ liệu

Hàm `dung_lai_vi_the()` biến mỗi vụ thành một vị thế trước khi bị thanh lý:
1. Bonus = thưởng / nợ trả: 1% → E-Mode (LT 95%), 6% → thường (LT 81%). Kết quả: 19 vị thế E-Mode, 3 vị thế thường.
2. Nợ ban đầu D: nếu nợ trả ≥ 2.000 USD thì close factor 50% nên D = 2 × nợ trả; ngược lại D = nợ trả.
3. Thế chấp theo giá oracle C = HF_oracle × D / LT; đổi sang số wstETH theo giá thật C / (1 + ε).

Sai số: HF_oracle khớp tuyệt đối với dữ liệu; HF_thật lệch tối đa khoảng 0,03%. **Lưu ý:** vì vị thế được dựng ngược từ
chính 22 vụ thật, việc mô hình khớp tổng số vụ và tổng nợ trả là **kiểm tra nhất quán**, chưa phải kiểm chứng độc lập.

#### 2.2.3. Giả định của mô hình

- Toàn bộ thế chấp của mỗi vị thế là wstETH, toàn bộ nợ là WETH (khớp tỷ lệ HF_thật/HF_oracle = 1,0292 ở cả 22 vụ).
- Giá ETH cố định 2.062,71 USD; biến động giá ETH không làm đổi HF vì thế chấp và nợ cùng tính theo ETH.
- Người vay thụ động (không nạp thêm, không trả bớt) trong thời gian mô phỏng.
- Bot không tính phí gas, phí ưu tiên, trượt giá; việc bán tài sản thanh lý không làm oracle thay đổi.
- Tính bằng số thực, không khớp tới đơn vị nhỏ nhất (wei) như hợp đồng.

### 2.3. Các tham số

| Tham số | Giá trị | Nguồn |
|---|---|---|
| Tỷ giá thật wstETH/stETH | 1,22885 | hợp đồng token (`getStETHByWstETH`) |
| Tỷ giá oracle trong sự cố | 1,19395 → ε = −2,84% | oracle Aave |
| Giá ETH | 2.062,71 USD | suy từ vụ thanh lý thật đầu tiên |
| E-Mode: LT / bonus | 95% / 1% | đọc từ chain |
| Ngoài E-Mode: LT / bonus | 81% / 6% | LT theo tài liệu Aave (chưa đối chiếu chain), bonus khớp dữ liệu |
| Close factor | 50%; 100% khi HF ≤ 0,95 | luật Aave V3 |
| Ngưỡng vị thế nhỏ | 2.000 USD | luật Aave V3 |
| Số Borrower | 22 | dựng từ dữ liệu |
| Số Liquidator / sức xử lý | 3 bot / tối đa 6 vị thế mỗi block | giả định |
| Bước thời gian | 1 bước = 1 block | thiết kế |
| Số block mô phỏng | 8 (24.626.860 → 24.626.867) | khoảng có thanh lý thật |
| Seed | 0–4 | kiểm tra ổn định |

### 2.4. Thiết kế mô hình Mesa

#### 2.4.1. Oracle

Đối tượng thường (không phải tác nhân), giống `CPMMPool` trong ví dụ MesaBasic. Trả giá wstETH tính theo ETH tại block hiện
tại: **tỷ giá thật × (1 + ε)** trong cửa sổ sự cố, **tỷ giá thật** ngoài cửa sổ.

#### 2.4.2. Borrower

Tác nhân `mesa.Agent`, thụ động (không có hành động riêng). Giữ: lượng thế chấp, lượng nợ, LT, bonus. Tính:
- `hf_oracle` = thế chấp × giá oracle × LT / nợ;
- `hf_true` = thế chấp × tỷ giá thật × LT / nợ.

Ghi lại: đã bị thanh lý chưa, có bị oan không, thưởng thanh lý đã mất.

#### 2.4.3. Liquidator

Tác nhân `mesa.Agent`, mỗi block (`step()`):
1. tìm các Borrower có HF_oracle < 1;
2. xáo trộn danh sách, xét tối đa 6 vị thế;
3. với mỗi vị thế, kiểm tra lại HF_oracle < 1 (bot khác có thể vừa thanh lý) rồi thanh lý.

Luật thanh lý (`CapoModel.thanh_ly`): chọn close factor (50%, hoặc 100% nếu HF ≤ 0,95 hoặc vị thế < 2.000 USD); nợ trả =
nợ × close factor; thế chấp bị lấy = nợ trả × (1 + bonus) / giá oracle (nếu vượt số thế chấp còn lại thì lấy hết); cập
nhật số dư; đánh dấu **oan** nếu HF_thật tại thời điểm đó ≥ 1.

#### 2.4.4. CapoModel: một bước = một block

`mesa.Model` tạo Oracle, 22 Borrower, 3 Liquidator và DataCollector. Mỗi lần gọi `step()`:
1. Oracle chuyển sang block mới;
2. 3 Liquidator chạy `step()` theo thứ tự ngẫu nhiên (`agents_by_type[Liquidator].shuffle_do("step")`);
3. DataCollector ghi một dòng số liệu.

Hàm `chay(eps, seed, so_block)` tạo mô hình và gọi `step()` đủ số block.

#### 2.4.5. DataCollector và các biến đầu ra

| Biến | Cấp | Ý nghĩa |
|---|---|---|
| `so_vu`, `so_vu_oan` | mô hình | số vụ thanh lý, số vụ oan (cộng dồn) |
| `no_tra_usd` | mô hình | nợ bị trả (USD) |
| `bonus_mat_usd` | mô hình | thưởng thanh lý người vay mất (USD) |
| `so_hf_oracle_lt1` | mô hình | số vị thế còn HF_oracle < 1 |
| `hf_oracle`, `hf_true`, `bi_thanh_ly`, `bi_oan`, `bonus_mat` | từng Borrower | trạng thái từng vị thế |

Thiệt hại thật được tính sau khi chạy bằng hàm `mat_that()` (công thức 2.1.3).

### 2.5. Thiết kế thực nghiệm

#### 2.5.1. Kịch bản cơ sở (tái hiện sự cố)

ε = −2,84%, close factor 50%, 3 bot, 8 block, seed 1. File `capo_mesa.py`. So sánh với dữ liệu thật: tổng số vụ, nợ trả,
thưởng thanh lý, và phân bố theo từng block.

#### 2.5.2. Quét độ lệch oracle

ε ∈ {0; −0,5%; −1%; −2%; −2,84%; −4%; −6%}, close factor 50%, mỗi mức 5 seed (35 lần chạy). File `capo_sweep.py`.

#### 2.5.3. Quét close factor

Close factor ∈ {5%; 10%; 20%; 25%; 30%; 40%; 50%; 75%; 100%}, chạy ở hai mức độ lệch: ε = −2,84% (sự cố) và ε = −4%; mỗi
mức 5 seed (90 lần chạy). Luật "100% khi HF ≤ 0,95 hoặc vị thế < 2.000 USD" giữ nguyên. File `capo_closefactor.py`.
Thí nghiệm close factor linh hoạt (mục 4.2) dùng file riêng `capo_closefactor_linhhoat.py`.

#### 2.5.4. Kiểm tra ổn định (5 seed) và kiểm thử tự động

- Mỗi mức tham số chạy 5 seed; kết quả được đánh dấu "ổn định" nếu cả 5 seed cho cùng kết quả.
- 5 kiểm thử tự động (`tests/test_mesa_capo.py`): dựng lại đúng HF của 22 vị thế; ε = 0 → 0 vụ oan; ε = −2,84% → 22 vụ
  oan; cùng seed → cùng kết quả; close factor linh hoạt (quy tắc A) đưa HF về đúng mục tiêu.

---

## CHƯƠNG 3. KẾT QUẢ VÀ THẢO LUẬN

### 3.1. Cài đặt và cách chạy

Môi trường: Python 3.12, quản lý bằng `uv`; Mesa 3.5.4, pandas, matplotlib, numpy (nhóm tuỳ chọn `mesa` trong
`pyproject.toml`, hoặc `mesa_capo/requirements.txt`).

```bash
uv sync --extra dev --extra mesa
uv run python mesa_capo/capo_mesa.py          # kịch bản cơ sở   → capo_mesa.png
uv run python mesa_capo/capo_sweep.py         # quét độ lệch      → capo_sweep.png
uv run python mesa_capo/capo_closefactor.py   # quét close factor → capo_closefactor.png
uv run python mesa_capo/capo_closefactor_linhhoat.py  # close factor linh hoạt → capo_closefactor_linhhoat.png
uv run pytest tests/test_mesa_capo.py -q      # 5 kiểm thử
```

Tổ chức mã theo phong cách MesaBasic: mỗi file là một ví dụ tự chạy, có docstring nêu mục tiêu – tác nhân – cách chạy, chú
thích tiếng Việt. `capo_mesa.py` định nghĩa mô hình; các file thí nghiệm `import` lại mô hình đó nên mọi thí nghiệm dùng chung một
luật. Hướng dẫn đọc mã cho thành viên: `mesa_capo/HUONG-DAN-DOC-CODE.md`.

### 3.2. Kết quả tái hiện sự cố

#### 3.2.1. So sánh tổng thể với thực tế

Bảng 3.1. Kịch bản cơ sở so với thực tế

| Chỉ số | Mô hình | Thực tế |
|---|---|---|
| Số vụ thanh lý oan | 22 | 22 |
| Nợ bị trả | 21.014.052 USD | 21.014.052 USD |
| Thưởng thanh lý người vay mất | 210.145 USD | 210.145 USD |

Mô hình ra đúng các con số tổng. Như đã nêu ở 2.2.2, đây là **kiểm tra nhất quán**: nó cho thấy luật thanh lý trong mô hình
tính đúng, chưa phải bằng chứng mô hình dự đoán đúng.

**[Chèn Hình 3.1: `mesa_capo/capo_mesa.png` – (trái) HF theo giá thật so với HF theo giá oracle của 22 vụ, vẽ từ dữ liệu
on-chain; (phải) nợ bị trả cộng dồn theo block, mô hình so với thực tế]**

#### 3.2.2. Diễn biến theo từng block

Bảng 3.2. Phân bố theo block

| Block | Mô hình: số vụ / nợ trả | Thực tế: số vụ / nợ trả |
|---|---|---|
| 24.626.860 | 18 / 18,20 tr USD | 1 / 13,00 tr USD |
| 24.626.861 | 4 / 2,82 tr USD | 15 / 8,01 tr USD |
| 24.626.862 – 864 | 0 | 0 |
| 24.626.865 – 867 | 0 | 6 / ≈ 0 USD |

Diễn biến trong mô hình (seed 1): ở block đầu, 3 bot mỗi bot thanh lý 6 vị thế (giới hạn 3 × 6 = 18 vụ/block), còn 4 vị thế
phải chờ sang block sau. Sau khi bị thanh lý, HF theo oracle của mọi vị thế đều lên trên 1 nên từ block thứ ba không còn vụ
nào.

- **Về tiền:** cả mô hình và thực tế đều dồn gần như toàn bộ nợ bị trả vào 2 block đầu.
- **Về số vụ:** chưa khớp. Thực tế block đầu chỉ có 1 vụ (vị thế lớn nhất, 13,0 tr USD) và 6 vụ rất nhỏ rải tới block
  24.626.867; mô hình chọn vị thế ngẫu nhiên nên dồn 18 vụ vào block đầu. Nguyên nhân khả dĩ (chưa kiểm): bot thật ưu tiên
  vị thế lớn, có độ trễ và cạnh tranh nhau.

#### 3.2.3. Thiệt hại thật và mức độ tập trung

- Thưởng thanh lý: **210.145 USD**. **Thiệt hại thật: 830.544 USD ≈ 3,95% nợ bị trả – gấp khoảng 4 lần.** Phần chênh khoảng
  620 nghìn USD là do tài sản của người vay bị lấy theo giá oracle rẻ hơn thật 2,84%.
- Thiệt hại **rất tập trung**: 17/22 vụ có nợ trả dưới 2.000 USD; một vị thế chiếm **61,9%** tổng nợ bị trả (13,0 tr USD).
  "22 vụ" chủ yếu là chuyện của vài vị thế lớn.

### 3.3. Kết quả quét độ lệch oracle

Bảng 3.3. Quét độ lệch oracle (close factor 50%, 8 block, 5 seed)

| Oracle thấp hơn giá thật | Ví bị oan | Vụ oan | Nợ bị trả (USD) | Thưởng thanh lý (USD) | Thiệt hại thật (USD) |
|---|---|---|---|---|---|
| 0% | 0 | 0 | 0 | 0 | 0 |
| 0,5% | 2 | 2 | 114 | 6 | 6 |
| 1% | 4 | 4 | 194 | 6 | 9 |
| 2% | 8 | 8 | 2.820.560 | 28.210 | 86.348 |
| **2,84% (sự cố)** | **22** | **22** | **21.014.052** | **210.145** | **830.544** |
| 4% | 22 | 23 | 22.423.289 | 224.238 | 1.167.885 |
| 6% | 22 | 37 | 40.016.001 | 400.165 | 2.979.920 |

**[Chèn Hình 3.2: `mesa_capo/capo_sweep.png` – độ lệch oracle → số ví bị oan; độ lệch oracle → thiệt hại thật và thưởng
thanh lý]**

- Độ lệch rất nhỏ (0,5%) đã đủ thanh lý oan vị thế mỏng nhất (HF thật 1,0017), nhưng đó là vị thế rất nhỏ nên thiệt hại
  không đáng kể. Thiệt hại tăng mạnh khi độ lệch vượt khoảng 2%, vì các vị thế lớn bắt đầu bị ảnh hưởng.
- Từ 4%, số ví dừng ở 22 **vì mô hình chỉ có 22 ví** → đường cong là **cận dưới** của thiệt hại thật.
- Thiệt hại vẫn tăng sau 4% vì HF theo oracle tụt dưới 0,95, close factor chuyển sang 100% và vị thế bị thanh lý thêm lần nữa
  (23 vụ ở 4%, 37 vụ ở 6%). Ở 6%, số vụ thay đổi theo seed (vị thế rất nhỏ bị thanh lý lặp); các con số tiền ổn định ở cả 5
  seed.

### 3.4. Kết quả quét close factor

Bảng 3.4. Quét close factor ở độ lệch của sự cố (ε = −2,84%, 8 block; cả 5 seed cho cùng kết quả)

| Close factor | Số vụ | Ví oan | Nợ bị trả (USD) | Thưởng thanh lý (USD) | Thiệt hại thật (USD) | So với CF 50% |
|---|---|---|---|---|---|---|
| 5% | 37 | 22 | 7.286.219 | 72.867 | 287.978 | 34,7% |
| 10% | 29 | 22 | 8.855.646 | 88.561 | 350.007 | 42,1% |
| 20% | 23 | 22 | 9.310.222 | 93.107 | 367.973 | 44,3% |
| 25% | 23 | 22 | 11.566.195 | 115.667 | 457.136 | 55,0% |
| 30% | 22 | 22 | 12.610.224 | 126.107 | 498.399 | 60,0% |
| 40% | 22 | 22 | 16.812.138 | 168.126 | 664.471 | 80,0% |
| **50% (luật hiện tại)** | 22 | 22 | 21.014.052 | 210.145 | **830.544** | 100% |
| 75% | 22 | 22 | 31.518.836 | 315.193 | 1.245.724 | 150,0% |
| 100% | 22 | 22 | 42.023.620 | 420.241 | 1.660.905 | 200,0% |

**[Chèn Hình 3.3: `mesa_capo/capo_closefactor.png` – close factor → thiệt hại; close factor → số vụ thanh lý]**

- Giảm close factor từ 50% xuống 10% giảm **58%** thiệt hại thật (830.544 → 350.007 USD); xuống 5% giảm 65%.
- Số ví bị oan **luôn là 22**: close factor không ngăn được thanh lý oan, chỉ giảm lượng tài sản bị lấy.
- Đường thiệt hại **không phải đường thẳng**: từ 30% đến 100%, mỗi ví chỉ bị thanh lý 1 lần nên thiệt hại tỷ lệ thuận với
  close factor; dưới 30%, một lần thanh lý không đủ đưa HF về ≥ 1 nên bot thanh lý lặp lại (23 → 37 vụ) và đường cong gãy
  bậc (ví dụ 20% và 25% cùng 23 vụ nhưng thiệt hại khác nhau rõ).
- Ở close factor 10%: 17 ví bị thanh lý 1 lần, 4 ví 2 lần, 1 ví 4 lần → 29 vụ, nhưng tổng nợ bị trả chỉ 8,86 tr USD so với
  21,01 tr USD ở 50%.

Bảng 3.5. Quét close factor ở độ lệch sâu hơn (ε = −4%, 8 block; cả 5 seed cho cùng kết quả)

| Close factor | Số vụ | Nợ bị trả (USD) | Thiệt hại thật (USD) | So với CF 50% |
|---|---|---|---|---|
| 5% | 80 | 19.972.440 | 1.040.236 | 89,1% |
| 10% | 50 | 20.504.764 | 1.067.962 | 91,4% |
| 20% | 33 | 21.087.046 | 1.098.289 | 94,0% |
| 25% | 30 | 21.061.857 | 1.096.977 | 93,9% |
| 30% | 28 | 22.262.875 | 1.159.530 | 99,3% |
| 40% | 27 | 26.896.731 | 1.400.877 | 119,9% |
| **50%** | 23 | 22.423.289 | **1.167.885** | 100% |
| 75% | 22 | 31.518.836 | 1.641.611 | 140,6% |
| 100% | 22 | 42.023.620 | 2.188.735 | 187,4% |

- Ở ε = −4%, close factor 10% **chỉ giảm 8,6%** thiệt hại (so với 58% ở ε = −2,84%). Lợi ích của close factor nhỏ phụ thuộc
  mạnh vào mức độ lệch.
- **Close factor 40% còn tệ hơn 50%** (thiệt hại 120%): với 40%, một lần thanh lý không đủ nên vị thế bị thanh lý lần hai
  trên phần nợ còn lại, tổng lượng bị lấy (≈ 40% + 60% × 40% = 64% nợ) vượt mức một lần 50%.
- Nguyên nhân (đã kiểm): ở ε = −4%, HF theo oracle của 22 vị thế là 0,962–0,988 – không vị thế nào chạm ngưỡng 0,95. Lý do
  thật nằm ở **E-Mode**: với LT 95% và bonus 1%, mỗi lần thanh lý lấy đi thế chấp bằng (1 + 1%) × nợ trả, nên phần "đóng
  góp vào HF" bị lấy đi là (1 + bonus) × LT ≈ 0,96 – rất gần 1. Do đó trả nợ chỉ cải thiện HF rất ít: muốn đưa một vị thế từ
  HF 0,97 lên 1,0 phải trả khoảng **70% nợ**. Khi oracle lệch sâu hơn, lượng nợ **cần** trả tiến gần hoặc vượt 50%, nên
  close factor nhỏ không còn "tiết kiệm" được nhiều mà chỉ chia thành nhiều lần.

### 3.5. Vùng đệm Health Factor an toàn

Vì HF_oracle = HF_thật × (1 + ε), vị thế không bị thanh lý oan khi HF_thật ≥ 1/(1 + ε).

Bảng 3.6. HF thật tối thiểu theo độ lệch oracle

| Oracle thấp hơn giá thật | 0,5% | 1% | 2% | 2,84% | 4% | 6% |
|---|---|---|---|---|---|---|
| HF thật tối thiểu | 1,005 | 1,010 | 1,020 | 1,029 | 1,042 | 1,064 |

Với sự cố CAPO: người vay giữ **HF ≥ 1,03** sẽ không bị thanh lý oan; cả 22 vị thế bị ảnh hưởng đều có HF thật 1,002–1,029.

### 3.6. Thảo luận

#### 3.6.1. Trả lời câu hỏi nghiên cứu

| Câu hỏi | Trả lời | Mức độ |
|---|---|---|
| RQ1 – Tái hiện sự cố | Khớp tổng số vụ, nợ trả, thưởng (do cách dựng); về tiền khớp thời điểm (2 block đầu); về số vụ theo block chưa khớp | Một phần |
| RQ2 – Độ lệch oracle → thiệt hại | Thiệt hại tăng mạnh khi lệch > 2%; ngưỡng gãy khi HF < 0,95; đường cong là cận dưới | Một phần |
| RQ3 – Close factor → thiệt hại | CF 10% giảm 58% thiệt hại ở ε = −2,84% nhưng chỉ 8,6% ở ε = −4%; không ngăn được vụ oan nào; close factor linh hoạt "vừa đủ" tốt hơn mọi mức cố định ở ε = −4% (mục 4.2) | Trả lời được (phía lợi) |

#### 3.6.2. Đánh đổi của close factor

| | Close factor nhỏ | Close factor lớn |
|---|---|---|
| Khi oracle báo sai (như CAPO) | Người vay mất ít hơn | Người vay mất nhiều |
| Khi giá sập thật | Thanh lý chậm → giao thức có thể gánh nợ xấu | Xử lý nhanh |
| Lợi nhuận gộp của bot | Ít hơn | Nhiều hơn |

Không có mức close factor tốt cho mọi trường hợp. Mô hình mới đo phía lợi (oracle sai); phía hại (giá sập thật) chưa mô
phỏng, nên nhóm không đề xuất đổi close factor. Muốn **không ai bị oan** cần chặn từ gốc, ví dụ tạm dừng thanh lý khi giá
oracle lệch tỷ giá thật vượt một ngưỡng nhỏ.

#### 3.6.3. Hạn chế của mô hình

- Chỉ 22 vị thế, đều là vị thế đã bị thanh lý thật: khớp tổng là kiểm tra nhất quán; đường cong độ nhạy là cận dưới. Muốn
  kiểm chứng độc lập cần nạp mọi vị thế thế chấp wstETH trước sự cố.
- Bot chọn vị thế ngẫu nhiên, không có độ trễ, phí ưu tiên hay cạnh tranh → chưa giải thích được thứ tự thanh lý thật.
- Một sự cố, một tài sản, tính bằng số thực; LT 81% của 3 vị thế ngoài E-Mode chưa đối chiếu chain.
- Thiệt hại thật giả định giá trị của wstETH bằng tỷ giá trong hợp đồng (chưa kiểm giá thị trường ngày 10/03/2026).
- Không mô hình hóa lợi nhuận ròng của bot (phí gas, phí ưu tiên, trượt giá khi bán).

### 3.7. Sử dụng AI trong quá trình làm

#### 3.7.1. Phạm vi sử dụng AI

Nhóm dùng trợ lý AI (Claude Code) để viết khung mô hình Mesa (`capo_mesa.py`), phiên bản ban đầu của hai file thí nghiệm
(`capo_sweep.py`, `capo_closefactor.py`), file thí nghiệm close factor linh hoạt (`capo_closefactor_linhhoat.py`, mục 4.2),
kiểm thử và biểu đồ. Nhóm đặt câu hỏi nghiên cứu, chọn thí nghiệm, chạy lại và đối
chiếu mọi kết quả với dữ liệu gốc trước khi đưa vào báo cáo.

#### 3.7.2. Phần chỉnh sửa do thành viên tự thực hiện (không dùng AI)

Nguyễn Quốc Bảo tự chỉnh sửa:
- `capo_sweep.py`: thống nhất độ lệch của kịch bản sự cố từ −2,85% (giá trị đã làm tròn) thành −2,84% (lấy trực tiếp từ hằng
  số `EPS_SU_CO`); bổ sung chỉ tiêu **thiệt hại thật** vào bảng kết quả và biểu đồ; mở rộng kiểm tra ổn định theo seed sang
  thiệt hại thật; vẽ lại biểu đồ với hai đường (thiệt hại thật và thưởng thanh lý).
- `capo_closefactor.py`: mở rộng lưới close factor từ 4 lên 9 mức (5% → 100%, giữ 50% làm mốc); tách phần quét thành hàm
  `quet_closefactor(positions, eps)` để chạy ở nhiều độ lệch; thêm bảng thứ hai ở ε = −4% và phần so sánh mức giảm thiệt hại
  của close factor 10% giữa hai độ lệch (Bảng 3.4, 3.5).

#### 3.7.3. Lỗi của AI được nhóm phát hiện và sửa

| Lỗi | Cách phát hiện và xử lý |
|---|---|
| AI viết "oracle lệch trong 8 block" | Đối chiếu dữ liệu: độ lệch đo được trong khoảng block 24.626.631 → 24.627.823; 8 block chỉ là khoảng có thanh lý |
| AI nói "7 ví bị thanh lý lại" khi close factor 10% | Chạy lại mô hình: 4 ví 2 lần, 1 ví 4 lần |
| Biểu đồ trái của `capo_mesa.png` dễ bị hiểu là kết quả mô phỏng | Ghi rõ đó là dữ liệu on-chain |
| Hai file dùng hai giá trị độ lệch khác nhau (−2,85% và −2,84%) | Thống nhất về −2,84% |
| AI dự đoán sai kết quả một thí nghiệm trước khi chạy | Giữ nguyên dự đoán đã ghi để minh bạch; báo cáo theo kết quả thật |
| Quy tắc close factor B (k × (1 − HF)) cho thiệt hại "thấp nhất" | Kiểm tra thêm: quy tắc không hội tụ, hết 8 block vẫn còn vị thế HF < 1 → loại khỏi so sánh (mục 4.2) |

---

## CHƯƠNG 4. KẾT LUẬN VÀ HƯỚNG PHÁT TRIỂN

### 4.1. Kết luận

1. Sự cố oracle CAPO ngày 10/03/2026 gây 22 vụ thanh lý oan trên Aave V3 Core, nợ bị trả 21,01 triệu USD.
2. Mô hình Mesa Oracle – Borrower – Liquidator tái hiện đúng quy mô sự cố và việc thiệt hại dồn vào 2 block đầu; chưa khớp
   phân bố số vụ theo block.
3. Thiệt hại thật của người vay khoảng **830 nghìn USD**, gấp khoảng 4 lần con số thưởng thanh lý 210 nghìn USD.
4. Thiệt hại tăng mạnh khi oracle lệch trên 2%. Giữ HF ≥ 1,03 đủ để tránh thanh lý oan trong sự cố này.
5. Close factor 10% giảm 58% thiệt hại ở độ lệch của sự cố nhưng chỉ 8,6% khi oracle lệch 4%, và không ngăn được vụ oan
   nào. Nguyên nhân là ở E-Mode, thanh lý cải thiện HF rất ít nên lượng nợ "cần trả" đã gần 50%.
6. Close factor linh hoạt "vừa đủ đưa HF về 1,001" giảm 63% thiệt hại ở ε = −2,84% và 12% ở ε = −4%, không có thanh lý lặp
   – tốt hơn mọi mức close factor cố định ở ε = −4%. Phía hại (vị thế sát ngưỡng sau thanh lý) chưa được đo.

### 4.2. Đóng góp của đề tài

- Định lượng lại thiệt hại của sự cố: con số thường được nêu (thưởng thanh lý) đánh giá thấp khoảng 4 lần.
- Cho thấy thiệt hại tập trung vào vài vị thế lớn và tăng phi tuyến theo độ lệch oracle.
- Phân tích close factor cho thấy đánh đổi thiết kế giữa bảo vệ người vay khi oracle sai và an toàn giao thức khi giá sập.
- Mô hình Mesa mã nguồn mở, chạy lại được, có kiểm thử và hướng dẫn đọc mã.

**Kết quả vượt mong đợi: close factor linh hoạt.**

*Ý tưởng.* Thay close factor cố định bằng close factor **linh hoạt theo từng vị thế**, rồi kiểm tra có giảm thiệt hại của vụ
CAPO hơn mức cố định không. Thí nghiệm do nhóm đề xuất; mã (`mesa_capo/capo_closefactor_linhhoat.py`) và lượt chạy do trợ lý
AI thực hiện, nhóm đối chiếu kết quả.

*Thiết kế.* Hai quy tắc, mỗi quy tắc chạy ở ε = −2,84% và ε = −4%, 5 seed, cả khi giữ và khi bỏ luật Aave "100% khi HF ≤ 0,95
hoặc vị thế < 2.000 USD":
- **Quy tắc A – HF mục tiêu** (gần ý tưởng "target health factor" của Aave V4): mỗi lần chỉ được trả lượng nợ x vừa đủ đưa HF
  theo oracle về mức T. Từ HF' = (c − x(1+b)/p)·p·LT / (d − x) = T suy ra x = (c·p·LT − T·d) / ((1+b)·LT − T).
  T ∈ {1,001; 1,01; 1,02; 1,05}.
- **Quy tắc B – theo mức tụt**: close factor = min(1, k × (1 − HF)), k ∈ {5; 10; 20}.

*Kết quả* (giữ luật 100% của Aave; bỏ luật cho kết quả gần như trùng với quy tắc A):

| Quy tắc | ε = −2,84%: số vụ / thiệt hại thật | So với 50% | ε = −4%: số vụ / thiệt hại thật | So với 50% |
|---|---|---|---|---|
| Cố định 50% (hiện tại) | 22 / 830.544 | 100% | 23 / 1.167.885 | 100% |
| Cố định 10% | 29 / 350.007 | 42,1% | 50 / 1.067.962 | 91,4% |
| Cố định 5% | 37 / 287.978 | 34,7% | 80 / 1.040.236 | 89,1% |
| **A: HF mục tiêu 1,001** | **22 / 305.683** | **36,8%** | **22 / 1.028.227** | **88,0%** |
| A: HF mục tiêu 1,01 | 22 / 547.208 | 65,9% | 22 / 1.235.050 | 105,8% |
| A: HF mục tiêu 1,02 | 22 / 731.290 | 88,0% | 22 / 1.392.684 | 119,2% |
| A: HF mục tiêu 1,05 | 22 / 1.039.450 | 125,2% | 22 / 1.656.568 | 141,8% |
| B: k = 5 / 10 / 20 | 116–125 vụ, **chưa xong** | – | 118–125 vụ, **chưa xong** | – |

**[Chèn Hình 4.1: `mesa_capo/capo_closefactor_linhhoat.png` – thiệt hại thật theo từng quy tắc ở hai mức độ lệch]**

*Nhận xét.*
- **Quy tắc A với mục tiêu 1,001** giảm **63%** thiệt hại ở ε = −2,84% (gần bằng close factor 5% cố định) nhưng **mỗi vị thế
  chỉ bị thanh lý đúng 1 lần** (22 vụ so với 37). Ở ε = −4%, quy tắc A là phương án **tốt nhất** trong mọi phương án đã thử
  (−12%), tốt hơn cả close factor 5% cố định với 80 vụ. Close factor linh hoạt vì vậy cho kết quả tốt và ổn định hơn mọi
  mức cố định khi độ lệch thay đổi.
- Mục tiêu càng cao thì càng lấy nhiều: T = 1,05 còn tệ hơn luật 50% hiện tại. Lợi ích chỉ có khi mục tiêu sát 1.
- **Quy tắc B không dùng được**: k × (1 − HF) nhỏ dần khi HF tiến tới 1 nên thanh lý lặp mãi mà không đưa được HF về ≥ 1; hết
  8 block vẫn còn 1–22 vị thế có HF < 1. Thiệt hại "thấp" của B là do bị cắt ngang, không phải nhờ quy tắc tốt.
- **Đánh đổi:** thanh lý "vừa đủ" để lại vị thế ngay sát ngưỡng (HF 1,001); nếu giá giảm tiếp, vị thế lại bị thanh lý, và
  trong lúc giá sập thật giao thức có thể gánh nợ xấu. Thí nghiệm này chỉ đo phía lợi khi oracle sai. Kết quả cũng dùng
  22 vị thế đã bị thanh lý nên là cận dưới.

### 4.3. Hướng phát triển

1. Nạp mọi vị thế thế chấp wstETH trước sự cố để kiểm chứng độc lập và có đường cong thiệt hại đầy đủ.
2. Mô hình hóa nhiều bot cạnh tranh bằng phí ưu tiên, dùng dữ liệu phí thật của 22 giao dịch, để giải thích thứ tự thanh lý
   và biết tiền của người vay chảy về bot hay về builder/validator.
3. Thêm kịch bản giá sập thật để đo phía hại của close factor nhỏ (nợ xấu).
4. Mở rộng sang các token staking khác (weETH, rETH, cbETH) và các thị trường Aave khác.
