// Typed client for the Python API (src/liqex/api). Every error arrives as {error:{code,message}}.

export class ApiFailure extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

export const isAbort = (e: unknown) => e instanceof DOMException && e.name === "AbortError";

export interface WindowInfo {
  id: string;
  label: string;
  from_block: number;
  to_block: number;
  blocks: number;
  start: string;
  end: string;
  study: { cases: number; repaid_usd: number } | null;
}
export interface Meta {
  windows: WindowInfo[];
  recent_days_max: number;
  spokes: string[];
  market: string;
}
export interface EventRow {
  tx: string;
  log_index: number;
  block: number;
  time: string;
  user: string;
  liquidator: string;
  collateral: { symbol: string; amount: number };
  debt: { symbol: string; amount: number };
  receive_a_token: boolean;
}
export interface WalletLiquidations {
  address: string;
  window: { id: string; label: string; from_block: number; to_block: number; blocks: number };
  total: number;
  truncated: boolean;
  events: EventRow[];
}
export interface TxEvents {
  tx: string;
  events: EventRow[];
}
export interface Summary {
  hf_before: number | null;
  debt_repaid_usd: number;
  seized_usd: number;
  bonus_usd: number;
  excess_bonus_usd: number;
  reachable: boolean;
  over_ratio: number | null;
  oracle_wrongful: boolean;
}
export interface CapoReport {
  symbol: string;
  role: string;
  anomalous: boolean;
  wrongful: boolean;
  deviation_pct: number;
  oracle_ratio: number;
  true_ratio: number;
  hf_as_priced: number | null;
  hf_corrected: number | null;
}
export interface RescueOption {
  kind: "top_up" | "repay";
  symbol: string;
  reachable: boolean;
  amount: number;
  amount_usd: number;
  hf_after: number | null;
  note: string;
}
export interface CaseDetail {
  tx: string;
  log_index: number;
  block: number;
  time: string;
  user: string;
  liquidator: string;
  collateral: { symbol: string; amount: number; seized_amount: number };
  debt: { symbol: string; amount: number };
  position: { collateral_usd: number; debt_usd: number };
  hf: {
    previous_block: number | null;
    at_tx: number | null;
    after_actual: number | null;
    after_minimum: number | null;
  };
  oracle_moved_in_block: boolean;
  waterfall: {
    debt_repaid_usd: number;
    seized_usd: number;
    bonus_usd: number;
    protocol_fee_usd: number;
    liquidator_bonus_usd: number;
  };
  excess: {
    reachable: boolean;
    minimum_debt: number;
    actual_debt: number;
    ratio: number | null;
    excess_collateral_usd: number;
    excess_bonus_usd: number;
  };
  capo: CapoReport[];
  rescue: RescueOption[];
  verification: {
    available: boolean;
    engine_matches_event?: boolean;
    debt_paid?: boolean;
    collateral_received?: boolean | null;
    protocol_fee_moved?: boolean | null;
    ok?: boolean;
  };
}
// ---- Evidence: raw inputs, sources and the commands that reproduce them -------------------------
// Big integers are strings on purpose: a JS number loses digits above 2**53.
export interface LedgerRow {
  symbol: string;
  asset: string;
  asset_url: string;
  role: "collateral" | "debt";
  decimals: number;
  scaled: { raw: string; token: string; token_url: string; block: number; cmd: string };
  index: { raw: string; block: number; cmd: string };
  balance: { raw: string; amount: number; rounding: string };
  price: {
    tx_raw: string;
    prev_raw: string | null;
    tx_usd: number;
    prev_usd: number | null;
    changed: boolean | null;
    prev_cmd: string;
  };
  threshold: { bps: number; source: string; cmd: string } | null;
  value_usd: number;
  weighted_usd: number | null;
}
export interface TransferLeg {
  role: string;
  label: string;
  token: string;
  token_url: string;
  decimals: number;
  expected_raw: string;
  found: boolean;
  found_raw: string | null;
  from: string | null;
  to: string | null;
  equal: boolean;
}
export interface GasInfo {
  available: boolean;
  gas_used?: number;
  gas_price_gwei?: number;
  cost_eth?: number;
  eth_price_usd?: number;
  cost_usd?: number;
  events_in_tx?: number;
}
export interface RuleInfo {
  symbol: string;
  reachable: boolean;
  minimum: number | null;
  actual: number;
  max_allowed: number;
  actual_share_of_max: number | null;
  regime: "50%" | "100%";
  reason: "half" | "full_low_hf" | "full_small";
  inputs: {
    reserve_collateral_usd: number;
    reserve_debt_usd: number;
    total_debt_usd: number;
    hf: number;
    collateral_at_least_2000: boolean;
    debt_at_least_2000: boolean;
    hf_above_095: boolean;
  };
}
export interface Evidence {
  block_before: number;
  event: {
    tx: string;
    tx_url: string;
    block: number;
    block_url: string;
    log_index: number;
    user: string;
    user_url: string;
    liquidator: string;
    liquidator_url: string;
    pool: string;
    pool_url: string;
    debt_to_cover: { raw: string; symbol: string; decimals: number };
    collateral_amount: { raw: string; symbol: string; decimals: number };
    receive_a_token: boolean;
  };
  transfers: TransferLeg[];
  ledger: {
    rows: LedgerRow[];
    totals: { collateral_usd: number; weighted_usd: number; debt_usd: number; hf_raw: string; hf: number | null };
    emode: number;
  };
  selfcheck: { available: boolean; block: number; chain_raw?: string; engine_raw?: string; equal?: boolean; cmd: string; reason?: string };
  prices: { changed_symbols: string[]; any_changed: boolean; oracle: string; oracle_url: string };
  rule: RuleInfo;
  parties: {
    borrower: { debt_removed_usd: number; collateral_lost_usd: number; bonus_lost_usd: number; excess_bonus_usd: number | null; hf_before: number; hf_after: number | null };
    liquidator: { gross_bonus_usd: number; gas: GasInfo; net_after_gas_usd: number | null; note: string };
    protocol: { fee_usd: number; collateral_ratio: number | null; bad_debt: boolean };
  };
  commands: { id: string; label: string; why: string; cmd: string }[];
  limits: string[];
  sources: { checked_on: string; items: { id: string; title: string; url: string; side: string; quotes: string[] }[] };
}
export interface Timeline {
  step_blocks: number;
  points: { blocks_before: number; hf: number | null }[];
  below_one_blocks: number | null;
}
export interface V4Spoke {
  spoke: string;
  skipped: string | null;
  loss_v3_usd?: number;
  loss_v4_usd?: number;
  debt_v3_usd?: number;
  debt_v4_usd?: number;
  seized_v3_usd?: number;
  seized_v4_usd?: number;
  bonus_v3_pct?: number;
  bonus_v4_pct?: number;
  rate_v3_pct?: number | null;
  rate_v4_pct?: number | null;
  debt_ratio?: number | null;
  hf_after_v3?: number | null;
  hf_after_v4?: number | null;
  target_hf?: number | null;
  v4_worse?: boolean;
}
export interface CaseV4 {
  collateral: string;
  spokes: V4Spoke[];
}
export interface V4Holding {
  reserve_id: number;
  symbol: string;
  role: "collateral" | "debt";
  amount: number;
  usd: number;
  price_usd: number;
  collateral_factor: number | null;
}
export interface V4Evidence {
  spoke_url: string;
  spoke_address: string;
  oracle_url: string;
  block: number;
  compare: { label: string; decimals: number; chain_raw: string; local_raw: string; equal: boolean }[] | null;
  holdings: {
    reserve_id: number;
    symbol: string;
    decimals: number;
    supplied_shares: string;
    drawn_shares: string;
    premium_shares: string;
    price_raw: string;
    collateral_factor_bps: number;
  }[];
  commands: { id: string; label: string; why: string; cmd: string }[];
}
export interface V4Position {
  evidence: V4Evidence | null;
  spoke: string;
  block: number;
  verified: boolean;
  has_premium: boolean;
  hf: number | null;
  has_debt: boolean;
  collateral_usd: number;
  debt_usd: number;
  target_hf: number | null;
  holdings: V4Holding[];
  fall: { status: "safe" | "liquidatable" | "no_debt" | "unreachable"; change_pct: number | null };
  rises: { symbol: string; change_pct: number }[];
}
export interface V4WalletData {
  address: string;
  block: number;
  positions: V4Position[];
}
export interface LiquidationOutcome {
  collateral_symbol: string;
  debt_symbol: string;
  debt_repaid: number;
  collateral_removed: number;
  collateral_usd: number;
  bonus_pct: number;
  hf_after: number | null;
  fully_closed: boolean;
  bad_debt: boolean;
  unpaid_usd: number;
}
export interface Simulation {
  hf_now: number | null;
  hf_scenario: number | null;
  liquidatable: boolean;
  liquidation: LiquidationOutcome | { error: string } | null;
  rescue: RescueOption[];
}
export interface SimulateBody {
  address: string;
  spoke: string;
  block: number;
  moves: Record<number, number>;
  target_hf: number;
}

function errorFrom(status: number, body: unknown): ApiFailure {
  const err = (body as { error?: { code?: string; message?: string } } | null)?.error;
  return new ApiFailure(
    status,
    err?.code ?? "http_error",
    err?.message ?? `Máy chủ trả về lỗi ${status}.`,
  );
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, init);
  } catch (e) {
    if (isAbort(e)) throw e;
    throw new ApiFailure(
      0,
      "network",
      "Không kết nối được máy chủ API. Hãy kiểm tra máy chủ đang chạy (uv run python -m liqex.api).",
    );
  }
  const text = await res.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    /* non-JSON body: fall through to the generic message below */
  }
  if (!res.ok) throw errorFrom(res.status, body);
  return body as T;
}

const qs = (params: Record<string, string | number | undefined | null>) => {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  const s = q.toString();
  return s ? `?${s}` : "";
};

// Free RPC tiers throttle quickly, so row summaries are fetched a few at a time.
function createLimiter(max: number) {
  let active = 0;
  const queue: (() => void)[] = [];
  const next = () => {
    active--;
    queue.shift()?.();
  };
  return <T>(task: () => Promise<T>): Promise<T> =>
    new Promise<T>((resolve, reject) => {
      const run = () => {
        active++;
        task().then(resolve, reject).finally(next);
      };
      if (active < max) run();
      else queue.push(run);
    });
}
const summaryLimiter = createLimiter(3);
const summaryCache = new Map<string, Promise<Summary>>();

export interface CaseRef {
  tx: string;
  user?: string;
  logIndex?: number;
}
const caseQuery = (r: CaseRef) => qs({ tx: r.tx, user: r.user, log_index: r.logIndex });

export const api = {
  meta: (signal?: AbortSignal) => request<Meta>("/meta", { signal }),
  walletLiquidations: (address: string, windowId: string, days: number | undefined, signal?: AbortSignal) =>
    request<WalletLiquidations>(
      `/wallet/${encodeURIComponent(address)}/liquidations${qs({ window: windowId, days })}`,
      { signal },
    ),
  txEvents: (tx: string, signal?: AbortSignal) =>
    request<TxEvents>(`/tx/${encodeURIComponent(tx)}/events`, { signal }),
  /** Cached for the page's lifetime: Lookup and Wallet show the same rows. */
  summary: (r: CaseRef): Promise<Summary> => {
    const key = `${r.tx}|${r.user ?? ""}|${r.logIndex ?? ""}`;
    let hit = summaryCache.get(key);
    if (!hit) {
      hit = summaryLimiter(() => request<Summary>(`/liquidation/summary${caseQuery(r)}`));
      hit.catch(() => summaryCache.delete(key));
      summaryCache.set(key, hit);
    }
    return hit;
  },
  caseDetail: (r: CaseRef, signal?: AbortSignal) => request<CaseDetail>(`/case${caseQuery(r)}`, { signal }),
  timeline: (user: string, block: number, signal?: AbortSignal) =>
    request<Timeline>(`/case/timeline${qs({ user, block })}`, { signal }),
  caseEvidence: (r: CaseRef, signal?: AbortSignal) => request<Evidence>(`/case/evidence${caseQuery(r)}`, { signal }),
  caseV4: (r: CaseRef, signal?: AbortSignal) => request<CaseV4>(`/case/v4${caseQuery(r)}`, { signal }),
  v4Wallet: (address: string, signal?: AbortSignal) =>
    request<V4WalletData>(`/v4/wallet/${encodeURIComponent(address)}`, { signal }),
  simulate: (body: SimulateBody, signal?: AbortSignal) =>
    request<Simulation>("/v4/simulate", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
      signal,
    }),
};
