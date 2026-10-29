# Vấn đề tồn đọng

Danh sách những gì chưa xong, chưa chắc, hoặc có thể làm sai lệch cách đọc kết quả. Mỗi mục nêu vấn đề,
vì sao quan trọng, và hướng xử lý. Số liệu lấy từ lần chạy cuối (2026-10-14). Cách hệ thống hoạt động:
[luong-chay.md](luong-chay.md). Cách chạy: [cach-su-dung.md](cach-su-dung.md).

Phase 6 (viết paper) được chủ dự án chủ động để lại, nên không liệt kê ở đây.

## A. Cần hành động từ bạn

| # | Vấn đề | Việc cần làm |
|---|---|---|
| A1 | **Key Alchemy đã lộ.** Key từng được dán vào một cuộc trò chuyện. | Xoay (rotate) key trong dashboard Alchemy, cập nhật `.env`, trước khi công khai bất cứ thứ gì. |
| A2 | **Thư mục chưa phải repo git.** Không có `.git`, nên không có lịch sử thay đổi hay bản sao lưu. | `git init`, kiểm tra `.gitignore` (đã loại `.env`, `data/`, `.venv/`), commit. Nên làm trước khi sửa tiếp. |
| A3 | **SVR chưa làm.** Plan nêu phát hiện thanh lý đi qua đấu giá SVR (so block của `AnswerUpdated` trên feed SVR với block thanh lý). Mô tả feed trên chain không ghi feed nào là SVR, và chưa có danh sách chính thức để làm chuẩn. | Cần danh sách địa chỉ feed SVR từ Chainlink/Aave. Có danh sách thì làm được; không thì quyết định bỏ hẳn khỏi phạm vi. Đoán thì không kiểm chứng được. |

## B. Những điều làm giới hạn kết luận nghiên cứu

### B1. Ánh xạ vị thế V3 sang V4 chưa được kiểm chứng

Mọi con số "nếu là V4" dựa trên giả định: không có premium debt, giá cổ phần của hub tỉ lệ 1:1, và
liquidator hỏi không giới hạn (chế độ `target`). Engine V4 chính nó đã khớp 235/235 sự kiện thật, nhưng
cách đặt một vị thế *V3* vào đầu vào của V4 thì không có dữ liệu thật nào để đối chiếu. Thực tế V4 có
65/235 vụ chạy ở chế độ `capped` (liquidator tự trả ít hơn target).
*Hướng xử lý:* khi V4 có vị thế vay thật tương tự vị thế V3 (cùng tài sản, cùng mức nguy hiểm), so trực tiếp.

### B2. Nhóm tài sản ổn định còn dưới 1.0 sau thanh lý ở V4

Với Forex và Main/USDC, USDT, khoảng 7–10% vị thế vẫn dưới HF 1.0 sau khi áp luật V4. Nguyên nhân chưa
được xác định. Giả thuyết: ngưỡng thanh lý (LT) của V3 và hệ số thế chấp (CF) của V4 không tương đương cho
các tài sản này. Đây mới là giả thuyết, chưa kiểm chứng. Ghi chú Q3 trong `reference/NOTES.md` bàn về mapping LT↔CF.

### B2b. Trang V4 Health: nhánh risk premium chưa được kiểm chứng ở đâu cả

Gate 5 so 297 trạng thái ví với số của spoke và cả 297 trùng. Nhưng **không trạng thái nào có risk premium hoặc
premium shares lớn hơn 0**, nên các nhánh tính premium (cộng premium vào nợ, trả premium trước, tính lại premium sau
thanh lý) chưa được thử với dữ liệu thật ở cả bước tính HF lẫn bước mô phỏng. Trang tự hiện cảnh báo vàng khi gặp ví
có premium, và tự đối chiếu HF với số chain báo trên từng ví. Nhưng lượng "nạp thêm/trả bớt" và mô phỏng thanh lý cho
ví có premium là ước lượng chưa kiểm chứng.
*Hướng xử lý:* tìm vài ví có risk premium lớn hơn 0 (cần quét sự kiện vay, hoặc người dùng thật tự báo) rồi chạy lại Gate 5.

### B3. Dữ liệu V4 thật quá êm và quá nhỏ

235 sự kiện, 227 giao dịch, $4.43M nợ trả. 217/235 vụ có HF trước thanh lý trong [0.99, 1.0), chỉ 5 vụ dưới 0.95.
Chỉ 5 trên 13 spoke có sự kiện. Premium debt bằng 0 ở cả 235 vụ, nên nhánh tính premium chưa được kiểm chứng với dữ liệu thật.
Vụ tràn số của rsETH (04/2026) chưa được mô hình hóa; rsETH có CF = 0 nên không thanh lý được theo luật thường.
Kết quả: khoảng tin cậy của V4 thật chồng với V3 yên tĩnh (V4 3.11%, 2.10–4.58; V3 yên tĩnh 4.91%, 4.36–5.89),
nên **chưa kết luận được V4 làm tăng hay giảm thanh lý thừa**. Đây là giới hạn của dữ liệu, không sửa được bằng code.
*Hướng xử lý:* chạy lại `scripts/scan_v4_liquidations.py` và `v4_real.py` sau này, khi V4 trải qua một đợt giá giảm mạnh.

### B4. Đơn vị phân tích là lệnh thanh lý, nhưng các lệnh không độc lập

Một ví có thể bị thanh lý nhiều lần. Ở Jan–Feb 2026, 3 ví chiếm 255/4,298 lệnh (6%), trong đó một ví có 203 lệnh.
Khoảng tin cậy trên trang Cohort (bootstrap theo lệnh) vì vậy hơi hẹp. Thử gom theo ví thì khoảng rộng hơn một chút,
nhưng kết luận giữ nguyên:

| Cửa sổ | Bonus thừa / nợ trả | CI theo lệnh | CI gom theo ví |
|---|---|---|---|
| 12/2025 yên tĩnh | 4.91% | 4.36–5.89 | 4.36–5.89 |
| 10/2025 cascade | 3.43% | 2.82–3.96 | 2.70–4.12 |
| 01–02/2026 cascade | 4.70% | 4.56–4.84 | 4.44–4.99 |

Oct và Jan vẫn không chồng nhau, và đừng diễn giải đó là khác biệt về hành vi (xem B5).
*Hướng xử lý:* đổi `cohort_stats.v3_excess_ci` sang bootstrap theo ví; nếu vậy cũng nên làm tương tự cho V4 thật.

### B5. Hai cascade không cùng cơ cấu vị thế

Oct 2025 có 29% vụ HF dưới 0.95, nơi Aave bắt buộc thanh lý 100%. Jan–Feb 2026 chỉ 5%. Vì vậy tỉ lệ
"gấp bao nhiêu lần mức tối thiểu" và "bonus thừa / nợ trả" không so được một cách thẳng giữa hai đợt.
Cửa sổ yên tĩnh có tỉ lệ rất cao (41×) vì vị thế chỉ vừa chạm ngưỡng, nên mức tối thiểu rất nhỏ.

### B6. Ba ví mất khả năng thanh toán kéo con số tiêu đề của Jan xuống

255 lệnh thế chấp BAL của Jan đến từ đúng 3 ví, HF trước thanh lý trung vị 0.72, bị thanh lý thành nhiều lát
nhỏ (trung vị khoảng $1,700 mỗi lệnh). Mỗi lát nhỏ so với mức tối thiểu của *cả vị thế*, nên tỉ lệ trung vị
chỉ 0.009×, tức "thanh lý thiếu" theo thước đo này. Hệ quả: "96% vượt 1.05× mức tối thiểu" ở Jan là 99.6%
nếu bỏ BAL (tỉ lệ trung vị 29.7× thay vì 28.1×). Chưa phân tích sâu hiện tượng bị thanh lý từng lát.
*Hướng xử lý:* tách nhóm ví mất khả năng thanh toán (HF < 0.95 kéo dài, hoặc nhiều lệnh liên tiếp) ra khỏi thống kê chính.

### B7. Loại trừ các vụ lặp trong cùng block

Các vụ cùng ví, cùng block bị loại vì trạng thái trước giao dịch của lần thứ hai không phải cuối block N-1:
44 vụ ở Oct, 222 ở Jan. Chưa kiểm tra xem việc loại này có thiên lệch hay không (các ví bị thanh lý nhiều lần
trong một block có thể là các ví nguy hiểm nhất). Có thể dựng trạng thái chính xác cho các vụ này bằng cách
áp tuần tự các lệnh trong block.

### B8. Chỉ có thị trường V3 Core

Prime, EtherFi và các thị trường V3 khác chưa được quét. Sự cố oracle 10/03/2026 tìm được 22 vụ oan ở Core, trong khi plan trích 34 ví bị ảnh hưởng.
Chưa đối chiếu hai con số, và chưa rõ nguồn trong plan tính trên những thị trường nào.

### B9. Giả định của kiểm tra oracle

`forensics/capo.py` coi tài sản gốc (stETH, USDe) bằng giá oracle của chính nó. Nếu tài sản gốc mất neo, nó cũng hiện ra
như độ lệch. Chỉ năm token sinh lãi được kiểm tra (wstETH, weETH, cbETH, rETH, sUSDe); các token khác dùng cách
định giá khác (ví dụ PT, LBTC) chưa được kiểm tra. Không có cảnh báo nhầm trong 134 lần kiểm tra ở các cửa sổ không có sự cố.

### B10. Chi phí cứu là mức tối thiểu phía giao thức

Chưa tính supply cap, trạng thái đóng băng của reserve, số dư ví của người vay, và thời gian phản ứng.
Tính ở trạng thái của giao dịch (đáy của đợt giảm giá), nên người hành động sớm hơn sẽ cần ít hơn.
Tiền nạp thêm vẫn là của người vay, còn bonus là giá trị mất đi: không được trình bày hai số này như một phép so sánh chi phí.
Có 11 vị thế ở Jan, 9 ở Oct, 1 ở đối chứng là "vô vọng" (cần nạp nhiều hơn cả khoản nợ) và bị loại khỏi thống kê.

## C. Hạn chế của công cụ

| # | Hạn chế | Ghi chú |
|---|---|---|
| C1 | **Tìm theo ví chỉ trong một cửa sổ block.** | RPC miễn phí cho khoảng 100 block mỗi `getLogs` (Alchemy 10), nên quét toàn lịch sử một ví cần khoảng 100,000 request. Cần nguồn có chỉ mục (Dune export, dataset Fan & Sun) để tra toàn lịch sử. |
| C2 | Chưa hỗ trợ tên ENS ở trang Wallet. | Chỉ nhận địa chỉ `0x…` 40 ký tự. |
| C3 | Chỉ hỗ trợ V3 Core trên Ethereum ở các trang Explain/Wallet. | Giao dịch của thị trường hoặc chain khác chỉ nhận được cảnh báo không tìm thấy sự kiện thanh lý nào của Core. |
| C4 | Tham số V4 đóng băng ở block 26,170,919 (2026-10-12). | Governance đổi tham số thì `data/v4_params.json` lỗi thời. Chưa có script làm mới; hàm có sẵn là `ingest/v4_params.read_all_spokes` và `dump_json`. |
| C5 | Cần chạy từ thư mục gốc repo. | `data/v4_params.json` và thư mục cache dùng đường dẫn tương đối. |
| C6 | Trang Explain cần `FALLBACK_RPC_URL` có `debug_traceTransaction`. | Nhà cung cấp miễn phí có thể đổi giới hạn bất cứ lúc nào. |
| C7 | Không mô hình hóa `updateIsolatedDebt`. | Cố ý: chỉ đổi bộ đếm trần nợ toàn giao thức, không đổi vị thế người vay. |
| C9 | Trang V4 Health chỉ đọc một block, không theo dõi. | Không có cảnh báo tự động. Số liệu chỉ đúng tại block hiển thị. Chưa tính giới hạn nạp/vay của thị trường (supply/borrow cap), số dư ví và việc giá tiếp tục đổi. |
| C10 | Mô phỏng thanh lý ở trang V4 Health chọn một cặp (thế chấp lớn nhất, nợ lớn nhất). | Người thanh lý thật có thể chọn cặp khác và có thể chỉ trả một phần. |
| C11 | Lần đọc đầu một ví mất vài giây đến vài chục giây. | 13 lần hỏi để dò spoke, rồi khoảng 30 lần hỏi cho mỗi spoke có vị thế. Chưa chạy song song. |
| C8 | Nhánh `receiveAToken = true` không có dữ liệu thật để kiểm chứng. | 0 trên 5,490 thanh lý ở ba cửa sổ. |
| C12 | **Giao diện React chưa có trang Tổng quan và So sánh V3/V4.** | Thiết kế gốc có hai trang này, nhưng toàn bộ số liệu trong đó là số giữ chỗ, và nhiều số mâu thuẫn với kết quả thật (thiết kế ghi thanh lý thừa 63,8–74,1% và "68,4%", kết quả thật là 90–98%; thiết kế ghi 235 sự kiện V4 với tổng nợ $18,4M, kết quả thật là $4,43M; thiết kế ghi phần thưởng thừa $201K / $3,7M / $10,9M, kết quả thật là $0,27M / $3,85M / $13,78M). Vì vậy hai trang bị bỏ chứ không giữ số sai. Cùng nội dung có sẵn ở trang Cohort của bản Streamlit. Nối chúng vào API là việc nhỏ vì `forensics/cohort_stats.py` đã gom sẵn số liệu. |
| C13 | **API không có xác thực.** | Chỉ dùng trên máy cá nhân (mặc định chỉ lắng nghe 127.0.0.1). Nếu mở ra mạng, ai cũng có thể tiêu hạn mức RPC của bạn. Chưa có giới hạn tốc độ theo người dùng. Chỉ có giới hạn tổng số yêu cầu chạm blockchain cùng lúc. |
| C14 | **Cửa sổ "N ngày gần nhất" không có thanh tiến độ.** | Mỗi ngày chưa quét mất khoảng 20 giây, nên 7 ngày có thể mất vài phút trong một yêu cầu duy nhất; trang chỉ hiện chữ "Đang quét". Có thể bị cắt giữa chừng nếu đặt sau một proxy có giới hạn thời gian. Các cửa sổ có sẵn thì tức thì. |
| C15 | **Danh sách tối đa 200 vụ mỗi lần tra cứu, số liệu từng dòng tính 25 vụ một lần.** | Ví có hàng trăm vụ (một ví BAL có 203 vụ) chỉ hiện 200 vụ đầu, và các số tổng ở Hồ sơ ví chỉ cộng những vụ đã tính (trang ghi rõ "N/M vụ"). |
| C16 | Biểu đồ ở Hồ sơ ví chỉ vẽ hệ số **lúc bị thanh lý** của từng vụ. | Không phải hệ số theo dõi liên tục theo thời gian; cần ít nhất 2 vụ có số liệu mới vẽ. |
| C17 | Mọi thời gian hiển thị theo UTC. | Để khớp Etherscan. Chưa có lựa chọn múi giờ địa phương. |
| C18 | **Giao diện tải phông chữ Inter từ Google Fonts.** | Mỗi lần mở trang, trình duyệt gọi `fonts.googleapis.com` (Google thấy địa chỉ IP, không thấy ví bạn nhập). Thiết kế gốc làm vậy. Có thể tự lưu phông trong `web/public` để chạy hoàn toàn offline. |
| C19 | Ví V4 làm ví dụ là địa chỉ công khai của người thật. | Vị thế của ví đó có thể đóng bất cứ lúc nào, khi đó trang báo "không có vị thế". Nút ví dụ ở trang Mô phỏng khi đó không còn minh họa được. |
| C20 | **Ba nguồn bên ngoài trích nguyên văn có thể lỗi thời.** | Blog Aave Labs, trang trợ giúp Aave và bài của Chaos Labs được đọc ngày 2026-10-19 và chép cứng vào `api/evidence.py` (`SOURCES`). Nếu các trang đó sửa nội dung thì trích dẫn trên giao diện không còn khớp. Không có kiểm tra tự động; phải đọc lại bằng tay. Ba nguồn này cũng không đại diện cho mọi ý kiến, chỉ cho thấy các quan điểm khác nhau. |
| C21 | **Giá oracle thay đổi trong cùng block với vụ thanh lý không lấy được bằng một lệnh `cast call`.** | Giá "lúc giao dịch" lấy từ trace giao dịch (cần `debug_traceTransaction`); lệnh `cast call` kèm theo chỉ cho giá ở cuối block trước đó. Tab Kiểm chứng ghi rõ điều này, và người đọc muốn kiểm giá lúc giao dịch phải tự chạy trace. |
| C22 | **"Mức tối thiểu" phụ thuộc giả định đích hệ số = 1,0.** | Tab Kiểm chứng gắn nhãn "Giả định" cho mọi con số "thanh lý thừa". Chọn đích khác (ví dụ 1,05) thì mức tối thiểu và phần thừa đổi theo. |
| C23 | **Phần "người thanh lý còn lại" là mức tối đa, không phải lợi nhuận.** | Chỉ trừ phí gas và chỉ khi giao dịch có đúng một vụ thanh lý. Chưa tính khoản trả cho builder, phí flash loan, chi phí vốn, rủi ro giá. Trang đã ghi chú nhưng vẫn dễ bị đọc như lợi nhuận. |
| C24 | Yêu cầu bằng chứng chậm hơn các yêu cầu khác (khoảng 2 giây khi đã có cache, lâu hơn khi chưa). | Nó đọc thêm giá khối trước, receipt, giá WETH và dựng lại hệ số. Receipt không được cache (xem D8). Chỉ được hỏi khi mở tab. |
| C25 | **Chat chỉ dùng tin nhắn người dùng cuối cùng.** | Agent hiện nhận một câu hỏi; các tin trước được kiểm giới hạn nhưng không đưa vào prompt, nên Copilot không nhớ lượt trước. Trang chỉ gửi đúng câu hỏi vừa gõ và không lưu lịch sử. |
| C26 | **Chat chưa chạy được với LLM thật: tài khoản OrcaRouter chưa mở model.** | Cần liên kết GitHub hoặc nạp tiền để gateway mở model. Đến lúc đó `POST /api/chat` trả 503 `llm_unavailable` và trang hiện thông báo lỗi. Các chức năng khác (Stress, Mô phỏng, Tra cứu) không phụ thuộc LLM. Eval offline (26/26) chỉ chứng minh đường ống, không đo chất lượng model; eval live phải do chủ dự án chạy sau khi có model. |
| C27 | **Mọi lần chạy stress đều gắn nhãn "giả định", kể cả lần chạy gốc.** | Đường giá là hình dạng đợt sập áp lên vị thế hiện tại, không phải điều đã xảy ra với ví. Kết quả cho biết "vị thế này sẽ ra sao nếu giá đi như vậy", không phải lịch sử. |
| C28 | **Tham số spoke ghim của WETH/wstETH được áp cho mọi tài sản.** | Khi chạy stress, một số tham số (ví dụ thưởng thanh lý) lấy theo cặp WETH/wstETH rồi áp cho các tài sản còn lại, kể cả tài sản có tham số thật khác. Kết quả của tài sản khác ETH chỉ là xấp xỉ. |
| C29 | **Đọc ví V4 chậm khi thiếu Alchemy.** | Nếu `ALCHEMY_RPC_URL` còn là placeholder, API rơi về dRPC: đọc một ví V4 mất khoảng 44–60 giây (trang Mô phỏng, Stress ví thật). Chức năng vẫn đúng. E2E dùng `E2E_RPC_TIMEOUT` (mặc định 240000 ms) cho các bước này. |
| C30 | Tài sản không có đường giá được giữ nguyên giá. | Dòng "…% giá trị vị thế không có đường giá" ở trang Stress cho biết phần bị giữ giá; trên 20% có cảnh báo, kết quả khi đó kém tin cậy hơn. |

## D. Nợ kỹ thuật

| # | Vấn đề | Chi tiết |
|---|---|---|
| D1 | **Giao diện Streamlit chỉ có test tự động cho trang V4 Health.** | Trang V4 Health có 8 test offline (`tests/test_v4_health_page.py`, dùng `streamlit.testing.AppTest` với RPC giả). Explain, Wallet và Cohort vẫn chỉ được chạy thử thủ công (các script đó không nằm trong repo). Nút "Xem giải thích" của trang Wallet (`st.switch_page`) chưa được chạy thử; chưa thử trong trình duyệt thật. |
| D2 | Lớp mạng thiếu test offline. | `ingest/v3_position.py` chỉ được kiểm gián tiếp bằng Gate 1; `chain/rpc.py` và `chain/cache.py` chỉ được dùng qua các test network. Không có test offline riêng cho ba module này (test offline dùng RPC giả). |
| D3 | Gate 3 mới chạy trên ca mẫu. | Waterfall so với lệnh chuyển ERC-20 trong cùng tx chưa chạy trên cả cohort. |
| D4 | Chưa đối chiếu chéo với simulator Aave bên ngoài. | Plan nêu simulator Apache-2.0 của Spadea & Seneviratne để cross-check engine V3. Chưa làm. |
| D5 | `debtToCover` của sự kiện V4 chỉ suy ra. | Event không chứa lượng liquidator yêu cầu; hai chế độ `target`/`capped` được chọn bằng cách thử cái nào khớp. |
| D6 | Dòng lỗi mạng tạm thời phải xử lý thủ công. | `cohort.py` ghi dòng `"error"` như dữ liệu và không thử lại. Phải xóa dòng lỗi rồi chạy lại. Có thể làm script tự thử lại. |
| D7 | Engine thay đổi thì cohort cũ bị lỗi thời. | Các trường `hf_after_*` phụ thuộc engine. Đã gặp một lần (sửa `replay_actual` và bad debt phải chạy lại cả ba cohort). Chưa có kiểm tra phiên bản engine ghi trong từng dòng. |
| D8 | Receipt, timestamp block và trace không được cache. | Chỉ `eth_call` và `getLogs` được cache (xem `chain/rpc.py`). Mỗi lần chạy lại cohort hoặc mở lại trang Explain đều gọi lại RPC cho ba thứ này, trong khi chúng bất biến nên cache được. Làm vậy sẽ giảm thời gian chạy lại và số lỗi mạng tới dRPC. Hiện chưa đo mức cải thiện. |
| D9 | **Kiểm thử trình duyệt (`npm run e2e`) chạy thủ công, không nằm trong CI.** | Nó cần API đang chạy, Chrome, RPC sống và các file dữ liệu của nghiên cứu, nên không thể chạy khép kín. Một lần thất bại có thể do nhà cung cấp RPC giới hạn tốc độ. |
| D10 | Giao diện React chỉ có test cho các hàm thuần (106 test) và kiểm thử trình duyệt đầu-cuối (89 kiểm tra). | Chưa có test thành phần riêng lẻ. Các hàm chuyển dữ liệu của API (`api/service.py`) và lớp bằng chứng (`api/evidence.py`) thì có test offline (`tests/test_api.py`, `tests/test_evidence.py`). Test bằng chứng đã được phá thử 3 chỗ: hai chỗ ban đầu không bị bắt (ranh giới đúng $2.000 và tỉ lệ so với mức tối đa) nên đã bổ sung test. |
| D11 | Bộ nhớ đệm trong tiến trình API không tự làm mới. | Số vụ và nợ trả của ba giai đoạn ở trang chủ (`cohort_totals`) được đọc từ file một lần khi chạy; nếu chạy lại nghiên cứu thì phải khởi động lại API. Kết quả theo từng vụ (đã ghim theo block) thì bất biến nên không bị lỗi thời. |
| D12 | Khách hàng HTTP dùng chung giữa nhiều luồng. | `ArchiveRpc` dùng một `requests.Session` cho mọi yêu cầu, trong khi API chạy nhiều luồng. `requests` không cam kết an toàn đa luồng cho Session, dù đã chạy ổn khi kiểm thử với 3 yêu cầu song song. Chưa thử chịu tải. |
| D13 | Còn CSS của thiết kế phục vụ các trang đã bỏ. | `web/src/index.css` vẫn chứa kiểu cho trang Tổng quan và So sánh. Vô hại nhưng thừa; nên dọn khi quyết định có làm lại hai trang đó không. |
| D14 | **Một số file Python chưa theo `ruff format`.** | Lúc chốt Lát 1–2 có 17 file; đếm lại bằng `uv run ruff format --check src tests scripts` ở cuối phiên là 19 (có file đang được agent khác sửa). `ruff check` (lint) vẫn sạch. Chưa chạy `ruff format` hàng loạt vì sẽ tạo diff lớn lẫn vào các thay đổi khác; nên làm một commit riêng. |

## E. Lưu ý khi diễn giải kết quả (tóm tắt)

1. V3 thanh lý thừa ở cả ba cửa sổ (90–98% số vụ vượt 1.05× mức tối thiểu; bonus thừa 3.4–4.9% nợ trả). Đây là kết quả vững.
2. Tác động của V4 **đổi dấu theo spoke** (BlueChip rẻ hơn V3, Main ngang hoặc đắt hơn), và là kết quả phụ thuộc vào B1.
3. V4 đưa HF về target của spoke nên vị thế an toàn hơn sau thanh lý (ETH/BTC gần như không còn dưới 1.0), nhưng trả nhiều nợ hơn mỗi lần gọi và thường đóng hẳn vị thế.
4. Dữ liệu V4 thật chưa đủ để nói V4 giảm thanh lý thừa hay không (B3).
5. Không so tiền tuyệt đối giữa V3 và V4; dùng tỉ lệ bonus và HF sau thanh lý.
