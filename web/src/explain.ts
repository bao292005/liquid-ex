// Pure helpers behind the plain-language views (intro page, case story, V4 dot plot).
// No React here so `npm test` can import it directly.
import type { CaseDetail, LedgerRow, RescueOption, V4Spoke } from "./api.ts";
import { shortAddr, usd } from "./format.ts";

// ---- Health-factor zones ----------------------------------------------------------------------

export type Zone = "safe" | "danger" | "liquidated";
/** The tool's own bands (not Aave's): >= 1.1 safe, 1 to 1.1 close to the edge, < 1 liquidatable. */
export const ZONE_EDGE = 1.1;
export function hfZone(v: number | null | undefined): Zone | null {
  if (v == null) return null;
  if (v < 1) return "liquidated";
  return v < ZONE_EDGE ? "danger" : "safe";
}
export const ZONE_TONE = { safe: "safe", danger: "warning", liquidated: "danger" } as const;
export const ZONE_LABEL: Record<Zone, string> = {
  safe: "An toàn (từ 1,1 trở lên)",
  danger: "Nguy hiểm (1,0 đến 1,1)",
  liquidated: "Có thể bị thanh lý (dưới 1,0)",
};

/** The parts of [lo, hi] that fall in each zone, top to bottom; empty parts are dropped. */
export function hfZones(lo: number, hi: number): { zone: Zone; from: number; to: number }[] {
  const bands: { zone: Zone; from: number; to: number }[] = [
    { zone: "safe", from: ZONE_EDGE, to: Infinity },
    { zone: "danger", from: 1, to: ZONE_EDGE },
    { zone: "liquidated", from: -Infinity, to: 1 },
  ];
  return bands
    .map((b) => ({ zone: b.zone, from: Math.max(b.from, lo), to: Math.min(b.to, hi) }))
    .filter((b) => b.to > b.from);
}

// ---- Intro page: a made-up position under a price drop ------------------------------------------

export interface IntroInput {
  units: number; // collateral units (e.g. ETH)
  price: number; // starting price in USD
  threshold: number; // liquidation threshold, 0..1
  debtUsd: number; // stablecoin debt
  bonus: number; // liquidation bonus, 0..1
  dropPct: number; // price drop in percent, 0..100
}
export interface IntroResult {
  priceNow: number;
  collateralUsd: number;
  weightedUsd: number;
  hf: number;
  liquidatable: boolean;
  closeFactor: 0 | 0.5 | 1;
  repaidUsd: number;
  seizedUsd: number;
  bonusUsd: number;
  hfAfter: number | null; // null once all debt is repaid
  /** Smallest drop (percent) that makes HF fall below 1. */
  breakEvenDropPct: number;
}

/** V3-style rules: up to 50% of the debt when HF > 0.95, all of it at 0.95 or below. */
export function introScenario(i: IntroInput): IntroResult {
  const priceNow = i.price * (1 - i.dropPct / 100);
  const collateralUsd = i.units * priceNow;
  const weightedUsd = collateralUsd * i.threshold;
  const hf = weightedUsd / i.debtUsd;
  const liquidatable = hf < 1;
  const closeFactor: IntroResult["closeFactor"] = !liquidatable ? 0 : hf > 0.95 ? 0.5 : 1;
  let repaidUsd = i.debtUsd * closeFactor;
  let seizedUsd = repaidUsd * (1 + i.bonus);
  if (seizedUsd > collateralUsd) {
    seizedUsd = collateralUsd;
    repaidUsd = collateralUsd / (1 + i.bonus);
  }
  const debtLeft = i.debtUsd - repaidUsd;
  const hfAfter = !liquidatable ? hf : debtLeft <= 1e-9 ? null : ((collateralUsd - seizedUsd) * i.threshold) / debtLeft;
  const startHf = (i.units * i.price * i.threshold) / i.debtUsd;
  return {
    priceNow,
    collateralUsd,
    weightedUsd,
    hf,
    liquidatable,
    closeFactor,
    repaidUsd,
    seizedUsd,
    bonusUsd: seizedUsd - repaidUsd,
    hfAfter,
    breakEvenDropPct: startHf <= 1 ? 0 : (1 - 1 / startHf) * 100,
  };
}

// ---- Case story -------------------------------------------------------------------------------

/** Weighted collateral and debt in USD from the evidence ledger, at the previous block's or the tx's prices. */
export function ledgerBalance(rows: LedgerRow[], at: "prev" | "tx"): { weighted: number; debt: number } {
  let weighted = 0;
  let debt = 0;
  for (const r of rows) {
    const price = at === "prev" ? (r.price.prev_usd ?? r.price.tx_usd) : r.price.tx_usd;
    const value = r.balance.amount * price;
    if (r.role === "debt") debt += value;
    else if (r.threshold) weighted += (value * r.threshold.bps) / 10000;
  }
  return { weighted, debt };
}

/** Same two bars without the ledger: weighted collateral = HF x debt (that is what HF means). */
export function balanceFromHf(hf: number | null, debtUsd: number): { weighted: number; debt: number } | null {
  return hf == null ? null : { weighted: hf * debtUsd, debt: debtUsd };
}

/** First reachable rescue (the API sorts them cheapest first). */
export function cheapestRescue(rows: RescueOption[]): RescueOption | null {
  return rows.find((r) => r.reachable) ?? null;
}

/** One plain sentence for the top of a case. */
export function caseSentence(d: Pick<CaseDetail, "user" | "collateral" | "debt" | "waterfall" | "rescue">): string {
  const w = d.waterfall;
  const best = cheapestRescue(d.rescue);
  const head = `Ví ${shortAddr(d.user)} bị lấy ${usd(w.seized_usd, 0)} ${d.collateral.symbol} để trả ${usd(w.debt_repaid_usd, 0)} nợ ${d.debt.symbol}, mất ${usd(w.bonus_usd, 0)}.`;
  if (!best) return `${head} Lúc đó không có cách đơn lẻ nào (nạp thêm hay trả bớt) đưa hệ số về lại 1,0.`;
  const action = best.kind === "top_up" ? `nạp thêm khoảng ${usd(best.amount_usd, 0)} ${best.symbol}` : `trả bớt khoảng ${usd(best.amount_usd, 0)} nợ ${best.symbol}`;
  return `${head} Nếu ${action} ngay trước giao dịch thì đã không bị thanh lý.`;
}

export interface Segment {
  key: "debt" | "liquidator" | "fee";
  label: string;
  usd: number;
  share: number;
}
/** Seized collateral split into debt repaid + liquidator's bonus + protocol fee. */
export function flowSegments(w: CaseDetail["waterfall"]): Segment[] {
  const parts: Omit<Segment, "share">[] = [
    { key: "debt", label: "Nợ được trả", usd: Math.max(0, w.debt_repaid_usd) },
    { key: "liquidator", label: "Thưởng người thanh lý", usd: Math.max(0, w.liquidator_bonus_usd) },
    { key: "fee", label: "Phí giao thức", usd: Math.max(0, w.protocol_fee_usd) },
  ];
  const total = parts.reduce((s, p) => s + p.usd, 0) || 1;
  return parts.map((p) => ({ ...p, share: p.usd / total }));
}

/**
 * Display widths (percent, summing to 100) where every non-zero share gets at least `min`, so a 5%
 * bonus next to a 95% repayment is still visible. The labels keep the true numbers.
 */
export function displayWidths(shares: number[], min = 3): number[] {
  const pct = shares.map((s) => Math.max(0, s) * 100);
  const small = pct.map((p) => p > 0 && p < min);
  const lifted = small.reduce((s, b) => s + (b ? min : 0), 0);
  const restTotal = pct.reduce((s, p, i) => s + (small[i] ? 0 : p), 0);
  if (restTotal === 0) return pct;
  const scale = (100 - lifted) / restTotal;
  return pct.map((p, i) => (small[i] ? min : p * scale));
}

/**
 * Bar lengths (percent of the longest) for a few positive amounts. Switches to a log scale when the
 * largest is more than `logAbove` times the smallest, so the small bar does not vanish.
 */
export function barWidths(values: number[], logAbove = 20): { log: boolean; widths: number[] } {
  const pos = values.filter((v) => v > 0);
  const hi = pos.length ? Math.max(...pos) : 0;
  const lo = pos.length ? Math.min(...pos) : 0;
  if (hi === 0) return { log: false, widths: values.map(() => 0) };
  if (hi / lo <= logAbove) return { log: false, widths: values.map((v) => (Math.max(0, v) / hi) * 100) };
  const top = 1 + Math.log10(hi / lo);
  return { log: true, widths: values.map((v) => (v > 0 ? ((1 + Math.log10(v / lo)) / top) * 100 : 0)) };
}

// ---- V3 -> V4 comparison ------------------------------------------------------------------------

export type Trend = "thấp hơn" | "ngang" | "cao hơn" | "không so được";
/** "ngang" when the difference is within `tol`; a tiny gap is not a direction. */
export const trend = (v4: number | null | undefined, v3: number | null | undefined, tol: number): Trend =>
  v4 == null || v3 == null ? "không so được" : Math.abs(v4 - v3) <= tol ? "ngang" : v4 < v3 ? "thấp hơn" : "cao hơn";
export const RATE_TOL = 0.05; // percentage points
export const LOSS_TOL = 0.01; // share of the V3 amount
export const rateTrend = (s: V4Spoke) => trend(s.rate_v4_pct, s.rate_v3_pct, RATE_TOL);
export const lossTrend = (s: V4Spoke) => trend(s.loss_v4_usd, s.loss_v3_usd, LOSS_TOL * Math.abs(s.loss_v3_usd ?? 0));

/** One sentence on the total bonus across spokes. Counts only; no "better/worse" verdict. */
export function v4Headline(spokes: V4Spoke[]): string {
  const ok = spokes.filter((s) => !s.skipped);
  if (ok.length === 0) return "Không có thị trường con V4 nào mô phỏng được cho vị thế này.";
  const n = (t: Trend) => ok.filter((s) => lossTrend(s) === t).length;
  const lower = n("thấp hơn");
  const higher = n("cao hơn");
  const same = n("ngang");
  const total = ok.length;
  if (lower === total) return `Với vị thế này, tổng phần thưởng người vay phải trả theo luật V4 thấp hơn V3 ở cả ${total} thị trường con mô phỏng được.`;
  if (higher === total) return `Với vị thế này, tổng phần thưởng người vay phải trả theo luật V4 cao hơn V3 ở cả ${total} thị trường con mô phỏng được.`;
  return `Với vị thế này, tổng phần thưởng người vay phải trả theo luật V4 thấp hơn V3 ở ${lower}, ngang ở ${same}, cao hơn ở ${higher} trong ${total} thị trường con: kết quả phụ thuộc thị trường con.`;
}

/** Padded [lo, hi] for a dot plot; never a zero-width range. */
export function dotDomain(values: number[]): [number, number] {
  const v = values.filter((x) => Number.isFinite(x));
  if (v.length === 0) return [0, 1];
  let lo = Math.min(...v);
  let hi = Math.max(...v);
  if (hi === lo) {
    const pad = Math.abs(hi) * 0.1 || 1;
    return [lo - pad, hi + pad];
  }
  const pad = (hi - lo) * 0.08;
  lo -= pad;
  hi += pad;
  return [lo, hi];
}
export const dotPos = (v: number, [lo, hi]: [number, number]) => ((v - lo) / (hi - lo)) * 100;

// ---- Glossary -----------------------------------------------------------------------------------

export type TermId = "hf" | "lt" | "cf" | "bonus" | "oracle" | "spoke";
export const GLOSSARY: Record<TermId, { term: string; text: string }> = {
  hf: {
    term: "Hệ số an toàn (health factor, HF)",
    text: "Giá trị thế chấp đã nhân ngưỡng thanh lý chia cho nợ. Trên 1,0 là an toàn; xuống dưới 1,0 thì ai cũng có quyền thanh lý ví.",
  },
  lt: {
    term: "Ngưỡng thanh lý",
    text: "Phần giá trị thế chấp được tính để đỡ khoản nợ, ví dụ 82,5% với ETH. Thế chấp $100 với ngưỡng 82,5% chỉ đỡ được $82,5 nợ.",
  },
  cf: {
    term: "Close factor",
    text: "Phần nợ tối đa được trả trong một lần thanh lý. Aave V3: tới 50% khi hệ số trên 0,95, tới 100% khi từ 0,95 trở xuống (hoặc khi khoản nhỏ dưới $2.000).",
  },
  bonus: {
    term: "Thưởng thanh lý",
    text: "Người thanh lý trả nợ hộ và nhận lại thế chấp nhiều hơn số đã trả, thường thêm 4–10%. Phần thêm đó là thiệt hại của người vay; một phần nhỏ là phí giao thức.",
  },
  oracle: {
    term: "Oracle (nguồn giá)",
    text: "Hợp đồng báo giá tài sản cho Aave. Aave chỉ dùng giá này, kể cả khi nó lệch giá thị trường.",
  },
  spoke: {
    term: "Thị trường con (spoke)",
    text: "Aave V4 chia thành nhiều thị trường con, mỗi nơi có bộ tham số riêng (ngưỡng, thưởng, hệ số mục tiêu). Cùng một vị thế có thể bị đối xử khác nhau ở mỗi nơi.",
  },
};
