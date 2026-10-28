// Client cho POST /api/stress (kế hoạch F3). Không phán "tốt/kém": chỉ chuyển dữ liệu của máy chủ.
// `../api.ts` chỉ được nạp lúc gọi mạng (import động): file đó dùng parameter property nên
// `node --test` (strip-only) không nạp được, mà test cần các hàm thuần ở đây.

export type ScenarioId = "oct2025" | "jan2026";
export const SCENARIOS: { id: ScenarioId; label: string }[] = [
  { id: "oct2025", label: "Đợt sập 10/2025" },
  { id: "jan2026", label: "Đợt sập 01–02/2026" },
];

export const SAMPLE_IDS = ["eth_usdc_hf12", "eth_usdc_hf15", "eth_usdc_hf20", "wsteth_weth_hf12"] as const;
export type SampleId = (typeof SAMPLE_IDS)[number];
export const SAMPLE_LABEL: Record<SampleId, string> = {
  eth_usdc_hf12: "10 ETH vay USDC, HF 1,2",
  eth_usdc_hf15: "10 ETH vay USDC, HF 1,5",
  eth_usdc_hf20: "10 ETH vay USDC, HF 2,0",
  wsteth_weth_hf12: "100 wstETH vay WETH, HF 1,2",
};
export const DEFAULT_SAMPLE: SampleId = "eth_usdc_hf12";

/** Đúng một trong `address` hoặc `sample`. */
export interface StressBody {
  address?: string;
  sample?: string;
  scenario: ScenarioId;
  spoke?: string;
  compare_spokes?: boolean;
}

export type LabelKind = "observed" | "derived" | "assumed";

export interface StressEvent {
  block: number;
  k: number;
  collateral: string;
  debt: string;
  debt_repaid_usd: number;
  collateral_seized_usd: number;
  bonus_usd: number;
  protocol_fee_usd: number;
  hf_before: number | null;
  hf_after: number | null;
  bad_debt: boolean;
  unpaid_usd: number;
}

export interface StressTotals {
  n_liquidations: number;
  debt_repaid_usd: number;
  bonus_lost_usd: number;
  protocol_fee_usd: number;
  first_liquidation_block: number | null;
  min_hf: number | null;
}

export interface StressRun {
  rules: string;
  spoke: string;
  label_kind: LabelKind;
  flags: string[];
  events: StressEvent[];
  /** [block, hệ số an toàn | null] */
  hf_series: [number, number | null][];
  totals: StressTotals;
  /** Đơn vị phần trăm (0–100). */
  missing_value_pct: number;
  stop_reasons: { block: number | null; reason: string }[];
}

export interface StressScenario {
  id: string;
  start_block: number;
  end_block: number;
  step: number;
  n_points: number;
  assets_covered: string[];
  assets_missing: string[];
  missing_value_pct: number;
}

export interface PathAsset {
  symbol: string;
  address: string;
  trough_change_pct: number;
  trough_block: number;
  final_change_pct: number;
}

export interface StressResponse {
  address: string | null;
  sample: string | null;
  block: number | null;
  scenario: StressScenario;
  path_summary: { n_points: number; complete: boolean; assets: PathAsset[] };
  runs: StressRun[];
  assumptions: string[];
  limits: string[];
  warn_missing: boolean;
}

export interface FailureInfo {
  status: number;
  code: string;
  message: string;
}

/** Thông điệp tiếng Việt cho lỗi của /api/stress; không hiện câu tiếng Anh thô của máy chủ. */
export function stressFailure(status: number, code: string, serverMessage: string): FailureInfo {
  const info = (message: string): FailureInfo => ({ status, code, message });
  if (status === 503 && code === "price_path_missing") {
    return info("Chưa dựng đường giá: chạy scripts/build_price_paths.py");
  }
  if (status === 422) {
    const known: Record<string, string> = {
      bad_scenario: "Kịch bản không hợp lệ: chọn đợt sập 10/2025 hoặc 01–02/2026.",
      bad_sample: "Vị thế mẫu không hợp lệ.",
      bad_args: "Cần đúng một trong hai: địa chỉ ví hoặc vị thế mẫu.",
      unverified: serverMessage,
    };
    return info(known[code] ?? `Yêu cầu không hợp lệ (${code}). ${serverMessage}`.trim());
  }
  if (status === 403) return info("Máy chủ từ chối yêu cầu này (403).");
  if (status === 404 && code === "no_position") return info("Ví không có vị thế Aave V4 (ở thị trường con đã chọn) tại block hiện tại.");
  return info(serverMessage || `Máy chủ trả về lỗi ${status}.`);
}

export async function stress(body: StressBody, signal?: AbortSignal): Promise<StressResponse> {
  const { ApiFailure, isAbort } = await import("../api.ts");
  let res: Response;
  try {
    res = await fetch("/api/stress", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
      signal,
    });
  } catch (e) {
    if (isAbort(e)) throw e;
    throw new ApiFailure(0, "network", "Không kết nối được máy chủ API. Hãy kiểm tra máy chủ đang chạy (uv run python -m liqex.api).");
  }
  const text = await res.text();
  let parsed: unknown = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    /* thân không phải JSON: dùng thông điệp chung bên dưới */
  }
  if (!res.ok) {
    const err = (parsed as { error?: { code?: string; message?: string } } | null)?.error;
    const f = stressFailure(res.status, err?.code ?? "http_error", err?.message ?? "");
    throw new ApiFailure(f.status, f.code, f.message);
  }
  return parsed as StressResponse;
}
