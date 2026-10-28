// Hàm thuần của trang Chat: đọc tham số URL thành context gửi máy chủ, dựng href cho nút link,
// định dạng chip số và markdown tối thiểu. Không phụ thuộc React để chạy được bằng `npm test`.
import type { ChatContext, ChatFact, ChatLink, ChatMove } from "./chatApi.ts";
import { amount, dateTime, hf, num, pct, usd } from "../format.ts";

type Params = Record<string, string | undefined>;

const ADDRESS_RE = /^0x[0-9a-fA-F]{40}$/;
const TX_RE = /^0x[0-9a-fA-F]{64}$/;
const SPOKE_RE = /^[A-Za-z][A-Za-z0-9_ -]{0,31}$/;
const ID_RE = /^[a-z0-9_]{1,40}$/;
const UINT_RE = /^\d{1,15}$/;
const NUMBER_RE = /^[+-]?\d+(\.\d+)?$/;

export const CONTEXT_SOURCES = ["simulate", "stress", "xray", "sandbox", "case"] as const;
export const LINK_PATHS = ["/simulate", "/case", "/stress"] as const;
export const MAX_MOVES = 8;
export const MOVE_PCT_RANGE: [number, number] = [-95, 500];
export const TARGET_HF_RANGE: [number, number] = [1, 3];

const clean = (v: string | undefined) => (v ?? "").trim();

function parseNumber(s: string, lo: number, hi: number): number | undefined {
  if (!NUMBER_RE.test(s)) return undefined;
  const n = Number(s);
  return Number.isFinite(n) && n >= lo && n <= hi ? n : undefined;
}

/** `move` = "20" | "-20" | "2:-20" | "0:-20,1:10" → danh sách {reserve_id?, pct}; mục sai bị bỏ. */
export function parseMoves(raw: string | undefined): ChatMove[] {
  const out: ChatMove[] = [];
  for (const part of clean(raw).split(",")) {
    const bits = part.trim().split(":");
    if (bits.length > 2) continue;
    const pctText = bits[bits.length - 1].trim();
    const value = parseNumber(pctText, MOVE_PCT_RANGE[0], MOVE_PCT_RANGE[1]);
    if (value === undefined) continue;
    if (bits.length === 2) {
      const id = bits[0].trim();
      if (!UINT_RE.test(id)) continue;
      out.push({ reserve_id: Number(id), pct: value });
    } else {
      out.push({ pct: value });
    }
    if (out.length >= MAX_MOVES) break;
  }
  return out;
}

/** Tham số URL → `context` gửi máy chủ. Giá trị sai định dạng bị bỏ; không còn gì thì trả undefined. */
export function contextFromParams(params: Params): ChatContext | undefined {
  const ctx: ChatContext = {};
  const from = clean(params.from);
  if ((CONTEXT_SOURCES as readonly string[]).includes(from)) ctx.from = from;
  const address = clean(params.address);
  if (ADDRESS_RE.test(address)) ctx.address = address;
  const user = clean(params.user);
  if (ADDRESS_RE.test(user)) ctx.user = user;
  const tx = clean(params.tx);
  if (TX_RE.test(tx)) ctx.tx = tx;
  const spoke = clean(params.spoke);
  if (SPOKE_RE.test(spoke)) ctx.spoke = spoke;
  const block = clean(params.block);
  if (UINT_RE.test(block) && Number(block) >= 1) ctx.block = Number(block);
  const log = clean(params.log);
  if (UINT_RE.test(log)) ctx.log = Number(log);
  const target = parseNumber(clean(params.target), TARGET_HF_RANGE[0], TARGET_HF_RANGE[1]);
  if (target !== undefined) ctx.target = target;
  const scenario = clean(params.scenario);
  if (ID_RE.test(scenario)) ctx.scenario = scenario;
  const sample = clean(params.sample);
  if (ID_RE.test(sample)) ctx.sample = sample;
  const moves = parseMoves(params.move);
  if (moves.length) ctx.moves = moves;
  return Object.keys(ctx).length ? ctx : undefined;
}

/** `#/path?query` cho nút link; chỉ nhận path trong danh sách trắng, ngoài ra trả null. */
export function linkHref(link: Pick<ChatLink, "path" | "params">): string | null {
  if (!(LINK_PATHS as readonly string[]).includes(link.path)) return null;
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(link.params ?? {})) if (typeof v === "string" && v) q.set(k, v);
  const s = q.toString();
  return `#${link.path}${s ? `?${s}` : ""}`;
}

// ---- Chip số ---------------------------------------------------------------------------------------

/** Số của một fact, định dạng như máy chủ (hf 5 số lẻ, usd/pct 2, token co giãn, ngày UTC). */
export function formatFactValue(f: Pick<ChatFact, "value" | "unit">): string {
  const { value, unit } = f;
  if (unit === "date") {
    const iso = typeof value === "number" ? new Date(value * 1000).toISOString() : String(value);
    return Number.isNaN(new Date(iso).getTime()) ? String(value) : dateTime(iso);
  }
  const v = Number(value);
  if (!Number.isFinite(v)) return String(value);
  switch (unit) {
    case "hf":
      return hf(v);
    case "usd":
      return usd(v);
    case "pct":
      return pct(v);
    case "token":
      return amount(v);
    case "bps":
      return `${num(v, Number.isInteger(v) ? 0 : 2)} bps`;
    default:
      return num(v, 0);
  }
}

/** Nguồn của fact: "Công cụ get_positions · hợp đồng 0x… · hàm getUserAccountData" (+ block nếu biết). */
export function factSourceText(f: Pick<ChatFact, "source">, block?: number | null): string {
  const parts = [`Công cụ ${f.source.tool}`];
  if (f.source.contract) parts.push(`hợp đồng ${f.source.contract}`);
  if (f.source.method) parts.push(`hàm ${f.source.method}`);
  if (block != null) parts.push(`block ${num(block, 0)}`);
  return parts.join(" · ");
}

/** Thay `{{f3}}` còn sót trong văn bản bằng số của fact (máy chủ thường đã thay; đây là lớp phòng hờ). */
export function splitFactRefs(text: string): { type: "text" | "fact"; value: string }[] {
  const out: { type: "text" | "fact"; value: string }[] = [];
  let last = 0;
  for (const m of text.matchAll(/\{\{\s*(f[1-9][0-9]*)\s*\}\}/g)) {
    if (m.index > last) out.push({ type: "text", value: text.slice(last, m.index) });
    out.push({ type: "fact", value: m[1] });
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push({ type: "text", value: text.slice(last) });
  return out;
}

/** Block mà fact được đọc (nếu một tool call ghi block trong args), để hiện trong tooltip. */
export function blockOf(calls: { name: string; args: Record<string, unknown> }[], tool: string): number | null {
  for (const c of calls) {
    const b = c.args?.block;
    if (c.name === tool && typeof b === "number" && Number.isInteger(b) && b > 0) return b;
  }
  return null;
}

// ---- Thẻ "Đang hỏi về" -----------------------------------------------------------------------------

const FROM_LABEL: Record<string, string> = {
  simulate: "Mô phỏng V4",
  stress: "Stress test",
  xray: "X-quang ví",
  sandbox: "Sandbox",
  case: "Vụ thanh lý",
};

export function describeContext(ctx: ChatContext | undefined): { label: string; value: string }[] {
  if (!ctx) return [];
  const rows: { label: string; value: string }[] = [];
  const add = (label: string, value: string | undefined) => value && rows.push({ label, value });
  add("Từ trang", ctx.from ? (FROM_LABEL[ctx.from] ?? ctx.from) : undefined);
  add("Ví", ctx.address);
  add("Spoke", ctx.spoke);
  add("Block", ctx.block != null ? num(ctx.block, 0) : undefined);
  add("Giao dịch", ctx.tx);
  add("Người vay", ctx.user);
  add("Log", ctx.log != null ? String(ctx.log) : undefined);
  if (ctx.moves?.length)
    add(
      "Giá thay đổi",
      ctx.moves.map((m) => `${m.reserve_id != null ? `#${m.reserve_id} ` : ""}${m.pct > 0 ? "+" : ""}${pct(m.pct, 1)}`).join(", "),
    );
  add("HF mục tiêu", ctx.target != null ? hf(ctx.target, 2) : undefined);
  add("Kịch bản", ctx.scenario);
  add("Mẫu", ctx.sample);
  return rows;
}

/** Dạng tách rời của linkHref để gọi `navigate(path, params)`; null nếu path không hợp lệ. */
export function linkTarget(link: Pick<ChatLink, "path" | "params">): { path: string; params: Record<string, string> } | null {
  if (!(LINK_PATHS as readonly string[]).includes(link.path)) return null;
  const params: Record<string, string> = {};
  for (const [k, v] of Object.entries(link.params ?? {})) if (typeof v === "string" && v) params[k] = v;
  return { path: link.path, params };
}

// ---- Markdown tối thiểu: đoạn, danh sách, **đậm**, link etherscan ------------------------------------

export type Inline = { type: "text" | "bold"; text: string } | { type: "link"; text: string; href: string };
export type Block = { type: "p"; inline: Inline[] } | { type: "ul" | "ol"; items: Inline[][] };

/** Chỉ https://etherscan.io/... (không userinfo, không cổng lạ) được làm link bấm. */
export function safeEtherscan(url: string): string | null {
  try {
    const u = new URL(url);
    const ok = u.protocol === "https:" && u.hostname === "etherscan.io" && !u.username && !u.password && !u.port;
    return ok ? u.href : null;
  } catch {
    return null;
  }
}

const INLINE_RE = /\*\*(.+?)\*\*|\[([^\]]+)\]\((https:\/\/[^\s)]+)\)|(https:\/\/[^\s)<>]+)/g;

export function parseInline(text: string): Inline[] {
  const out: Inline[] = [];
  const pushText = (t: string) => t && out.push({ type: "text", text: t });
  let last = 0;
  for (const m of text.matchAll(INLINE_RE)) {
    pushText(text.slice(last, m.index));
    last = m.index + m[0].length;
    if (m[1] !== undefined) out.push({ type: "bold", text: m[1] });
    else {
      const href = safeEtherscan(m[3] ?? m[4]);
      if (href) out.push({ type: "link", text: m[2] ?? m[4], href });
      else pushText(m[0]); // link ngoài danh sách: giữ là chữ thường, không bấm được
    }
  }
  pushText(text.slice(last));
  return out;
}

const UL_RE = /^\s*[-*•]\s+(.*)$/;
const OL_RE = /^\s*\d+[.)]\s+(.*)$/;

export function parseMarkdown(text: string): Block[] {
  const blocks: Block[] = [];
  let para: string[] = [];
  let list: { type: "ul" | "ol"; items: Inline[][] } | null = null;
  const flushPara = () => {
    if (para.length) blocks.push({ type: "p", inline: parseInline(para.join("\n")) });
    para = [];
  };
  const flushList = () => {
    if (list) blocks.push(list);
    list = null;
  };
  for (const line of text.replace(/\r\n?/g, "\n").split("\n")) {
    const ul = UL_RE.exec(line);
    const ol = ul ? null : OL_RE.exec(line);
    const item = ul ?? ol;
    if (item) {
      flushPara();
      const type = ul ? "ul" : "ol";
      if (list && list.type !== type) flushList();
      list ??= { type, items: [] };
      list.items.push(parseInline(item[1]));
    } else if (!line.trim()) {
      flushPara();
      flushList();
    } else {
      flushList();
      para.push(line.trim());
    }
  }
  flushPara();
  flushList();
  return blocks;
}
