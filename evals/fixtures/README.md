# Fixtures cho eval Credit Copilot

**Đây là dữ liệu mẫu/ghim viết tay, KHÔNG phải trạng thái chain thật.** Chúng chỉ để `scripts/eval_copilot.py --offline`
chạy các tool thật (`run_tool`) trên dữ liệu cố định, không cần RPC. Con số đúng duy nhất lấy từ kế hoạch là
phần thưởng $2.966,89 của ca vàng; mọi số còn lại (HF, số dư, tỷ lệ cohort...) là số minh họa.

| File | Dùng cho | Tool |
|---|---|---|
| `cases.json` | `case_detail` theo tx (ca vàng `0x938df4dd…`, CAPO `0x9064b507…`) | `explain_liquidation` |
| `positions.json` | vị thế V4 (ví mẫu `0xdcb1f9df…`; ví `0x2222…` có symbol chứa lệnh), block ghim | `get_positions`, `simulate_price_change`, `liquidation_distance`, `rescue_options` |
| `data/` | `Deps.data_dir`: `v4_params.json`, `capo_mar2026.json`, `cohort_*.jsonl`, `v4_real_analysis.json` | `get_spoke_params`, `get_research_findings` |
| `price_paths/oct2025.json` | `Deps.price_path_dir`: đường giá 6 điểm (WETH/USDC/wstETH + 2 địa chỉ giả của `v4_params.json`); cố ý không có `jan2026.json` để thử đường "thiếu đường giá" | `stress_test` |
| `scripts.json` | kịch bản FakeLLM theo id câu hỏi (`{{@đoạn nhãn}}` → `{{fN}}`) | — |

Offline chứng minh harness + đường ống (tool, placeholder, grounding, miễn trừ, từ chối) chạy đúng; nó KHÔNG đo chất lượng
model — việc đó là của `--live`.

## Làm mới khi có RPC

1. Đọc trạng thái thật bằng `ArchiveRpc` tại một block cố định rồi ghi lại cùng cấu trúc: `read_v4_wallet(rpc, addr, block)`
   → `positions.json` (mỗi holding: reserve_id, symbol, decimals, price_usd, role, amount, collateral_factor, ...);
   `service.case_detail(tx, user, log_index)` → `cases.json`.
2. Sao `data/v4_params.json`, `data/capo_mar2026.json`, `data/v4_real_analysis.json` từ thư mục `data/` của repo;
   cohort chỉ cần vài dòng đại diện (không chép cả file).
3. Chạy lại `uv run python scripts/eval_copilot.py --offline`; nếu số đổi, sửa `must_mention` trong `evals/questions.jsonl`.
