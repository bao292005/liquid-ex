# Luồng chạy của hệ thống

Tài liệu này cho thấy dữ liệu đi từ đâu đến đâu và mỗi bước làm gì. Các sơ đồ dùng lời thường; tên file và
module (dành cho người đọc code) nằm ở bảng ngay dưới mỗi sơ đồ. Cách chạy ở [cach-su-dung.md](cach-su-dung.md),
các hạn chế ở [ton-dong.md](ton-dong.md).

> **Xem sơ đồ.** Sơ đồ viết bằng mermaid. GitHub và GitLab tự vẽ. Trong VS Code cần tiện ích
> "Markdown Preview Mermaid Support". Hoặc dán nội dung một khối vào mermaid.live.
> Hình chữ nhật là một bước, hình thoi là một câu hỏi rẽ nhánh, hình trụ là nơi lưu dữ liệu.

## 0. Thuật ngữ cần biết trước

| Từ | Nghĩa dễ hiểu |
|---|---|
| **Aave** | Nền tảng cho vay trên mạng Ethereum. Đang có hai đời: **V3** (đang dùng phổ biến) và **V4** (mới, ra từ 03/2026). |
| **Thế chấp** | Tài sản người vay gửi vào để làm tin, ví dụ ETH. |
| **Nợ** | Số tiền người vay đã mượn, ví dụ USDC. |
| **Health factor (HF)**, "chỉ số sức khỏe" | Giá trị thế chấp (đã nhân hệ số an toàn) chia cho nợ. Từ 1.0 trở lên là an toàn. **Dưới 1.0 thì ví có thể bị thanh lý.** |
| **Thanh lý** | Khi HF dưới 1.0, một người khác (**người thanh lý**) trả bớt nợ thay ví đó và nhận lại thế chấp, kèm một khoản thưởng. |
| **Bonus** (thưởng thanh lý) | Phần thế chấp người thanh lý nhận thêm so với nợ họ đã trả. **Đây mới là thiệt hại thật của người vay**, vì phần thế chấp còn lại đã đổi lấy việc xóa nợ cùng giá trị. |
| **Mức tối thiểu** | Số nợ ít nhất phải trả để HF về đúng 1.0. Trả hơn mức này gọi là **thanh lý thừa**. |
| **Close factor** | Luật của V3: mỗi lần chỉ được trả tối đa một tỉ lệ nợ cố định (50% hoặc 100%). Tỉ lệ cố định này là nguyên nhân gây thanh lý thừa. |
| **Mục tiêu HF** (V4) | V4 chỉ trả vừa đủ để đưa HF lên một mức mục tiêu cao hơn 1.0, thay vì một tỉ lệ cố định. |
| **Spoke** (V4) | Một thị trường con của Aave V4, mỗi spoke có luật riêng (mục tiêu HF, thưởng...). V4 hiện có 13 spoke. |
| **Oracle** | Dịch vụ báo giá tài sản cho Aave. Giá sai thì ví bị thanh lý oan. |
| **Block** (khối) | Đơn vị thời gian của Ethereum, khoảng 12 giây một khối. **Block N** là khối chứa vụ thanh lý, **block N-1** là khối ngay trước đó. |
| **Giao dịch (tx)** | Một thao tác ghi lên Ethereum, có mã dạng `0x...`. Một vụ thanh lý nằm trong một giao dịch. |
| **Sự kiện (event, log)** | Bản ghi mà hợp đồng Aave để lại khi có chuyện xảy ra. Mỗi vụ thanh lý để lại một sự kiện `LiquidationCall` ghi số nợ đã trả và thế chấp đã lấy. |
| **RPC, nhà cung cấp** | Dịch vụ cho phép đọc dữ liệu Ethereum. Dự án dùng **Alchemy** và **dRPC** (bản miễn phí, có giới hạn). |
| **Đọc trạng thái, tìm sự kiện, trace, biên nhận** | Bốn kiểu câu hỏi gửi cho nhà cung cấp. *Đọc trạng thái* (`eth_call`): tại block X thì ví có bao nhiêu. *Tìm sự kiện* (`getLogs`): trong đoạn block này có sự kiện nào. *Trace*: xem từng bước bên trong một giao dịch. *Biên nhận* (receipt): kết quả của giao dịch. |
| **Cache** (bộ nhớ đệm) | Bản lưu trên máy các câu trả lời đã nhận, để lần sau khỏi hỏi lại. |
| **API** | Một cổng để chương trình này hỏi chương trình kia. Ở đây: trang web (chạy trong trình duyệt) hỏi chương trình Python để lấy số liệu thật. |
| **React** | Công cụ dựng trang web. Giao diện mới của dự án viết bằng React. |
| **Cohort** | Cả nhóm vụ thanh lý trong một khoảng thời gian, phân tích chung. |
| **Cascade** | Đợt thanh lý hàng loạt khi giá sụt mạnh. Dự án phân tích hai đợt (10/2025 và 01–02/2026) và một giai đoạn yên tĩnh (12/2025) để đối chứng. |
| **Nợ xấu** (deficit) | Khi thế chấp đã bị lấy hết mà nợ vẫn còn, Aave xóa phần nợ còn lại và giao thức chịu lỗ. |
| **Token sinh lãi** | Token có giá trị tăng dần so với tài sản gốc, ví dụ wstETH (so với ETH). Giá của nó phải khớp với tỉ giá thật. |
| **wei** | Đơn vị nhỏ nhất của ETH (1 ETH = 10^18 wei). "Khớp từng wei" nghĩa là khớp tuyệt đối, không sai số. |
| **bps** | 1/10,000. 10 bps = 0.1%. |
| **Cổng kiểm chứng (gate)** | Một bài kiểm tra so kết quả của bộ tính toán với dữ liệu thật trên chain. |

## 1. Bức tranh tổng thể

Dữ liệu đi một chiều từ trên xuống:

```mermaid
flowchart TD
    CHAIN["Blockchain Ethereum<br/>nơi lưu mọi giao dịch của Aave"]
    SRV["Hai nhà cung cấp để đọc dữ liệu<br/>Alchemy và dRPC"]
    CACHE[("Bộ nhớ đệm trên máy<br/>câu nào đã hỏi thì không hỏi lại")]
    READ["Tầng 1: Đọc dữ liệu<br/>vụ thanh lý nào xảy ra, ví đang có gì, giá lúc đó"]
    REBUILD["Tầng 2: Dựng lại ví<br/>ảnh chụp ví ngay trước khi bị thanh lý"]
    CALC["Tầng 3: Tính toán thuần túy<br/>luật Aave V3, luật Aave V4, tìm mức tối thiểu<br/>không cần internet"]
    ANA["Tầng 4: Phân tích<br/>tiền đi đâu, lấy thừa bao nhiêu,<br/>oracle có sai không, nếu là V4 thì sao"]
    OUT["Tầng 5: Hiển thị<br/>web app và các script chạy hàng loạt"]

    CHAIN --> SRV --> CACHE --> READ --> REBUILD --> CALC --> ANA --> OUT
```

| Tầng | Thư mục | Ghi chú |
|---|---|---|
| Nhà cung cấp, bộ nhớ đệm | `chain/` | `rpc.py` gửi câu hỏi và thử lại khi lỗi; `cache.py` lưu vào `data/cache.sqlite`. |
| 1. Đọc dữ liệu | `ingest/` | Vụ thanh lý V3 và V4, vị thế, tham số V4, trace, tìm theo ví. |
| 2. Dựng lại ví | `forensics/reconstruct.py` | Ghép dữ liệu thành một "ảnh chụp ví". |
| 3. Tính toán | `engine/` | Không bao giờ gọi mạng, nên kiểm thử được hoàn toàn offline. |
| 4. Phân tích | `forensics/` | Một số hàm ở đây nhận thêm đối tượng `rpc` để đọc bổ sung (`capo`, `timeline`, `v4_gate2`, `v4_excess`); `attribution`, `v4_what_if`, `cohort_stats` là hàm thuần. |
| 5. Hiển thị | `app/`, `scripts/` | Trang web Streamlit và các script. |

## 2. Một vụ thanh lý được giải thích thế nào (trang Explain)

**Ví dụ xuyên suốt: ca mẫu** (mã giao dịch `0x938df4dd…`, block 24,365,203):
ví gửi khoảng $147,944 thế chấp và vay khoảng $118,676. HF lúc thanh lý là **0.99977**, chỉ thấp hơn 1.0 một chút.
Người thanh lý trả $59,338 nợ và lấy $62,305 thế chấp, tức nhận **bonus $2,967**. Nhưng chỉ cần trả khoảng **$216**
là HF đã về 1.0; thực tế đã trả gấp **275 lần** mức đó, đẩy HF lên 1.128. Phần bonus thừa là **$2,956**.
Nếu người vay nạp thêm khoảng **$33** thế chấp trước đó thì đã không bị thanh lý.

```mermaid
flowchart TD
    S1["1. Người dùng dán mã giao dịch thanh lý"] --> S2["2. Đọc giao dịch,<br/>tìm vụ thanh lý nằm trong đó"]
    S2 --> MANY{"Giao dịch có nhiều<br/>vụ thanh lý không?"}
    MANY -->|"có"| PICK["Cho chọn một vụ<br/>theo ví hoặc thứ tự"]
    MANY -->|"không"| S3
    PICK --> S3["3. Đã biết: ví nào, block nào,<br/>trả bao nhiêu nợ, lấy bao nhiêu thế chấp"]
    S3 --> S4["4. Hỏi blockchain: lúc giao dịch chạy,<br/>hệ thống đã dùng giá nào cho từng tài sản"]
    S4 --> S5["5. Dựng lại ví ngay trước khi bị thanh lý:<br/>có gì, nợ gì, giá bao nhiêu"]
    S5 --> S6["6. Tính HF của ví lúc đó"]

    S6 --> A1["Tiền đã đi đâu<br/>nợ được trả, thế chấp bị lấy, thưởng, phí"]
    S6 --> A2["Lẽ ra chỉ cần thanh lý bao nhiêu,<br/>so với thực tế: phần bị lấy thừa"]
    S5 --> A3["Oracle có báo sai giá<br/>so với tỉ giá thật không"]
    S3 --> A4["Sức khỏe của ví trong khoảng<br/>40 phút trước đó, 40 mốc"]
    S5 --> A5["Cần nạp thêm thế chấp hoặc trả bớt nợ<br/>bao nhiêu để không bị thanh lý"]
    S5 --> A6["Nếu vụ này xảy ra trên Aave V4<br/>thì ví mất bao nhiêu, ở từng spoke"]
    S3 --> A7["Đối chiếu với các lệnh chuyển token<br/>thật trong giao dịch"]

    A1 --> PAGE["Trang Explain hiển thị tất cả"]
    A2 --> PAGE
    A3 --> PAGE
    A4 --> PAGE
    A5 --> PAGE
    A6 --> PAGE
    A7 --> PAGE
```

| Bước | Module | Việc làm |
|---|---|---|
| 2 | `ingest/v3_liquidations` | Đọc biên nhận giao dịch, giải mã sự kiện `LiquidationCall`. |
| 4 | `ingest/tx_trace` | Xem lại từng bước bên trong giao dịch (trace) để lấy giá mà hệ thống thực sự đọc. Nếu một tài sản có hai giá khác nhau trong cùng giao dịch thì báo lỗi, vì không thể có chuyện đó. |
| 5 | `forensics/reconstruct`, `ingest/v3_position` | Xem sơ đồ kế tiếp. |
| 6 | `engine/v3_rules` | Công thức HF của Aave, giữ đúng cách làm tròn của hợp đồng. Đã so với số trên chain ở 200/200 ca. |
| Tiền đi đâu | `forensics/attribution` | Lấy số từ sự kiện; chỉ phần chia phí là tính. |
| Lấy thừa | `engine/min_necessary`, `forensics/attribution` | Tìm số nợ nhỏ nhất đưa HF về 1.0, rồi so với thực tế. |
| Oracle | `forensics/capo` | So giá oracle với tỉ giá đọc từ chính hợp đồng token; lệch quá 0.1% thì cảnh báo. |
| 40 mốc | `forensics/timeline` | Mỗi 5 block một mốc. |
| Nạp thêm | `engine/survival` | Tìm từng wei trên cùng công thức HF. |
| Nếu là V4 | `forensics/v4_what_if`, `engine/counterfactual` | Đặt ví vào luật của từng spoke V4 có nhận tài sản thế chấp đó. |
| Đối chiếu | `forensics/transfers` | So với các lệnh chuyển ERC-20 trong cùng giao dịch. |

**Vì sao bước 4 cần giá từ chính giao dịch:** giá thường vừa được cập nhật ngay trong cùng block, trước lệnh
thanh lý. Nếu chỉ nhìn trạng thái cuối block N-1 thì ví của ca mẫu trông còn khỏe (HF 1.00228), trong khi lúc
giao dịch chạy giá đã đổi và HF chỉ còn 0.99977.

### Bước 5: dựng lại ví từ ba nguồn

```mermaid
flowchart LR
    subgraph B1["Từ ngay trước block thanh lý"]
        A1["Ví đang có bao nhiêu thế chấp,<br/>nợ bao nhiêu"]
        A2["Tài sản nào đang dùng làm thế chấp,<br/>tài sản nào đang vay"]
        A3["Ví có bật chế độ đặc biệt<br/>cho vay dễ hơn không"]
    end
    subgraph B2["Từ block thanh lý"]
        C1["Luật của từng tài sản:<br/>ngưỡng thanh lý, thưởng, phí"]
        C2["Tiền lãi đã cộng dồn<br/>vào số dư và nợ"]
    end
    subgraph T["Từ chính giao dịch thanh lý"]
        D1["Giá mà hệ thống đã dùng<br/>cho từng tài sản"]
    end
    A1 --> P["Ảnh chụp ví<br/>đủ để tính HF"]
    A2 --> P
    A3 --> P
    C1 --> P
    C2 --> P
    D1 --> P
    D2["Tài sản nào không có trong giao dịch:<br/>lấy giá ở block thanh lý"] -.-> P
```

## 3. Phân tích cả nhóm vụ thanh lý (trang Cohort)

```mermaid
flowchart LR
    SC["Quét: lấy danh sách mọi vụ thanh lý<br/>trong một khoảng block"] --> J1[("Danh sách vụ thanh lý")]
    J1 --> CO["Phân tích từng vụ:<br/>dựng ví, tính phần thừa,<br/>thử với từng spoke V4"]
    J1 --> RE["Với từng vụ: cần nạp thêm<br/>bao nhiêu để không bị thanh lý"]
    CO --> J2[("Kết quả phân tích<br/>một dòng mỗi vụ")]
    RE --> J3[("Kết quả chi phí cứu")]
    CO -->|"có dòng bị lỗi mạng"| FIX["Xóa dòng lỗi,<br/>chạy lại đúng lệnh cũ"]
    FIX --> CO
    J2 --> ST["Tổng hợp số liệu"]
    J3 --> ST
    V4J[("Kết quả phân tích 235 vụ V4 thật")] --> ST
    ST --> REP["In báo cáo ra màn hình"]
    ST --> PG["Trang Cohort"]
```

| Bước | File |
|---|---|
| Quét | `scripts/scan_v3_liquidations.py` → `data/v3core_<tên>.json` |
| Phân tích từng vụ | `scripts/cohort.py` → `data/cohort_<tên>_final.jsonl` |
| Chi phí cứu | `scripts/rescue_cost.py` → `data/rescue_<tên>.jsonl` |
| Tổng hợp | `forensics/cohort_stats.py` (dùng chung cho báo cáo in ra và trang web, nên hai nơi luôn cùng số) |
| 235 vụ V4 thật | `data/v4_real_analysis.json`, xem mục 4 |

Chạy lại được: nếu script bị ngắt giữa chừng thì chạy lại đúng lệnh, nó bỏ qua những vụ đã làm. Dòng bị lỗi mạng được
ghi như dữ liệu và **không tự thử lại**, nên phải xóa dòng đó rồi chạy lại.

Khi đọc kết quả, các dòng đi qua bộ lọc sau:

```mermaid
flowchart LR
    RAW["Các dòng trong file kết quả"] --> E{"Dòng này<br/>bị lỗi?"}
    E -->|"có"| D1["Bỏ, chỉ đếm số lượng"]
    E -->|"không"| R{"Cùng ví đã bị thanh lý<br/>trong cùng block rồi?"}
    R -->|"có, đây là lần thứ hai trở đi"| D2["Bỏ, chỉ đếm số lượng.<br/>Lý do: ví này đã bị thay đổi bởi<br/>lần trước nên không dựng lại<br/>đúng được"]
    R -->|"không"| X{"Mô phỏng lệch<br/>vài wei so với thật?"}
    X -->|"có"| K1["Vẫn giữ, chỉ đếm số lượng"]
    X -->|"không"| K2["Giữ"]
    K1 --> USE["Dùng để tổng hợp"]
    K2 --> USE
```

Cách so V3 với V4: V4 trả nhiều nợ hơn mỗi lần gọi, nên so sánh **tỉ lệ bonus** (bonus chia cho nợ đã trả)
và **HF sau thanh lý**, không so tổng số tiền tuyệt đối. Ba cửa sổ block xem ở [cach-su-dung.md](cach-su-dung.md).

## 4. Dữ liệu Aave V4 thật

```mermaid
flowchart LR
    P["Đọc luật hiện hành<br/>của 13 spoke V4 từ chain"] --> PJ[("Bảng luật V4<br/>chụp ở block 26,170,919")]
    S["Quét mọi vụ thanh lý V4<br/>từ khi V4 ra mắt"] --> LJ[("235 vụ thanh lý V4 thật<br/>trong 227 giao dịch")]
    LJ --> G["Thử tái tạo từng vụ bằng<br/>bộ tính toán của dự án"]
    G --> GJ[("Kết quả thử:<br/>235/235 khớp từng wei,<br/>kèm cách đã khớp")]
    LJ --> R["Đo mức thanh lý thừa<br/>trên dữ liệu thật"]
    GJ --> R
    PJ -->|"tên tài sản"| R
    R --> RJ[("Kết quả phân tích V4 thật")]
    RJ --> PG["Trang Cohort, phần 5"]
    PJ --> CW["Kịch bản 'nếu là V4'<br/>ở trang Explain và Cohort"]
```

| Bước | File |
|---|---|
| Đọc luật V4 | `ingest/v4_params.py` → `data/v4_params.json` |
| Quét | `scripts/scan_v4_liquidations.py` → `data/v4_liquidation_logs.jsonl` (khoảng 14 nghìn lần hỏi, có lưu tiến độ để chạy tiếp) |
| Tái tạo (Gate 2) | `scripts/replay_v4.py` → `data/gate2_results.json` |
| Đo thanh lý thừa | `scripts/v4_real.py` → `data/v4_real_analysis.json` |

**Gate 2 là bài kiểm tra quan trọng nhất của phần V4:** nếu bộ tính toán của dự án tái tạo được đúng từng con số
của 235 vụ thật thì mới tin được khi dùng nó để hỏi "nếu là V4 thì sao" với các vụ V3. Mỗi vụ được thử tối đa bốn
cách, dừng ở cách đầu tiên cho ra kết quả giống hệt (cả 8 con số, từng wei):

```mermaid
flowchart TD
    START["Một vụ thanh lý V4 có thật"] --> C1["Cách 1: lấy trạng thái ngay trước block thanh lý,<br/>giả sử người thanh lý muốn trả càng nhiều càng tốt"]
    C1 --> Q1{"Kết quả có giống hệt<br/>dữ liệu thật?"}
    Q1 -->|"giống"| OK1["Xong: cách 1 đúng<br/>91 vụ"]
    Q1 -->|"không"| C2["Cách 2: như cách 1 nhưng giả sử họ chỉ<br/>yêu cầu trả đúng số nợ đã trả thật"]
    C2 --> Q2{"Giống hệt?"}
    Q2 -->|"giống"| OK2["Xong: cách 2 đúng<br/>27 vụ"]
    Q2 -->|"không"| C3["Cách 3: giá có thể vừa đổi trong cùng block,<br/>nên lấy giá từ chính giao dịch rồi thử lại như cách 1"]
    C3 --> Q3{"Giống hệt?"}
    Q3 -->|"giống"| OK3["Xong: cách 3 đúng<br/>79 vụ"]
    Q3 -->|"không"| C4["Cách 4: như cách 3 nhưng yêu cầu<br/>đúng số nợ đã trả thật"]
    C4 --> Q4{"Giống hệt?"}
    Q4 -->|"giống"| OK4["Xong: cách 4 đúng<br/>38 vụ"]
    Q4 -->|"không"| FAIL["Báo lệch và ghi rõ con số nào sai<br/>chưa xảy ra vụ nào"]

    classDef good fill:#d4f4dd,stroke:#2d8a4e
    classDef bad fill:#f8d7da,stroke:#b02a37
    class OK1,OK2,OK3,OK4 good
    class FAIL bad
```

Vì sao có hai kiểu "giả sử": sự kiện chỉ ghi số nợ **đã trả**, không ghi người thanh lý **đã yêu cầu** trả bao nhiêu.
Nên bộ tính toán phải thử đoán cả hai khả năng và xem khả năng nào ra đúng kết quả thật.
Module: `forensics/v4_gate2.replay_event`. Sau đó `v4_real.py` dùng đúng cách đã khớp của từng vụ để tính nợ tối thiểu,
nợ cần trả để đạt mục tiêu HF, HF sau thanh lý và bonus thực nhận (`forensics/v4_excess`).

## 5. Tìm các vụ thanh lý của một ví (trang Wallet)

```mermaid
flowchart TD
    IN["Địa chỉ ví và khoảng thời gian cần tìm"] --> V{"Địa chỉ hợp lệ?<br/>0x và 40 ký tự"}
    V -->|"không"| ERR["Báo lỗi, không tìm"]
    V -->|"có"| SLICE["Chia khoảng thời gian<br/>thành từng lát 1,000 block"]
    SLICE --> CH["Chia tiếp mỗi lát<br/>thành đoạn 100 block"]
    CH --> HIT{"Đoạn này đã từng quét<br/>và lưu lại chưa?"}
    HIT -->|"rồi"| GOT["Có danh sách sự kiện thanh lý của đoạn"]
    HIT -->|"chưa"| NET["Hỏi dRPC rồi lưu lại"]
    NET --> GOT
    GOT --> FILT["Giữ lại những sự kiện<br/>thuộc về ví đang tìm"]
    FILT --> MORE{"Còn lát nào<br/>chưa quét?"}
    MORE -->|"còn"| SLICE
    MORE -->|"hết"| TABLE["Bảng các vụ thanh lý của ví<br/>trong khoảng thời gian này"]
    TABLE --> OPEN["Người dùng chọn một vụ"] --> EXPL["Chuyển sang trang Explain"]
```

Chỉ tìm theo khoảng thời gian, không quét được toàn bộ lịch sử, vì nhà cung cấp miễn phí chỉ cho hỏi khoảng 100 block
mỗi lần (Alchemy chỉ 10). Việc lọc theo ví làm ở phía máy mình thay vì nhờ nhà cung cấp lọc, để dùng chung bản lưu với
các script phân tích nhóm: những khoảng đã quét trước đó trả về gần như tức thì. Module: `ingest/wallet.py`.

## 5b. Kiểm tra sức khỏe một ví V4 (trang V4 Health)

```mermaid
flowchart TD
    IN["Địa chỉ ví"] --> HEAD["Lấy số block mới nhất"]
    HEAD --> LOOP["Lần lượt từng thị trường con (spoke)<br/>trong 13 cái của V4"]
    LOOP --> ACC["Hỏi spoke: ví này có vị thế không,<br/>chỉ số sức khỏe và tổng nợ là bao nhiêu<br/>(1 lần hỏi)"]
    ACC --> HAS{"Có thế chấp<br/>hoặc khoản vay?"}
    HAS -->|"không"| NEXT["Bỏ qua spoke này"]
    HAS -->|"có"| READ["Đọc từng tài sản của ví trong spoke:<br/>số dư, nợ, giá, hệ số thế chấp,<br/>luật thanh lý của spoke"]
    READ --> POS["Ảnh chụp vị thế V4"]
    POS --> OWN["Công cụ TỰ tính lại chỉ số sức khỏe,<br/>tổng nợ, tổng thế chấp"]
    OWN --> SAME{"Trùng từng chữ số<br/>với số spoke báo?"}
    SAME -->|"không"| WARN["Cảnh báo đỏ, ẩn các phần bên dưới"]
    SAME -->|"có"| OK["Hiện thẻ của spoke"]
    OK --> D["Giá giảm bao nhiêu thì bị thanh lý"]
    OK --> R["Nạp thêm hoặc trả bớt bao nhiêu<br/>để đạt HF mục tiêu"]
    OK --> S["Kéo thanh trượt đổi giá<br/>rồi tính lại chỉ số sức khỏe"]
    S --> LIQ{"Chỉ số sức khỏe<br/>dưới 1.0?"}
    LIQ -->|"có"| SIM["Mô phỏng thanh lý bằng đúng công thức V4:<br/>trả bao nhiêu, lấy bao nhiêu, nợ xấu không"]
    LIQ -->|"không"| SAFE["Vẫn an toàn"]
    NEXT --> LOOP

    classDef bad fill:#f8d7da,stroke:#b02a37
    class WARN bad
```

| Bước | Module |
|---|---|
| Đọc ví | `ingest/v4_position.read_v4_wallet` (cùng các hàm đọc mà Gate 2 đã dùng) |
| Tự tính HF, nợ, thế chấp | `engine/v4_account.account` |
| Giá giảm bao nhiêu thì bị thanh lý | `engine/v4_account.fall_to_liquidation`, `rise_to_liquidation` (tìm nhị phân trên chính hàm tính HF) |
| Nạp thêm, trả bớt | `engine/v4_account.top_up_for_target`, `repay_for_target` (công thức đóng, rồi kiểm lại bằng số thật của hub và nhích lên nếu còn thiếu) |
| Thanh lý | `engine/v4_account.simulate_liquidation`, gọi lại `engine/v4_liquidation` đã khớp 235/235 sự kiện |
| Giao diện | `app/pages/4_V4_Health.py` |

Quy tắc **nợ xấu** của V4: khoản thế chấp cuối cùng cạn mà vẫn còn nợ thì phần nợ còn lại thành nợ xấu. "Thế chấp cuối cùng"
tính theo số thế chấp **hoạt động**: được bật, hệ số lớn hơn 0 **và có số dư**. Một tài sản được bật làm thế chấp nhưng
số dư bằng 0 không được tính. Định nghĩa này khớp số đếm mà chính spoke báo ở 297/297 trạng thái.

## 5c. Giao diện React và máy chủ API

Giao diện React không tự tính gì cả. Nó hỏi một máy chủ Python nhỏ (API), máy chủ đó gọi đúng bộ tính toán đã được kiểm chứng ở các mục trên.

```mermaid
flowchart LR
    BR["Trình duyệt<br/>giao diện React<br/>trong thư mục web"] -->|"hỏi số liệu qua /api"| API["Máy chủ API<br/>src/liqex/api"]
    API --> SV["Lớp chuyển đổi<br/>biến kết quả tính toán<br/>thành dữ liệu cho trang web"]
    SV --> CORE["Bộ tính toán và các bước đọc blockchain<br/>(các mục 2 đến 5b ở trên)"]
    CORE --> NET["Nhà cung cấp RPC<br/>và bộ nhớ đệm"]
    API -->|"cũng phục vụ"| UI["Các file giao diện đã build<br/>web/dist"]
    UI --> BR
```

Máy chủ cũng là nơi phục vụ chính trang web, nên chạy một lệnh là có cả hai. Khi phát triển giao diện thì chạy riêng hai bên, bên web tự chuyển các yêu cầu `/api` sang máy chủ Python.

### Khi mở trang Chi tiết vụ

Các phần được hỏi tách riêng và **song song**, để trang hiện dần thay vì chờ tất cả:

```mermaid
flowchart TD
    OPEN["Mở trang chi tiết vụ"] --> A["Yêu cầu 1: dựng lại vị thế và tính<br/>dòng tiền, phần thanh lý thừa,<br/>cảnh báo oracle, cách tránh,<br/>đối chiếu lệnh chuyển token"]
    A --> SHOW["Hiện ngay các thẻ chỉ số và tab Tóm tắt"]
    A --> B["Yêu cầu 2: hệ số 40 khối trước đó<br/>(chậm hơn, mỗi mốc là một lần hỏi blockchain)"]
    B --> CHART["Biểu đồ hệ số xuất hiện sau<br/>(trong lúc chờ có dòng Đang đọc)"]
    SHOW --> TAB{"Người dùng mở tab<br/>So sánh V3/V4?"}
    TAB -->|"có"| C["Yêu cầu 3: mô phỏng vị thế này<br/>trên từng thị trường con V4"]
    TAB -->|"chưa"| WAIT["Chưa hỏi, đỡ tốn lượt RPC"]
```

### Khi mở tab Kiểm chứng

Tab này chỉ hỏi thêm khi bạn mở nó. Mục đích: mỗi con số trên trang đều đi kèm cách để **bạn tự kiểm tra, không phải tin ta**. Nó làm ba việc:

```mermaid
flowchart TD
    OPEN["Mở tab Kiểm chứng"] --> RAW["Đọc lại số liệu thô trước vụ thanh lý<br/>(số dư gốc, chỉ số lãi, giá, ngưỡng)<br/>và giữ nguyên dạng số nguyên đầy đủ"]
    RAW --> SELF["Tự tính hệ số an toàn<br/>rồi so với con số chính Aave báo<br/>cho cùng ví, cùng thời điểm"]
    RAW --> CMD["Ghép sẵn lệnh cast call<br/>để bạn tự hỏi blockchain<br/>cùng câu hỏi đó"]
    SELF --> SAME{"Hai con số<br/>giống nhau?"}
    SAME -->|"giống"| OKK["Hiện cạnh nhau, ghi rõ trùng"]
    SAME -->|"lệch"| BAD["Vẫn hiện cả hai, không giấu"]
    RAW --> LABEL["Gắn nhãn cho từng nhận định:<br/>đọc từ chain, suy ra bằng công thức,<br/>hay chỉ là giả định"]
    LABEL --> LIM["Liệt kê những gì chưa được tính<br/>và những gì nhờ vào giả định"]
```

Ba điểm cần nhớ:

- **Vì sao số được viết đủ từng chữ số:** trình duyệt dùng số thực nên làm tròn mọi số quá lớn. Số dư và chỉ số lãi có tới 18 đến 27 chữ số, nên máy chủ gửi chúng dưới dạng chuỗi chữ và trang chỉ ghép dấu chấm dấu phẩy, không làm phép tính nào.
- **Vì sao có thể coi phép so sánh với `getUserAccountData` là bằng chứng độc lập:** đó là hàm của chính Aave, trả số liệu tính trên chain. Nếu công thức của ta sai thì hai số sẽ lệch.
- **Điều tab này không chứng minh được:** các mục "Giả định" (ví dụ "mức tối thiểu" dựa vào việc chọn đích hệ số 1,0), và giá oracle nếu nó thay đổi ngay trong block của vụ thanh lý (không lấy được bằng `cast call` thường). Các giới hạn này được ghi ngay trong tab.

### Khi mở danh sách các vụ thanh lý

Bảng hiện ngay khi biết có những vụ nào. Số liệu từng dòng (hệ số, nợ trả, thưởng, mức thanh lý thừa) tính riêng và đến dần:

```mermaid
flowchart TD
    LIST["Danh sách vụ thanh lý<br/>(thời gian, khối, cặp tài sản)"] --> TABLE["Bảng hiện ngay"]
    LIST --> Q["Xếp hàng tính số liệu cho 25 vụ đầu"]
    Q --> LIM["Chỉ tính 3 vụ cùng lúc<br/>để không làm nhà cung cấp RPC miễn phí quá tải"]
    LIM --> ROW["Mỗi dòng điền dần khi có kết quả"]
    ROW --> MEM["Kết quả nhớ trong phiên làm việc:<br/>chuyển giữa Tra cứu và Hồ sơ ví<br/>không phải tính lại"]
    TABLE --> MORE{"Còn vụ chưa tính?"}
    MORE -->|"có"| BTN["Nút Tính số liệu cho 25 vụ tiếp theo"]
    MORE -->|"không"| DONE["Xong"]
    BTN --> Q
```

Các số tổng ở trang Hồ sơ ví chỉ cộng những vụ đã tính, và trang ghi rõ "tính từ N/M vụ".

### Khi có lỗi

Mọi lỗi từ máy chủ đều có cùng một dạng và trang hiển thị bằng lời dễ hiểu, kèm nút Thử lại khi lỗi có thể do mạng:

| Tình huống | Mã trạng thái | Trang hiện |
|---|---|---|
| Địa chỉ hoặc mã giao dịch sai định dạng | 422 | Nói rõ cần định dạng nào |
| Giao dịch không tồn tại, hoặc không có vụ thanh lý của Aave V3 Core | 404 | Không tìm thấy giao dịch, hoặc giao dịch không có thanh lý |
| Giao dịch có nhiều vụ mà chưa chọn một vụ | 409 | Hãy chọn một vụ cụ thể |
| Số tính ở đây lệch số hợp đồng báo (ví V4) | 409 | Không mô phỏng, giải thích lý do |
| Nhà cung cấp RPC lỗi hoặc quá tải | 502 | Thử lại sau ít phút (không lộ địa chỉ RPC hay khóa) |
| Máy chủ API không chạy | không có | Nhắc chạy `uv run python -m liqex.api`, có nút Thử lại |
| Lỗi bất ngờ trong code | 500 | Lỗi nội bộ, chi tiết nằm trong nhật ký máy chủ |

Địa chỉ ví và mã giao dịch được kiểm tra ở máy chủ trước khi chạm blockchain; số yêu cầu chạm blockchain cùng lúc cũng bị giới hạn (mặc định 6).

## 5d. Credit Copilot: luồng chat và luồng stress

### Khi bạn gửi một câu hỏi trong Chat

Điểm mấu chốt: **LLM không tự tính con số nào**. Nó chỉ chọn công cụ để gọi; số liệu đến từ engine và chain, rồi bước
grounding kiểm từng con số trong câu trả lời.

```mermaid
flowchart TD
    A["Trang Chat gửi POST /api/chat<br/>(câu hỏi cuối + context có cấu trúc)"] --> B{"Request từ localhost?<br/>context hợp lệ?<br/>còn hạn mức token trong ngày?"}
    B -->|"không"| E1["Trả lỗi 403 / 422 / 429<br/>trang hiện lời tiếng Việt"]
    B -->|"có"| C["Agent gửi câu hỏi + danh sách tool cho LLM"]
    C --> D{"LLM muốn gọi tool?"}
    D -->|"có (tối đa vài vòng)"| T["Chạy tool thật: kiểm tham số,<br/>đọc chain / chạy engine V4, trả facts"]
    T --> C
    D -->|"không, đã có câu trả lời"| G["Grounding: mọi con số trong câu trả lời<br/>phải khớp một fact đã đọc"]
    G -->|"đủ căn cứ"| OK["Trả câu trả lời + facts (chip số) + link<br/>do máy chủ dựng"]
    G -->|"có số không truy được"| H["hidden = true: ẩn văn bản,<br/>chỉ trả bảng facts + cảnh báo"]
    C -.->|"LLM lỗi / chưa cấu hình"| E2["503 llm_unavailable<br/>(không lộ key hay tên model nội bộ)"]
```

- Chat chỉ đưa **tin nhắn người dùng cuối cùng** vào agent; các tin trước được kiểm giới hạn nhưng chưa dùng.
- Link ("Mở trong Mô phỏng V4"…) do máy chủ dựng từ các tool đã chạy thành công, LLM không được viết URL.
- Mỗi fact mang nhãn đọc từ chain / suy ra / giả định, và nguồn (tool, hợp đồng, block); đó là thứ hiện khi bạn bấm chip.

### Khi bạn chạy Stress test

```mermaid
flowchart TD
    S1["Trang Stress gửi POST /api/stress<br/>(địa chỉ hoặc vị thế mẫu + kịch bản)"] --> S2["Đọc vị thế V4 ở block gần nhất<br/>(ví thật) hoặc dựng từ vị thế mẫu"]
    S2 --> S3["Nạp đường giá đã dựng sẵn<br/>data/price_paths/{kịch bản}.json"]
    S3 --> S4["Với mỗi điểm giá: tính lại hệ số;<br/>nếu dưới 1 thì áp luật thanh lý V4 và ghi sự kiện"]
    S4 --> S5["Tính % giá trị vị thế thiếu đường giá<br/>(tài sản thiếu giữ nguyên giá)"]
    S5 --> S6["Trả các lần chạy, mọi lần gắn nhãn 'giả định',<br/>kèm danh sách giả định và giới hạn"]
```

Đường giá được dựng một lần bằng `scripts/build_price_paths.py` (đọc oracle của Aave V3 theo lưới block của từng đợt sập), không dựng lúc bạn bấm.
"So sánh thị trường con" chạy lại cùng vị thế với tham số của các spoke khác; đó là giả định, không phải điều từng xảy ra.
Nút "Hỏi Copilot về kết quả này" chỉ chuyển tham số đầu vào (địa chỉ/mẫu, kịch bản) sang Chat; Chat tự gọi tool stress để tính lại.

## 6. Hỏi dữ liệu blockchain và bộ nhớ đệm

```mermaid
flowchart TD
    Q["Cần đọc một thông tin từ blockchain"] --> KIND{"Thông tin thuộc loại nào?"}

    KIND -->|"Trạng thái tại một block<br/>số dư, nợ, giá..."| CC{"Đã từng hỏi đúng câu này<br/>và lưu lại chưa?"}
    CC -->|"rồi"| RET["Dùng bản đã lưu, không tốn lần hỏi nào"]
    CC -->|"chưa"| AL["Hỏi Alchemy"]
    AL -->|"trả lời được"| SAVE["Lưu lại vĩnh viễn"]
    AL -->|"lỗi mạng"| DR["Hỏi lại, các lần sau chuyển sang dRPC,<br/>chờ lâu dần, tối đa 5 lần"]
    AL -->|"giao dịch thử bị từ chối<br/>hoặc câu hỏi không hợp lệ"| ERR["Báo lỗi ngay, không hỏi lại"]
    DR --> SAVE
    SAVE --> RET

    KIND -->|"Danh sách sự kiện<br/>trong một đoạn block"| LC{"Đã từng hỏi đoạn này<br/>và lưu lại chưa?"}
    LC -->|"rồi"| RET
    LC -->|"chưa"| DL["Hỏi dRPC, mỗi lần khoảng 100 block"]
    DL -->|"bị từ chối vì đoạn quá dài"| NARROW["Rút ngắn đoạn rồi hỏi lại"]
    NARROW --> DL
    DL -->|"trả lời được"| SAVE2["Lưu lại"]
    SAVE2 --> RET

    KIND -->|"Chi tiết một giao dịch:<br/>biên nhận, giờ của block,<br/>các bước bên trong"| NC["Hỏi thẳng, KHÔNG lưu lại.<br/>Các bước bên trong luôn hỏi dRPC;<br/>biên nhận và giờ block hỏi Alchemy trước"]
    NC --> RET

    classDef warn fill:#fff3cd,stroke:#b8860b
    class NC warn
```

| Loại thông tin | Tên kỹ thuật | Lưu lại? |
|---|---|---|
| Trạng thái tại một block | `eth_call` | Có, vĩnh viễn. Khóa là (block, địa chỉ, câu hỏi). Block cũ không bao giờ đổi nên lưu mãi được. Bắt buộc phải là số block cụ thể, không chấp nhận "block mới nhất". |
| Danh sách sự kiện | `eth_getLogs` | Có. Tự rút ngắn đoạn khi nhà cung cấp từ chối. |
| Biên nhận, giờ của block, các bước bên trong giao dịch | `getTransactionReceipt`, `getBlockByNumber`, `debug_traceTransaction` | **Không.** Mỗi lần chạy lại đều hỏi lại. Nhiều khả năng đây là lý do chạy lại cohort vẫn mất khoảng 0.8 giây mỗi vụ và dễ gặp lỗi mạng (đây là suy luận, chưa đo riêng). |

Hai nhà cung cấp khác nhau: **Alchemy** đọc trạng thái lịch sử tốt nhưng chỉ cho tìm sự kiện trong 10 block và không có
tính năng xem bên trong giao dịch. **dRPC** cho tìm trong khoảng 100 block và có xem bên trong giao dịch.

**Cẩn thận:** không bao giờ tính block bằng "block mới nhất trừ N" ở chỗ lặp lại. Mỗi lần chạy ra một block khác nhau,
câu hỏi nào cũng "mới" nên bộ nhớ đệm mất tác dụng (đã gặp: 24 giây giảm còn 0.9 giây khi ghim block cố định).

## 7. Hai chỗ dễ nhầm trong cách tính

### Sự kiện chỉ ghi số nợ đã trả, không ghi người thanh lý đã yêu cầu bao nhiêu

Muốn tái tạo đúng một vụ, bộ tính toán phải đoán người thanh lý đã yêu cầu bao nhiêu. Nếu giới hạn đến từ việc ví
**hết thế chấp** (chứ không phải từ tỉ lệ cố định 50% của V3), thì chỉ khi giả sử "yêu cầu trả tối đa" mới ra đúng
từng wei. Cách xử lý (`attribution.replay_actual`):

```mermaid
flowchart TD
    EVT["Sự kiện cho biết: nợ đã trả,<br/>thế chấp người thanh lý nhận"] --> S1["Mô phỏng với giả sử:<br/>họ yêu cầu đúng số nợ đã trả"]
    S1 --> M1{"Kết quả giống hệt<br/>sự kiện thật?"}
    M1 -->|"giống"| U1["Dùng kết quả này"]
    M1 -->|"không"| S2["Mô phỏng với giả sử:<br/>họ yêu cầu trả tối đa"]
    S2 --> M2{"Giống hệt?"}
    M2 -->|"giống"| U2["Dùng kết quả này"]
    M2 -->|"không"| U3["Giữ kết quả lần đầu và đánh dấu<br/>là lệch, để còn nhìn thấy"]
```

### Khi một vụ thanh lý lấy hết thế chấp của ví

```mermaid
flowchart TD
    A["Thanh lý xong,<br/>tính xem ví còn gì"] --> Q{"Thế chấp bị lấy (kể cả phí)<br/>bằng đúng toàn bộ thế chấp của ví?"}
    Q -->|"không"| P["Chỉ trừ phần nợ đã trả"]
    Q -->|"có"| F{"Đang tính để hỏi<br/>'trả bao nhiêu thì đủ'?"}
    F -->|"không, tính hậu quả thật"| BD["Aave xóa toàn bộ nợ còn lại ở mọi tài sản.<br/>Phần chưa trả thành nợ xấu,<br/>giao thức chịu lỗ"]
    F -->|"có, chỉ giả định trả nợ"| P2["Chỉ trừ phần nợ đã trả,<br/>vì xóa nợ xấu không làm ví khỏe lên"]
```

(Công tắc này là tham số `burn_bad_debt` của hàm `apply_liquidation`.)

### Một số quy ước khác

- **Mọi số tiền là số nguyên** theo đơn vị nhỏ nhất của giao thức; số thập phân chỉ xuất hiện khi hiển thị.
  V3 tính tiền với 8 chữ số thập phân (1 USD = 100,000,000). V4 dùng thang lớn hơn nhiều (1 USD = 10^26).
- **Hai block:** trạng thái của ví lấy ở N-1, luật của từng tài sản lấy ở N, giá lấy từ chính giao dịch.
- **Mã nguồn hợp đồng đã đưa vào repo có hai bản.** Bản trên nhánh chính của Aave khác bản đang chạy trên mainnet ở
  cách làm tròn. Bộ tính toán theo bản đang chạy (`reference/v3_deployed_LiquidationLogic.sol`).
- **Không dùng con số tham số V4 từ diễn đàn thảo luận của Aave.** Mức thưởng 18–28% và mục tiêu HF 1.02–1.14 từng được
  bàn nhưng chưa bao giờ được triển khai. Luôn đọc từ chain.

## 8. Các cổng kiểm chứng

Mỗi cổng so kết quả của bộ tính toán với dữ liệu thật trên chain.

| Cổng | So cái gì | Kết quả | Chạy bằng |
|---|---|---|---|
| 1 | HF tự tính với số HF mà chính Aave báo | 200/200 khớp | `scripts/gate1.py` |
| 1b | Mô phỏng vụ thanh lý V3 với sự kiện thật | 200/200 khớp từng wei | `scripts/replay_events.py` |
| 2 | Bộ tính toán V4 với sự kiện V4 thật | 235/235 khớp từng wei | `scripts/replay_v4.py`, `tests/test_v4_gate2.py` |
| 3 | Dòng tiền với các lệnh chuyển token thật trong giao dịch | khớp trên ca mẫu (chưa chạy cả nhóm) | trang Explain, mục "Kiểm chứng" |
| 4 | Ca đã biết trước: oracle sai giá wstETH ngày 10/03/2026; luật 50% và 100% của close factor | đạt | `tests/test_capo.py`, `tests/test_v3_rules.py` |
| 5 | HF, nợ, thế chấp, số thế chấp hoạt động và số khoản vay do công cụ tính, với `getUserAccountData` của spoke V4 | 297/297 trùng từng chữ số (110 ví, 9 trên 13 spoke). Chưa có trạng thái nào có risk premium | `scripts/v4_health_gate.py`, `tests/test_v4_account.py -m network` |
| Bổ sung | Dự đoán "ví hết nợ sau thanh lý" với trạng thái thật trên chain | không có ca nào bộ tính toán báo hết nợ mà chain còn nợ | `tests/test_v3_rules.py -m network` |
