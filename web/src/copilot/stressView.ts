// Hàm thuần cho trang Stress: đọc/ghi tham số URL, cảnh báo thiếu đường giá, tóm tắt từng lần chạy.
// Không phán "tốt/kém": chỉ so số với dung sai giống tab V3/V4 (LOSS_TOL).
import { LOSS_TOL, trend, type Trend } from "../explain.ts";
import { isAddress } from "../format.ts";
import type { ChartPoint } from "../charts.tsx";
import { SAMPLE_IDS, type SampleId, type ScenarioId, type StressRun } from "./stressApi.ts";

/** Ngưỡng cảnh báo, cùng giá trị với STRESS_MISSING_WARN_PCT của máy chủ. */
export const MISSING_WARN_PCT = 20;

export type ParamBag = Record<string, string | undefined>;

export interface StressInput {
  address?: string;
  sample?: SampleId;
  scenario: ScenarioId;
  spoke?: string;
  compare: boolean;
}

const isSample = (v: string | undefined): v is SampleId => !!v && (SAMPLE_IDS as readonly string[]).includes(v);

/** Đọc `address, sample, scenario, spoke, compare` từ URL; giá trị sai bị bỏ, scenario mặc định oct2025. */
export function parseStressParams(p: ParamBag): StressInput {
  const address = p.address && isAddress(p.address) ? p.address.trim() : undefined;
  const sample = !address && isSample(p.sample) ? p.sample : undefined;
  const scenario: ScenarioId = p.scenario === "jan2026" ? "jan2026" : "oct2025";
  const spoke = address && p.spoke ? p.spoke : undefined;
  return { address, sample, scenario, spoke, compare: p.compare === "1" };
}

/** Ngược lại của `parseStressParams`: tham số để đưa lên URL (chia sẻ được). */
export function stressParams(s: StressInput): ParamBag {
  return {
    address: s.address,
    sample: s.address ? undefined : s.sample,
    scenario: s.scenario,
    spoke: s.address ? s.spoke : undefined,
    compare: s.compare ? "1" : undefined,
  };
}

/** Có gì để chạy không: đúng một trong address / sample. */
export const hasSubject = (s: StressInput) => Boolean(s.address) !== Boolean(s.sample);

/** Cảnh báo nổi bật khi phần trăm giá trị thiếu đường giá vượt 20; ngược lại null. */
export function missingWarning(pct: number | null | undefined): string | null {
  if (pct == null || !Number.isFinite(pct) || pct <= MISSING_WARN_PCT) return null;
  return "Kết quả có thể lạc quan: phần lớn vị thế dùng tài sản không có lịch sử giá trong đợt sập.";
}

export interface RunSummary {
  firstEvent: StressRun["events"][number] | null;
  bonusLost: number;
  minHf: number | null;
  nLiquidations: number;
  /** Chuỗi HF theo block, bỏ điểm không có HF (không nợ). */
  chart: ChartPoint[];
  /** Mỗi lần thanh lý một điểm lớn, đặt ở HF ngay trước khi bị thanh lý. */
  marks: ChartPoint[];
}

export function summarizeRun(run: StressRun): RunSummary {
  const chart: ChartPoint[] = run.hf_series.flatMap(([x, y]) => (y == null || !Number.isFinite(y) ? [] : [{ x, y }]));
  const marks: ChartPoint[] = run.events.map((e) => ({
    x: e.block,
    y: e.hf_before ?? 1,
    tone: "danger",
    title: `Thanh lý #${e.k + 1} ở block ${e.block}`,
  }));
  return {
    firstEvent: run.events[0] ?? null,
    bonusLost: run.totals.bonus_lost_usd,
    minHf: run.totals.min_hf,
    nLiquidations: run.totals.n_liquidations,
    chart,
    marks,
  };
}

export interface SpokeRow {
  name: string;
  value: number;
  trend: Trend;
  infeasible: boolean;
}

/**
 * Tách `runs` của máy chủ: các lần chạy theo chính vị thế (mỗi vị thế một lần; vị thế mẫu luôn là 1)
 * và các lần "nếu ở spoke X" (label_kind = assumed, nằm sau). `base` là lần chạy dùng làm mốc so:
 * vị thế đầu tiên có nợ, giống cách máy chủ chọn vị thế để chạy so sánh.
 */
export function splitRuns(runs: StressRun[], isSample: boolean): { own: StressRun[]; assumed: StressRun[]; base: StressRun | null } {
  const n = isSample ? Math.min(1, runs.length) : runs.filter((r) => r.label_kind !== "assumed").length;
  const own = runs.slice(0, n);
  return { own, assumed: runs.slice(n), base: own.find((r) => r.hf_series.length > 0) ?? own[0] ?? null };
}

/**
 * Các lần chạy "nếu ở spoke X" so với lần chạy mốc theo thưởng mất, dung sai LOSS_TOL × số của mốc.
 * Hàng infeasible bị loại (không có số để so).
 */
export function spokeRows(own: StressRun | null, assumed: StressRun[]): SpokeRow[] {
  if (!own) return [];
  const tol = LOSS_TOL * Math.abs(own.totals.bonus_lost_usd);
  const rows = assumed.map((r) => {
    const infeasible = r.flags.includes("infeasible");
    return {
      name: r.spoke,
      value: r.totals.bonus_lost_usd,
      trend: infeasible ? ("không so được" as Trend) : trend(r.totals.bonus_lost_usd, own.totals.bonus_lost_usd, tol),
      infeasible,
    };
  });
  return rows.filter((r) => !r.infeasible);
}
