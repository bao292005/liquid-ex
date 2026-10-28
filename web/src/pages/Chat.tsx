import { Fragment, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import "./Chat.css";
import { ApiFailure, isAbort } from "../api";
import { chat, type ChatFact, type ChatResponse } from "../copilot/chatApi";
import {
  blockOf,
  contextFromParams,
  describeContext,
  factSourceText,
  formatFactValue,
  linkTarget,
  parseMarkdown,
  splitFactRefs,
  type Inline,
} from "../copilot/chatContext";
import { navigate, useRoute } from "../router";
import { Button, Callout, ErrorState, KindBadge, Loading, PageShell, Card } from "../ui";

// ---- Chip số: mỗi fact là một nút, bấm để xem nguồn (công cụ, block, hợp đồng) -------------------

function FactChip({ fact, block, open, onToggle, inline = false }: { fact: ChatFact; block: number | null; open: boolean; onToggle: () => void; inline?: boolean }) {
  return (
    <button
      type="button"
      className={`cx-chip cx-chip-${fact.kind}${inline ? " cx-chip-inline" : ""}`}
      title={`${fact.label} — ${factSourceText(fact, block)}`}
      aria-expanded={open}
      onClick={onToggle}
    >
      {!inline && <small>{fact.label}</small>}
      <b>{formatFactValue(fact)}</b>
    </button>
  );
}

function FactDetail({ fact, block }: { fact: ChatFact; block: number | null }) {
  return (
    <div className="cx-detail" role="region" aria-label={`Nguồn của ${fact.label}`}>
      <div>
        <KindBadge kind={fact.kind} />
      </div>
      <dl>
        <dt>Số liệu</dt>
        <dd>
          {fact.label}: <b>{formatFactValue(fact)}</b>
        </dd>
        <dt>Công cụ</dt>
        <dd>{fact.source.tool}</dd>
        {fact.source.contract && (
          <>
            <dt>Hợp đồng</dt>
            <dd>{fact.source.contract}</dd>
          </>
        )}
        {fact.source.method && (
          <>
            <dt>Hàm</dt>
            <dd>{fact.source.method}</dd>
          </>
        )}
        {block != null && (
          <>
            <dt>Block</dt>
            <dd>{block}</dd>
          </>
        )}
      </dl>
    </div>
  );
}

/** Bảng facts: hiện khi grounding hỏng (không dám đưa văn bản) và là bản đối chiếu đầy đủ. */
function FactsTable({ facts, calls }: { facts: ChatFact[]; calls: ChatResponse["tool_calls"] }) {
  if (!facts.length) return <p className="cx-hint">Lượt này không có số liệu nào được ghi nhận.</p>;
  return (
    <div className="cx-table-wrap">
      <table className="cx-table">
        <thead>
          <tr>
            <th>Số liệu</th>
            <th>Giá trị</th>
            <th>Loại</th>
            <th>Nguồn</th>
          </tr>
        </thead>
        <tbody>
          {facts.map((f) => (
            <tr key={f.id}>
              <td>{f.label}</td>
              <td className="cx-num">{formatFactValue(f)}</td>
              <td>
                <KindBadge kind={f.kind} />
              </td>
              <td>{factSourceText(f, blockOf(calls, f.source.tool))}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---- Markdown tối thiểu: dựng bằng phần tử React, không dùng dangerouslySetInnerHTML ---------------

type FactCtx = { facts: Map<string, ChatFact>; calls: ChatResponse["tool_calls"]; openId: string | null; toggle: (id: string) => void };

function Text({ text, fx }: { text: string; fx: FactCtx }) {
  return (
    <>
      {splitFactRefs(text).map((part, i) => {
        if (part.type === "text") return <Fragment key={i}>{part.value}</Fragment>;
        const fact = fx.facts.get(part.value);
        if (!fact) return <Fragment key={i}>{`{{${part.value}}}`}</Fragment>;
        return <FactChip key={i} inline fact={fact} block={blockOf(fx.calls, fact.source.tool)} open={fx.openId === fact.id} onToggle={() => fx.toggle(fact.id)} />;
      })}
    </>
  );
}

function InlineNodes({ nodes, fx }: { nodes: Inline[]; fx: FactCtx }): ReactNode {
  return nodes.map((n, i) => {
    if (n.type === "bold") return <strong key={i}>{n.text}</strong>;
    if (n.type === "link")
      return (
        <a key={i} className="lx-link" href={n.href} target="_blank" rel="noopener noreferrer">
          {n.text} ↗
        </a>
      );
    return <Text key={i} text={n.text} fx={fx} />;
  });
}

function Markdown({ text, fx }: { text: string; fx: FactCtx }) {
  return (
    <div className="cx-answer">
      {parseMarkdown(text).map((b, i) => {
        if (b.type === "p") return <p key={i}><InlineNodes nodes={b.inline} fx={fx} /></p>;
        const items = b.items.map((it, j) => <li key={j}><InlineNodes nodes={it} fx={fx} /></li>);
        return b.type === "ul" ? <ul key={i}>{items}</ul> : <ol key={i}>{items}</ol>;
      })}
    </div>
  );
}

// ---- Một câu trả lời ------------------------------------------------------------------------------

/** Máy chủ nối miễn trừ vào cuối câu trả lời; tách ra để hiện đúng một lần ở dòng riêng. */
function withoutDisclaimer(answer: string, disclaimer: string): string {
  const a = answer.trimEnd();
  const d = disclaimer.trim();
  return d && a.endsWith(d) ? a.slice(0, a.length - d.length).trimEnd() : a;
}

function AnswerCard({ res }: { res: ChatResponse }) {
  const [openId, setOpenId] = useState<string | null>(null);
  const facts = res.facts ?? [];
  const byId = useMemo(() => new Map(facts.map((f) => [f.id, f])), [facts]);
  const toggle = (id: string) => setOpenId((cur) => (cur === id ? null : id));
  const fx: FactCtx = { facts: byId, calls: res.tool_calls ?? [], openId, toggle };
  const open = openId ? byId.get(openId) : undefined;
  const links = (res.links ?? []).flatMap((l) => {
    const t = linkTarget(l);
    return t ? [{ label: l.label, ...t }] : [];
  });
  const tools = (res.tool_calls ?? []).map((c) => `${c.name}${c.ok ? "" : " (lỗi)"}`);
  return (
    <Card className="cx-bot">
      {res.hidden ? (
        <>
          <Callout title="Câu trả lời bị ẩn vì chưa kiểm chứng được số liệu">
            {res.warning ?? "Một số con số trong câu trả lời không truy được về dữ liệu đã đọc, nên không được hiển thị."}
          </Callout>
          <FactsTable facts={facts} calls={res.tool_calls ?? []} />
        </>
      ) : (
        <>
          <Markdown text={withoutDisclaimer(res.answer, res.disclaimer)} fx={fx} />
          {facts.length > 0 && (
            <div className="cx-chips" aria-label="Số liệu trong câu trả lời">
              <span className="cx-chips-title">Số liệu (bấm để xem nguồn):</span>
              {facts.map((f) => (
                <FactChip key={f.id} fact={f} block={blockOf(fx.calls, f.source.tool)} open={openId === f.id} onToggle={() => toggle(f.id)} />
              ))}
            </div>
          )}
          {open && <FactDetail fact={open} block={blockOf(fx.calls, open.source.tool)} />}
        </>
      )}
      {links.length > 0 && (
        <div className="cx-links">
          {links.map((l) => (
            <Button key={`${l.path}?${JSON.stringify(l.params)}`} kind="secondary" onClick={() => navigate(l.path, l.params)}>
              {l.label}
            </Button>
          ))}
        </div>
      )}
      {tools.length > 0 && <div className="cx-tools">Công cụ đã dùng: {tools.join(", ")}</div>}
      <div className="cx-disclaimer">{res.disclaimer}</div>
    </Card>
  );
}

// ---- Trang Chat -----------------------------------------------------------------------------------

type NewTurn =
  | { role: "user"; text: string }
  | { role: "bot"; res: ChatResponse }
  | { role: "error"; error: ApiFailure; question: string };
type Turn = NewTurn & { id: number };

const SUGGESTIONS = [
  "Sự cố oracle CAPO tháng 3/2026 có bao nhiêu ca thanh lý oan?",
  "V4 tốt hơn V3 cho người vay không?",
  "Vị thế Aave V4 của ví 0xdcb1f9dff7860a9f4df3f3eb944a9a74c6fb42b6 đang thế nào?",
  "Giải thích vụ thanh lý tx 0x938df4dd32ef79315d915e25665a96294bdb34d4daabeb608ecbea31c6e4ef5f: người vay mất bao nhiêu tiền thưởng thanh lý?",
];
const FROM_PAGE_QUESTION = "Kịch bản tôi đang xem trên trang này nghĩa là gì?";
const MAX_QUESTION = 2000;

export default function Chat() {
  const { params } = useRoute();
  const context = useMemo(() => contextFromParams(params), [params]);
  const contextRows = describeContext(context);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [pending, setPending] = useState(false);
  const nextId = useRef(1);
  const abort = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => () => abort.current?.abort(), []);
  useEffect(() => {
    endRef.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [turns, pending]);

  const ask = async (raw: string) => {
    const question = raw.trim();
    if (!question || pending) return;
    const add = (t: NewTurn) => setTurns((cur) => [...cur, { ...t, id: nextId.current++ }]);
    add({ role: "user", text: question });
    setText("");
    setPending(true);
    const controller = new AbortController();
    abort.current = controller;
    try {
      // Máy chủ chỉ dùng tin nhắn người dùng cuối cùng, nên chỉ gửi đúng câu hỏi này (không gửi lại câu trả lời cũ).
      const res = await chat({ messages: [{ role: "user", content: question }], context, lang: "vi" }, controller.signal);
      add({ role: "bot", res });
    } catch (e) {
      if (isAbort(e)) return;
      add({ role: "error", error: e instanceof ApiFailure ? e : new ApiFailure(0, "unknown", "Đã xảy ra lỗi không xác định."), question });
    } finally {
      if (abort.current === controller) setPending(false);
    }
  };

  const suggestions = contextRows.length ? [FROM_PAGE_QUESTION, ...SUGGESTIONS] : SUGGESTIONS;

  return (
    <PageShell title="Hỏi Copilot" subtitle="Hỏi về vị thế Aave V4, vụ thanh lý hoặc kết quả nghiên cứu. Mọi con số là một chip bấm được để xem nguồn.">
      <div className="cx-wrap">
        {contextRows.length > 0 && (
          <Card className="cx-context">
            <div className="cx-context-head">
              <strong>Đang hỏi về:</strong>
              <Button kind="ghost" onClick={() => navigate("/chat", {}, { replace: true })}>
                Bỏ ngữ cảnh
              </Button>
            </div>
            <dl>
              {contextRows.map((r) => (
                <Fragment key={r.label}>
                  <dt>{r.label}</dt>
                  <dd>{r.value}</dd>
                </Fragment>
              ))}
            </dl>
          </Card>
        )}
        {turns.length === 0 && (
          <div className="cx-suggest" aria-label="Câu hỏi gợi ý">
            {suggestions.map((q) => (
              <button key={q} type="button" disabled={pending} onClick={() => ask(q)}>
                {q}
              </button>
            ))}
          </div>
        )}
        <div className="cx-thread" aria-live="polite">
          {turns.map((t) => (
            <div key={t.id} className="cx-turn">
              {t.role === "user" && <div className="cx-user">{t.text}</div>}
              {t.role === "bot" && <AnswerCard res={t.res} />}
              {t.role === "error" && <ErrorState error={t.error} title="Copilot chưa trả lời được" onRetry={() => ask(t.question)} />}
            </div>
          ))}
          {pending && <Loading title="Copilot đang trả lời…" note="Đọc dữ liệu chain và kiểm từng con số, có thể mất vài chục giây." />}
          <div ref={endRef} />
        </div>
        <form
          className="cx-form"
          onSubmit={(e) => {
            e.preventDefault();
            void ask(text);
          }}
        >
          <textarea
            aria-label="Câu hỏi cho Copilot"
            placeholder="Nhập câu hỏi, ví dụ: Ví 0x… ở spoke Main cách mức bị thanh lý bao xa?"
            value={text}
            maxLength={MAX_QUESTION}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void ask(text);
              }
            }}
          />
          <div className="cx-form-row">
            <span className="cx-hint">Enter để gửi, Shift+Enter xuống dòng. Lịch sử chỉ nằm trong trang này, không được lưu.</span>
            <Button type="submit" disabled={pending || !text.trim()}>
              Gửi câu hỏi
            </Button>
          </div>
        </form>
      </div>
    </PageShell>
  );
}
