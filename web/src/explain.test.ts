// Run with `npm test`.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { LedgerRow, RescueOption, V4Spoke } from "./api.ts";
import {
  GLOSSARY,
  balanceFromHf,
  barWidths,
  caseSentence,
  cheapestRescue,
  displayWidths,
  dotDomain,
  dotPos,
  flowSegments,
  hfZone,
  hfZones,
  introScenario,
  ledgerBalance,
  lossTrend,
  rateTrend,
  trend,
  v4Headline,
} from "./explain.ts";

const close = (a: number | null, b: number, eps = 1e-9) => assert.ok(a != null && Math.abs(a - b) < eps, `${a} != ${b}`);

describe("hfZone / hfZones", () => {
  it("bands at 1 and 1.1", () => {
    assert.equal(hfZone(null), null);
    assert.equal(hfZone(0.99), "liquidated");
    assert.equal(hfZone(1), "danger");
    assert.equal(hfZone(1.0999), "danger");
    assert.equal(hfZone(1.1), "safe");
  });
  it("clips the bands to the visible range and drops empty ones", () => {
    assert.deepEqual(hfZones(0.9, 1.3), [
      { zone: "safe", from: 1.1, to: 1.3 },
      { zone: "danger", from: 1, to: 1.1 },
      { zone: "liquidated", from: 0.9, to: 1 },
    ]);
    assert.deepEqual(hfZones(1.2, 1.5), [{ zone: "safe", from: 1.2, to: 1.5 }]);
    assert.deepEqual(hfZones(0.95, 1.05).map((z) => z.zone), ["danger", "liquidated"]);
  });
});

describe("introScenario", () => {
  const base = { units: 10, price: 3000, threshold: 0.825, debtUsd: 20000, bonus: 0.05, dropPct: 0 };
  it("safe position: no liquidation", () => {
    const r = introScenario(base);
    close(r.hf, 1.2375);
    assert.equal(r.liquidatable, false);
    assert.equal(r.closeFactor, 0);
    assert.equal(r.repaidUsd, 0);
    close(r.breakEvenDropPct, (1 - 1 / 1.2375) * 100);
  });
  it("HF between 0.95 and 1: half the debt, bonus on top", () => {
    const r = introScenario({ ...base, dropPct: 20 });
    close(r.hf, 0.99);
    assert.equal(r.closeFactor, 0.5);
    close(r.repaidUsd, 10000);
    close(r.seizedUsd, 10500);
    close(r.bonusUsd, 500);
    close(r.hfAfter, (13500 * 0.825) / 10000);
  });
  it("HF at or below 0.95: all the debt", () => {
    const r = introScenario({ ...base, dropPct: 25 });
    assert.equal(r.closeFactor, 1);
    close(r.repaidUsd, 20000);
    assert.equal(r.hfAfter, null);
  });
  it("seizure capped by the collateral that exists", () => {
    const r = introScenario({ ...base, dropPct: 35 }); // collateral $19.500 < $21.000 needed
    close(r.seizedUsd, 19500);
    close(r.repaidUsd, 19500 / 1.05);
    close(r.hfAfter, 0);
  });
});

const row = (role: "collateral" | "debt", amount: number, tx: number, prev: number | null, bps?: number) =>
  ({ role, balance: { amount }, price: { tx_usd: tx, prev_usd: prev }, threshold: bps == null ? null : { bps } }) as unknown as LedgerRow;

describe("ledgerBalance / balanceFromHf", () => {
  const rows = [row("collateral", 2, 100, 110, 8000), row("collateral", 1, 50, null, 7000), row("debt", 150, 1, 1)];
  it("weights collateral by its threshold, at either price", () => {
    assert.deepEqual(ledgerBalance(rows, "tx"), { weighted: 2 * 100 * 0.8 + 50 * 0.7, debt: 150 });
    // a missing previous price falls back to the tx price
    assert.deepEqual(ledgerBalance(rows, "prev"), { weighted: 2 * 110 * 0.8 + 50 * 0.7, debt: 150 });
  });
  it("without the ledger: weighted = HF x debt", () => {
    assert.deepEqual(balanceFromHf(0.98, 1000), { weighted: 980, debt: 1000 });
    assert.equal(balanceFromHf(null, 1000), null);
  });
});

const rescue = (reachable: boolean, amount_usd: number, kind: "top_up" | "repay" = "top_up"): RescueOption => ({
  kind,
  symbol: kind === "top_up" ? "WETH" : "USDC",
  reachable,
  amount: 0.01,
  amount_usd,
  hf_after: 1,
  note: "",
});

describe("caseSentence", () => {
  const d = {
    user: "0x46224aDc611146a0Af57e097D453D93A05cad259",
    collateral: { symbol: "WETH", amount: 0, seized_amount: 0 },
    debt: { symbol: "USDC", amount: 0 },
    waterfall: { seized_usd: 62305.4, debt_repaid_usd: 59355.2, bonus_usd: 2967.1, protocol_fee_usd: 0, liquidator_bonus_usd: 2967.1 },
    rescue: [rescue(false, 0), rescue(true, 33.2)],
  };
  it("names the amounts and the cheapest rescue", () => {
    assert.equal(
      caseSentence(d),
      "Ví 0x4622…d259 bị lấy $62.305 WETH để trả $59.355 nợ USDC, mất $2.967. Nếu nạp thêm khoảng $33 WETH ngay trước giao dịch thì đã không bị thanh lý.",
    );
  });
  it("repay wording and the no-rescue case", () => {
    assert.ok(caseSentence({ ...d, rescue: [rescue(true, 40, "repay")] }).includes("trả bớt khoảng $40 nợ USDC"));
    assert.ok(caseSentence({ ...d, rescue: [rescue(false, 0)] }).includes("không có cách đơn lẻ nào"));
  });
  it("cheapestRescue skips unreachable rows", () => {
    assert.equal(cheapestRescue([rescue(false, 1), rescue(true, 5)])?.amount_usd, 5);
    assert.equal(cheapestRescue([]), null);
  });
});

describe("flowSegments / displayWidths / barWidths", () => {
  it("segments add up to the seized collateral", () => {
    const s = flowSegments({ seized_usd: 105, debt_repaid_usd: 100, bonus_usd: 5, liquidator_bonus_usd: 4.5, protocol_fee_usd: 0.5 });
    assert.deepEqual(s.map((x) => x.key), ["debt", "liquidator", "fee"]);
    close(s.reduce((a, x) => a + x.share, 0), 1);
    close(s[0].share, 100 / 105);
  });
  it("small shares get a minimum width, total stays 100", () => {
    const w = displayWidths([0.95, 0.045, 0.005, 0], 3);
    close(w.reduce((a, b) => a + b, 0), 100);
    assert.equal(w[2], 3);
    assert.equal(w[3], 0);
    assert.ok(w[1] > 3);
  });
  it("linear when close, log when far apart", () => {
    assert.deepEqual(barWidths([50, 100]), { log: false, widths: [50, 100] });
    const far = barWidths([1, 1000]);
    assert.equal(far.log, true);
    close(far.widths[1], 100);
    close(far.widths[0], 25); // 1 / (1 + 3)
    assert.deepEqual(barWidths([0, 0]), { log: false, widths: [0, 0] });
  });
});

const spoke = (name: string, v3: number, v4: number, r3 = 5, r4 = 5): V4Spoke => ({
  spoke: name,
  skipped: null,
  loss_v3_usd: v3,
  loss_v4_usd: v4,
  rate_v3_pct: r3,
  rate_v4_pct: r4,
});

describe("V4 comparison", () => {
  it("trend respects the tolerance", () => {
    assert.equal(trend(1.009, 1, 0.01), "ngang");
    assert.equal(trend(0.9, 1, 0.01), "thấp hơn");
    assert.equal(trend(null, 1, 0.01), "không so được");
    assert.equal(lossTrend(spoke("A", 100, 100.5)), "ngang");
    assert.equal(rateTrend(spoke("A", 1, 1, 5, 4.4)), "thấp hơn");
  });
  it("headline counts, never a verdict", () => {
    const mixed = v4Headline([spoke("A", 100, 90), spoke("B", 100, 120), spoke("C", 100, 100), { spoke: "D", skipped: "x" }]);
    assert.ok(mixed.includes("thấp hơn V3 ở 1, ngang ở 1, cao hơn ở 1 trong 3"));
    assert.ok(!/tốt hơn|kém hơn/.test(mixed));
    assert.ok(v4Headline([spoke("A", 100, 90)]).includes("thấp hơn V3 ở cả 1"));
    assert.ok(v4Headline([]).startsWith("Không có"));
  });
  it("dot domain is padded and never empty", () => {
    const d = dotDomain([10, 20]);
    assert.ok(d[0] < 10 && d[1] > 20);
    close(dotPos(15, d), 50);
    const flat = dotDomain([5, 5]);
    assert.ok(flat[1] > flat[0]);
    assert.deepEqual(dotDomain([]), [0, 1]);
  });
});

describe("glossary", () => {
  it("every term has a Vietnamese explanation", () => {
    for (const g of Object.values(GLOSSARY)) assert.ok(g.term.length > 0 && g.text.length > 40);
  });
});
