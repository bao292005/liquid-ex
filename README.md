# Liquidation Explainer

Per-position forensics for Aave liquidations on Ethereum, plus a counterfactual: what the same
position would have lost under Aave V4's liquidation rules.

Three questions drive it:

1. How much more than necessary does an Aave V3 liquidation take (the *excess*)?
2. What would the October 2025 and January-February 2026 cascades have cost under V4 rules?
3. On real V4 data, did over-liquidation actually go down?

Results and caveats live in `PROGRESS.md`. Longer write-ups (in Vietnamese) are in `docs/`:
[`luong-chay.md`](docs/luong-chay.md) (how the system runs),
[`cach-su-dung.md`](docs/cach-su-dung.md) (how to use it),
[`ton-dong.md`](docs/ton-dong.md) (open issues and known limits). The headline: V3 over-liquidates in 90-98% of cases,
V4's effect on the borrower **changes sign by spoke**, and real V4 data is still too calm and too
small to show either direction.

## Run it

There are two interfaces over the same engine.

**React UI (new, `web/`)**: the dark dashboard design wired to real data. Four views: lookup by wallet or
transaction, one liquidation in depth, wallet profile with CSV export, and a live Aave V4 scenario simulator.
It talks to a small Python API (`src/liqex/api`). Every claim on the case page is labelled as read from chain /
derived by formula / assumption, and a "Kiểm chứng" (verification) tab gives the raw integers digit for digit, a side-by-side
check against Aave's own `getUserAccountData`, copyable `cast call` commands to reproduce each input, the limits of the
analysis, and three outside sources quoted verbatim. The V3/V4 comparison shows several measures side by side instead of a verdict.

```bash
uv sync
cp .env.example .env          # fill ALCHEMY_RPC_URL (full URL incl. key) and FALLBACK_RPC_URL
cd web && npm install && npm run build && cd ..
uv run python -m liqex.api    # http://127.0.0.1:8000  (API + the built UI)
```

For UI development run `uv run python -m liqex.api` and `cd web && npm run dev` (port 5173, proxies `/api`).
The API has **no authentication** and binds to 127.0.0.1: every request spends your RPC quota, so do not expose it.
It does not (yet) have the cohort overview or V3-vs-V4 comparison views; those are in the Streamlit app below.

**Credit Copilot (GĐ1, Lát 1–2)**: ba trang mới trong UI React.

- `#/learn` – "Thanh lý là gì?": giải thích cho người mới, có ví dụ kéo thanh trượt giá.
- `#/stress` – Stress test: chạy một vị thế Aave V4 (ví thật hoặc "vị thế mẫu") qua đường giá thật của đợt sập 10/2025 hoặc 01–02/2026. Phần "so sánh thị trường con" là giả định và được gắn nhãn.
- `#/chat` – Hỏi Copilot: LLM gọi công cụ (engine thật), mỗi con số là một chip bấm được để xem nguồn; số nào không truy được về dữ liệu thì câu trả lời bị ẩn. **Chat cần một model LLM chạy được**; không có thì API trả 503 `llm_unavailable` (các trang khác vẫn dùng bình thường).

Cấu hình LLM trong `.env` (xem `.env.example`; không commit): `LLM_BASE_URL`, `LLM_API_KEY` (gateway tương thích OpenAI),
`LLM_MODEL` (ghim model sau khi probe), và các trần `LLM_MAX_TOOL_CALLS`, `LLM_MAX_ROUNDS`, `LLM_MAX_OUTPUT_TOKENS`,
`LLM_DAILY_TOKEN_CAP`. Chat chỉ nhận request từ localhost.

```bash
uv run python scripts/build_price_paths.py --scenario all   # dựng đường giá cho Stress (cần RPC; có --dry-run; ghi data/price_paths/)
uv run python scripts/llm_probe.py --dry-run                # kiểm cấu hình LLM, chưa gọi mạng
uv run python scripts/eval_copilot.py --offline             # eval offline: LLM giả + tool thật (26/26)
uv run python scripts/eval_copilot.py --live --model ID     # eval với LLM thật (chủ dự án tự chạy, tốn token)
```

**Streamlit app (original, has every view including Cohort)**:

```bash
uv sync
cp .env.example .env        # then fill ALCHEMY_RPC_URL (full URL incl. key) and FALLBACK_RPC_URL
uv run streamlit run src/liqex/app/main.py
```

The app has a primer plus four pages (Vietnamese by default, English from the sidebar):

| Page | What it does |
|---|---|
| **Explain** | Paste a V3 liquidation tx hash: story, money flow, excess vs the minimum, health-factor timeline, oracle-mismatch warning, what would have prevented it, V4 what-if per spoke. |
| **Wallet** | List a wallet's liquidations in a block window you pick (free RPC cannot scan full history). |
| **Cohort** | Aggregates over both cascades and a quiet control window, the V4 counterfactual, and the real V4 events. Needs the data files below. |
| **V4 Health** | Live: enter any wallet, read its Aave V4 positions across all 13 spokes, see HF, how far prices can fall before liquidation, the least top-up or repayment for a target HF, price-scenario sliders and what a liquidation would do. Needs no data files, only an RPC. |

Sample case for Explain: `0x938df4dd32ef79315d915e25665a96294bdb34d4daabeb608ecbea31c6e4ef5f`.
Oracle-incident case (10 March 2026, wstETH priced 2.84% low):
`0x9064b507f16bd8b85fb5aea0185153b01fa23b3205f7153f986e5107ce988a9c`.

## RPC and cost

Everything works on free tiers. `eth_call` (pinned to fixed blocks) and `getLogs` are cached forever in
`data/cache.sqlite`, so repeat runs are much cheaper. Receipts, block timestamps and traces are not cached yet. Two provider limits shape the design:

* Alchemy free: `eth_getLogs` is capped at 10 blocks and there are no `debug_*` methods.
* dRPC free (`FALLBACK_RPC_URL`): about 100 blocks per `getLogs` and `debug_traceTransaction`
  works. Traces recover the oracle prices a liquidation tx actually saw, which matters when an
  oracle update lands in the same block.

## Reproduce the study

```bash
# scan a window, analyse every liquidation, print the numbers (resumes if interrupted)
uv run python scripts/scan_v3_liquidations.py cascade_oct2025 23536461 23557920
uv run python scripts/cohort.py data/v3core_cascade_oct2025.json cascade_oct2025_final
uv run python scripts/cohort_report.py cascade_oct2025_final

# cheapest top-up that would have avoided each liquidation
uv run python scripts/rescue_cost.py data/v3core_cascade_oct2025.json cascade_oct2025
uv run python scripts/rescue_cost.py --report cascade_oct2025

# real Aave V4 liquidations
uv run python scripts/scan_v4_liquidations.py && uv run python scripts/replay_v4.py
uv run python scripts/v4_real.py

# oracle-mismatch (CAPO) incident, 10 March 2026
uv run python scripts/scan_v3_liquidations.py capo_mar2026 24626631 24628121
uv run python scripts/capo_incident.py data/v3core_capo_mar2026.json
```

Windows: October 2025 `23536461-23557920`, quiet December 2025 `23914921-23957250`,
January-February 2026 `24351128-24394065`. The Cohort page reads
`data/cohort_{control_dec2025,cascade_oct2025,cascade_jan2026}_final.jsonl`,
`data/rescue_*.jsonl` and `data/v4_real_analysis.json`.

## How far to trust it

| Check | Result |
|---|---|
| Health factor recomputed vs `pool.getUserAccountData` (200 V3 cases) | 200/200 |
| V3 replay vs the real `LiquidationCall` event | 200/200 wei-exact |
| V4 engine vs real V4 `LiquidationCall` events | 235/235 wei-exact |
| Money-flow waterfall vs ERC-20 transfers in the same tx | exact on the sample case (not run across the cohort) |
| "Debt fully gone after this liquidation" vs on-chain state | agrees on every wallet not liquidated twice in the block |
| V4 wallet health factor vs the spoke's own `getUserAccountData` (Gate 5) | 297/297 identical (HF, debt, collateral, active-collateral and borrow counts), 110 wallets, 9 of 13 spokes. **No state had a risk premium**, so the premium branch is not covered |
| Oracle mismatch on 10 March 2026 | 22 wrongful liquidations found, 0 false alarms in 134 checks elsewhere |

Not validated: the mapping of a V3 position onto V4 inputs (no premium debt, 1:1 hub share
price). It is the main assumption behind every V4 what-if number. Not modelled: supply and borrow
caps, the borrower's wallet balance, and isolation-mode debt-ceiling bookkeeping.

## Layout

```
src/liqex/
  api/        FastAPI app for the React UI (service.py = JSON views of the engine)
  chain/      RPC client, ABI helpers, cached eth_call and getLogs
  ingest/     V3 and V4 events, positions, traces, V4 spoke parameters, wallet search
  engine/     V3 rules, V4 rules (ports of the deployed contracts), minimum liquidation,
              counterfactual, survival (top-up solver)
  forensics/  reconstruct a position, waterfall, HF timeline, oracle check, cohort statistics
  app/        Streamlit app and Vietnamese/English strings
web/          React UI (Vite + TypeScript): src/pages, src/api.ts (typed client), e2e/ (browser smoke test)
reference/    vendored Solidity with commit hashes (PROVENANCE.md) and verification notes
scripts/      scans and batch analyses
tests/        pytest; tests marked `network` need an archive RPC (`-m network`)
```

```bash
uv run pytest -m "not network"   # offline suite (288 tests, about 3 s)
uv run pytest -m network         # against a real archive node (16 tests)
uv run ruff check src tests scripts
cd web && npm test               # 34 unit tests of the formatting helpers
cd web && npm run e2e            # 58 browser checks; needs the API running, Chrome, and live RPC
```

The Alchemy key used during development was pasted into a chat transcript. Rotate it before
publishing anything.
