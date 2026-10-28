// Client cho POST /api/chat của Credit Copilot. Lỗi luôn là ApiFailure với thông điệp tiếng Việt.
import { ApiFailure, isAbort } from "../api";
import type { Kind } from "../ui";

export type ChatRole = "user" | "assistant";
export interface ChatMessage {
  role: ChatRole;
  content: string;
}

export interface ChatMove {
  reserve_id?: number;
  pct: number;
}

/** Tham số có cấu trúc từ trang khác (tên trường như máy chủ chấp nhận). */
export interface ChatContext {
  from?: string;
  address?: string;
  spoke?: string;
  block?: number;
  tx?: string;
  user?: string;
  log?: number;
  moves?: ChatMove[];
  target?: number;
  scenario?: string;
  sample?: string;
}

export interface ChatRequest {
  messages: ChatMessage[];
  context?: ChatContext;
  lang: "vi" | "en";
}

export interface FactSource {
  tool: string;
  contract: string | null;
  method: string | null;
}
export type FactUnit = "hf" | "usd" | "pct" | "token" | "block" | "count" | "bps" | "date";
export interface ChatFact {
  id: string;
  label: string;
  value: number | string;
  unit: FactUnit;
  kind: Kind;
  source: FactSource;
}
export interface ChatLink {
  label: string;
  path: string;
  params: Record<string, string>;
}
export interface ChatToolCall {
  name: string;
  args: Record<string, unknown>;
  ok: boolean;
  ms?: number;
}
export interface ChatResponse {
  answer: string;
  facts: ChatFact[];
  links: ChatLink[];
  tool_calls: ChatToolCall[];
  usage: { prompt_tokens?: number; completion_tokens?: number; rounds?: number };
  model: string | null;
  grounding: { ok: boolean; ungrounded: unknown[] };
  hidden: boolean;
  warning: string | null;
  disclaimer: string;
}

/** Thông điệp tiếng Việt theo mã HTTP; mã lạ thì dùng thông điệp chung. */
export function chatErrorMessage(status: number, serverMessage?: string): string {
  switch (status) {
    case 403:
      return "Chat Copilot chỉ chạy trên chính máy chủ này (localhost). Hãy mở trang từ máy đang chạy API.";
    case 422:
      return "Yêu cầu không hợp lệ: câu hỏi hoặc tham số ngữ cảnh sai định dạng. Hãy sửa rồi hỏi lại.";
    case 429:
      return "Đã hết hạn mức token trong ngày của Copilot. Hãy thử lại vào ngày mai (giờ UTC) hoặc nâng LLM_DAILY_TOKEN_CAP.";
    case 503:
      return "Copilot chưa sẵn sàng: chưa cấu hình hoặc không kết nối được LLM. Hãy chạy scripts/llm_probe.py để kiểm tra rồi ghim model vào LLM_MODEL.";
    default:
      return serverMessage || `Máy chủ trả về lỗi ${status}.`;
  }
}

/** Gọi /api/chat. Ném ApiFailure (hoặc AbortError nếu bị hủy). */
export async function chat(body: ChatRequest, signal?: AbortSignal): Promise<ChatResponse> {
  let res: Response;
  try {
    res = await fetch("/api/chat", {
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
    /* thân không phải JSON: dùng thông điệp theo mã */
  }
  if (!res.ok) {
    const err = (parsed as { error?: { code?: string; message?: string } } | null)?.error;
    throw new ApiFailure(res.status, err?.code ?? "http_error", chatErrorMessage(res.status, err?.message));
  }
  return parsed as ChatResponse;
}
