// Run with `npm test`.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { stressFailure, type StressEvent, type StressRun } from "./stressApi.ts";
import { hasSubject, missingWarning, parseStressParams, splitRuns, spokeRows, stressParams, summarizeRun } from "./stressView.ts";

const ADDR = "0x" + "ab".repeat(20);

const event = (over: Partial<StressEvent> = {}): StressEvent => ({
  block: 100,
  k: 0,
  collateral: "WETH",
  debt: "USDC",
  debt_repaid_usd: 1000,
  collateral_seized_usd: 1050,
  bonus_usd: 50,
  protocol_fee_usd: 5,
  hf_before: 0.97,
  hf_after: 1.1,
  bad_debt: false,
  unpaid_usd: 0,
  ...over,
});

const run = (over: Partial<StressRun> = {}, bonus = 50): StressRun => ({
  rules: "v4",
  spoke: "Main",
  label_kind: "derived",
  flags: [],
  events: [event()],
  hf_series: [
    [90, 1.3],
    [95, null],
    [100, 0.97],
    [105, 1.1],
  ],
  totals: { n_liquidations: 1, debt_repaid_usd: 1000, bonus_lost_usd: bonus, protocol_fee_usd: 5, first_liquidation_block: 100, min_hf: 0.97 },
  missing_value_pct: 0,
  stop_reasons: [],
  ...over,
});

describe("missingWarning", () => {
  it("không cảnh báo ở đúng 20% hoặc thấp hơn", () => {
    assert.equal(missingWarning(0), null);
    assert.equal(missingWarning(20), null);
  });
  it("cảnh báo khi vượt 20%", () => {
    assert.match(missingWarning(20.01) ?? "", /lạc quan/);
    assert.match(missingWarning(100) ?? "", /không có lịch sử giá/);
  });
  it("không cảnh báo khi không có số", () => {
    assert.equal(missingWarning(null), null);
    assert.equal(missingWarning(NaN), null);
  });
});

describe("parseStressParams / stressParams", () => {
  it("đọc ví hợp lệ, scenario và spoke", () => {
    const s = parseStressParams({ address: ADDR, scenario: "jan2026", spoke: "Main", compare: "1" });
    assert.deepEqual(s, { address: ADDR, sample: undefined, scenario: "jan2026", spoke: "Main", compare: true });
  });
  it("scenario sai hoặc thiếu thì về oct2025", () => {
    assert.equal(parseStressParams({ sample: "eth_usdc_hf12", scenario: "x" }).scenario, "oct2025");
    assert.equal(parseStressParams({}).scenario, "oct2025");
  });
  it("bỏ địa chỉ sai và mẫu lạ", () => {
    const s = parseStressParams({ address: "0x123", sample: "khong_co" });
    assert.equal(s.address, undefined);
    assert.equal(s.sample, undefined);
    assert.equal(hasSubject(s), false);
  });
  it("địa chỉ thắng mẫu; spoke chỉ đi cùng địa chỉ", () => {
    const s = parseStressParams({ address: ADDR, sample: "eth_usdc_hf12", spoke: "Main" });
    assert.equal(s.sample, undefined);
    assert.equal(s.spoke, "Main");
    const m = parseStressParams({ sample: "eth_usdc_hf15", spoke: "Main" });
    assert.equal(m.sample, "eth_usdc_hf15");
    assert.equal(m.spoke, undefined);
  });
  it("ghi rồi đọc lại ra cùng trạng thái", () => {
    const a = parseStressParams({ sample: "wsteth_weth_hf12", scenario: "jan2026", compare: "1" });
    assert.deepEqual(parseStressParams(stressParams(a)), a);
    const b = parseStressParams({ address: ADDR, scenario: "oct2025", spoke: "Main" });
    assert.deepEqual(parseStressParams(stressParams(b)), b);
  });
  it("không ghi tham số rỗng lên URL", () => {
    const p = stressParams(parseStressParams({ sample: "eth_usdc_hf12" }));
    assert.equal(p.address, undefined);
    assert.equal(p.compare, undefined);
    assert.equal(p.scenario, "oct2025");
  });
});

describe("summarizeRun", () => {
  it("chuỗi HF bỏ điểm null và giữ thứ tự block", () => {
    const s = summarizeRun(run());
    assert.deepEqual(s.chart.map((p) => p.x), [90, 100, 105]);
    assert.deepEqual(s.chart.map((p) => p.y), [1.3, 0.97, 1.1]);
  });
  it("mỗi lần thanh lý một điểm đánh dấu ở HF trước khi bị thanh lý", () => {
    const s = summarizeRun(run({ events: [event(), event({ block: 105, k: 1, hf_before: 0.99 })] }));
    assert.equal(s.marks.length, 2);
    assert.deepEqual([s.marks[1].x, s.marks[1].y], [105, 0.99]);
    assert.match(s.marks[1].title ?? "", /#2/);
  });
  it("lấy sự kiện đầu, tổng thưởng mất và min HF", () => {
    const s = summarizeRun(run());
    assert.equal(s.firstEvent?.block, 100);
    assert.equal(s.bonusLost, 50);
    assert.equal(s.minHf, 0.97);
    assert.equal(s.nLiquidations, 1);
  });
  it("không có thanh lý thì không có sự kiện đầu và không có điểm đánh dấu", () => {
    const s = summarizeRun(run({ events: [], totals: { ...run().totals, n_liquidations: 0, bonus_lost_usd: 0, first_liquidation_block: null } }));
    assert.equal(s.firstEvent, null);
    assert.deepEqual(s.marks, []);
  });
});

const asm = (spoke: string, bonus: number, flags: string[] = ["assumed"]) => run({ spoke, label_kind: "assumed", flags }, bonus);

describe("splitRuns / spokeRows", () => {
  it("ví: lần chạy derived là của vị thế, assumed đứng sau; mốc là vị thế đầu tiên có nợ", () => {
    const noDebt = run({ spoke: "Trống", hf_series: [] });
    const s = splitRuns([noDebt, run({ spoke: "Main" }), asm("A", 1)], false);
    assert.equal(s.own.length, 2);
    assert.equal(s.assumed.length, 1);
    assert.equal(s.base?.spoke, "Main");
  });
  it("vị thế mẫu: lần chạy đầu là của mẫu dù nhãn assumed", () => {
    const s = splitRuns([asm("Sample/Main", 100), asm("A", 50)], true);
    assert.equal(s.own.length, 1);
    assert.equal(s.assumed.length, 1);
  });
  it("so với mốc, ngang khi chênh trong 1%", () => {
    const rows = spokeRows(run({}, 100), [asm("A", 100.5), asm("B", 60), asm("C", 150)]);
    assert.deepEqual(rows.map((r) => r.trend), ["ngang", "thấp hơn", "cao hơn"]);
  });
  it("loại hàng infeasible, không có mốc thì rỗng", () => {
    assert.deepEqual(spokeRows(run(), [asm("X", 0, ["assumed", "infeasible"])]), []);
    assert.deepEqual(spokeRows(null, [asm("A", 1)]), []);
    assert.deepEqual(splitRuns([], false), { own: [], assumed: [], base: null });
  });
});

describe("stressFailure", () => {
  it("503 price_path_missing chỉ cách dựng đường giá", () => {
    const e = stressFailure(503, "price_path_missing", "Chưa có đường giá cho kịch bản oct2025");
    assert.equal(e.status, 503);
    assert.match(e.message, /scripts\/build_price_paths\.py/);
  });
  it("422 dùng thông điệp tiếng Việt, không để lộ câu tiếng Anh", () => {
    const e = stressFailure(422, "bad_scenario", "scenario must be one of: oct2025, jan2026.");
    assert.match(e.message, /Kịch bản không hợp lệ/);
    assert.doesNotMatch(e.message, /must be/);
  });
  it("403 và lỗi khác có thông điệp", () => {
    assert.match(stressFailure(403, "forbidden", "").message, /403/);
    assert.equal(stressFailure(502, "rpc_error", "Không đọc được RPC").message, "Không đọc được RPC");
    assert.match(stressFailure(500, "internal", "").message, /500/);
  });
});
