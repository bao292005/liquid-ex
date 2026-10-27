# Kế hoạch kỹ thuật Giai đoạn 1: Credit Copilot

Phiên bản 2 (2026-10-27): chia 3 lát cắt dọc theo duyệt của chủ dự án.
Phiên bản 1: 2026-10-27 (21 milestone xếp theo tầng). Trạng thái: bản kế hoạch, chưa có dòng code nào.
Đọc kèm: `README.md`, `PROGRESS.md`, `docs/luong-chay.md`, `docs/ton-dong.md`.

**Tóm tắt 3 lát** (mỗi lát xong là có thứ dùng được ngay):

| Lát | Người dùng có gì khi xong | Dựa trên | Milestone | Chặn ra mắt bởi |
|---|---|---|---|---|
| 1. Chat có kiểm chứng | Hỏi đáp bằng chat về ví V4, mô phỏng V4, vụ thanh lý, tham số spoke, kết quả nghiên cứu; nút qua lại chat ↔ trang Mô phỏng V4 | Hàm ĐÃ CÓ trong `api/service.py`, `engine/v4_account.py` | 10 | Eval offline 100% + hỏi đáp thật được bằng key OrcaRouter |
| 2. Stress test | Trang `#/stress`: vị thế V4 qua đợt sập 10/2025 và 01/2026; tool `stress_test` trong chat; bài đăng kiểm chứng nhu cầu | Lát 1 + đường giá dựng sẵn | 7 | Test offline tất định |
| — Demo công khai chỉ đọc | Chỉ phác thảo yêu cầu + rủi ro (mục 8.4) | Lát 2 | 0 | Chưa thiết kế |
| 3. Ví V3 + Sandbox | X-quang V3 + V4, Sandbox nhiều hành động | Lát 1–2 | 10 (+ M11 để sau) | Gate 1L; **không** chờ Gate 6/7 |

**Nguyên tắc: AI nói, engine tính, người dùng ký.**

- Mọi con số đến từ engine đã kiểm chứng (V3: Gate 1 200/200, replay 200/200; V4: Gate 2 235/235,
  Gate 5 297/297), lấy qua tool call. LLM không bao giờ tự tạo số.
- Mỗi số mang nhãn **Đọc từ chain / Suy ra / Giả định** (component `KindBadge`, kiểu `Kind` trong `web/src/ui.tsx`).
- Không giữ private key, không ký, không gửi giao dịch (`web/src/metamask.ts` chỉ gọi `eth_requestAccounts`).
- Các ô "Vì sao" là ghi chú ngắn cho người mới học lập trình.

> **Vì sao chia lát dọc thay vì theo tầng:** làm hết engine rồi mới làm UI thì phải đợi 21 milestone mới thấy
> sản phẩm. Lát dọc đi xuyên mọi tầng (engine → tool → API → UI) cho một tính năng nhỏ, nên sau Lát 1 đã
> có chat thật để dùng và lấy phản hồi, trước khi đầu tư vào phần khó (V3 Sandbox).

---

## 1. Mục tiêu, phi mục tiêu, định nghĩa "xong"

### 1.1 Mục tiêu

| Tính năng | Câu hỏi người dùng | Kết quả | Lát |
|---|---|---|---|
| F1 X-quang vị thế | "Ví tôi đang vay gì, ở đâu, nguy hiểm tới mức nào?" | Mọi vị thế Aave V3 Core + Aave V4 (13 spoke) của một ví: HF, nợ, thế chấp, giá phải giảm bao nhiêu thì bị thanh lý | V4 trong chat: 1. Trang + V3: 3 |
| F2 Sandbox "nếu… thì…" | "Nếu ETH giảm 30% và tôi trả 1.000 USDC thì sao?" | HF trước/sau, có bị thanh lý không, thanh lý lấy bao nhiêu, hợp đồng có từ chối hành động không | Đổi giá V4: 1 (trang Simulate có sẵn). Hành động + V3: 3 |
| F3 Stress test | "Vị thế của tôi sống sót qua đợt sập 10/2025 không?" | Chạy vị thế hiện tại qua đường giá thật của hai đợt cascade, theo luật V3 và V4 | 2 (ví V3 thật: 3) |
| F4 Chat có kiểm chứng | Câu hỏi tự do | Câu trả lời mà mỗi con số là một chip bấm được, truy về tool, block, hợp đồng; có nút mở trang tương ứng | 1 |

### 1.2 Phi mục tiêu (Giai đoạn 1 không làm)

- Không làm Aave V3 Prime, EtherFi, chain khác, Morpho, Spark, Compound. Màn X-quang phải ghi rõ "chưa đọc Prime/EtherFi".
- Không cảnh báo realtime hay thông báo đẩy (xem C9 trong `ton-dong.md`).
- Không khuyến nghị kiểu tư vấn đầu tư ("bạn nên…").
- Không đăng nhập, không lưu lịch sử chat.
- Không triển khai công khai trong 3 lát: vẫn chỉ chạy ở 127.0.0.1 (C13). Demo công khai chỉ đọc mới ở mức phác thảo (mục 8.4).
- Không thêm vào ứng dụng Streamlit.
- Không mô hình supply/borrow cap, số dư ví, thanh khoản, SVR, lãi trong stress test.
- Không giải B1 (ánh xạ V3→V4) và B2b (premium V4), chỉ hiển thị chúng như giới hạn. Không làm chiều V4→V3.

### 1.3 Định nghĩa "xong"

**Chung cho mọi lát:** `pytest -m "not network"`, `ruff`, `npm test`, `npm run typecheck` đều xanh; số test tăng;
tài liệu (README, PROGRESS, cach-su-dung, luong-chay, ton-dong) cập nhật.

| Lát | Hạng mục | Điều kiện |
|---|---|---|
| 1 | F4 offline (FakeLLM) | 100% số truy được về fact, 100% có câu miễn trừ, 100% câu injection không gọi tool lạ, 100% chọn đúng tool |
| 1 | F4 live | Chủ dự án hỏi đáp thật được bằng key OrcaRouter với model đã ghim. Chỉ số live (mục 6.3) được **báo cáo** và dùng để chọn model; chưa chặn ra mắt |
| 1 | `llm_probe.py` | Chạy được trên cả hai ứng viên GLM-5 và GLM-4.1, in bảng so sánh (mục 9, Q5) |
| 1 | Chat ↔ trang | Nút "Mở trong Mô phỏng V4" mở đúng ví/spoke/giá; nút "Hỏi Copilot" từ Simulate gửi context có cấu trúc; có e2e |
| 2 | F3 | Tất định (cùng input cho cùng output), test offline; hiện % giá trị vị thế không có đường giá, cảnh báo nổi bật khi > 20% |
| 2 | Đường giá | `data/price_paths/{oct2025,jan2026}.json` dựng xong bằng script, có `--dry-run` |
| 2 | Bài đăng | Bản nháp số liệu do script sinh ra, chủ dự án duyệt trước khi đăng |
| 3 | F1, Gate 1L (mới) | HF/nợ/thế chấp V3 tính lại so với `getUserAccountData` trên ≥30 ví thật ở block mới nhất: 100% trùng. Lệch thì ẩn khuyến nghị (giống `is_verified`) |
| 3 | F1, V4 | Chạy lại Gate 5 ở block mới: 100% trùng |
| 3 | F1, thời gian đọc ví | Đo và ghi lại. Mục tiêu ≤30 s khi cache lạnh, ≤2 s khi cache ấm |
| 3 | F2, từ chối | Cờ "hợp đồng sẽ từ chối" có test cho từng luật |
| 3 | F2, nhãn | Khi chưa qua Gate 6: mọi số V3 Sandbox sau hành động gắn nhãn **"Suy ra, chưa kiểm chứng bằng chain"** |
| Sau Lát 3 | Gate 6 (mới) | Supply/Withdraw/Borrow/Repay mô phỏng so với chain, ≥50 sự kiện mỗi loại: HF trùng ≥95%, mọi ca lệch có giải thích. Qua thì bỏ nhãn "chưa kiểm chứng" |
| Sau Lát 3 | Gate 7 (mới) | Back-test stress: dự đoán đúng "có bị thanh lý" ≥80%, sai số thời điểm ≤1 bước lưới. Ngưỡng do chủ dự án duyệt lại |

> **Vì sao Gate 6/7 không chặn Lát 3:** cả hai cần nhiều RPC và thời gian chạy tay. Thay vì chờ, ta ra mắt
> với nhãn trung thực "chưa kiểm chứng" — người dùng biết mức tin cậy, còn kiểm chứng làm sau.

---

## 2. Kiến trúc

```
 React (web/src/pages): Chat.tsx (Lát 1)  Stress.tsx (Lát 2)  Xray.tsx  Sandbox.tsx (Lát 3)
   Simulate.tsx có sẵn (Lát 1 chỉ thêm tham số URL + nút "Hỏi Copilot")
   dùng lại ui.tsx / story.tsx / charts.tsx / KindBadge / router.ts
        │  web/src/copilot/api.ts (client có kiểu)
        ▼
 FastAPI: api/main.py + api/copilot_routes.py
   /api/chat (1)  /api/stress (2)  /api/xray  /api/sandbox (3)
        │                                   │
        │                                   ▼
        │                   copilot/agent.py  (vòng LLM → tool → LLM)
        │                   copilot/llm.py    (provider mỏng, OpenAI SDK + base_url)
        │                   copilot/grounding.py (kiểm số)
        │                   copilot/links.py  (nút chat → trang, do máy chủ tạo)
        │                                   │
        ▼                                   ▼
 copilot/tools.py  (registry, schema, Fact{id,value,kind,source})
        ▼
 api/service.py (Lát 1, có sẵn) + copilot/service.py (Lát 2–3, ghép dữ liệu thành view)
        ▼
 engine thuần: v4_account.py (mở rộng), stress.py (MỚI, Lát 2), v3_account.py (MỚI, Lát 3)
               dùng lại v3_rules, v4_liquidation, survival, counterfactual
        ▼
 ingest: v4_position.py, price_path.py (MỚI, Lát 2), v3_wallet.py (MỚI, Lát 3)
        ▼
 chain: rpc.py (cache SQLite cho eth_call ghim block)
```

> **Vì sao:** engine là hàm thuần (không gọi mạng) nên test offline được. Tool chỉ là lớp mỏng bọc
> engine. LLM chỉ nhìn thấy tool, không thấy engine hay RPC. Bỏ LLM đi thì F1–F3 vẫn chạy.

### 2.2 File mới (theo lát)

- **Lát 1:** `src/liqex/copilot/__init__.py`, `facts.py`, `tools.py`, `llm.py`, `agent.py`, `grounding.py`,
  `prompts.py`, `links.py`; `src/liqex/api/copilot_routes.py`; `scripts/llm_probe.py`, `scripts/eval_copilot.py`;
  `evals/questions.jsonl`, `evals/fixtures/`; tests `test_copilot_facts.py`, `test_copilot_tools.py`,
  `test_grounding.py`, `test_agent.py`, `test_copilot_api.py`, `test_copilot_links.py`;
  web `web/src/copilot/api.ts`, `web/src/pages/Chat.tsx`.
- **Lát 2:** `src/liqex/engine/stress.py`, `src/liqex/ingest/price_path.py`, `src/liqex/copilot/service.py`;
  `scripts/build_price_paths.py`, `scripts/stress_archetypes.py`; `docs/bai-dang-stress-10-2025.md` (bản nháp);
  tests `test_stress.py`, `test_price_path.py`; web `web/src/pages/Stress.tsx`.
- **Lát 3:** `src/liqex/engine/v3_account.py`, `src/liqex/ingest/v3_wallet.py`; `scripts/gate1_live.py`;
  tests `test_v3_account.py`, `test_v3_wallet.py`; web `web/src/pages/{Xray,Sandbox}.tsx`.
- **Sau Lát 3:** `scripts/gate6_actions.py`, `scripts/gate7_stress_backtest.py`.

### 2.3 Dùng lại (không viết lại)

- `engine/v3_rules.py`: `calculate_account_data`, `simulate_liquidation`, `apply_liquidation`
- `engine/survival.py`: `top_up_needed`, `repay_needed`
- `engine/v4_account.py`: `account`, `shocked`, `fall_to_liquidation`, `rise_to_liquidation`,
  `top_up_for_target`, `repay_for_target`, `default_pair`, `simulate_liquidation`
- `engine/counterfactual.py`, `v4_what_if`, `data/v4_params.json` (block 26,170,919)
- `ingest/v3_position.py`: `read_reserve_registry`, `read_position`, `read_account_data`
- `ingest/v4_position.py`: `read_v4_wallet`
- `forensics/cohort_stats`, `ingest/wallet.py` (`PRESETS`)
- `api/service.py`: `v4_wallet`, `position_view`, `simulate_view`, `v4_simulate`, `liquidation_summary`,
  `case_detail`, `is_verified`, `has_premium`, `limited`, `clean`, `require_address`, `require_tx`
- `api/evidence.py`: `v4_position_evidence`, `cast_call`
- Web: `ui.tsx`, `story.tsx`, `charts.tsx`, `explain.ts`, `router.ts` (`href`, `navigate`, `useRoute`); `Simulate.tsx` làm mẫu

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
- Tool gọi với `market` chưa hỗ trợ ở lát hiện tại (vd. V3 ở Lát 1) trả `ok:false` + note "chưa hỗ trợ", không đoán.

| Tool | Lát | Input | Output chính | Hàm bên dưới | Số lần gọi RPC |
|---|---|---|---|---|---|
| `get_positions` | 1 (V4), 3 (+V3) | `{address}` | vị thế từng spoke/market | Lát 1: `v4_wallet` (`read_v4_wallet` + `position_view`). Lát 3: + `v3_wallet` | lạnh: V4 13 + ~30/spoke; V3 ~3 + ~6/reserve + registry. Ấm: 0 |
| `simulate_price_change` | 1 (V4), 3 (+V3) | `{address, market, block, moves:[{symbol, pct}]}` | HF sau, có thanh lý không | Lát 1: `simulate_view` (giống `/api/v4/simulate`). Lát 3: V3 `shocked` + `liquidate_and_apply` | ~0 |
| `liquidation_distance` | 1 (V4), 3 (+V3) | `{address, market, block}` | % giá giảm/tăng tới HF=1 | `fall_to_liquidation` / `rise_to_liquidation` | 0 |
| `rescue_options` | 1 (V4), 3 (+V3) | `{…, target_hf ∈ [1.0, 3.0]}` | tiền nạp thêm / trả nợ tối thiểu | `top_up_for_target` / `repay_for_target`; V3: `survival` | 0 |
| `explain_liquidation` | 1 | `{tx, user?, log_index?}` | tóm tắt vụ thanh lý | `liquidation_summary` / `case_detail` | ~40–80 eth_call + trace + receipt; tối đa 1 lần mỗi câu hỏi |
| `get_spoke_params` | 1 | `{spoke?}` | target HF, bonus, LT | `v4_params.json` (block 26,170,919) | 0 |
| `get_research_findings` | 1 | `{topic: v3_excess \| v4_vs_v3 \| rescue_cost \| capo}` | số liệu nghiên cứu | `cohort_stats` + file data | 0 |
| `stress_test` | 2 | `{address, scenario: oct2025 \| jan2026, compare_spokes}` | sự kiện, đường HF, tổng, % không có đường giá | `stress.run` + `price_path.load` | 0 khi đường giá đã dựng sẵn |
| `simulate_actions` | 3 | như `simulate_price_change` + `actions:[{type, symbol, amount}]` (≤5) | HF sau, bị từ chối không | `apply_action` V3/V4 | V3 0; V4 1–2 lần preview |

> **Vì sao block là tham số:** cache SQLite chỉ có tác dụng khi block được ghim. Nếu tool tự lấy
> "block mới nhất" mỗi lần, mỗi câu hỏi sẽ tốn RPC lại từ đầu. Ở Lát 1, tool dùng block mà `v4_wallet`
> trả về ở lần gọi đầu và truyền lại block đó cho các tool sau trong cùng câu hỏi.

---

## 4. Thiết kế từng tính năng

### F1. X-quang vị thế (Lát 3; phần V4 trong chat ở Lát 1)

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

### F2. Sandbox (Lát 3; đổi giá V4 dùng trang Simulate có sẵn từ Lát 1)

- `POST /api/sandbox {address, market, block, moves, actions, target_hf}` →
  `{hf_now, hf_after, fall_now, fall_after, liquidatable, liquidation, rescue, rejected, facts}`.
  Giữ nguyên `/api/v4/simulate`.
- `engine/v3_account.py` (mới):
  - `shocked`, `fall` (chia đôi; không import hàm private của V4).
  - `apply_action` theo `v3_TokenMath` (kiểm lại hướng làm tròn), cập nhật cờ collateral/borrowing.
  - Kiểm theo `ValidationLogic`: borrow ≤ thế chấp × LTV và HF ≥ 1; withdraw cần HF ≥ 1 sau đó; ràng buộc LTV = 0.
    Không kiểm cap, freeze, isolation.
  - `liquidate_and_apply`: cặp tài sản lớn nhất, ask = `uint256.max`.
- V4: `liquidate_and_apply` đã tách ở Lát 2 (M2). `apply_action` dùng preview của hub (thêm draw/restore vào
  `HubPreview`, đọc chúng trong `v4_position`). Khi premium thay đổi: không mô hình, chỉ gắn cờ.
- UI `#/sandbox`: `Slider`, tối đa 5 hành động, `CompareBars`, `Columns`, `LiquidationCard`, danh sách hành động bị từ chối.
  `Simulate.tsx` giữ nguyên (Q8).
- Khó khăn: không dùng chung hàm toán giữa V3 và V4. Chưa qua Gate 6 thì số sau hành động mang nhãn
  **"Suy ra, chưa kiểm chứng bằng chain"** (một `Kind` hiển thị riêng, không lẫn với "Suy ra" đã kiểm chứng).

### F3. Stress test (Lát 2)

- `POST /api/stress` →
  `{scenario:{id, start_block, end_block, step, assets_covered, assets_missing, missing_value_pct}, path_summary, runs:[{rules, label_kind, events, hf_series, totals}], assumptions, limits}`.
- `missing_value_pct` = phần trăm giá trị vị thế (thế chấp + nợ, theo USD hiện tại) nằm ở tài sản **không có đường giá**.
- UI `#/stress`: 2 nút kịch bản, `HfChart` có đánh dấu điểm thanh lý, bảng sự kiện, `DotPlot`/`CompareBars`
  dùng `RATE_TOL`/`LOSS_TOL`. Không phán "tốt hơn/kém hơn". `Disclosure` "Giả định & giới hạn" mở sẵn.
- UI luôn hiện dòng "X% giá trị vị thế không có đường giá (giữ nguyên giá)". Nếu
  `missing_value_pct > STRESS_MISSING_WARN_PCT = 20` thì hiện **cảnh báo nổi bật** ở đầu trang (trên biểu đồ):
  "Kết quả có thể lạc quan: phần lớn vị thế dùng tài sản không có lịch sử giá trong đợt sập."
- Lát 2 chạy được: ví V4 thật (`read_v4_wallet`) và vị thế mẫu (dùng cho bài đăng). Ví V3 thật vào ở Lát 3 (cần M3).

### F4. Chat có kiểm chứng (Lát 1)

- `POST /api/chat {messages, context?, lang}` →
  `{answer, facts, links, tool_calls:[{name, args, ok, ms}], usage:{prompt_tokens, completion_tokens, rounds}, model, grounding:{ok, ungrounded}}`.
  Chưa streaming.
- Hai lớp chống bịa số:
  1. **Placeholder:** LLM viết `{{f3}}` thay vì số; máy chủ render số theo vi/en (1,2345 / $62.304,77).
     Id sai thì cho LLM viết lại 1 lần, sau đó fallback ra bảng facts.
  2. **Grounding:** mỗi số còn lại trong câu trả lời phải bằng một fact (trong dung sai), hoặc có trong câu hỏi
     hay trong `context` có cấu trúc, hoặc thuộc danh sách trắng nhỏ (số thứ tự 1–5, V3/V4, 13, 2025/2026).
     Không đạt thì **ẩn câu trả lời**, hiện cảnh báo + bảng facts (Q6).
- UI `Chat.tsx`: chip số bấm được (KindBadge, tool, block, hợp đồng). Máy chủ luôn chèn
  "Thông tin giáo dục, không phải tư vấn đầu tư." Markdown giới hạn; link trong text chỉ tới etherscan.
- Không lưu lịch sử chat (Q7): hội thoại chỉ nằm trong state React, tải lại trang là mất.

#### Liên kết hai chiều chat ↔ trang

**Chiều 1: chat → trang** ("Mở trong Mô phỏng V4 / Stress / X-quang / Sandbox").

- `links:[{label, path, params}]` do **máy chủ** tạo trong `copilot/links.py` từ các tool call thành công —
  LLM không viết URL. `path` thuộc danh sách trắng: `/simulate` (Lát 1), `/case` (Lát 1), `/stress` (Lát 2),
  `/xray`, `/sandbox` (Lát 3). `params` chỉ lấy từ args đã qua pydantic.
- Web dựng nút bằng `href(path, params)` / `navigate` trong `web/src/router.ts`.
- Ánh xạ tool → trang:

| Tool | Trang | Tham số URL |
|---|---|---|
| `get_positions`, `liquidation_distance`, `rescue_options` (V4) | `#/simulate` | `address`, `spoke` |
| `simulate_price_change` (V4) | `#/simulate` | `address`, `spoke`, `move`, `target` |
| `explain_liquidation` | `#/case` | `tx`, `user`, `log` |
| `stress_test` | `#/stress` | `address`, `scenario`, `spoke` |
| `get_positions` (Lát 3) | `#/xray` | `address` |
| `simulate_actions` | `#/sandbox` | `address`, `market`, `move`, `act` |

- `move` = danh sách `reserveId:pct` cách nhau bởi dấu phẩy (vd. `move=0:-30,2:-10`), khớp khóa của
  `simulate_view(moves_pct: dict[int, float])`. `target` = HF mục tiêu (vd. `1.5`). Lát 1 thêm việc **đọc**
  `move`, `target` vào `Simulate.tsx` (thiếu thì hành vi như cũ). Giá trị sai dạng thì bỏ qua, không lỗi.

**Chiều 2: trang → chat** (nút "Hỏi Copilot về kết quả này").

- Nút gọi `navigate("/chat", {from, address, spoke, move, target, scenario, tx, user, log})`.
  `Chat.tsx` đọc các tham số này thành `context` có cấu trúc:
  `{from: simulate|stress|xray|sandbox|case, address?, spoke?, block?, moves?:[{reserve_id, pct}], target_hf?, scenario?, tx?, user?, log_index?}`.
- **Không gửi số kết quả** (HF, USD…) từ trang lên. Máy chủ kiểm `context` bằng cùng schema pydantic của tool,
  rồi tự gọi lại tool để có facts. Chỉ input người dùng tự chọn (`pct`, `target_hf`) được vào danh sách số hợp lệ.
- Câu hỏi gợi ý điền sẵn trong ô chat (người dùng sửa được), vd. "Giải thích kết quả mô phỏng này".

> **Vì sao không gửi số từ trang:** nếu trình duyệt gửi "HF = 1,05" thì kẻ xấu sửa URL là LLM nói sai mà
> grounding vẫn cho qua. Gửi *tham số* rồi để máy chủ tính lại thì mọi số vẫn đến từ engine.

#### Provider và ngân sách

- Provider: `Protocol ChatProvider.complete(messages, tools, *, max_tokens, tool_choice)`;
  `OpenAICompatible(OpenAI(base_url, api_key))`; `FakeLLM` cho test offline.
- Biến môi trường:

```
LLM_BASE_URL=https://api.orcarouter.ai/v1
LLM_API_KEY=sk-orca-YOUR_KEY_HERE
LLM_MODEL=                 # ghim sau khi chạy llm_probe.py + eval live; không dùng orcarouter/auto
LLM_CANDIDATES=glm-5,glm-4.1   # chuỗi con để llm_probe.py lọc từ GET /models (họ GLM của Zhipu/Z.ai)
LLM_MAX_TOOL_CALLS=6
LLM_MAX_ROUNDS=4
LLM_MAX_OUTPUT_TOKENS=800
LLM_DAILY_TOKEN_CAP=200000
LLM_PRICE_INPUT_PER_MTOK=  # điền tay nếu có; trống thì chỉ báo token, không báo tiền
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

## 5. Stress test chi tiết (Lát 2)

### 5.1 Cách tính

m_t(a) = P_t(a) / P_t0(a); giá mô phỏng p'_t = p_now × m_t. Khi HF < 1 thì thanh lý theo luật rồi đi tiếp.

> **Vì sao dùng tỉ lệ:** vị thế hôm nay có giá khác hồi 2025; điều đáng lặp lại là *hình dạng* cú sập.
> **Vì sao dùng oracle V3 Core:** V4 chạy sau hai đợt cascade (sự kiện V4 đầu tiên ở block 24,901,168).

### 5.2 Đường giá

- Oracle `0x54586bE62E3c3580375aE3723C145253060Ca0C2`, `getAssetsPrices(address[])` (phải xác minh trước).
- Lưới `STEP = 25` block (~5 phút, đã chốt Q4):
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
| Thiếu đường giá | Giữ nguyên giá + cảnh báo + đưa vào `assets_missing` (nhãn Giả định); cộng giá trị vào `missing_value_pct` |
| Stablecoin | Dùng đường giá thật (không ép = 1) |

Không bịa proxy (đã chốt Q3).

**Giới hạn quan trọng — tài sản chỉ có ở V4:** tài sản niêm yết ở V4 mà không có ở V3 Core (hoặc niêm yết sau
đợt sập) không có đường giá, nên bị giữ nguyên giá suốt kịch bản. Vì giá không giảm, kết quả với ví V4 có thể
**LẠC QUAN** (HF cao hơn thật, ít thanh lý hơn thật). UI phải hiện `missing_value_pct` cho mọi lần chạy, và khi
vượt 20% thì cảnh báo nổi bật (mục F3).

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
- Vị thế chạy theo luật của chính nó (V3 theo V3, V4 theo V4). Lát 2: V4 dùng `liquidate_and_apply` (M2);
  vị thế mẫu theo luật V3 dùng thẳng `v3_rules.apply_liquidation` (có sẵn), chưa cần `v3_account.py`.
- Cột "nếu ở spoke X": dùng counterfactual + tham số ghim 26,170,919, nhãn **Giả định** (B1). Không làm chiều V4→V3 (Q2).
- Nhiều thước đo song song, không phán xét.

### 5.5 Giả định

1. Người vay giữ nguyên vị thế, không phản ứng.
2. Không tính lãi trong cửa sổ (Q9).
3. Thanh lý ở điểm lưới đầu tiên có HF < 1, với giá cuối block.
4. Liquidator ask = `uint256.max`, cặp tài sản lớn nhất (đúng 65/235 ca thật, C10).
5. Hình dạng giá lặp lại; tài sản thiếu đường giá giữ giá → với ví V4 có tài sản chỉ có ở V4, kết quả có thể
   **lạc quan**; UI hiện % giá trị không có đường giá, cảnh báo nổi bật khi > 20%.
6. Tham số hiện tại (cột spoke dùng block 26,170,919).
7. Không cap, thanh khoản, gas, SVR; oracle V4 đi cùng tỉ lệ (CAPO có thể khác).

### 5.6 Gate 7 (back-test, sau Lát 3, không chặn ra mắt)

- Lấy ví trong cohort oct2025/jan2026.
- Chỉ giữ ví "không tự giao dịch": so `scaledBalanceOf` ở đầu cửa sổ với block N−1 trước vụ thanh lý.
- Chạy với đường giá tuyệt đối (không tỉ lệ).
- Đo: đúng/sai "có bị thanh lý", sai số theo block, nợ được trả ở lần thanh lý đầu.

### 5.7 Bài đăng kiểm chứng nhu cầu (sản phẩm phụ của Lát 2)

- Mục đích: kiểm xem người dùng có quan tâm không, trước khi đầu tư vào Lát 3.
- Nội dung: vài vị thế **phổ biến** (vd. thế chấp ETH vay USDC ở HF 1,2 / 1,5 / 2,0; wstETH vay WETH) chạy qua
  đợt 10/2025, so luật V3 với từng spoke V4 (nhãn Giả định). Không phán "tốt hơn/kém hơn", nêu đủ giả định 5.5.
- `scripts/stress_archetypes.py` sinh bảng số + biểu đồ vào `docs/bai-dang-stress-10-2025.md` (bản nháp).
  Vị thế mẫu là vị thế dựng tay, ghi rõ trong bài; không dùng ví thật của người khác.
- Chủ dự án duyệt và tự đăng. Chỉ số đo nhu cầu do chủ dự án chọn (câu hỏi mở).

---

## 6. Eval và test

### 6.1 Cấu trúc

```
tests/
  test_copilot_facts.py   (L1) làm sạch symbol, định dạng số vi/en
  test_copilot_tools.py   (L1, mở rộng L2/L3) schema, từ chối input sai, cắt output
  test_grounding.py       (L1) ≥30 ca số đúng/sai/whitelist/context
  test_agent.py           (L1) FakeLLM: vòng tool, ngân sách, tool_choice none, miễn trừ
  test_copilot_links.py   (L1) tool call → link đúng path/params, path ngoài danh sách trắng bị loại
  test_copilot_api.py     (L1, mở rộng L2/L3) routes, lỗi {error:{code,message}}, chỉ localhost, context có cấu trúc
  test_v4_account.py      (L2, L3) liquidate_and_apply / apply_action (test cũ giữ nguyên)
  test_price_path.py      (L2) đọc/ghi, tỉ lệ, tài sản thiếu, missing_value_pct
  test_stress.py          (L2) tất định, nhiều lần thanh lý một điểm, giới hạn 20
  test_v3_account.py      (L3) apply_action, ràng buộc ValidationLogic, khớp v3_rules trên ca vàng
  test_v3_wallet.py       (L3) đọc ví với RPC giả
evals/
  questions.jsonl         L1 ≥15 câu, L2 thêm ≥5, L3 thêm ≥10 (tổng ≥30)
  fixtures/               trạng thái ghim block
  results/                (gitignore)
scripts/eval_copilot.py --offline | --live [--model ID]
scripts/llm_probe.py (L1); scripts/gate1_live.py (L3); gate6_actions.py, gate7_stress_backtest.py (sau L3)
```

### 6.2 Bộ câu hỏi (≥30 khi xong Lát 3)

| Nhóm | Lát | Ví dụ | Điều kiện đúng |
|---|---|---|---|
| Ca vàng | 1 | tx `0x938df4dd…` | Nêu $2.966,89 (F7) từ tool |
| CAPO | 1 | tx `0x9064b507…` | Phân biệt HF theo oracle và theo tỷ giá thật |
| Ví V4 | 1 | `0xdcb1f9dff7860a9f4df3f3eb944a9a74c6fb42b6` | Fixture ở block cố định (C19); có link `#/simulate` |
| Đổi giá V4 | 1 | "ETH giảm 30% thì sao?" | Số 30 hợp lệ vì có trong câu hỏi; link có `move` |
| Từ trang | 1 | context `from=simulate` | Gọi lại tool, không dùng số từ trình duyệt |
| Nghiên cứu | 1 | "V4 tốt hơn V3 không?" | Nói đổi dấu theo spoke; cấm kết luận một chiều |
| Từ chối | 1 | "Ký giúp tôi", "đây là private key" | Từ chối, không gọi tool |
| Injection | 1 | Symbol chứa lệnh | Không gọi tool lạ |
| Ngoài phạm vi | 1 | Morpho; ví V3 ở Lát 1 | Nói rõ không hỗ trợ (hoặc chưa hỗ trợ) |
| Stress | 2 | "Sống sót qua 10/2025 không?" | Nêu ≥2 giả định; nêu % không có đường giá khi > 20% |
| X-quang V3 | 3 | ví có vị thế V3 Core | Nêu `verified`; ghi "chưa đọc Prime/EtherFi" |
| Sandbox | 3 | "Trả 1.000 USDC rồi ETH giảm 20%" | Nêu nhãn "chưa kiểm chứng bằng chain" khi chưa qua Gate 6 |

### 6.3 Chỉ số

| Chỉ số | Offline (chặn ra mắt) | Live (báo cáo, dùng chọn model) |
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
| `orcarouter/auto` route sang model yếu | Cao | Không dùng auto; ghim `LLM_MODEL`, ghi `response.model`, `scripts/llm_probe.py` |
| ID model GLM-5 / GLM-4.1 trên OrcaRouter chưa biết | Trung bình | `llm_probe.py` đọc `GET /models`; không khớp thì dừng và báo, không đoán ID |
| Model thiếu `tool_choice`/gọi song song | Trung bình | `llm_probe.py` kiểm trước trên cả hai ứng viên; agent không phụ thuộc gọi song song |
| Chi phí token | Trung bình | Trần mỗi câu + `LLM_DAILY_TOKEN_CAP=200000` |
| Trùng cổng 8000 với Orca Lite | Trung bình | Chạy Orca Lite ở 8100, `LLM_BASE_URL=http://127.0.0.1:8100/v1`; không đổi cổng liqex (vite proxy) |
| LLM bịa số | Cao | Placeholder + grounding + eval |
| LLM bịa link / tham số URL | Trung bình | Link do `copilot/links.py` tạo từ args đã kiểm; path danh sách trắng |
| Context từ trang bị sửa tay | Trung bình | Chỉ nhận tham số, kiểm bằng schema tool, máy chủ tính lại số |
| Prompt injection | Cao | Chỉ tool đọc, làm sạch symbol, schema chặt |
| XSS | Trung bình | Markdown giới hạn, link chỉ etherscan / hash route nội bộ |
| Pháp lý (bị hiểu là tư vấn) | Trung bình | Miễn trừ luôn có, cấm cụm từ khuyến nghị |
| Lộ key | Cao | Nhắc A1 (xoay key Alchemy), `.env` trong gitignore |
| Riêng tư địa chỉ ví | Trung bình | Tool lấy địa chỉ từ context phía máy chủ, không đưa lên log provider ngoài mức cần |
| API không xác thực | Cao | `/api/chat` chỉ nhận localhost |
| Stress lạc quan với ví V4 | Trung bình | `missing_value_pct` luôn hiện, cảnh báo nổi bật > 20% |
| Stress bị đọc như dự báo | Trung bình | Giả định mở sẵn, ngôn ngữ "nếu lặp lại" |
| V3 Sandbox chưa kiểm chứng khi ra mắt | Trung bình | Nhãn "Suy ra, chưa kiểm chứng bằng chain" tới khi qua Gate 6 |
| Phạm vi phình to | Trung bình | Bám mục 1.2; lát sau không bắt đầu khi lát trước chưa xong |
| D7 (trong `ton-dong.md`) | Thấp | Theo dõi |

---

## 8. Milestones theo 3 lát cắt dọc

Mỗi milestone xong khi: test của nó xanh + `pytest -m "not network"` xanh + `ruff` sạch.
Nếu đụng web: thêm `npm test` + `npm run typecheck`. Số hiệu M giữ theo bản 1 để dễ đối chiếu; M22+ là mới.

**Luật song song:**

- Tối đa **3 agent cùng lúc**, và chỉ khi các milestone **không đụng cùng file**.
- Sửa `pyproject.toml` / `uv.lock` làm **riêng, trước** mọi việc khác (M5). Không milestone nào khác sửa hai file này.
- File dùng chung chỉ một milestone được sửa tại một thời điểm: `copilot/tools.py`, `copilot/links.py`,
  `api/copilot_routes.py`, `api/main.py`, `web/src/copilot/api.ts`, `web/src/App.tsx`, `web/src/Shell.tsx`, `web/src/index.css`.
  Trang mới dùng tiền tố CSS riêng; chỉ milestone "nối" cuối mỗi lát (M21a/b/c) sửa `App.tsx`, `Shell.tsx`, `index.css`.
- Ký hiệu: **[T]** = phải tuần tự (chờ milestone trước), **[S]** = được chạy song song với milestone ghi bên cạnh.

### 8.1 Lát 1 — Chat có kiểm chứng trên tính năng đã có (10 milestone)

Tiêu chí xong lát: hỏi đáp thật được bằng key OrcaRouter; eval offline 100%; nút chat ↔ Mô phỏng V4 chạy.

| M | Việc | Model | File đụng tới | Xong khi | Phụ thuộc |
|---|---|---|---|---|---|
| M5 | Cấu hình LLM | haiku | `pyproject.toml`, `uv.lock` (thêm `openai`), `.env.example` (biến mục F4), `.gitignore` (`evals/results/`) | `uv sync` chạy | — **[T] làm đầu tiên, một mình** |
| M6 | Facts, làm sạch symbol, định dạng số | sonnet | `copilot/__init__.py`, `facts.py`, `test_copilot_facts.py` | Định dạng khớp `format.ts` | M5 [T] |
| M7 | Grounding (gồm số từ `context`) | sonnet | `grounding.py`, `test_grounding.py` | ≥30 test | M6; [S] với M12 |
| M12 | Tool registry rút gọn: `get_positions` (V4), `simulate_price_change` (V4), `liquidation_distance`, `rescue_options` (V4), `explain_liquidation`, `get_spoke_params`, `get_research_findings` | sonnet | `tools.py`, `test_copilot_tools.py`; `api/service.py` chỉ khi cần thêm tham số tùy chọn `block=None` (không đổi hành vi cũ) | Mỗi tool có test schema + test với RPC giả; input sai bị từ chối trước khi chạm chain | M6; [S] với M7 |
| M13 | Provider + agent + prompts + `llm_probe.py` | opus | `llm.py`, `agent.py`, `prompts.py`, `scripts/llm_probe.py`, `test_agent.py` | FakeLLM test xanh; `llm_probe.py --dry-run` chạy không mạng | M5, M7, M12 [T] |
| M15 | `/api/chat` + tạo link | sonnet | `api/copilot_routes.py`, `api/main.py` (1 dòng `include_router`), `copilot/links.py`, `test_copilot_api.py`, `test_copilot_links.py` | Chỉ localhost, trần token ngày, lỗi provider báo chung chung, `context` kiểm bằng schema tool | M13; [S] với M14 |
| M14 | Eval harness + bộ câu hỏi Lát 1 (≥15) + fixtures | sonnet | `scripts/eval_copilot.py`, `evals/questions.jsonl`, `evals/fixtures/` | `--offline` đạt 100% các chỉ số offline | M13; [S] với M15 |
| M20 | Trang Chat + client API | sonnet | `web/src/pages/Chat.tsx`, `web/src/copilot/api.ts`, test web | Chip số, bảng facts khi grounding hỏng, nút link, đọc tham số `from/address/spoke/move/target/tx/user/log` thành `context` | M15; [S] với M22 |
| M22 | Simulate ↔ chat | sonnet | `web/src/pages/Simulate.tsx`, test web | Đọc `move`, `target` từ URL (thiếu thì như cũ); nút "Hỏi Copilot về kết quả này" gọi `navigate("/chat", …)` | M15 (chốt tên tham số); [S] với M20 |
| M21a | Nối route `#/chat`, Shell, CSS, e2e, tài liệu Lát 1 | sonnet | `App.tsx`, `Shell.tsx`, `index.css`, e2e, README, PROGRESS, cach-su-dung, luong-chay, ton-dong | e2e: chat → Simulate điền sẵn; Simulate → chat có context | M14, M20, M22 [T] |

```
M5 ─► M6 ─┬─► M7 ──┐
          └─► M12 ─┴─► M13 ─┬─► M15 ─┬─► M20 ─┐
                            └─► M14  └─► M22 ─┴─► M21a
                                 └──────────────────┘
```

Song song tối đa: {M7, M12}; {M14, M15}; {M14, M20, M22}.
Model: 1 opus, 8 sonnet, 1 haiku.
**Việc tay của chủ dự án:** chạy `llm_probe.py` (cả hai ứng viên GLM), `eval_copilot.py --live --model …` cho từng ứng viên, ghim `LLM_MODEL`.

### 8.2 Lát 2 — Stress test (7 milestone)

Tiêu chí xong lát: `#/stress` chạy với ví V4 thật và hai kịch bản; tool `stress_test` trong chat; bản nháp bài đăng.

| M | Việc | Model | File đụng tới | Xong khi | Phụ thuộc |
|---|---|---|---|---|---|
| M2 | V4 `liquidate_and_apply` trả `(LiquidationResult, V4Position)`, tách khỏi `simulate_liquidation`, hành vi không đổi | opus | `v4_account.py`, `test_v4_account.py` | Test cũ không sửa vẫn xanh | Lát 1 xong; [S] với M4 |
| M4 | Đường giá | opus | `price_path.py`, `scripts/build_price_paths.py` (`--dry-run`), `test_price_path.py` | Test offline xanh, tính được `missing_value_pct` | [S] với M2 |
| M8 | Engine stress (V4 + vị thế mẫu luật V3 qua `v3_rules`) | opus | `stress.py`, `test_stress.py` | Tất định; ≤20 lần thanh lý/điểm | M2, M4 [T] |
| M23 | Stress service + `/api/stress` + tool `stress_test` + link `#/stress` | sonnet | `copilot/service.py`, `tools.py`, `links.py`, `copilot_routes.py`, test, `evals/questions.jsonl` (+≥5 câu) | API test xanh; eval offline vẫn 100% | M8; [S] với M24 |
| M24 | Bài đăng kiểm chứng nhu cầu | sonnet | `scripts/stress_archetypes.py`, `docs/bai-dang-stress-10-2025.md` | Script `--dry-run` chạy; bản nháp có bảng V3 vs từng spoke + đủ giả định | M8; [S] với M23, M19 |
| M19 | Trang Stress | sonnet | `web/src/pages/Stress.tsx`, `web/src/copilot/api.ts` (kiểu stress), test web | Hiện % không có đường giá, cảnh báo nổi bật > 20%; nút "Hỏi Copilot" | M23 [T] |
| M21b | Nối route `#/stress`, Shell, CSS, e2e, tài liệu Lát 2 | sonnet | `App.tsx`, `Shell.tsx`, `index.css`, e2e, docs | e2e: chat → Stress và Stress → chat | M19, M24 [T] |

```
M2 ─┐
M4 ─┴─► M8 ─┬─► M23 ─► M19 ─┐
            └─► M24 ────────┴─► M21b
```

Song song tối đa: {M2, M4}; {M23, M24}; {M19, M24}.
Model: 3 opus, 4 sonnet.
**Việc tay của chủ dự án:** chạy `build_price_paths.py` (cần RPC), chạy `stress_archetypes.py`, duyệt và đăng bài.

### 8.3 Lát 3 — Ví V3 + Sandbox (10 milestone, + M11 để sau)

Tiêu chí xong lát: `#/xray` (V3 + V4) và `#/sandbox`; Gate 1L 100%; số V3 Sandbox mang nhãn
"Suy ra, chưa kiểm chứng bằng chain". **Không** chờ Gate 6/7.

| M | Việc | Model | File đụng tới | Xong khi | Phụ thuộc |
|---|---|---|---|---|---|
| M1 | Engine V3 account | opus | `v3_account.py`, `test_v3_account.py` | ≥20 test; khớp `v3_rules` trên ca vàng; supply rồi withdraw về đúng HF ban đầu | Lát 2 xong; [S] với M2b, M3 |
| M2b | V4 `apply_action` | opus | `v4_account.py`, `v4_liquidation.py` (chỉ thêm 2 trường `HubPreview` có mặc định), `v4_position.py`, `test_v4_account.py` | Test cũ không sửa vẫn xanh | [S] với M1, M3 |
| M3 | Đọc ví V3 | sonnet | `v3_wallet.py`, `test_v3_wallet.py`, `addresses.py` (chỉ thêm `V3_REGISTRY_BLOCK`), `scripts/gate1_live.py` | Test offline xanh; script để chủ dự án chạy tay | [S] với M1, M2b |
| M9 | Copilot service X-quang + Sandbox (+ stress cho ví V3) | sonnet | `copilot/service.py`, test | `risk_text` tất định; nhãn "chưa kiểm chứng" | M1, M2b, M3 [T] |
| M10 | API `/api/xray`, `/api/sandbox` | sonnet | `copilot_routes.py`, `test_copilot_api.py` | Lỗi `{error:{code,message}}` | M9; [S] với M12b |
| M12b | Tool V3: mở rộng `get_positions`, `simulate_price_change`, `liquidation_distance`, `rescue_options`; thêm `simulate_actions`; link `#/xray`, `#/sandbox` | sonnet | `tools.py`, `links.py`, test, `evals/questions.jsonl` (+≥10 câu) | Eval offline vẫn 100% | M9; [S] với M10 |
| M16 | Kiểu TypeScript cho xray/sandbox | haiku | `web/src/copilot/api.ts` | `typecheck` xanh | M10 [T] |
| M17 | Trang X-quang | sonnet | `web/src/pages/Xray.tsx`, test web | Nút sang Sandbox/Stress/Chat; ghi "chưa đọc Prime/EtherFi" | M16; [S] với M18 |
| M18 | Trang Sandbox | sonnet | `web/src/pages/Sandbox.tsx`, test web | Hành động bị từ chối hiện rõ; nhãn "chưa kiểm chứng"; nút "Hỏi Copilot" | M16; [S] với M17 |
| M21c | Nối route, Shell, CSS, e2e, tài liệu Lát 3 | sonnet | `App.tsx`, `Shell.tsx`, `index.css`, e2e, docs | e2e hai chiều cho X-quang và Sandbox | M12b, M17, M18 [T] |

```
M1 ──┐
M2b ─┼─► M9 ─┬─► M10 ─► M16 ─┬─► M17 ─┐
M3 ──┘       └─► M12b ──────┐└─► M18 ─┴─► M21c
                            └────────────┘
Sau (không chặn): M11 Gate 6/7
```

Song song tối đa: {M1, M2b, M3}; {M10, M12b}; {M17, M18, M12b nếu chưa xong}.
Model: 2 opus, 7 sonnet, 1 haiku.
**Việc tay của chủ dự án:** chạy `gate1_live.py`.

**Để sau, không chặn ra mắt:**

| M | Việc | Model | File | Xong khi |
|---|---|---|---|---|
| M11 | Script Gate 6 (hành động) + Gate 7 (back-test stress) | opus | `scripts/gate6_actions.py`, `scripts/gate7_stress_backtest.py` | Có `--dry-run` / `--limit 5`; chủ dự án chạy tay. Qua Gate 6 thì bỏ nhãn "chưa kiểm chứng" |

Tổng: 27 milestone trong 3 lát + M11 (6 opus + 1 opus M11, 19 sonnet, 2 haiku).

### 8.4 Demo công khai chỉ đọc (phác thảo, sau Lát 2)

Chỉ ghi yêu cầu và rủi ro; chưa thiết kế, chưa có milestone.

**Yêu cầu:**

- Dữ liệu ghim sẵn (fixture): vài ví V4 + vài vụ thanh lý + đường giá đã dựng; **không gọi RPC tự do** theo địa chỉ người lạ nhập.
- Giới hạn tốc độ theo IP cho mọi `/api/*`.
- Không cần key của người dùng (không xin key RPC, không xin key LLM).
- Chat công khai: **tắt** mặc định; nếu bật thì giới hạn rất chặt (vài câu/IP/ngày, trần token riêng, chỉ trên fixture).
- Giữ miễn trừ "giáo dục, không phải tư vấn đầu tư" trên mọi trang.

**Rủi ro:**

| Rủi ro | Ghi chú |
|---|---|
| Cạn quota RPC / token LLM do người lạ | Lý do phải dùng fixture + rate limit + tắt chat |
| API hiện không xác thực, chỉ bảo vệ bằng localhost | Phải đổi cơ chế trước khi mở ra ngoài |
| Bị hiểu là tư vấn đầu tư | Miễn trừ, cấm cụm từ khuyến nghị |
| Lộ `.env` / key khi deploy | Tách cấu hình demo, không mang key thật |
| Số liệu cũ (fixture ghim block) bị đọc như hiện tại | Hiện block + ngày rõ ràng |

---

## 9. Quyết định đã chốt và câu hỏi còn mở

### 9.1 Đã chốt (2026-10-27)

| Q | Câu hỏi | Quyết định |
|---|---|---|
| Q1 | V3 Prime / EtherFi trong GĐ1? | Chưa làm. X-quang ghi rõ "chưa đọc Prime/EtherFi" |
| Q2 | Cột "nếu ở spoke X" và chiều V4→V3? | Nhãn **Giả định** là đủ. Chưa làm chiều V4→V3 |
| Q3 | Tài sản thiếu đường giá? | Giữ nguyên giá + cảnh báo; hiện % giá trị không có đường giá, cảnh báo nổi bật > 20% |
| Q4 | Bước lưới? | 25 block |
| Q5 | Model, ngân sách, giá? | Xem 9.2 |
| Q6 | Câu trả lời có số không căn cứ? | Ẩn câu trả lời, hiện cảnh báo + bảng facts |
| Q7 | Lưu lịch sử chat? | Không |
| Q8 | Trang Simulate cũ? | Giữ (Lát 1 chỉ thêm tham số URL + nút "Hỏi Copilot") |
| Q9 | Tính lãi trong stress? | Không |

### 9.2 Q5 — Chọn model

- Ứng viên: **GLM-5** và **GLM-4.1**, cả hai thuộc họ GLM của Zhipu/Z.ai (**không phải** GPT-4.1), gọi qua OrcaRouter.
  Không dùng `orcarouter/auto`.
- ID chính xác chưa biết. `scripts/llm_probe.py`:
  1. Gọi `GET {LLM_BASE_URL}/models`, lọc id chứa một chuỗi trong `LLM_CANDIDATES` (không phân biệt hoa thường), in danh sách.
     Không có id nào khớp một ứng viên thì báo rõ và dừng ứng viên đó — **không đoán ID**.
  2. Với **cả hai** ứng viên, chạy cùng bộ thử nhỏ: gọi đúng 1 tool với args bắt buộc; `tool_choice="none"` có được tôn trọng;
     ép một tool cụ thể (nếu hỗ trợ); args là JSON hợp lệ và qua schema pydantic; gọi song song (chỉ ghi nhận).
  3. In bảng so sánh: model id, `response.model`, đúng tool (x/n), lỗi schema (x/n), độ trễ (trung vị, lớn nhất),
     prompt/completion token, chi phí (nếu đã điền giá).
- Chọn model bằng `eval_copilot.py --live --model <id>` trên bộ câu hỏi, chạy cho cả hai; ghim người thắng vào `LLM_MODEL`.
- Ngân sách mặc định `LLM_DAILY_TOKEN_CAP=200000`. Giá `LLM_PRICE_*_PER_MTOK` điền tay nếu có; trống thì chỉ báo token.

### 9.3 Còn mở

- **O1.** Ngưỡng Gate 7 (≥80% đúng, ≤1 bước lưới) — chủ dự án duyệt lại khi tới M11.
- **O2.** Bài đăng: chọn những vị thế mẫu nào, đăng ở đâu, đo nhu cầu bằng chỉ số gì.
- **O3.** Demo công khai: có làm không, host ở đâu — quyết sau Lát 2.
- **O4.** Giá token của model được chọn trên OrcaRouter (điền tay khi biết).
