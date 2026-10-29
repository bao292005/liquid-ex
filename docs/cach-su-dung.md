# Cách sử dụng

Mọi lệnh chạy từ **thư mục gốc của repo** (`liqud-ex/`). Một số đường dẫn mặc định
(`data/v4_params.json`, thư mục cache) là đường dẫn tương đối, nên chạy từ nơi khác sẽ không tìm thấy dữ liệu.

## 1. Cài đặt

```bash
uv sync
cp .env.example .env
```

Điền `.env`:

| Biến | Bắt buộc | Ý nghĩa |
|---|---|---|
| `ALCHEMY_RPC_URL` | có | **URL đầy đủ** gồm key: `https://eth-mainnet.g.alchemy.com/v2/<KEY>`. Gói free có archive `eth_call`. |
| `FALLBACK_RPC_URL` | nên có | Mặc định mẫu là `https://eth.drpc.org`. Cần cho `getLogs` (quét thanh lý) và `debug_traceTransaction` (giá thật của giao dịch). |
| `LIQEX_DATA_DIR` | không | Nơi đặt cache và dữ liệu. Mặc định `./data`. |

Không có `FALLBACK_RPC_URL` thì trang Explain không lấy được trace, và các script quét không chạy được.

## 2. Chạy ứng dụng

Có hai giao diện dùng chung một bộ tính toán. **Giao diện React** (mục 2a) là bản mới, theo thiết kế dark mode, nối dữ liệu thật.
**Giao diện Streamlit** (mục 2b) là bản đầu tiên, vẫn giữ vì có trang Cohort (bức tranh tổng thể) mà bản React chưa có.

### 2a. Giao diện React (`web/`)

Cần Node 22 trở lên và npm (không cần pnpm).

```bash
cd web && npm install && npm run build && cd ..
uv run python -m liqex.api            # mở http://127.0.0.1:8000
```

Máy chủ này phục vụ cả API (`/api/...`) và giao diện đã build. **Không có xác thực**: chỉ chạy trên máy của bạn
(mặc định chỉ lắng nghe 127.0.0.1), vì mỗi yêu cầu đều tiêu hạn mức RPC của bạn. Có thể đổi cổng bằng `--port`; số yêu cầu
chạm blockchain cùng lúc giới hạn bằng biến `LIQEX_API_CONCURRENCY` (mặc định 6).

Khi sửa giao diện: chạy API như trên, rồi `cd web && npm run dev` (cổng 5173, tự chuyển `/api` sang cổng 8000).
Sau khi sửa code Python trong `src/liqex/`, khởi động lại API.

Các màn hình (địa chỉ nằm trong URL, nên tải lại trang hoặc gửi đường dẫn vẫn mở đúng nơi):

| Màn hình | Đường dẫn | Làm gì |
|---|---|---|
| Trang chủ | `#/` | Dán mã giao dịch (0x + 64 ký tự) hoặc địa chỉ ví (0x + 40 ký tự). Mã giao dịch có một vụ thì mở thẳng vụ đó. Có nút xem ca ví dụ thật, ba giai đoạn đã phân tích (số vụ và nợ trả lấy từ nghiên cứu) và ca sự cố oracle. |
| Tra cứu | `#/lookup?address=…&window=jan2026` | Các vụ thanh lý của một ví trong một cửa sổ (4 cửa sổ có sẵn hoặc 1 đến 7 ngày gần nhất), hoặc các vụ trong một giao dịch (`?tx=…`). Bảng hiện ngay, số liệu từng dòng (hệ số, nợ trả, thưởng, mức thanh lý thừa) đến dần; mỗi lần tính 25 vụ, bấm để tính tiếp. |
| Chi tiết vụ | `#/case?tx=…&user=…&log=…&tab=summary` | Bốn thẻ: Tóm tắt (nguyên nhân, mốc thời gian, biểu đồ hệ số 40 khối, thang "tối thiểu / thực trả / tối đa luật cho phép", có tránh được không, ba góc nhìn bên ngoài), Tài sản & dòng tiền (nhìn từ người vay, người thanh lý, giao thức, kèm đối chiếu với lệnh chuyển token thật), So sánh V3/V4 (theo từng spoke, nhiều thước đo song song, không phán "tốt hơn/kém hơn"), **Kiểm chứng** (xem bên dưới). Có khung cảnh báo khi oracle báo sai giá. |
| Hồ sơ ví | `#/wallet?address=…&window=…` | Tổng nợ đã trả, thế chấp bị lấy, thưởng mất, thưởng thừa; biểu đồ hệ số lúc bị thanh lý; bảng các vụ; xuất CSV. |
| Mô phỏng V4 | `#/simulate?address=…&spoke=Main` | Đọc ví ở 13 thị trường con V4, hiện hệ số, khoảng cách tới thanh lý, thanh trượt đổi giá từng tài sản, mô phỏng thanh lý và nợ xấu, nạp thêm hoặc trả bớt tối thiểu để đạt hệ số mục tiêu; xuất kịch bản ra JSON. Nút **Hỏi Copilot về kịch bản này** mang địa chỉ, spoke, các mức đổi giá sang Chat. |
| Thanh lý là gì? | `#/learn` | Giải thích cho người mới, kèm ví dụ kéo thanh trượt giá để thấy vị thế bị thanh lý thế nào. |
| Stress test | `#/stress?sample=…&scenario=oct2025` | Chạy một vị thế V4 qua đường giá thật của đợt sập 10/2025 hoặc 01–02/2026. Xem mục "Stress test và Chat" bên dưới. |
| Hỏi Copilot | `#/chat` | Hỏi bằng tiếng Việt; mỗi con số là một chip bấm được để xem nguồn. Cần LLM chạy được. |

### Stress test và Chat (Credit Copilot)

**Stress test** (`#/stress`): nhập địa chỉ ví V4 hoặc bấm **Dùng vị thế mẫu** (4 vị thế mẫu, ví dụ 10 ETH vay USDC với hệ số 1,2),
chọn kịch bản **Đợt sập 10/2025** hoặc **01–02/2026**, rồi xem: biểu đồ hệ số an toàn qua đợt sập, số lần thanh lý, thưởng mất,
hệ số thấp nhất, bảng các sự kiện thanh lý. Đọc kỹ dòng "…% giá trị vị thế không có đường giá": tài sản nào thiếu đường giá thì
giữ nguyên giá, nên kết quả chỉ đáng tin tương ứng phần còn lại; trên 20% sẽ có cảnh báo. Mọi lần chạy đều mang nhãn **giả định**
(vì là mô phỏng, không phải điều đã xảy ra với ví). Ô "So sánh với các thị trường con khác" áp tham số spoke khác lên vị thế này;
đó cũng là giả định, chỉ để so, không kết luận nơi nào tốt hơn.

**Chat** (`#/chat`): gõ câu hỏi (Enter gửi, Shift+Enter xuống dòng) hoặc bấm câu gợi ý. Copilot gọi công cụ thật (đọc chain, engine),
rồi trả lời; **mỗi con số là một chip**, bấm để xem công cụ, hợp đồng, block đã đọc. Nếu một con số không truy được về dữ liệu,
câu trả lời bị ẩn và chỉ hiện bảng số liệu kèm cảnh báo. Nút bên dưới câu trả lời mở thẳng Mô phỏng V4, Chi tiết vụ hoặc Stress test
với tham số điền sẵn. Chat chỉ dùng **câu hỏi cuối cùng** (không nhớ các lượt trước) và lịch sử không được lưu.
Nếu thấy "Copilot chưa sẵn sàng", tức là chưa cấu hình hoặc LLM chưa chạy được (xem `LLM_*` trong `.env.example`).

**Nút qua lại.** Mô phỏng V4 → "Hỏi Copilot về kịch bản này", Stress → "Hỏi Copilot về kết quả này": Chat mở ra với thẻ
**Đang hỏi về** (địa chỉ, spoke, kịch bản…), các tham số này được gửi kèm câu hỏi; bấm **Bỏ ngữ cảnh** để hỏi chung.
Chiều ngược lại: link trong câu trả lời của Chat mở Mô phỏng V4, Chi tiết vụ hoặc Stress. Chat không gửi số kết quả (hệ số, USD)
từ trang sang, chỉ gửi tham số đầu vào, và máy chủ tự đọc lại số.

Nút **Kết nối ví** (MetaMask) chỉ để điền sẵn địa chỉ đang chọn vào ô tìm kiếm: chỉ gọi `eth_requestAccounts`, không ký, không gửi
giao dịch. Bạn luôn có thể dán địa chỉ mà không cần kết nối. Mọi thời gian hiển thị theo UTC để khớp Etherscan.

**Cách đọc nhãn và tự kiểm chứng một vụ.** Mỗi nhận định trên trang mang một trong ba nhãn:

| Nhãn | Nghĩa | Bạn kiểm tra bằng cách |
|---|---|---|
| Đọc từ chain | Số do blockchain ghi lại hoặc trả về | Chạy lệnh `cast call …` ghi kèm (có nút Sao chép), hoặc mở Etherscan |
| Suy ra bằng công thức | Tính từ số đọc từ chain bằng công thức nêu rõ | Tự tính lại bằng máy tính từ các số nguyên trong bảng |
| Giả định | Phụ thuộc một định nghĩa hay giả định, không phải điều đã xảy ra | Đọc phần "Giới hạn" của tab Kiểm chứng và tự đánh giá |

Tab **Kiểm chứng** gồm: bảng "nhận định nào thuộc loại nào" (bấm để nhảy tới bằng chứng), các kiểm tra nhanh chỉ cần Etherscan,
sổ cái từng tài sản (số dư gốc, chỉ số lãi, giá, ngưỡng thanh lý; **số nguyên được hiển thị đủ từng chữ số**, không làm tròn),
phép tính hệ số bằng tay, so sánh hệ số tự tính với `getUserAccountData` của chính Aave tại block trước đó, bảng giá oracle,
luật close factor đang áp dụng, các lệnh `cast call` để tái lập, và danh sách giới hạn. Ba nguồn bên ngoài (blog Aave Labs, trang trợ giúp
Aave, Chaos Labs) được trích nguyên văn tiếng Anh kèm ngày đọc 2026-10-19; hãy mở liên kết để đối chiếu, vì nội dung có thể đổi.
Trang Mô phỏng V4 có khung tương tự: số của spoke đặt cạnh số tự tính, bảng số dư gốc và lệnh `cast call`.

Kiểm thử giao diện:

```bash
cd web && npm test          # 106 test hàm thuần (định dạng ngày/tiền/hệ số, ngữ cảnh chat, kết quả stress)
cd web && npm run e2e       # 89 kiểm tra trên Chrome thật, cần API đang chạy (chat được chặn bằng phản hồi giả, không gọi LLM)
```

`npm run e2e` đọc dữ liệu sống và dùng các ví trong nghiên cứu, nên một lần thất bại có thể do nhà cung cấp RPC giới hạn tốc độ: chạy lại
trước khi nghi ngờ code. Có thể đặt `CHROME_PATH`, `E2E_BASE`, `E2E_SHOTS` (thư mục lưu ảnh chụp) và `E2E_RPC_TIMEOUT` (ms, mặc định 240000: thời gian chờ đọc ví V4; tăng lên nếu RPC chậm).
Nên bật API ở cổng riêng (`uv run python -m liqex.api --port 8012`) rồi `E2E_BASE=http://127.0.0.1:8012 npm run e2e` để không đụng bản đang dùng.

API có tài liệu tự sinh tại `http://127.0.0.1:8000/api/docs`. Mọi lỗi đều trả dạng `{"error": {"code": ..., "message": ...}}`.

### 2b. Giao diện Streamlit

```bash
uv run streamlit run src/liqex/app/main.py
```

Chọn ngôn ngữ (Tiếng Việt mặc định, English) ở thanh bên. Trang chủ có phần giải thích từ đầu cho người
chưa biết gì về web3, rồi bốn trang:

### Explain: giải thích một vụ thanh lý

Dán mã giao dịch thanh lý V3 Core. Trang hiện lần lượt: câu chuyện của vụ, dòng tiền, có bị lấy thừa
không, HF của ví trước khi bị thanh lý, "cần làm gì để không bị thanh lý", "nếu là V4", và mục kiểm chứng.
Nếu oracle lệch khỏi tỷ giá thật, đầu trang có khung cảnh báo đỏ hoặc vàng.

Hai ca để thử:

| Ca | Mã giao dịch | Điều đáng xem |
|---|---|---|
| Ca mẫu | `0x938df4dd32ef79315d915e25665a96294bdb34d4daabeb608ecbea31c6e4ef5f` | Oracle cập nhật cùng block đẩy HF từ 1.00228 xuống 0.99977; chỉ cần nạp ~$33 để tránh, trong khi thanh lý lấy ~$2,967 bonus. |
| Sự cố oracle | `0x9064b507f16bd8b85fb5aea0185153b01fa23b3205f7153f986e5107ce988a9c` | 10/03/2026: oracle định giá wstETH thấp 2.84%, thanh lý oan. |

Một tx có nhiều sự kiện thì trang cho chọn.

### Wallet: tìm thanh lý của một ví

Nhập địa chỉ `0x…` (chưa hỗ trợ tên ENS), chọn cửa sổ:

- bốn cửa sổ có sẵn (cascade 10/2025, quý yên tĩnh 12/2025, cascade 01–02/2026, sự cố oracle 03/2026): trả về gần như tức thì vì đã có cache;
- "N ngày gần nhất" (1–14): lần đầu mất khoảng 20 giây cho mỗi ngày, lần sau tức thì.

**Kết quả "không có" chỉ có nghĩa là không có trong cửa sổ đã chọn**, không có nghĩa là ví chưa từng bị thanh lý.
Chọn một dòng rồi bấm "Xem giải thích" để chuyển sang Explain.

### V4 Health: ví của bạn trên Aave V4 có an toàn không?

Trang này làm việc **trực tiếp với dữ liệu V4 hiện tại** (không cần file dữ liệu nào, chỉ cần RPC). Nhập địa chỉ ví,
bấm "Kiểm tra". Công cụ đọc ví ở cả 13 thị trường con (spoke) của V4, mất vài giây đến vài chục giây, rồi hiện mỗi thị trường con
có vị thế một thẻ riêng:

- **HF hiện tại**, kèm nhận xét theo mốc (dưới 1.0, dưới 1.1, dưới 1.3, từ 1.3 trở lên). Các mốc 1.1 và 1.3 là
  mốc tham khảo của công cụ, không phải quy định của Aave.
- **Giá thế chấp giảm bao nhiêu phần trăm thì bị thanh lý**, và giá khoản nợ tăng bao nhiêu thì bị thanh lý.
- **Cần làm gì để an toàn hơn:** chọn HF mục tiêu (1.0 đến 2.0), xem lượng tối thiểu cần nạp thêm hoặc trả bớt.
- **Thử kịch bản giá:** bảng "nếu toàn bộ thế chấp cùng giảm 10% đến 50%" và các thanh trượt đổi giá từng tài sản.
  Nếu kịch bản làm HF dưới 1.0, trang mô phỏng thanh lý: người thanh lý trả bao nhiêu, lấy bao nhiêu, thưởng
  bao nhiêu, HF còn lại, và có nợ xấu không.

Cách đọc an toàn:
- Mỗi thẻ có dòng **"Đã đối chiếu"**: HF, tổng nợ và tổng thế chấp mà công cụ tự tính phải trùng từng chữ số với số
  chính hợp đồng báo. Nếu lệch, thẻ hiện cảnh báo đỏ và **ẩn** các phần "nạp thêm" và "thử kịch bản".
- Nếu ví có phí rủi ro (premium) trong nợ, có cảnh báo vàng: phần mô phỏng thanh lý với premium chưa từng được
  kiểm chứng bằng dữ liệu thật.
- Dữ liệu đọc ở một block cố định (hiện số block trên trang). Giá và lãi tiếp tục thay đổi, nên hãy kiểm tra lại
  ngay trước khi hành động. Chưa có cảnh báo tự động.
- Chỉ các tài sản **có số dư** mới có thanh trượt. Một tài sản có thể được bật làm thế chấp mà số dư bằng 0
  (thường gặp ở ví từng bị thanh lý), đổi giá nó không ảnh hưởng gì.

Để thử, có thể dùng một ví từng bị thanh lý trên V4 và vẫn còn vị thế (lấy từ `data/v4_liquidation_logs.jsonl`).

### Cohort: bức tranh tổng thể

Cần các file dữ liệu ở mục 4. Trang có năm phần: V3 có thanh lý thừa không; nếu là V4 thì sao (chọn
cửa sổ, xem theo spoke); sau thanh lý vị thế an toàn đến đâu; cần nạp thêm bao nhiêu để không bị thanh lý;
V4 thật đã làm gì. Phần cuối tự so khoảng tin cậy của V3 yên tĩnh với V4 thật và chọn câu kết luận tương ứng.

## 3. Dùng như thư viện

```python
from dotenv import load_dotenv
from liqex.chain.rpc import ArchiveRpc
from liqex.config.addresses import V3_CORE
from liqex.engine.survival import top_up_needed
from liqex.forensics.reconstruct import explain_tx

load_dotenv()          # ArchiveRpc không tự đọc .env; không gọi thì báo "Set ALCHEMY_RPC_URL"
rpc = ArchiveRpc()
rec, ex = explain_tx(rpc, V3_CORE, "0x938df4dd32ef79315d915e25665a96294bdb34d4daabeb608ecbea31c6e4ef5f")
# Tx có nhiều sự kiện thì truyền thêm user= hoặc log_index=.

ex.excess.over_liquidation_ratio   # 274.99: nợ thực trả gấp ~275 lần mức tối thiểu
ex.waterfall.bonus_base            # 296689384847 = $2,966.89 (đơn vị 1e-8 USD)
top_up_needed(rec.pre, rec.event.collateral_asset).amount   # 14930343582352162 wei = 0.0149 WETH
```

(Ba giá trị trên là kết quả chạy thật với ca mẫu.)

Mọi số tiền trong engine là số nguyên theo đơn vị của giao thức (xem
[luong-chay.md](luong-chay.md), mục 7).

## 4. Tái lập nghiên cứu

Các cửa sổ block đã dùng:

| Tên | Từ block | Đến block |
|---|---|---|
| `cascade_oct2025` | 23536461 | 23557920 |
| `control_dec2025` | 23914921 | 23957250 |
| `cascade_jan2026` | 24351128 | 24394065 |
| `capo_mar2026` | 24626631 | 24628121 |

**V3, mỗi cửa sổ:**

```bash
uv run python scripts/scan_v3_liquidations.py cascade_oct2025 23536461 23557920
uv run python scripts/cohort.py data/v3core_cascade_oct2025.json cascade_oct2025_final
uv run python scripts/cohort_report.py cascade_oct2025_final

uv run python scripts/rescue_cost.py data/v3core_cascade_oct2025.json cascade_oct2025
uv run python scripts/rescue_cost.py --report cascade_oct2025
```

Tốc độ đo được: khoảng 0.8 giây mỗi vụ khi cache đã ấm, 1.8–2.8 giây khi chưa có. Cascade 01–02/2026 (4,520 vụ)
mất khoảng 1 giờ nếu cache ấm và khoảng 2–3.5 giờ ở lần chạy đầu. Cả hai script đều **chạy tiếp được** nếu bị ngắt: chạy lại đúng lệnh.
Nếu có dòng `"error"` do lỗi mạng tạm thời (thường gặp khi máy ngủ), xóa các dòng đó khỏi file `.jsonl` rồi chạy lại.

Trang Cohort đọc đúng các tên này, nên đặt tên đầu ra như sau:

```
data/cohort_control_dec2025_final.jsonl     data/rescue_control_dec2025.jsonl
data/cohort_cascade_oct2025_final.jsonl     data/rescue_cascade_oct2025.jsonl
data/cohort_cascade_jan2026_final.jsonl     data/rescue_cascade_jan2026.jsonl
data/v4_real_analysis.json
```

**V4 thật:**

```bash
uv run python scripts/scan_v4_liquidations.py   # ~14k request, có checkpoint, chạy tiếp được
uv run python scripts/replay_v4.py              # Gate 2: tỉ lệ khớp từng wei
uv run python scripts/v4_real.py                # thanh lý thừa trên dữ liệu thật
uv run python scripts/branch_coverage.py        # nhánh nào của luật V4 được dữ liệu thật chạm tới
```

**Sự cố oracle 10/03/2026:**

```bash
uv run python scripts/scan_v3_liquidations.py capo_mar2026 24626631 24628121
uv run python scripts/capo_incident.py data/v3core_capo_mar2026.json data/capo_mar2026.json
uv run python scripts/capo_specificity.py cascade_oct2025_final control_dec2025_final cascade_jan2026_final
```

**Kiểm chứng HF của trang V4 Health (Gate 5):**

```bash
uv run python scripts/v4_health_gate.py 100 0   # 100 sự kiện mẫu, seed 0; khoảng 15 phút, ghi data/v4_health_gate.json
uv run pytest tests/test_v4_account.py -m network
```

Script so HF, tổng nợ, tổng thế chấp và hai số đếm (thế chấp hoạt động, khoản vay) tính cục bộ với
`getUserAccountData` của spoke, ở 136 ví từng bị thanh lý (block hiện tại) và ở một mẫu block lịch sử. Sau khi chạy
nó in cả **độ phủ** (có bao nhiêu trạng thái có nợ, nhiều tài sản, có premium), vì một cổng chưa gặp trường hợp nào
thì không nói gì về trường hợp đó.

**Kiểm chứng engine:**

```bash
uv run python scripts/gate1.py 200 0            # HF tự tính vs getUserAccountData
uv run python scripts/replay_events.py 200 0    # replay vs event V3 thật
```

**Tham số V4 từ chain.** `data/v4_params.json` được ghim ở block 26,170,919. Chưa có script riêng để làm
mới nó (xem [ton-dong.md](ton-dong.md)); hàm tương ứng là
`liqex.ingest.v4_params.read_all_spokes` rồi `dump_json`.

## 5. Kiểm thử và chất lượng

```bash
uv run pytest -m "not network"     # 288 test, chạy offline, khoảng 3 giây
uv run pytest -m network           # 16 test, cần RPC archive (Gate 2, ca vàng CAPO, bad debt, HF V4)
uv run ruff check src tests scripts
uv run ruff format src tests scripts
```

Test offline dùng vị thế tổng hợp trong `tests/fixtures.py` với tham số giống thật.

## 6. Xử lý sự cố thường gặp

| Triệu chứng | Nguyên nhân | Cách xử lý |
|---|---|---|
| `debug_traceTransaction needs FALLBACK_RPC_URL` | Chưa đặt biến fallback | Đặt `FALLBACK_RPC_URL` trong `.env`. |
| `Set ALCHEMY_RPC_URL (see .env.example)` | Chưa nạp `.env` (dùng thư viện mà không gọi `load_dotenv()`) hoặc chưa đặt biến | Gọi `load_dotenv()` trước `ArchiveRpc()`, hoặc đặt biến môi trường. |
| Mọi lệnh gọi Alchemy đều lỗi dù đã đặt biến | `ALCHEMY_RPC_URL` chỉ có địa chỉ gốc, thiếu key | Dùng URL đầy đủ có `/v2/<KEY>`. |
| `eth_getLogs … up to a 10 block range` | Gói free của Alchemy | Bình thường; code tự thu hẹp. Quét lớn thì dùng dRPC. |
| `NameResolutionError`, `Max retries exceeded` với dRPC | Mất mạng, thường do máy ngủ | Chạy lại lệnh; script tự tiếp tục. Dòng đã ghi lỗi thì xóa rồi chạy lại. |
| Trang Cohort báo "Chưa có dữ liệu cohort" | Thiếu các file `*_final.jsonl` | Chạy mục 4, hoặc đặt dữ liệu vào `data/`. |
| Trang Explain chậm ở lần đầu, nhanh ở lần sau | Cache `eth_call` đang nguội | Bình thường. |
| Chạy lại vẫn chậm như lần đầu | Có chỗ tính block bằng `block_number() - N` nên khóa cache luôn mới | Ghim block cố định. |
| `KeyError: 'h_timeline'` (hoặc khóa chuỗi khác), `ImportError: cannot import name …` ở trang Streamlit, trong khi `pytest` vẫn pass | Server Streamlit chạy từ trước khi sửa code. Streamlit nạp lại script của trang nhưng giữ nguyên các module thư viện (`liqex.*`) đã import lúc khởi động. Dấu hiệu: số dòng trong traceback không khớp file hiện tại. | Dừng server (Ctrl+C) rồi chạy lại `uv run streamlit run src/liqex/app/main.py`. Sau khi sửa code trong `src/liqex/` thì luôn khởi động lại server. |
| `LookupError: N LiquidationCall events match` | Tx có nhiều sự kiện | Truyền `user=` hoặc `log_index=`. |
