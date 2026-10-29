# Liquidation Explainer — Tiến trình hiện tại

Cập nhật: 2026-10-18. Block mainnet được ghim cho tham số V4: **26,170,919**. Tài liệu chi tiết nằm trong `docs/` (luồng chạy, cách sử dụng, vấn đề tồn đọng).

Kế hoạch gốc: `/Users/nguyenquocbao/.claude/plans/vast-doodling-gadget.md` (7 phase, 0–6).
Kế hoạch đã được cập nhật theo các phát hiện F2–F4 và kết quả Phase 0–5 (xem hai mục "Cập nhật" ở cuối file kế hoạch).

## 1. Trạng thái tổng quan

| Phase | Nội dung | Trạng thái |
|---|---|---|
| 0 | Nền tảng và verify tham số V4 từ chain | **Xong** |
| 1 | Forensics một ca V3, Gate 1 và Gate 3 | **Xong**: Gate 1 200/200, replay event 200/200 wei-exact; eMode 26/26; trang Explain có HF timeline (vi/en). Đã port nhánh bad debt (`hasNoCollateralLeft`: hết thế chấp thì mọi khoản nợ bị đốt và ghi thành deficit), khớp chain; `updateIsolatedDebt` cố ý không port vì chỉ đổi bộ đếm trần nợ toàn giao thức, không đổi vị thế người vay |
| 2 | Engine phản thực tế V4 và Gate 2 | **Gate 2 xong: 235/235 event V4 thật khớp từng wei** (không cần Foundry). Đã áp luật V4 lên cohort V3 bằng engine đã validate (Phase 3) |
| 3 | Cohort study hai đợt cascade | **Xong**: pipeline `scan_v3_liquidations.py` → `cohort.py` → `cohort_report.py`. Ba cửa sổ V3 Core, file cuối `data/cohort_{control_dec2025,cascade_oct2025,cascade_jan2026}_final.jsonl` (chạy với engine đã có bad debt và replay đúng ask); các bản cũ chuyển sang `data/superseded/`. Cascade 10/2025: 916 ca, 871 phân tích; đối chứng 12/2025: 54; cascade 01–02/2026: 4,520 ca |
| 4 | Kiểm chứng V4 trên dữ liệu thật | **Phân tích xong** trên 235 sự kiện / 227 tx (`forensics/v4_excess.py`, `scripts/v4_real.py`, kết quả `data/v4_real_analysis.json`, 5 test). Kết luận: chưa thấy giảm thanh lý thừa đo được; xem mục "Kết quả Phase 4" |
| 5 | CAPO, solver "nạp thêm X", SVR, chế độ nhập ví, narrative vi/en | **Gần xong, còn SVR**. Xong: solver `engine/survival.py` (nạp thêm thế chấp / trả bớt nợ tối thiểu, chính xác tới wei, tính trên trạng thái tại tx; có mục "Cần làm gì để không bị thanh lý?" trên trang Explain, 10 test). Ca mẫu 0x938df4dd: chỉ cần nạp ~$33 WETH, trong khi thanh lý lấy $2,967 bonus. **CAPO xong** (`forensics/capo.py`, 5 tài sản sinh lãi: wstETH, weETH, cbETH, rETH, sUSDe; ngưỡng 10 bps; banner trên trang Explain; 11 test gồm 2 ca vàng network). **Chế độ nhập ví xong** (`ingest/wallet.py` + `pages/2_Wallet.py`: tìm theo cửa sổ block, 4 cửa sổ preset đã có cache hoặc N ngày gần nhất, nút chuyển sang trang Explain; 8 test). **Chi phí cứu vào cohort** (`scripts/rescue_cost.py`, kết quả `data/rescue_<name>.jsonl`): xong cả ba cửa sổ. **Trang Cohort** (`pages/3_Cohort.py` + `forensics/cohort_stats.py`, 7 test) gom V3 thừa, V4 theo spoke, HF sau, chi phí cứu và V4 thật; **README.md** có hướng dẫn chạy và bảng độ tin cậy. **SVR chưa làm có chủ đích**: mô tả feed trên chain không đánh dấu SVR và chưa có danh sách feed SVR chính thức để làm chuẩn, nên phát hiện bằng cách đoán sẽ không kiểm chứng được |
| 6 | Paper | Sau cùng |

Kiểm thử: **288 test offline pass** (+16 test network: Gate 2, ca vàng CAPO, bad debt so với chain, HF V4 so với spoke), cộng 34 test web (`npm test`) và 58 kiểm tra trình duyệt (`npm run e2e`), `ruff` sạch. Chạy lại có cache mất khoảng 0.9s.

### Credit Copilot GĐ1 – Lát 1–2 (2026-10-29)

Kế hoạch: `docs/ke-hoach-credit-copilot-gd1.md`. Đã có:

- **Backend Copilot** (`src/liqex/copilot/`, `src/liqex/api/copilot_routes.py`): provider LLM tương thích OpenAI, agent (LLM → tool → engine → grounding), registry 7 tool + tool `stress_test`, grounding kiểm số, `POST /api/chat` (chỉ localhost, trần token theo ngày, link do máy chủ dựng), `POST /api/stress`.
- **Engine**: V4 `liquidate_and_apply`, engine stress test (đường giá → hệ số → sự kiện thanh lý).
- **Đường giá thật**: `data/price_paths/oct2025.json` (block 23.536.461–23.557.920, bước 25, 55 tài sản) và `jan2026.json` (24.351.128–24.394.065, bước 25, 60 tài sản), dựng bằng `scripts/build_price_paths.py` từ oracle Aave V3 Core.
- **Web**: trang `#/learn`, `#/stress`, `#/chat`; nút qua lại Mô phỏng ↔ Chat và Stress ↔ Chat; nav 6 mục, không tràn ngang ở 390px.
- **Eval**: `scripts/eval_copilot.py --offline` 26/26 (LLM giả + tool thật; chỉ chứng minh đường ống, không đo chất lượng model). `scripts/llm_probe.py` để dò model.
- **Kiểm thử (2026-10-29)**: 734 test offline pass (+16 network bỏ qua), 106 test web, `ruff check` sạch, `tsc` sạch. E2E `web/e2e/smoke.mjs` **89/89 PASS** (chạy API cổng riêng, đọc chain thật qua dRPC); phần mới (12a–12d) kiểm Stress, hai nút qua lại, Chat với `/api/chat` giả (chip số, link, `hidden`, 503), nav và 390px. Timeout chờ RPC nay là `E2E_RPC_TIMEOUT` (mặc định 240000 ms).

Còn thiếu:

- **Chưa có LLM chạy được**: tài khoản OrcaRouter chưa mở model (cần liên kết GitHub/nạp tiền), nên chat thật trả 503 `llm_unavailable`. Chưa chạy eval live, chưa ghim `LLM_MODEL`.
- Chat chỉ dùng tin nhắn người dùng cuối; mọi run stress gắn nhãn "giả định"; tham số spoke ghim của WETH/wstETH áp cho mọi tài sản; đọc ví V4 chậm (~44–60s) khi thiếu Alchemy; 17–19 file Python chưa theo `ruff format`. Chi tiết: `docs/ton-dong.md` (C25–C30, D14).

## 2. Phát hiện (tái lập được từ engine)

Chi tiết đầy đủ nằm ở `memory/findings.md` và `reference/NOTES.md`.

- **F1 — V3 thanh lý thừa ~2.27x** ở ca cơ sở tổng hợp. Close factor cho phép trả 8,500 USDC, mức tối thiểu để HF = 1.0 là 3,738 USDC. Đã verify bằng bisection với luật hợp đồng chính xác.
- **F2 — Bonus động của V4 thực tế gần như phẳng trên mainnet.**
  - `liquidationBonusFactor` chỉ nhận 8000, 9000 hoặc 10000.
  - Chênh lệch min–max lớn nhất là 130bps, và bằng 0 ở các spoke dùng 10000.
  - Max bonus thực tế từ 1.00% đến 8.33%, không phải 18–28% như thảo luận governance.
  - **Không được trích dẫn các khoảng giá trị trên diễn đàn governance.**
- **F3 — Ràng buộc feasibility có thật nhưng không bao giờ bị chạm.** Headroom tối thiểu là 238bps trên 31 reserve thế chấp.
- **F4 — Tham số quyết định là target health factor (1.0137 đến 1.3075), không phải bonus.**
  - Ở mức nguy khó nhẹ (HF 0.95–1.0), V4 trả ~75% nợ trong khi V3 chỉ cho 50%, nên V4 **tệ hơn** cho người vay.
  - Dưới HF 0.95, V4 thắng nếu bonus của spoke thấp hơn 5% của V3.
  - Dấu của kết quả phụ thuộc spoke: BlueChip/WETH 4.44% (V4 tốt hơn) và Main/WETH 5.55% (V4 tệ hơn).
  - Dấu không đổi dù chọn mapping `v3_threshold` hay `preset`.
  - Giả thuyết giữ hai chiều.
- **F5 — Differential test với mainnet bắt được lỗi port.** Bản Python clamp bonus về mức tối thiểu khi HF ≥ 1e18, trong khi hợp đồng revert panic `0x11`. Đã sửa bằng `v4_rules.BonusUnderflow`. Kết quả khớp **198/198** trên 6 spoke, 22 reserve thế chấp và 9 mức HF.
- **F7 — Ca thật `0x938df4dd…` (block 24,365,203): thanh lý thừa ~275x.** HF lúc thanh lý 0.99977 (do oracle cập nhật cùng block, HF cuối block N−1 là 1.00228). Chỉ cần trả ~215.84 USDC để HF = 1.0, liquidator trả 59,354.60 USDC và lấy $62,304.77 collateral (bonus $2,966.89, trong đó $296.69 cho treasury). Thừa: $62,078 collateral, $2,956 bonus.
- **F8 — Source V3 vendored từ `main` KHÔNG phải code đang chạy trên mainnet.** Bản deployed (solc 0.8.27) dùng `percentMul`/`percentDiv` half-up trong `_calculateAvailableCollateralToLiquidate`; `main` dùng Floor/Ceil, lệch 2 wei so với event thật. Engine đã theo bản deployed và khớp wei-exact (nợ và collateral). Xem `reference/PROVENANCE.md`.
- **F9 — Gate 1 và replay trên 200 ca cascade (mẫu ngẫu nhiên seed 1, mỗi ví đúng 1 lần bị thanh lý).**
  - Gate 1 (`scripts/gate1.py`): HF và 4 trường khác của engine khớp `getUserAccountData` tại cuối block N−1 trên **200/200**, 0 lỗi.
  - Replay (`scripts/replay_events.py`): với giá lấy từ trace tx, nợ trả và collateral của liquidator khớp event **200/200 tới từng wei**.
  - 143/200 ca có HF ≥ 1 ở cuối block N−1, nhưng cả 200 ca có HF < 1 lúc tx chạy. Oracle update cùng block là hiện tượng phổ biến trong cascade, không phải ngoại lệ, nên dùng giá từ trace là bắt buộc.
  - Event ghi `debtToCover` *sau khi* contract đã cắt, nên yêu cầu gốc của liquidator không biết được. 192 ca khớp khi hỏi đúng số nợ đó, 8 ca chỉ khớp khi hỏi `uint256.max` (contract tự cắt theo số dư collateral, lệch vài wei nếu truyền lại số đã cắt). Đây là điểm yếu của cách replay, không phải lỗi engine.
  - **Giới hạn:** chỉ 2/200 ca có eMode (category 2) và 0/200 ca `receiveAToken`, nên nhánh eMode gần như chưa được kiểm tra. Mẫu chỉ là ví bị thanh lý một lần, chưa có ca nhiều reserve phức tạp hay HF<0.95 được lọc riêng.
- **F6 — rsETH bị vô hiệu hóa, không bị delist.** Spoke KelpE vẫn liệt kê rsETH với `collateralFactor = 0` ở `dynamicConfigKey = 1`.

## 2b. MVP hiện tại

Chạy: `uv run streamlit run src/liqex/app/main.py`, mở trang **Explain**, dán tx hash thanh lý V3 Core.
Trang hiển thị: HF lúc bị thanh lý, bảng "tiền đi đâu", mức thanh lý thừa so với tối thiểu, bảng "nếu ở V4" theo từng spoke live (cảnh báo: **chưa qua Gate 2**), và phần Verification (engine vs event, Transfer logs).
Ca mẫu: `0x938df4dd32ef79315d915e25665a96294bdb34d4daabeb608ecbea31c6e4ef5f`. Ở ca này V4 tốt hơn ở BlueChip (tiết kiệm $313) và tệ hơn ở Main (mất thêm $893); V4 trả nợ nhiều hơn V3 ($66–77k so với $59k), khớp F4.
Giao diện **mặc định tiếng Việt**, đổi sang English ở selectbox trong sidebar. Mọi chuỗi nằm ở `src/liqex/app/i18n.py` (`t(key, **fmt)`); `tests/test_i18n.py` kiểm tra mỗi key đều có đủ ngôn ngữ và placeholder khớp nhau.
**Giải thích cho người chưa biết web3:** trang chủ (`app/main.py`) có phần "Giải thích từ đầu" 7 bước (Aave là gì, ví dụ Lan đi vay, health factor, thanh lý, close factor, V4, cách dùng) và bảng thuật ngữ. Trang Explain mở đầu bằng "Câu chuyện của vụ này" viết bằng số thật của vụ đó, có tooltip cho từng metric và một dòng "cách đọc" dưới mỗi bảng/biểu đồ. Ví dụ của Lan là số giả định (trả tối thiểu khoảng 2,960 USD so với 6,000 USD theo close factor).
Mới kiểm tra bằng `AppTest` của Streamlit, chưa xem trên trình duyệt.
Chưa có: nhập địa chỉ ví, HF timeline, cohort, CAPO, solver "nạp thêm X", SVR.

## 3. Bản đồ file

```
liqud-ex/
  .env                         # ALCHEMY_RPC_URL (URL đầy đủ), FALLBACK_RPC_URL, LIQEX_DATA_DIR
  data/v4_params.json          # dump 13 spoke / 75 reserve @ 26,170,919
  reference/                   # Solidity vendored + PROVENANCE.md (sha256) + NOTES.md (Q1–Q5)
  src/liqex/
    config/addresses.py        # V3 markets, V4 hubs/spokes, topic LiquidationCall V3
    chain/{rpc,abi,cache,logs}.py
    ingest/{v4_params,v3_liquidations,v3_position,tx_trace}.py
    forensics/{reconstruct,attribution,transfers}.py
  scripts/{gate1,replay_events}.py   # kết quả ở data/gate1_results.json, data/replay_results.json
  data/cascade_liquidations_v3core.json   # 4,520 event của cascade 31/01–05/02/2026
    app/main.py, app/pages/1_Explain.py   # Streamlit
    engine/{math,types,v3_rules,v4_rules,min_necessary,counterfactual}.py
  tests/
    conftest.py                # load_dotenv()
    fixtures.py                # LT 8250 tổng hợp (Core WETH thật là 8300)
    test_v4_counterfactual.py  # gồm TestLiveMainnetParameters (6 test)
    test_v4_differential.py    # network, 198/198
    test_attribution.py        # waterfall, excess, Gate 1/3 trên ca mẫu (network)
    test_logs.py
```

Chưa có: `foundry/` (không cần), `ingest/oracle.py` (CAPO).

## 4. Còn chưa verify

- ~~Scaling `totalDebtValueRay`~~ **Đã xác nhận.** `Value` có 26 chữ số thập phân mỗi USD (`SpokeUtils.toValue = amount * price * 10**(18-decimals)`, giá oracle 8 chữ số), nên `DUST_LIQUIDATION_THRESHOLD = 1000e26`. Đây KHÁC đơn vị base-currency 8 chữ số của `v4_rules.DUST_LIQUIDATION_THRESHOLD_BASE`; module mới `engine/v4_liquidation.py` dùng đúng đơn vị 1e26. `debt_to_target_health_factor` cũ trong `v4_rules.py` là dạng đại số chưa validate, không dùng cho Gate 2.
- ~~Layout event `LiquidationCall` V4~~ **Đã xác nhận** từ `ISpoke.sol` L261-273. Decoder: `ingest/v4_liquidations.py`.
- ~~Quét log V4~~ **Xong** (24,766,692 → 26,170,919): **235 event, 227 tx** (Main 132, BlueChip 79, Gold 11, Forex 11, EtherFiE 2) trong `data/v4_liquidation_logs.jsonl`. Block đầu 24,901,168, block cuối 26,170,409.
- **Gate 2: 235/235 = 100% khớp từng wei** trên cả 8 trường (`debtAmountRestored`, `drawnSharesLiquidated`, 3 trường `premiumDelta`, `collateralAmountRemoved`, `collateralSharesLiquidated`, `collateralSharesToLiquidator`). Chạy: `uv run python scripts/replay_v4.py` (kết quả `data/gate2_results.json`). Code: `engine/v4_liquidation.py` (port `_calculateLiquidationAmounts`, trích dẫn số dòng), `ingest/v4_state.py` (đọc state), `forensics/v4_gate2.py` (replay hai lượt).
  - Phương pháp: đọc state tại N-1 nhưng ghi đè `block.timestamp` thành timestamp của N (`eth_call` với `blockOverrides.time`, đã thử trên Alchemy và dRPC) để lãi và tỷ giá share của hub đúng lúc giao dịch chạy. Lần đầu (không ghi đè) lệch 1 share ở ca đầu tiên.
  - Lượt 1 dùng state N-1; nếu không khớp (thường do oracle cập nhật cùng block, HF ở N-1 còn > 1) thì lượt 2 lấy giá từ `debug_traceTransaction` và tính lại HF/tổng nợ cục bộ theo `Spoke._processUserAccountData`. Chỉ lượt 1: 118/235; cần lượt 2: 117/235.
  - `debtToCover` không có trong event nên được suy ra: thử "không giới hạn" (đường target HF; 170 ca) rồi `debtToCover = debtAmountRestored` (đường bị chặn bởi yêu cầu của liquidator; 65 ca). Việc phân loại này là suy luận, không đọc từ calldata.
  - **Giới hạn của kết luận:** (1) trong 235 ca, `premiumRestoredRay` đều bằng 0, nên nhánh premium chưa được dữ liệu thật kiểm chứng (chỉ có test tổng hợp). (2) Độ phủ nhánh đo bằng `scripts/branch_coverage.py`: quy tắc dust làm đổi kết quả ở 123/235 ca, trả hết nợ 136/235, lấy hết collateral 21/235, 16 cặp (spoke, collateral reserve) khác nhau; premium debt = 0 ở cả 235 ca (không chỉ `premiumRestoredRay`). (3) Chỉ 5 spoke có thanh lý; 8 spoke còn lại chưa có ca nào. (4) Chưa mô hình overflow `mulDivDown` của rsETH (ca này CF=0).
- Foundry không cần cho Gate 2 (view function của spoke/hub đủ). Chưa cài.

### Kết quả Phase 3 sơ bộ (cascade 10/2025, Core pool, 871 ca)

- V3 thanh lý thừa: 90% ca vượt 1.05× mức tối thiểu (trung vị 7.2×, p90 92.8×). Bonus thừa $3.85M trên tổng nợ trả $112M.
- Bonus rate V4 thấp hơn V3 ở BlueChip/Forex/Ethena/EtherFi/LidoE (1–4%), ngang hoặc cao hơn ở Main (WETH 5.15% vs 5%, AAVE 8.2% vs 7.5%). Phân loại từng vị thế: 317 `v4_worse`, 259 `parameter_dependent`, 107 `v4_better`.
- Không dùng tổng "tiền tiết kiệm" tuyệt đối để kết luận: V4 trả nợ nhiều hơn mỗi lần gọi (wstETH gấp ~28×), nên mất mát tuyệt đối bị lệch theo quy mô. Dùng bonus rate, tỉ lệ nợ trả và HF sau thanh lý.
- Hạn chế: ánh xạ V3→V4 chưa được validate (không premium, hub 1:1); 45 ca lặp trong cùng block bị loại; 32 ca khớp wei chỉ khi ask = uint256.max.

### Kết quả Phase 3: ba cửa sổ V3 Core (bonus thừa = phần người vay thật sự mất)

| | Oct 2025 cascade | Dec 2025 đối chứng | Jan–Feb 2026 cascade |
|---|---|---|---|
| Ca phân tích | 871 | 54 | 4,298 |
| Nợ trả | $112.4M | $5.5M | $293.0M |
| Vượt 1.05× mức tối thiểu | 90% | 98% | 96% |
| Tỉ lệ trung vị so với tối thiểu | 7.2× | 41× | 28× |
| Bonus thừa | $3.85M (3.43% nợ trả) | $0.27M (4.91%) | $13.78M (4.70%) |
| HF lúc bị thanh lý, trung vị | 0.986 | 0.997 | 0.997 |
| Ca có HF dưới 0.95 | 29% | 19% | 5% |
| HF sau V3 thực tế, trung vị | 1.114 | 1.163 | 1.126 |
| Còn dưới 1.0 sau V3 thực tế | 20.1% | 3.7% | 5.8% |
| Bonus thừa / nợ trả, khoảng tin cậy 95% (bootstrap) | 3.43% (2.82–3.96) | 4.91% (4.36–5.89) | 4.70% (4.56–4.84) |

- Số liệu Jan–Feb ở trên là bản cuối (4,520 ca, 0 lỗi): các chỉ số tiêu đề giống bản chạy trước; chỉ HF sau thanh lý đổi nhẹ (còn dưới 1.0: 6.1% → 5.8%) do engine bad debt và replay đúng ask.
- V3 thanh lý thừa ở cả ba cửa sổ, và bonus thừa chiếm khoảng 3.4% đến 4.9% số nợ trả. Khoảng tin cậy của Oct và Jan không chồng nhau, nhưng đừng diễn giải thành khác biệt về hành vi: hai cửa sổ khác cơ cấu vị thế (Oct có 29% ca HF dưới 0.95, Jan chỉ 5%). Đợt cascade 10/2025 sâu hơn (nhiều ca HF dưới 0.95, close factor 100%) nên tỉ lệ trung vị thấp hơn; đừng đọc đó như "ít thừa hơn".
- V4 theo spoke (Jan–Feb, WETH): BlueChip bonus 4.00% so với 5.0% của V3; Main 5.01%, ngang V3, và V4 tệ hơn V3 ở 83% vị thế. Cùng hình dạng như Oct: dấu của kết quả đổi theo spoke. Phân loại 3,943 vị thế có thế chấp được liệt kê ở V4: 2,582 `parameter_dependent`, 727 `v4_better`, 634 `v4_worse`.
- HF sau V4: về đúng target của spoke (BlueChip 1.174, Main 1.24, LidoE 1.014); ETH/BTC còn dưới 1.0 sau thanh lý chỉ 0.0–0.1%, so với 5.8% sau V3 thực tế. Nhóm stable (Forex, Main/USDC, USDT) vẫn 7–10% còn dưới 1.0, có thể do ánh xạ LT↔CF.
- 67 ca mới thêm khi sửa lỗi Jan đều là thế chấp BAL (không spoke V4 nào liệt kê). Toàn bộ nhóm BAL ở Jan gồm 255 lệnh nhưng chỉ từ **3 ví** mất khả năng thanh toán (HF trước thanh lý trung vị 0.72), bị thanh lý thành nhiều lát nhỏ (trung vị ~$1,700 mỗi lệnh; tỉ lệ so với mức tối thiểu của cả vị thế trung vị 0.009×). Bỏ nhóm này thì tỉ lệ vượt 1.05× của Jan là 99.6% thay vì 96%. Chi tiết: `docs/ton-dong.md` mục B4 và B6.
- Lỗi đã sửa: file nguồn Jan thiếu `log_index` nên 209 ca (một ví bị nhiều lệnh trong cùng tx) báo `LookupError`. Quét lại bằng `scan_v3_liquidations.py` (nguồn mới `data/v3core_cascade_jan2026.json`) rồi chạy lại đúng 209 ca; 142 ca trong đó là lặp trong block và bị loại như thường lệ.
- Cột "saved $" theo nhóm HF trong báo cáo bị lệch theo quy mô (V4 trả nợ nhiều hơn mỗi lần gọi), không dùng để kết luận.
- Hạn chế: ánh xạ V3→V4 chưa validate (không premium, hub 1:1); chỉ V3 Core; 222 ca lặp trong block ở Jan bị loại.

### Chi phí để tránh bị thanh lý (nạp thêm thế chấp, tại đúng thời điểm tx)

| | Dec 2025 đối chứng | Oct 2025 cascade | Jan–Feb 2026 cascade |
|---|---|---|---|
| Ca tính được (bỏ ca "vô vọng": top-up lớn hơn cả khoản nợ) | 53 | 862 (9 vô vọng) | 4,287 (11 vô vọng) |
| Top-up so với thế chấp đang giữ, trung vị | 0.32% | 1.35% | 0.31% |
| Top-up so với thế chấp, p90 | 22.6% | 23.8% | 1.32% |
| HF 0.99–1.0 | 0.27% | 0.27% | 0.26% |
| HF 0.95–0.99 | 2.2% | 2.2% | 1.5% |
| HF dưới 0.95 | 22.9% | 16.4% | 45.8% |
| Thiệt hại tránh được lớn hơn vốn cần nạp | 83% | 55% | 92% |
| Thanh khoản cần / bonus mất | $37K / $280K | $92.3M / $6.8M | $67.0M / $15.6M |

- Nghĩa là: với phần lớn vị thế (HF trong [0.99, 1.0), 87% số ca ở Jan), chỉ cần nạp thêm khoảng 0.26% giá trị thế chấp để không bị thanh lý. Với vị thế đã sụp sâu (HF dưới 0.95) cần 16–46%, đây là điểm các cảnh báo sớm không còn cứu được. Jan ít vị thế sụp sâu (5%) hơn Oct (29%) nên mức trung vị thấp hơn.
- **Không đọc "thanh khoản cần" như chi phí.** Tiền nạp thêm vẫn là của người vay, còn bonus là giá trị mất đi. Hai con số chỉ cho biết quy mô vốn cần có so với thiệt hại tránh được: ở Oct, thiệt hại tránh được lớn hơn vốn cần ở 55% ca (đối chứng: 83%).
- Đây là mức tối thiểu phía giao thức, tính tại trạng thái của tx (đáy của đợt giảm giá). Chưa tính giới hạn supply cap, số dư ví, và thời gian phản ứng của người vay.

### Hướng ứng dụng V4, bước 1: trang V4 Health (2026-10-16)

Làm việc trực tiếp với vị thế V4 thật nên **không còn phụ thuộc giả định ánh xạ V3→V4**.
- **Engine thuần** `engine/v4_account.py`: HF, sốc giá, khoảng cách tới thanh lý, nạp thêm/trả bớt tối thiểu, mô phỏng thanh lý (dùng lại `engine/v4_liquidation` đã khớp 235/235), quy tắc nợ xấu của hợp đồng. **Đọc ví** `ingest/v4_position.py`: 13 lần hỏi để dò spoke, khoảng 30 lần cho mỗi spoke có vị thế. **Trang** `pages/4_V4_Health.py` (vi/en).
- **Gate 5** (`scripts/v4_health_gate.py`): HF, tổng nợ, tổng thế chấp, số thế chấp hoạt động và số khoản vay do công cụ tính **trùng từng chữ số** với `getUserAccountData` ở **297/297 trạng thái** (107 ở block hiện tại, 190 ở block lịch sử; 110 ví; 9 trên 13 spoke; 247 trạng thái có nợ; 95 có từ 2 khoản vay). **Không trạng thái nào có risk premium**, nên nhánh premium chưa được kiểm chứng ở cả bước tính HF lẫn mô phỏng. Trang tự đối chiếu từng ví với số chain báo, ẩn phần khuyến nghị nếu lệch, và hiện cảnh báo khi ví có premium.
- **Hai lỗi tìm ra khi dùng ví thật** (đều đã có test hồi quy): (1) quy tắc nợ xấu đếm số tài sản được bật cờ thế chấp, trong khi spoke đếm theo thế chấp *hoạt động* (cờ bật, hệ số > 0, có số dư; khớp 297/297); ví bật cờ WETH nhưng số dư 0 nên bị bỏ sót nợ xấu. (2) Trang hiện thanh trượt cho tài sản có số dư 0, kéo mà HF không đổi, gây hiểu lầm.
- **Chưa làm:** cảnh báo tự động theo thời gian thực; kiểm chứng ví có risk premium; đo thời gian đọc ví; chạy song song 13 spoke.

### Giao diện React theo thiết kế dark mode (2026-10-18)

Thiết kế nhận từ Figma Make (`Dark Mode Dashboard Design`) là prototype React với toàn số liệu mẫu. Đã chép vào `web/` (bỏ các plugin riêng của Figma), nối với một **API Python** (`src/liqex/api`, FastAPI) bọc đúng bộ tính toán đã kiểm chứng. Bản Streamlit vẫn giữ.
- **Đã nối dữ liệu thật:** Trang chủ, Tra cứu (theo ví hoặc theo giao dịch), Chi tiết vụ (3 thẻ), Hồ sơ ví (xuất CSV), Mô phỏng V4 trực tiếp (thay công thức tự chế của thiết kế bằng engine V4 đã kiểm chứng). Nút MetaMask giữ lại, chỉ để điền sẵn địa chỉ.
- **Cố ý chưa nối:** Tổng quan và So sánh V3/V4. Số liệu mẫu trong thiết kế mâu thuẫn kết quả thật (thanh lý thừa 68,4% so với 90–98%; V4 thật $18,4M so với $4,43M nợ) nên hai trang bị bỏ; nội dung có ở trang Cohort của Streamlit.
- **Phát hiện khi đối chiếu thiết kế:** ví mẫu `0x4622f68a…d259` trong thiết kế là địa chỉ không có thật (chỉ trùng phần rút gọn với ví thật `0x46224aDc…d259`); khoảng ngày các giai đoạn trong thiết kế sai (ví dụ "01–31/10/2025", thật là 09–11/10/2025). Các số của ca mẫu (HF 0,99977, $59.337,88, $2.966,89, phí $297, người thanh lý $2.670) thì khớp.
- **Lỗi thật tìm ra khi kiểm thử** (đều đã sửa, có test): (1) tx có `log_index` không tồn tại bị báo "nhiều vụ" (409) thay vì "không khớp" (404), do kiểm tra chữ "match" trong thông báo lỗi; (2) tx không tồn tại bị báo là lỗi RPC (502) thay vì 404, nay có `TxNotFoundError`; (3) hộp thoại ví không tự đóng sau khi kết nối; (4) chữ "Đọc vị thế" khớp cả đoạn mô tả (lỗi của kịch bản kiểm thử, không phải của ứng dụng).
- **Kiểm chứng:** 49 test offline cho API; 21 test web (đã phá thử 2 chỗ để chắc test bắt được lỗi); 31 kiểm tra trên Chrome thật (nhập sai/đúng, đổi tab, nút Back, tải lại, ví 45 vụ với số liệu đến dần, xuất CSV/JSON, mô phỏng −30% ra nợ xấu $10,86, MetaMask giả, API tắt rồi thử lại, màn hình điện thoại không tràn ngang).
- **Giới hạn:** API không xác thực (chỉ dùng trên máy cá nhân); cửa sổ "N ngày gần nhất" không có thanh tiến độ; mọi thời gian theo UTC; tải phông từ Google Fonts. Chi tiết: `docs/ton-dong.md` mục C12–C19 và D9–D13.

### Lớp bằng chứng và diễn giải khách quan (2026-10-19)

Yêu cầu: thông tin quá một chiều, cần khách quan hơn và người dùng tự kiểm chứng được. Diễn giải ra hai vấn đề: (1) số liệu không có cách kiểm tra; (2) chỉ có góc nhìn người vay và kết luận đọc như sự thật.
- **API:** `api/evidence.py` + endpoint `/api/case/evidence`: sổ cái từng tài sản (số dư gốc, chỉ số lãi, giá, ngưỡng) dưới dạng **chuỗi số nguyên** (JS mất độ chính xác trên 2^53), hệ số tự tính so với `getUserAccountData` tại block trước, giá block trước và lúc giao dịch, luật close factor (tối thiểu / thực trả / tối đa), ba bên (người vay, người thanh lý, giao thức) kèm phí gas, lệnh `cast call` cho từng đầu vào, danh sách giới hạn, ba nguồn ngoài trích nguyên văn (đọc 2026-10-19). `v4_position_evidence` cho trang Mô phỏng V4.
- **Giao diện:** tab "Kiểm chứng" mới; nhãn Đọc từ chain / Suy ra bằng công thức / Giả định trên từng nhận định; thang tối thiểu–thực trả–tối đa; so sánh V3/V4 bằng nhiều thước đo song song (nợ trả, tỉ lệ thưởng, hệ số sau, tổng thưởng) với ngưỡng coi là "ngang nhau" (`RATE_TOL` 0,05 điểm %, `LOSS_TOL` 1%), **bỏ nhãn "tốt hơn/kém hơn"**; khung xác minh ở trang Mô phỏng.
- **Kiểm chứng:** 288 test offline (thêm `tests/test_evidence.py`, mở rộng `tests/test_api.py`); 34 test web; 58 kiểm tra Chrome thật (tính lại hệ số bằng BigInt từ chuỗi trong bảng và khớp con số báo; nút Sao chép chép đúng lệnh đang hiển thị; số lệnh chuyển token khớp). Phá thử `evidence.py` 3 chỗ: 2 chỗ ban đầu không bị bắt (ranh giới đúng $2.000, tỉ lệ so với mức tối đa) nên đã thêm 2 test, sau đó cả 3 đều bị bắt.
- **Giới hạn mới:** `docs/ton-dong.md` mục C20–C24 (nguồn ngoài có thể lỗi thời, giá cùng block không tái lập bằng `cast call`, "mức tối thiểu" phụ thuộc đích HF 1,0, phần người thanh lý là mức tối đa không phải lợi nhuận, yêu cầu bằng chứng chậm).

### Kiểm chứng nhánh bad debt và trạng thái "đóng hẳn" so với chain

- Điều kiện của hợp đồng: giá trị thế chấp bị lấy (cả phí) bằng đúng tổng thế chấp thì mọi khoản nợ của ví bị đốt, phần chưa trả ghi thành deficit. Engine port điều kiện này trong `apply_liquidation` (tắt được bằng `burn_bad_debt=False` khi tính "mức tối thiểu", vì xóa nợ xấu không phải là trả nợ).
- Trên Oct 2025 + đối chứng: 30/30 vụ engine dự đoán hết thế chấp đều có nợ bằng 0 sau block N trên chain. Với toàn bộ 922 ca: 0 ca engine báo "đóng hẳn" mà chain còn nợ, và chỉ 2 ca ngược lại, cả hai là ví bị thanh lý 2 lần trong cùng block nên trạng thái cuối block gồm cả lần sau (test hồi quy loại các ví này).
- Lỗi tìm ra khi kiểm chứng: ca thanh lý bị giới hạn bởi thế chấp (ask = uint256.max) được replay bằng `debtToCover` của event nên lệch vài wei phí giao thức. `attribution.replay_actual` giờ thử cả hai ask và chọn cái khớp event; số ca "replay lệch" ở Oct giảm từ 32 xuống 1. Các số HF-after cũ bị ảnh hưởng nên cả ba cohort đã chạy lại.
- Thanh lý lấy sạch thế chấp: 5/54 ở đối chứng, 25/871 ở Oct (ước tính nợ không trả được: $65K và $143K). Ca lớn nhất đối chứng: $65K nợ trên $2 thế chấp.

### Kết quả Phase 4 (V4 thật, 235 sự kiện, 227 tx, nợ trả $4.43M)

- **Mẫu rất êm:** 217/235 vụ có HF trước thanh lý trong [0.99, 1.0); chỉ 5 vụ dưới 0.95. Chưa có đợt sụp mạnh nào trên V4 trong dữ liệu này, nên không so được với hai đợt cascade V3. Đối chứng đúng là cửa sổ yên tĩnh 12/2025 của V3 (HF trung vị 0.997 so với 0.998).
- **Thước đo "so với mức tối thiểu để HF=1.0" thiên lệch với V4 do thiết kế:** V4 chủ ý hồi HF về target 1.17–1.31, nên tỉ lệ trung vị là 52× (V3 yên tĩnh 41×, V3 cascade 7.2×). Với vị thế chỉ dưới ngưỡng một chút, mức tối thiểu rất nhỏ nên gần như mọi đồng nợ trả đều là "thừa" ở cả hai phiên bản. Con số này không dùng để kết luận V4 tệ hơn.
- **Thước đo công bằng hơn:** bonus thừa trên mỗi đô nợ trả. V4 thật 3.11% (CI bootstrap 95%: 2.10–4.58), V3 yên tĩnh 4.91% (4.36–5.89, n=54 và 98% số đô tập trung ở 3 ca), V3 cascade 3.43% (2.81–3.96). Các khoảng chồng nhau mạnh; trung vị từng vị thế 4.5% (V4) so với 4.84% (V3 yên tĩnh). **Không đủ bằng chứng để nói V4 giảm hay tăng thanh lý thừa.**
- **Đo được rõ ràng:** HF sau thanh lý trung vị 1.227 (p10 1.091), chỉ 1/156 vụ còn dưới 1.0 (cộng 79 vụ đóng hẳn nợ). V3 cascade: HF sau trung vị 1.11 và 23% còn dưới 1.0 (gồm cả vị thế mất khả năng thanh toán). 175/235 vụ trả từ 99% lượng target trở lên; 65 vụ liquidator tự trả ít hơn (mode capped).
- **Đóng hẳn vị thế:** 79/235 (34%). Phần lớn do luật dust: 60/101 vụ có tổng nợ dưới $1,000 bị đóng hẳn, so với 19/134 vụ từ $1,000 trở lên. Nợ trung vị mỗi vụ chỉ $1,057 (p10 $17, p90 $24K).
- **Bonus thực nhận:** trung vị 4.99% (1.00% đến 7.77%); liquidator nhận 99.5% số thế chấp bị lấy (còn lại là phí giao thức).
- **Công thức HF sau thanh lý được kiểm chứng:** trên 17 vụ trả đúng lượng target, HF sau lệch target trung vị 0.0000 (tối đa 0.0018).
- **Hạn chế:** n nhỏ và các vị thế rất nhỏ; premium debt = 0 ở cả 235 vụ; chỉ 5/13 spoke có sự kiện; thống kê theo đô bị chi phối bởi vài ca lớn.

### Giới hạn của chế độ nhập ví

- Không quét được toàn bộ lịch sử một ví: RPC free chỉ cho khoảng 100 block mỗi lần `getLogs`, kể cả khi lọc theo ví (đã đo: dRPC từ chối trên 100 block, Alchemy trên 10). Toàn bộ lịch sử V3 Core cần ~100,000 request.
- Vì vậy mỗi lần tìm là một cửa sổ, UI luôn hiện cửa sổ đã tìm. "Không có kết quả" nghĩa là không có trong cửa sổ đó.
- Quét không lọc theo ví rồi lọc phía client, để dùng chung cache với cohort: 4 cửa sổ preset trả về tức thì; 1 ngày chưa có cache mất ~20 giây, lần sau 0 giây. Muốn tra toàn bộ lịch sử cần nguồn dữ liệu có chỉ mục (Dune export hoặc dataset Fan & Sun).

### Kết quả CAPO (sự cố 10/03/2026, đã xác minh trên chain)

- Oracle wstETH/WETH báo 1.19395 trong khi `getStETHByWstETH` trả 1.22885 (lệch -2.84%) trong khoảng block 24,626,631 đến 24,627,823; hồi lại trước block 24,628,121. Ở trạng thái bình thường oracle và tỷ giá thật khớp tới 1 bps ở cả 5 tài sản.
- V3 Core có 22 vụ thanh lý trong cửa sổ, tất cả rơi vào block 24,626,860 đến 24,626,867, cùng thế chấp wstETH. Cả 22 đều có HF 0.973 đến 0.9995 theo giá oracle nhưng 1.002 đến 1.029 theo tỷ giá thật, tức đều là thanh lý oan. Tổng nợ bị trả $21.0M, bonus người vay mất $210K (script `scripts/capo_incident.py`, kết quả `data/capo_mar2026.json`).
- Chỉ tính V3 Core Ethereum; các thị trường khác (Prime, EtherFi, ...) chưa quét, nên số ví thực tế có thể lớn hơn.
- Độ đặc hiệu: 0 cảnh báo trên 134 lần kiểm tra ở các cửa sổ cascade và đối chứng, độ lệch lớn nhất 1 bps (`scripts/capo_specificity.py`).
- Giả định: tài sản gốc (stETH, USDe) được coi bằng giá oracle của chính nó; một depeg của tài sản gốc cũng hiện ra như độ lệch.

## 5. Bước tiếp theo

1. **Phase 1 còn lại** — eMode: ĐÃ XONG qua cohort (26/26 ca eMode≠0 khớp engine: Oct 10, Jan 16 đến thời điểm kiểm tra). `receiveAToken=true`: **0 trên 5,490 thanh lý** ở cả ba cửa sổ, nên nhánh này không có dữ liệu thật để validate trong phạm vi nghiên cứu (chỉ ghi nhận, không tạo mẫu). Test offline cho `tx_trace` và `v3_liquidations` ĐÃ XONG (`tests/test_ingest_offline.py`); `v3_position` chỉ được kiểm bằng Gate 1. HF timeline nhiều block trên trang Explain: ĐÃ XONG (`forensics/timeline.py`, 40 mẫu mỗi 5 block, cộng điểm HF thực tế tại tx; `tests/test_timeline.py`; đã chạy thử trang bằng `AppTest` ở cả vi và en). **Phase 1 xong.** Giới hạn đã biết, chưa port: nhánh `hasNoCollateralLeft`/bad debt và `updateIsolatedDebt` của library deployed.
   - Bad debt: ĐÃ port và kiểm chứng. `updateIsolatedDebt` không port có chủ đích (xem bảng trạng thái).
2. **Phase 2 còn lại** — ĐÃ XONG: đo độ phủ nhánh; `counterfactual.simulate_v4_liquidation` giờ gọi `engine/v4_liquidation` (đã validate, ánh xạ V3→V4: không premium, drawnIndex=RAY, hub 1:1); nhãn "thử nghiệm" ở UI đã đổi thành mô tả giả định ánh xạ. Còn lại: chạy engine mới trên cohort V3 (Phase 3).
3. Thêm bộ phân loại regime trong `counterfactual.py` (`v4_better` / `v4_worse` / `parameter_dependent`), cập nhật F2–F4 vào file plan.
4. Việc nhỏ:
   - Sửa tiêu đề "Two production facts" trong `NOTES.md` (liệt kê 3 mục).
   - Thêm fixture dùng tham số V3 Core thật (WETH LT 8300, bonus 10500).

## 6. Lưu ý an toàn và vận hành

- Key Alchemy từng bị ghi nhầm vào `.env.example` và đã được khôi phục về placeholder. **Nên rotate key.**
- Luôn ghim block trong test chạy lặp. Dùng `block_number() - N` làm mỗi cache key khác nhau và vô hiệu hóa cache SQLite (24s → 0.9s sau khi ghim).
- `ALCHEMY_RPC_URL` phải là URL đầy đủ (`https://eth-mainnet.g.alchemy.com/v2/KEY`).
- Chạy mọi thứ qua `uv run`. Test network: `uv run pytest -m network`.
- Không dùng chung implementation toán học giữa V3 (round-half-up) và V4 (Down/Up tường minh).

### Dễ đọc hơn: cỡ chữ và bố cục (2026-10-20)

Phản hồi: chữ nhỏ, bố cục khó nhìn. Đo trước khi sửa: 61–81% ký tự trên trang Chi tiết vụ nhỏ hơn 13px (tab Kiểm chứng tệ nhất, nhiều chữ 10–11px).
- **Thang cỡ chữ** dời lên một nấc (11→13, 12→14, 14→15, 15→16, tối thiểu 12px) và màu chữ phụ sáng hơn (`--muted`, `--muted-2`). Sau sửa: chữ dưới 13px còn 7% (chỉ nhãn/badge 12px), không còn chữ dưới 12px.
- **Bố cục:** thẻ số liệu đầu trang không còn cao cố định 100px (chữ bị chèn); mốc thời gian xếp dọc để đường nối không cắt tiêu đề; bảng chuyển token và bảng sổ cái vừa khung (gộp "Giá trị" + "Có trọng số", "Giá" + "Ngưỡng" thành ô hai dòng) và các số nguyên dài không bị bẻ dòng giữa chừng, vì người đọc phải đối chiếu từng chữ số; ô nhập địa chỉ ví hiện đủ 42 ký tự; trên điện thoại thanh điều hướng xuống hàng riêng.
- **Phát hiện khi kiểm thử:** hai quy tắc CSS của chính tôi gây lỗi mới (cột mô tả bị ép một chữ mỗi dòng; cột "Dựa vào" bị không-xuống-dòng làm bảng tràn 60px), được bắt bằng kiểm tra tự động mới và đã sửa.
- **Kiểm chứng:** e2e thêm 8 kiểm tra "readability" (không chữ dưới 12px, dưới 15% chữ dưới 13px, không bảng nào che cột sau thanh cuộn, số nguyên không bị bẻ dòng, hàng Tổng thẳng cột, ô địa chỉ không bị cắt); toàn bộ 58/58 đạt; 34 test web, `tsc` sạch.

### Dễ hiểu hơn: nhập môn và kể chuyện (2026-10-24)

Mục tiêu: người vay không biết HF, close factor, thưởng thanh lý vẫn đọc được một vụ. Theme, engine Python và API không đổi.
- **Trang mới `/learn` "Thanh lý là gì?"** (link ở thanh điều hướng và trang chủ): ví dụ tự đặt 10 ETH / $20.000 USDC, thanh trượt giá giảm 0–50%, hai cột "thế chấp × ngưỡng" và "nợ" với vạch mức nợ, HF đổi màu; khi HF < 1 hiện người thanh lý trả nợ hộ, lấy thế chấp, phần thưởng (thanh chồng SVG). Bốn thẻ khái niệm. Chỉ tính phía client (`introScenario`).
- **Case › Tóm tắt** thành câu chuyện 4 bước: câu tóm tắt một dòng (`caseSentence`), ① Trước đó (cột có trọng số vs nợ từ sổ cái, thiếu thì suy từ HF), ② Cú sốc giá (gọn cause-card), ③ Thanh lý (thế chấp bị lấy = nợ trả + thưởng người thanh lý + phí giao thức), ④ Lẽ ra có thể khác (thanh tối thiểu/thực trả/tối đa, tự chuyển log khi chênh > 20×, phương án cứu rẻ nhất). Bảng số, thang close factor, mọi phương án cứu nằm trong `<details>` "Chi tiết số liệu"; lưu ý + trích dẫn ngoài trong `<details>` "Lưu ý & giả định". KindBadge và tab Kiểm chứng giữ nguyên.
- **Biểu đồ HF**: vùng nền an toàn (≥ 1,1) / nguy hiểm (1–1,1) / bị thanh lý (< 1) + chú thích.
- **Tooltip thuật ngữ** (`Term`, hover + focus bàn phím): HF, ngưỡng thanh lý, close factor, thưởng thanh lý, oracle, spoke; trên Case, Simulate, Learn.
- **Tab So sánh V3/V4**: câu kết luận chỉ đếm (thấp hơn/ngang/cao hơn theo tổng phần thưởng, cùng dung sai 1%), dot plot SVG V3 → V4 theo spoke; bảng và callout giữ nguyên, vẫn không phán "tốt/kém hơn".
- **Mã**: hàm thuần trong `web/src/explain.ts` (+ `explain.test.ts`), thành phần SVG trong `web/src/story.tsx`; CSS nối cuối `index.css` chỉ dùng biến có sẵn.
- **Kiểm chứng**: `tsc` sạch, 52/52 test web, build OK, 288 pytest offline, ruff sạch. `e2e/smoke.mjs` đã sửa (mở hai `<details>` trước khi kiểm thang close factor và trích dẫn; thêm kiểm tra trang /learn, 4 bước, thanh chồng, tooltip, dot plot V4) nhưng **chưa chạy** (cần API + RPC). Trang /learn đã chụp kiểm tra tay ở 1280px và 390px: không tràn ngang, không lỗi JS.
