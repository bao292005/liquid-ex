import { useEffect, useState } from "react";
import { api, type EventRow, type TxEvents, type WalletLiquidations } from "../api";
import { DASH, EXCESS_LABEL, EXCESS_TONE, dateTime, excessLevel, hf, isAddress, isTx, usd } from "../format";
import { eventKey, useAsync, useMeta, useSummaries, type Async, type SummaryState } from "../hooks";
import { navigate, type Params } from "../router";
import { Badge, Button, Field, Select, rowLink } from "../ui";

export const PAGE = 25;

export type LookupData =
  | { kind: "tx"; tx: string; events: EventRow[]; total: number; truncated: boolean }
  | { kind: "wallet"; address: string; windowLabel: string; from: number; to: number; events: EventRow[]; total: number; truncated: boolean };

/** What the URL asks for: one transaction, or one wallet inside one window. */
export function useLookup(params: Params): Async<LookupData> & { retry: () => void } {
  const { tx, address, window: windowId = "jan2026", days } = params;
  const task = tx
    ? (signal: AbortSignal) =>
        api.txEvents(tx, signal).then(
          (r: TxEvents): LookupData => ({ kind: "tx", tx: r.tx, events: r.events, total: r.events.length, truncated: false }),
        )
    : address
      ? (signal: AbortSignal) =>
          api.walletLiquidations(address, windowId, days ? Number(days) : undefined, signal).then(
            (r: WalletLiquidations): LookupData => ({
              kind: "wallet",
              address: r.address,
              windowLabel: r.window.label,
              from: r.window.from_block,
              to: r.window.to_block,
              events: r.events,
              total: r.total,
              truncated: r.truncated,
            }),
          )
      : null;
  return useAsync(task, [tx, address, windowId, days]);
}

const EMPTY: EventRow[] = [];

/** Rows plus their lazily computed figures; `more()` computes the next batch. */
export function useRows(lookup: Async<LookupData>, resetKey: string) {
  const events = lookup.status === "ok" ? lookup.data.events : EMPTY;
  const [limit, setLimit] = useState(PAGE);
  useEffect(() => setLimit(PAGE), [resetKey]);
  const summaries = useSummaries(events, limit);
  return { events, summaries, limit, more: () => setLimit((n) => n + PAGE) };
}

export function openCase(ev: EventRow) {
  navigate("/case", { tx: ev.tx, user: ev.user, log: String(ev.log_index) });
}

function cell(state: SummaryState | undefined, show: (s: Extract<SummaryState, { status: "ok" }>["data"]) => string, className = "") {
  if (!state) return <td className={className}>{DASH}</td>;
  if (state.status === "loading") return <td className="lx-muted">…</td>;
  if (state.status === "error") return <td className="lx-muted" title={state.message}>{DASH}</td>;
  return <td className={className}>{show(state.data)}</td>;
}

export function LiquidationTable({ events, summaries }: { events: EventRow[]; summaries: Record<string, SummaryState> }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Thời gian</th>
            <th>Khối</th>
            <th>Cặp tài sản</th>
            <th>Hệ số lúc thanh lý</th>
            <th>Nợ đã trả</th>
            <th>Phần thưởng</th>
            <th>Mức thanh lý thừa</th>
          </tr>
        </thead>
        <tbody>
          {events.map((ev) => {
            const s = summaries[eventKey(ev)];
            return (
              <tr key={eventKey(ev)} {...rowLink(() => openCase(ev))} aria-label={`Mở vụ thanh lý tại khối ${ev.block}`}>
                <td>{dateTime(ev.time)}</td>
                <td className="mono">{ev.block.toLocaleString("vi-VN")}</td>
                <td>
                  <strong>
                    {ev.collateral.symbol} / {ev.debt.symbol}
                  </strong>
                </td>
                {cell(s, (d) => hf(d.hf_before), "mono text-danger")}
                {cell(s, (d) => usd(d.debt_repaid_usd))}
                {cell(s, (d) => usd(d.bonus_usd))}
                {s?.status === "ok" ? (
                  <td>
                    <ExcessBadge reachable={s.data.reachable} ratio={s.data.over_ratio} wrongful={s.data.oracle_wrongful} />
                  </td>
                ) : (
                  <td className="lx-muted">{s?.status === "loading" ? "…" : DASH}</td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function ExcessBadge({ reachable, ratio, wrongful }: { reachable: boolean; ratio: number | null; wrongful: boolean }) {
  if (wrongful) return <Badge tone="violet">Có thể oan · oracle sai</Badge>;
  const level = excessLevel(reachable, ratio);
  return <Badge tone={EXCESS_TONE[level]}>{EXCESS_LABEL[level]}</Badge>;
}

export function ExcessLegend() {
  return (
    <p className="lx-legend">
      <b>Mức thanh lý thừa</b> so nợ thực trả với nợ tối thiểu để đưa hệ số an toàn về 1,0: từ 10 lần trở lên là “thừa nhiều”,
      từ 1,05 lần là “thừa”, thấp hơn là “sát mức tối thiểu”. Hệ số lúc thanh lý là hệ số mà giao dịch thực sự thấy, đã tính cả
      lần cập nhật giá trong cùng khối.
    </p>
  );
}

/** Address-or-transaction box plus the window picker; used by Lookup and Wallet. */
export function SearchBar({
  path,
  params,
  allowTx,
  connected,
  submitLabel,
}: {
  path: string;
  params: Params;
  allowTx: boolean;
  connected: string;
  submitLabel: string;
}) {
  const meta = useMeta();
  const [query, setQuery] = useState(params.tx ?? params.address ?? "");
  const [windowId, setWindowId] = useState(params.window ?? "jan2026");
  const [days, setDays] = useState(Number(params.days) || 1);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    setQuery(params.tx ?? params.address ?? "");
    setWindowId(params.window ?? "jan2026");
    setDays(Number(params.days) || 1);
    setProblem("");
  }, [params.tx, params.address, params.window, params.days]);

  const windows = meta.status === "ok" ? meta.data.windows : [];
  const maxDays = meta.status === "ok" ? meta.data.recent_days_max : 7;

  const submit = () => {
    const q = query.trim();
    if (allowTx && isTx(q)) return navigate(path, { tx: q });
    if (isAddress(q)) {
      return navigate(path, { address: q, window: windowId, days: windowId === "recent" ? String(days) : undefined });
    }
    setProblem(allowTx ? "Nhập địa chỉ ví (0x + 40 ký tự) hoặc mã giao dịch (0x + 64 ký tự)." : "Địa chỉ ví chưa đúng: cần 0x và 40 ký tự hex.");
  };

  return (
    <>
      <div className="card filter-bar">
        <Field
          label={allowTx ? "Địa chỉ ví hoặc mã giao dịch" : "Địa chỉ ví"}
          placeholder={allowTx ? "Địa chỉ ví hoặc mã giao dịch · 0x..." : "Địa chỉ ví · 0x..."}
          value={query}
          onChange={(v) => {
            setQuery(v);
            setProblem("");
          }}
          onEnter={submit}
          invalid={Boolean(problem)}
        />
        <Select label="Cửa sổ thời gian" value={windowId} onChange={setWindowId}>
          {windows.map((w) => (
            <option key={w.id} value={w.id}>
              {w.label}
            </option>
          ))}
          {windows.length === 0 && <option value="jan2026">Biến động 01–02/2026</option>}
          <option value="recent">N ngày gần nhất</option>
        </Select>
        {windowId === "recent" && (
          <Select label="Số ngày" value={String(days)} onChange={(v) => setDays(Number(v))}>
            {Array.from({ length: maxDays }, (_, i) => i + 1).map((d) => (
              <option key={d} value={d}>
                {d} ngày
              </option>
            ))}
          </Select>
        )}
        <Button onClick={submit}>{submitLabel}</Button>
        {connected && (
          <button className="lx-link" onClick={() => setQuery(connected)}>
            Dùng địa chỉ đang chọn trong ví
          </button>
        )}
        <span className="filter-warning">
          <i />
          Không quét toàn bộ lịch sử: mỗi lần tìm là một cửa sổ thời gian
        </span>
      </div>
      {problem && <div className="filter-feedback error">{problem}</div>}
      {windowId === "recent" && (
        <div className="filter-feedback">Lần đầu mỗi ngày dữ liệu mất khoảng 20 giây để quét; lần sau gần như tức thì.</div>
      )}
    </>
  );
}
