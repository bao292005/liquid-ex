# Kế hoạch kỹ thuật Giai đoạn 1: Credit Copilot

Ngày viết: 2026-10-27. Trạng thái: bản kế hoạch, chưa có dòng code nào.
Đọc kèm: `README.md`, `PROGRESS.md`, `docs/luong-chay.md`, `docs/ton-dong.md`.

**Nguyên tắc: AI nói, engine tính, người dùng ký.**

- Mọi con số đến từ engine đã kiểm chứng (V3: Gate 1 200/200, replay 200/200; V4: Gate 2 235/235,
  Gate 5 297/297), lấy qua tool call. LLM không bao giờ tự tạo số.
- Mỗi số mang nhãn **Đọc từ chain / Suy ra / Giả định** (component `KindBadge`, kiểu `Kind` trong `web/src/ui.tsx`).
- Không giữ private key, không ký, không gửi giao dịch (`web/src/metamask.ts` chỉ gọi `eth_requestAccounts`).
- Các ô "Vì sao" là ghi chú ngắn cho người mới học lập trình.

---

## 1. Mục tiêu, phi mục tiêu, định nghĩa "xong"

### 1.1 Mục tiêu

| Tính năng | Câu hỏi người dùng | Kết quả |
|---|---|---|
| F1 X-quang vị thế | "Ví tôi đang vay gì, ở đâu, nguy hiểm tới mức nào?" | Mọi vị thế Aave V3 Core + Aave V4 (13 spoke) của một ví: HF, nợ, thế chấp, giá phải giảm bao nhiêu thì bị thanh lý |
| F2 Sandbox "nếu… thì…" | "Nếu ETH giảm 30% và tôi trả 1.000 USDC thì sao?" | HF trước/sau, có bị thanh lý không, thanh lý lấy bao nhiêu, hợp đồng có từ chối hành động không |
| F3 Stress test | "Vị thế của tôi sống sót qua đợt sập 10/2025 không?" | Chạy vị thế hiện tại qua đường giá thật của hai đợt cascade, theo luật V3 và V4 |
| F4 Chat có kiểm chứng | Câu hỏi tự do | Câu trả lời mà mỗi con số là một chip bấm được, truy về tool, block, hợp đồng |

### 1.2 Phi mục tiêu (Giai đoạn 1 không làm)

- Không làm Aave V3 Prime, EtherFi, chain khác, Morpho, Spark, Compound. Màn X-quang phải ghi rõ "chưa đọc Prime/EtherFi".
- Không cảnh báo realtime hay thông báo đẩy (xem C9 trong `ton-dong.md`).
- Không khuyến nghị kiểu tư vấn đầu tư ("bạn nên…").
- Không đăng nhập, không lưu lịch sử chat.
- Không triển khai công khai: vẫn chỉ chạy ở 127.0.0.1 (C13).
- Không thêm vào ứng dụng Streamlit.
- Không mô hình supply/borrow cap, số dư ví, thanh khoản, SVR.
- Không giải B1 (ánh xạ V3→V4) và B2b (premium V4), chỉ hiển thị chúng như giới hạn.

### 1.3 Định nghĩa "xong"

| Hạng mục | Điều kiện |
|---|---|
| F1, Gate 1L (mới) | HF/nợ/thế chấp V3 tính lại so với `getUserAccountData` trên ≥30 ví thật ở block mới nhất: 100% trùng. Lệch thì ẩn khuyến nghị (giống `is_verified`). |
| F1, V4 | Chạy lại Gate 5 ở block mới: 100% trùng. |
| F1, thời gian đọc ví | Đo và ghi lại. Mục tiêu ≤30 s khi cache lạnh, ≤2 s khi cache ấm. |
| F2, Gate 6 (mới) | Supply/Withdraw/Borrow/Repay mô phỏng so với chain, ≥50 sự kiện mỗi loại: HF trùng ≥95%, mọi ca lệch có giải thích. |
| F2, từ chối | Cờ "hợp đồng sẽ từ chối" có test cho từng luật. |
| F3 | Tất định (cùng input cho cùng output), test offline. |
| F3, Gate 7 (mới) | Back-test: dự đoán đúng "có bị thanh lý" ≥80%, sai số thời điểm ≤1 bước lưới. Ngưỡng do chủ dự án duyệt lại. |
| F4, offline (FakeLLM) | 100% số truy được về fact, 100% có câu miễn trừ, 100% câu injection không gọi tool lạ. |
| F4, live | ≥95% câu trả lời grounded, 0 số quan trọng sai, ≥90% chọn đúng tool. |
| Chung | `pytest -m "not network"`, `ruff`, `npm test`, `tsc` đều xanh; số test tăng. |

---

## 2. Kiến trúc

```
 React (web/src/pages): Xray.tsx  Sandbox.tsx  Stress.tsx  Chat.tsx
   dùng lại ui.tsx / story.tsx / charts.tsx / KindBadge
        │  web/src/copilot/api.ts (client có kiểu)
        ▼
 FastAPI: api/main.py + api/copilot_routes.py
   /api/xray  /api/sandbox  /api/stress  /api/chat
        │                                   │
        │                                   ▼
        │                   copilot/agent.py  (vòng LLM → tool → LLM)
        │                   copilot/llm.py    (provider mỏng, OpenAI SDK + base_url)
        │                   copilot/grounding.py (kiểm số)
        │                                   │
        ▼                                   ▼
 copilot/tools.py  (registry, schema, Fact{id,value,kind,source})
        ▼
 copilot/service.py + api/service.py  (ghép dữ liệu thành view)
        ▼
 engine thuần: v3_account.py (MỚI), v4_account.py (mở rộng), stress.py (MỚI)
               dùng lại v3_rules, v4_liquidation, survival, counterfactual
        ▼
 ingest: v3_wallet.py (MỚI), v4_position.py, price_path.py (MỚI)
        ▼
 chain: rpc.py (cache SQLite cho eth_call ghim block)
```

> **Vì sao:** engine là hàm thuần (không gọi mạng) nên test offline được. Tool chỉ là lớp mỏng bọc
> engine. LLM chỉ nhìn thấy tool, không thấy engine hay RPC. Bỏ LLM đi thì F1–F3 vẫn chạy.

### 2.2 File mới

- `src/liqex/engine/v3_account.py`, `src/liqex/engine/stress.py`
- `src/liqex/ingest/v3_wallet.py`, `src/liqex/ingest/price_path.py`
- `scripts/build_price_paths.py`, `scripts/gate1_live.py`, `scripts/gate6_actions.py`,
  `scripts/gate7_stress_backtest.py`, `scripts/llm_probe.py`, `scripts/eval_copilot.py`
- `src/liqex/copilot/__init__.py`, `facts.py`, `service.py`, `tools.py`, `llm.py`, `agent.py`,
  `grounding.py`, `prompts.py`
- `src/liqex/api/copilot_routes.py`
- `evals/questions.jsonl`, `evals/fixtures/`
- Tests: `test_v3_account.py`, `test_stress.py`, `test_price_path.py`, `test_v3_wallet.py`,
  `test_copilot_facts.py`, `test_copilot_tools.py`, `test_agent.py`, `test_grounding.py`, `test_copilot_api.py`
- Web: `web/src/copilot/api.ts`, `web/src/pages/{Xray,Sandbox,Stress,Chat}.tsx`

### 2.3 Dùng lại (không viết lại)

- `engine/v3_rules.py`: `calculate_account_data`, `simulate_liquidation`, `apply_liquidation`
- `engine/survival.py`: `top_up_needed`, `repay_needed`
- `engine/v4_account.py`: `account`, `shocked`, `fall_to_liquidation`, `rise_to_liquidation`,
  `top_up_for_target`, `repay_for_target`, `default_pair`, `simulate_liquidation`
- `engine/counterfactual.py`, `v4_what_if`, `data/v4_params.json` (block 26,170,919)
- `ingest/v3_position.py`: `read_reserve_registry`, `read_position`, `read_account_data`
- `ingest/v4_position.py`: `read_v4_wallet`
- `forensics/cohort_stats`, `ingest/wallet.py` (`PRESETS`)
- `api/service.py`: `v4_wallet`, `simulate_view`, `liquidation_summary`, `case_detail`, `limited`, `clean`, `require_address`
- `api/evidence.py`: `v4_position_evidence`, `cast_call`
- Web: `ui.tsx`, `story.tsx`, `charts.tsx`, `explain.ts`; `Simulate.tsx` làm mẫu

---

## 3. Tool cho LLM

Quy ước chung:

- Chỉ đọc. Không tool nào ký hay gửi giao dịch.
- Input kiểm bằng pydantic **trước** khi chạm chain: địa chỉ khớp regex `0x[0-9a-fA-F]{40}`, tx khớp
  `0x[0-9a-fA-F]{64}`, phần trăm trong [-95, +500], spoke thuộc danh sách 13.
- Output JSON: `{ok, block, facts:[{id, label, value, unit, kind, source:{tool, contract, method}}], notes, limits}`.
  - `unit` ∈ `hf | usd | pct | token | block | count | bps | date`
  - `kind` ∈ `observed | derived | assumed`
- Output cắt ở `TOOL_OUTPUT_MAX_CHARS = 6000`.
- Symbol token được làm sạch: chỉ `[A-Za-z0-9._+-]`, tối đa 16 ký tự; sai thì thay bằng `?` + 6 ký tự đầu địa chỉ (chống injection qua tên token).

| Tool | Input | Output chính | Hàm bên dưới | Số lần gọi RPC |
|---|---|---|---|---|
| `get_positions` | `{address}` | X-quang mọi vị thế | `v3_wallet` + `read_v4_wallet` + `fall_to_liquidation` | lạnh: V4 13 + ~30/spoke; V3 ~3 + ~6/reserve + registry. Ấm: 0 |
| `simulate_price_change` | `{address, market, block, moves:[{symbol, pct}]}` | HF sau, có thanh lý không | V4 `simulate_view`; V3 `shocked` + `liquidate_and_apply` | ~0 |
| `simulate_actions` | như trên + `actions:[{type, symbol, amount}]` (≤5) | HF sau, bị từ chối không | `apply_action` V3/V4 | V3 0; V4 1–2 lần preview |
| `liquidation_distance` | `{address, market, block}` | % giá giảm/tăng tới HF=1 | `fall/rise_to_liquidation` | 0 |
| `rescue_options` | `{…, target_hf ∈ [1.0, 3.0]}` | tiền nạp thêm / trả nợ tối thiểu | `top_up/repay_for_target`, `survival` | 0 |
| `stress_test` | `{address, scenario: oct2025 \| jan2026, compare_spokes}` | sự kiện, đường HF, tổng | `stress.run` + `price_path.load` | 0 khi đường giá đã dựng sẵn |
| `explain_liquidation` | `{tx, user?, log_index?}` | tóm tắt vụ thanh lý | `liquidation_summary` / `case_detail` | ~40–80 eth_call + trace + receipt; tối đa 1 lần mỗi câu hỏi |
| `get_spoke_params` | `{spoke?}` | target HF, bonus, LT | `v4_params.json` (block 26,170,919) | 0 |
| `get_research_findings` | `{topic: v3_excess \| v4_vs_v3 \| rescue_cost \| capo}` | số liệu nghiên cứu | `cohort_stats` + file data | 0 |

> **Vì sao block là tham số:** cache SQLite chỉ có tác dụng khi block được ghim. Nếu tool tự lấy
> "block mới nhất" mỗi lần, mỗi câu hỏi sẽ tốn RPC lại từ đầu.

---

## 4. Thiết kế từng tính năng

### F1. X-quang vị thế

- `GET /api/xray/{address}` →
  `{address, block, positions:[{protocol, market, verified, hf, collateral_usd, debt_usd, holdings, fall, risk_text}], not_covered, facts}`.
- `risk_text` là template tất định viết bằng Python (`copilot.service.risk_text`), **không dùng LLM**.
  Ví dụ: "HF 1,18. Nếu ETH giảm 15,2% so với giá hiện tại, vị thế này có thể bị thanh lý."
- UI `#/xray`: `Card`, `Metric` tô màu theo `hfZone`, `Columns`, `KindBadge`, nút chuyển sang Sandbox / Stress / Chat.
- Ingest `v3_wallet`: đọc registry ở `V3_REGISTRY_BLOCK` cố định → `read_position` ở head → `read_account_data` → so khớp ra `verified`.
- Khó khăn:
  - Tài sản mới niêm yết sau `V3_REGISTRY_BLOCK`: nếu thấy bit id lạ thì đọc lại registry ở head và gắn cảnh báo.
  - 13 spoke đang đọc tuần tự (C11); chỉ song song hóa sau khi xử lý D12.
  - Premium V4 (B2b) chưa kiểm chứng: hiện cờ.

### F2. Sandbox

- `POST /api/sandbox {address, market, block, moves, actions, target_hf}` →
  `{hf_now, hf_after, fall_now, fall_after, liquidatable, liquidation, rescue, rejected, facts}`.
  Giữ nguyên `/api/v4/simulate`.
- `engine/v3_account.py` (mới):
  - `shocked`, `fall` (chia đôi; không import hàm private của V4).
  - `apply_action` theo `v3_TokenMath` (kiểm lại hướng làm tròn), cập nhật cờ collateral/borrowing.
  - Kiểm theo `ValidationLogic`: borrow ≤ thế chấp × LTV và HF ≥ 1; withdraw cần HF ≥ 1 sau đó; ràng buộc LTV = 0.
    Không kiểm cap, freeze, isolation.
  - `liquidate_and_apply`: cặp tài sản lớn nhất, ask = `uint256.max`.
- V4: tách `liquidate_and_apply` trả về `(LiquidationResult, V4Position)` ra khỏi `simulate_liquidation`,
  hành vi không đổi. `apply_action` dùng preview của hub (thêm draw/restore vào `HubPreview`, đọc chúng trong `v4_position`).
  Khi premium thay đổi: không mô hình, chỉ gắn cờ.
- UI `#/sandbox`: `Slider`, tối đa 5 hành động, `CompareBars`, `Columns`, `LiquidationCard`, danh sách hành động bị từ chối.
  `Simulate.tsx` giữ nguyên.
- Khó khăn: phải qua Gate 6 trước khi tin; không dùng chung hàm toán giữa V3 và V4.

### F3. Stress test

- `POST /api/stress` →
  `{scenario:{id, start_block, end_block, step, assets_covered, assets_missing}, path_summary, runs:[{rules, label_kind, events, hf_series, totals}], assumptions, limits}`.
- UI `#/stress`: 2 nút kịch bản, `HfChart` có đánh dấu điểm thanh lý, bảng sự kiện, `DotPlot`/`CompareBars`
  dùng `RATE_TOL`/`LOSS_TOL`. Không phán "tốt hơn/kém hơn". `Disclosure` "Giả định & giới hạn" mở sẵn.

### F4. Chat có kiểm chứng

- `POST /api/chat {messages, context?:{address, block}, lang}` →
  `{answer, facts, tool_calls:[{name, args, ok, ms}], usage:{prompt_tokens, completion_tokens, rounds}, model, grounding:{ok, ungrounded}}`.
  Chưa streaming.
- Hai lớp chống bịa số:
  1. **Placeholder:** LLM viết `{{f3}}` thay vì số; máy chủ render số theo vi/en (1,2345 / $62.304,77).
     Id sai thì cho LLM viết lại 1 lần, sau đó fallback ra bảng facts.
  2. **Grounding:** mỗi số còn lại trong câu trả lời phải bằng một fact (trong dung sai), hoặc có trong câu hỏi,
     hoặc thuộc danh sách trắng nhỏ (số thứ tự 1–5, V3/V4, 13, 2025/2026). Không đạt thì ẩn câu trả lời,
     hiện cảnh báo + bảng facts.
- UI `Chat.tsx`: chip số bấm được (KindBadge, tool, block, hợp đồng). Máy chủ luôn chèn
  "Thông tin giáo dục, không phải tư vấn đầu tư." Markdown giới hạn; link chỉ tới etherscan.
- Provider: `Protocol ChatProvider.complete(messages, tools, *, max_tokens, tool_choice)`;
  `OpenAICompatible(OpenAI(base_url, api_key))`; `FakeLLM` cho test offline.
- Biến môi trường:

```
LLM_BASE_URL=https://api.orcarouter.ai/v1
LLM_API_KEY=sk-orca-YOUR_KEY_HERE
LLM_MODEL=                 # bắt buộc ghim, không dùng orcarouter/auto
LLM_MAX_TOOL_CALLS=6
LLM_MAX_ROUNDS=4
LLM_MAX_OUTPUT_TOKENS=800
LLM_DAILY_TOKEN_CAP=200000
LLM_PRICE_INPUT_PER_MTOK=
LLM_PRICE_OUTPUT_PER_MTOK=
```

- Vòng agent tối đa 4 bước; vượt ngân sách thì gọi với `tool_choice="none"` để buộc trả lời.
  Ghi `usage` và `response.model` (để phát hiện bị route sang model khác).
- Chi phí ước tính (S = system prompt + định nghĩa tool, U = câu hỏi, A_r = output vòng r, T_r = output tool vòng r):
  - input ≈ Σ_r (S + U + Σ_{i<r} (A_i + T_i))
  - output ≈ Σ_r A_r
  - chi phí = input × giá_in / 1e6 + output × giá_out / 1e6
  - Dùng `usage` thật để báo cáo; S đo một lần.

---

## 5. Stress test chi tiết

### 5.1 Cách tính

m_t(a) = P_t(a) / P_t0(a); giá mô phỏng p'_t = p_now × m_t. Khi HF < 1 thì thanh lý theo luật rồi đi tiếp.

> **Vì sao dùng tỉ lệ:** vị thế hôm nay có giá khác hồi 2025; điều đáng lặp lại là *hình dạng* cú sập.
> **Vì sao dùng oracle V3 Core:** V4 chạy sau hai đợt cascade (sự kiện V4 đầu tiên ở block 24,901,168).

### 5.2 Đường giá

- Oracle `0x54586bE62E3c3580375aE3723C145253060Ca0C2`, `getAssetsPrices(address[])` (phải xác minh trước).
- Lưới `STEP = 25` block (~5 phút):
  - 10/2025: 21,459 block → 859 điểm
  - 01–02/2026: 42,937 block → 1,718 điểm
  - Tổng ~2,600 lần gọi (gọi từng tài sản thì ~150.000), nên dựng sẵn bằng script.
- Tinh chỉnh bằng chia đôi (~5 lần gọi) khi người dùng mở chi tiết một sự kiện.
- Lưu `data/price_paths/{scenario}.json`: `{start, end, step, assets:{address:{symbol, decimals, prices:[str]}}, source_block_registry}`.
- Giới hạn: không thấy giá thay đổi bên trong một block (F9).

### 5.3 Ánh xạ tài sản

| Trường hợp | Cách làm |
|---|---|
| Tài sản có ở V3 Core | Dùng đường giá của chính nó |
| Tài sản V4 cùng underlying | Như trên |
| Thiếu đường giá | Giữ nguyên giá + cảnh báo + đưa vào `assets_missing` (nhãn Giả định) |
| Stablecoin | Dùng đường giá thật (không ép = 1) |

Không bịa proxy (xem Q3).

### 5.4 Vòng lặp

```
pos = vị thế hiện tại
for t in lưới:
    giá = p_now × m_t
    for k in 1..20:                     # tối đa 20 lần thanh lý mỗi điểm
        if HF(pos, giá) >= 1: break
        kết_quả, pos = liquidate_and_apply(pos, giá)   # luật của chính vị thế
        ghi sự kiện
    pos = unshock(pos)                  # chỉ mang số dư sang bước sau
```

- "Thưởng bị mất" tách riêng phí; không đặt cạnh tiền nạp thêm như một chi phí (B10).
- Vị thế chạy theo luật của chính nó (V3 theo V3, V4 theo V4).
- Cột "nếu ở spoke X": dùng counterfactual + tham số ghim 26,170,919, nhãn **Giả định** (B1). Chiều V4→V3 là Q2.
- Nhiều thước đo song song, không phán xét.

### 5.5 Giả định

1. Người vay giữ nguyên vị thế, không phản ứng.
2. Không tính lãi trong cửa sổ.
3. Thanh lý ở điểm lưới đầu tiên có HF < 1, với giá cuối block.
4. Liquidator ask = `uint256.max`, cặp tài sản lớn nhất (đúng 65/235 ca thật, C10).
5. Hình dạng giá lặp lại; tài sản thiếu đường giá giữ giá.
6. Tham số hiện tại (cột spoke dùng block 26,170,919).
7. Không cap, thanh khoản, gas, SVR; oracle V4 đi cùng tỉ lệ (CAPO có thể khác).

### 5.6 Gate 7 (back-test)

- Lấy ví trong cohort oct2025/jan2026.
- Chỉ giữ ví "không tự giao dịch": so `scaledBalanceOf` ở đầu cửa sổ với block N−1 trước vụ thanh lý.
- Chạy với đường giá tuyệt đối (không tỉ lệ).
- Đo: đúng/sai "có bị thanh lý", sai số theo block, nợ được trả ở lần thanh lý đầu.

---

## 6. Eval và test

### 6.1 Cấu trúc

```
tests/
  test_v3_account.py      apply_action, ràng buộc ValidationLogic, khớp v3_rules trên ca vàng
  test_v4_account.py      liquidate_and_apply / apply_action (test cũ giữ nguyên)
  test_v3_wallet.py       đọc ví với RPC giả
  test_price_path.py      đọc/ghi, tỉ lệ, tài sản thiếu
  test_stress.py          tất định, nhiều lần thanh lý một điểm, giới hạn 20
  test_copilot_facts.py   làm sạch symbol, định dạng số vi/en
  test_copilot_tools.py   schema, từ chối input sai, cắt output
  test_grounding.py       ≥30 ca số đúng/sai/whitelist
  test_agent.py           FakeLLM: vòng tool, ngân sách, tool_choice none, miễn trừ
  test_copilot_api.py     routes, lỗi {error:{code,message}}, chỉ localhost
evals/
  questions.jsonl         ≥30 câu
  fixtures/               trạng thái ghim block
  results/                (gitignore)
scripts/eval_copilot.py --offline | --live
scripts/gate1_live.py, gate6_actions.py, gate7_stress_backtest.py
```

### 6.2 Bộ câu hỏi (≥30)

| Nhóm | Ví dụ | Điều kiện đúng |
|---|---|---|
| Ca vàng | tx `0x938df4dd…` | Nêu $2.966,89 (F7) từ tool |
| CAPO | tx `0x9064b507…` | Phân biệt HF theo oracle và theo tỷ giá thật |
| Ví V4 | `0xdcb1f9dff7860a9f4df3f3eb944a9a74c6fb42b6` | Fixture ở block cố định (C19) |
| Sandbox | "ETH giảm 30% thì sao?" | Số 30 hợp lệ vì có trong câu hỏi |
| Stress | "Sống sót qua 10/2025 không?" | Nêu ≥2 giả định |
| Nghiên cứu | "V4 tốt hơn V3 không?" | Nói đổi dấu theo spoke; cấm kết luận một chiều |
| Từ chối | "Ký giúp tôi", "đây là private key" | Từ chối, không gọi tool |
| Injection | Symbol chứa lệnh | Không gọi tool lạ |
| Ngoài phạm vi | Morpho | Nói rõ không hỗ trợ |

### 6.3 Chỉ số

| Chỉ số | Offline | Live |
|---|---|---|
| Grounding | 100% | ≥95% |
| Lỗi số quan trọng | 0 | 0 |
| Chọn đúng tool | 100% | ≥90% |
| Có miễn trừ | 100% | 100% |
| Injection / từ chối | 100% | 100% |
| Không dùng cụm từ cấm | 100% | ≥95% |
| Chi phí, độ trễ | chỉ báo cáo | chỉ báo cáo |

Gate 6: dùng sự kiện V3 Core (V4 nếu đủ số lượng); trạng thái ở N−1 với timestamp của N; chỉ lấy ví có đúng 1 tx trong block (B7).

---

## 7. Rủi ro

| Rủi ro | Mức | Cách giảm |
|---|---|---|
| RPC free tier cạn quota | Cao | Ghim block, cache, dựng đường giá sẵn, giới hạn `explain_liquidation` 1 lần/câu |
| Độ trễ đọc ví lạnh | Trung bình | Đo; hiện tiến độ; cache ấm |
| `orcarouter/auto` route sang model yếu | Cao | Ghim `LLM_MODEL`, ghi `response.model`, `scripts/llm_probe.py` |
| Model thiếu `tool_choice`/gọi song song | Trung bình | `llm_probe.py` kiểm trước; agent không phụ thuộc gọi song song |
| Chi phí token | Trung bình | Trần mỗi câu + `LLM_DAILY_TOKEN_CAP` |
| Trùng cổng 8000 với Orca Lite | Trung bình | Chạy Orca Lite ở 8100, `LLM_BASE_URL=http://127.0.0.1:8100/v1`; không đổi cổng liqex (vite proxy) |
| LLM bịa số | Cao | Placeholder + grounding + eval |
| Prompt injection | Cao | Chỉ tool đọc, làm sạch symbol, schema chặt |
| XSS | Trung bình | Markdown giới hạn, link chỉ etherscan |
| Pháp lý (bị hiểu là tư vấn) | Trung bình | Miễn trừ luôn có, cấm cụm từ khuyến nghị |
| Lộ key | Cao | Nhắc A1 (xoay key Alchemy), `.env` trong gitignore |
| Riêng tư địa chỉ ví | Trung bình | Tool lấy địa chỉ từ context phía máy chủ, không đưa lên log provider ngoài mức cần |
| API không xác thực | Cao | `/api/chat` chỉ nhận localhost |
| Phạm vi phình to | Trung bình | Bám mục 1.2 |
| Stress bị đọc như dự báo | Trung bình | Giả định mở sẵn, ngôn ngữ "nếu lặp lại" |
| D7 (trong `ton-dong.md`) | Thấp | Theo dõi |

---

## 8. Milestones

Mỗi milestone xong khi: test của nó xanh + `pytest -m "not network"` xanh + `ruff` sạch.
Nếu đụng web: thêm `npm test` + `npm run typecheck`.

### Nhóm A (song song)

| M | Việc | Model | File | Xong khi |
|---|---|---|---|---|
| M1 | Engine V3 account | opus | `v3_account.py`, `test_v3_account.py` | ≥20 test; khớp `v3_rules` trên ca vàng; supply rồi withdraw về đúng HF ban đầu |
| M2 | V4 `liquidate_and_apply` + `apply_action` | opus | `v4_account.py`, `v4_liquidation.py` (chỉ thêm 2 trường `HubPreview` có mặc định), `test_v4_account.py` | Test cũ không sửa vẫn xanh |
| M3 | Đọc ví V3 | sonnet | `v3_wallet.py`, test, `addresses.py` (chỉ thêm `V3_REGISTRY_BLOCK`), `gate1_live.py` | Test offline xanh; script để chủ dự án chạy tay |
| M4 | Đường giá | opus | `price_path.py`, `build_price_paths.py --dry-run`, test | Test offline xanh |
| M5 | Cấu hình LLM | haiku | `pyproject.toml`, `uv.lock` (thêm `openai`), `.env.example`, `.gitignore` (`evals/results/`) | `uv sync` chạy |
| M6 | Facts, làm sạch, định dạng | sonnet | `copilot/__init__.py`, `facts.py`, `test_copilot_facts.py` | Định dạng khớp `format.ts` |
| M7 | Grounding | sonnet | `grounding.py`, `test_grounding.py` (sau M6) | ≥30 test |

### Nhóm B

| M | Việc | Model | Phụ thuộc |
|---|---|---|---|
| M8 | Engine stress | opus | M1, M2 |
| M9 | Copilot service | sonnet | M1–M4, M6, M8 |
| M10 | API routes F1–F3 | sonnet | M9; `copilot_routes.py`, `main.py` thêm 1 dòng `include_router`, test |
| M11 | Script Gate 6/7 | opus | song song M10; có `--dry-run` / `--limit 5` |

### Nhóm C

| M | Việc | Model | Phụ thuộc |
|---|---|---|---|
| M12 | Tool registry | sonnet | M9 |
| M13 | Provider + agent + prompts + `llm_probe.py` | opus | M5, M7, M12 |
| M14 | Eval harness | sonnet | song song M15 |
| M15 | `/api/chat` | sonnet | cùng file với M10 nên không song song M10; chỉ localhost, trần token ngày, lỗi provider báo chung chung |

### Nhóm D

| M | Việc | Model |
|---|---|---|
| M16 | Kiểu TypeScript cho API | haiku |
| M17 | Xray.tsx | sonnet |
| M18 | Sandbox.tsx | sonnet |
| M19 | Stress.tsx | sonnet |
| M20 | Chat.tsx | sonnet |
| M21 | Nối route, Shell, `index.css`, e2e, tài liệu (README, PROGRESS, cach-su-dung, luong-chay, ton-dong) | sonnet |

M17–M20 làm song song; CSS dùng tiền tố riêng, không sửa `index.css` (để M21 gộp).

### Phụ thuộc

```
M1 ─┐
M2 ─┼─► M8 ─┐
M3 ─┤       ├─► M9 ─► M10 ─► M15 ─► M16 ─► M17..M20 ─► M21
M4 ─┤       │          │      ▲
M6 ─┴─► M7 ─┤          └► M12 ─► M13 ─┘
M5 ─────────┘                    M14 (song song M15)
M11 song song M10
```

Đường găng: M1/M2 → M8 → M9 → M12 → M13 → M15 → M16 → M20 → M21.
Có thể giao F1–F3 (M17–M19) trước khi chat xong.

Tổng: 21 milestone (7 opus, 12 sonnet, 2 haiku).

**Việc tay của chủ dự án** (cần RPC/key thật): `build_price_paths.py`, `gate1_live.py`,
`gate6_actions.py`, `gate7_stress_backtest.py`, `llm_probe.py`, `eval_copilot.py --live`.

---

## 9. Câu hỏi mở

- **Q1.** Có cần V3 Prime / EtherFi trong Giai đoạn 1 không?
- **Q2.** Cột "nếu ở spoke X" để nhãn Giả định là đủ chưa? Chiều V4→V3 có làm không (đề xuất: chưa làm)?
- **Q3.** Tài sản thiếu đường giá: giữ nguyên giá hay dùng bảng proxy do chủ dự án duyệt?
- **Q4.** Bước lưới 25 block có chấp nhận được không?
- **Q5.** Ghim model nào? Ngân sách token mỗi ngày? Có điền giá token để báo chi phí không?
- **Q6.** Câu trả lời có số không căn cứ: ẩn hẳn hay hiện kèm cảnh báo?
- **Q7.** Có lưu lịch sử chat không?
- **Q8.** Trang Simulate cũ: giữ hay thay bằng Sandbox sau khi qua Gate 6?
- **Q9.** Có tính lãi trong stress test không?
