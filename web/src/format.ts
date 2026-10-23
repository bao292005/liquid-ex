// Display formatting. Numbers come from the API as floats; nothing here changes their meaning.

const formats = new Map<number, Intl.NumberFormat>();
const nf = (digits: number) => {
  let f = formats.get(digits);
  if (!f) {
    f = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
    formats.set(digits, f);
  }
  return f;
};

export const DASH = "—";

export const num = (v: number | null | undefined, digits = 2) => (v == null ? DASH : nf(digits).format(v));
export const usd = (v: number | null | undefined, digits = 2) => (v == null ? DASH : `$${nf(digits).format(v)}`);

/** $112,4M for large sums, otherwise whole dollars. */
export function usdShort(v: number | null | undefined): string {
  if (v == null) return DASH;
  if (Math.abs(v) >= 1e6) return `$${nf(1).format(v / 1e6)}M`;
  if (Math.abs(v) >= 1e4) return `$${nf(1).format(v / 1e3)}K`;
  return usd(v, 0);
}

export const hf = (v: number | null | undefined, digits = 5) => (v == null ? DASH : nf(digits).format(v));
export const times = (v: number | null | undefined) => (v == null ? DASH : `${nf(1).format(v)}×`);
export const pct = (v: number | null | undefined, digits = 2) => (v == null ? DASH : `${nf(digits).format(v)}%`);
export const signedPct = (v: number | null | undefined, digits = 2) =>
  v == null ? DASH : `${v > 0 ? "+" : ""}${nf(digits).format(v)}%`;

/** Token amounts: enough digits to be useful, not so many that they are noise. */
export function amount(v: number | null | undefined): string {
  if (v == null) return DASH;
  const a = Math.abs(v);
  const digits = a >= 1000 ? 2 : a >= 1 ? 4 : a >= 0.01 ? 5 : 6;
  return nf(digits).format(v);
}

export const shortAddr = (a: string) => (a.length > 12 ? `${a.slice(0, 6)}…${a.slice(-4)}` : a);
export const shortTx = (t: string) => (t.length > 14 ? `${t.slice(0, 8)}…${t.slice(-6)}` : t);

const p2 = (n: number) => String(n).padStart(2, "0");

/** "02/02/2026 · 06:09 UTC". All times are shown in UTC so they match block explorers. */
export function dateTime(iso: string): string {
  const d = new Date(iso);
  return `${p2(d.getUTCDate())}/${p2(d.getUTCMonth() + 1)}/${d.getUTCFullYear()} · ${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())} UTC`;
}

/** "09–11/10/2025", "31/01–05/02/2026", or a time span when the window is inside one day. */
export function dateSpan(startIso: string, endIso: string): string {
  const s = new Date(startIso);
  const e = new Date(new Date(endIso).getTime() - 1000); // an end exactly at midnight belongs to the day before
  const sameDay = s.getUTCFullYear() === e.getUTCFullYear() && s.getUTCMonth() === e.getUTCMonth() && s.getUTCDate() === e.getUTCDate();
  const day = (d: Date) => p2(d.getUTCDate());
  const month = (d: Date) => p2(d.getUTCMonth() + 1);
  if (sameDay) {
    const hm = (d: Date) => `${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}`;
    return `${day(s)}/${month(s)}/${s.getUTCFullYear()} · ${hm(s)}–${hm(e)} UTC`;
  }
  if (s.getUTCFullYear() !== e.getUTCFullYear())
    return `${day(s)}/${month(s)}/${s.getUTCFullYear()}–${day(e)}/${month(e)}/${e.getUTCFullYear()}`;
  if (s.getUTCMonth() !== e.getUTCMonth()) return `${day(s)}/${month(s)}–${day(e)}/${month(e)}/${e.getUTCFullYear()}`;
  return `${day(s)}–${day(e)}/${month(s)}/${s.getUTCFullYear()}`;
}

export const isTx = (t: string) => /^0x[0-9a-fA-F]{64}$/.test(t.trim());
export const isAddress = (t: string) => /^0x[0-9a-fA-F]{40}$/.test(t.trim());

export const etherscanTx = (tx: string) => `https://etherscan.io/tx/${tx}`;
export const etherscanAddress = (a: string) => `https://etherscan.io/address/${a}`;

/** Ratio of debt repaid to the least debt that would have fixed the position. */
export type ExcessLevel = "insolvent" | "high" | "some" | "tight";
export function excessLevel(reachable: boolean, ratio: number | null): ExcessLevel {
  if (!reachable) return "insolvent";
  if (ratio == null) return "tight";
  if (ratio >= 10) return "high";
  if (ratio >= 1.05) return "some";
  return "tight";
}
export const EXCESS_LABEL: Record<ExcessLevel, string> = {
  insolvent: "Mất khả năng thanh toán",
  high: "Thừa nhiều",
  some: "Thừa",
  tight: "Sát mức tối thiểu",
};
export const EXCESS_TONE = { insolvent: "danger", high: "danger", some: "warning", tight: "safe" } as const;

/**
 * An integer string with `decimals` implied decimals, shown digit for digit (no floating point).
 * exact("59354595972", 6) -> "59.354,595972": what a reader compares against Etherscan.
 */
export function exact(raw: string | null | undefined, decimals: number): string {
  if (raw == null || !/^-?\d+$/.test(raw)) return DASH;
  const negative = raw.startsWith("-");
  const digits = (negative ? raw.slice(1) : raw).padStart(decimals + 1, "0");
  const whole = digits.slice(0, digits.length - decimals).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  const fraction = decimals ? digits.slice(-decimals) : "";
  return `${negative ? "-" : ""}${whole}${fraction ? `,${fraction}` : ""}`;
}

/** Percent change from `prev` to `now`; null when there is nothing to compare. */
export function changePct(prev: number | null | undefined, now: number | null | undefined): number | null {
  return prev == null || now == null || prev === 0 ? null : ((now - prev) / prev) * 100;
}

/** "−1,20%" / "+0,50%" for a signed percent change; a dash when there is none. */
export function signedPctText(v: number | null | undefined, digits = 2): string {
  if (v == null || !Number.isFinite(v)) return DASH;
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${nf(digits).format(Math.abs(v))}%`;
}
