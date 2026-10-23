import { HfChart } from "../charts";
import { DASH, dateTime, hf, num, shortAddr, usd } from "../format";
import { eventKey } from "../hooks";
import { navigate, useRoute } from "../router";
import { Badge, Button, Callout, Card, ErrorState, Loading, Metric, PageShell, SectionTitle } from "../ui";
import { ExcessLegend, LiquidationTable, PAGE, SearchBar, useLookup, useRows } from "./shared";

function csvCell(v: string | number) {
  const s = String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export default function WalletPage({ connected }: { connected: string }) {
  const { params } = useRoute();
  const lookup = useLookup({ ...params, tx: undefined });
  const { events, summaries, limit, more } = useRows(lookup, `${params.address}|${params.window}|${params.days}`);

  const loaded = events.flatMap((ev) => {
    const s = summaries[eventKey(ev)];
    return s?.status === "ok" ? [{ ev, s: s.data }] : [];
  });
  const sum = (pick: (s: (typeof loaded)[number]["s"]) => number) => loaded.reduce((acc, { s }) => acc + pick(s), 0);
  const pending = events.length > limit ? Math.min(PAGE, events.length - limit) : 0;
  const settled = events.slice(0, limit).filter((ev) => summaries[eventKey(ev)]?.status !== "loading").length;
  const allSettled = settled >= Math.min(limit, events.length);

  const exportCsv = () => {
    const header = ["Thời gian (UTC)", "Khối", "Giao dịch", "Tài sản thế chấp", "Tài sản nợ", "Hệ số lúc thanh lý", "Nợ đã trả (USD)", "Phần thưởng (USD)", "Phần thưởng thừa (USD)"];
    const rows = events.map((ev) => {
      const s = summaries[eventKey(ev)];
      const d = s?.status === "ok" ? s.data : null;
      return [ev.time, ev.block, ev.tx, ev.collateral.symbol, ev.debt.symbol, d?.hf_before ?? "", d?.debt_repaid_usd ?? "", d?.bonus_usd ?? "", d?.excess_bonus_usd ?? ""];
    });
    const csv = "\uFEFF" + [header, ...rows].map((r) => r.map(csvCell).join(",")).join("\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `thanh-ly-${params.address?.slice(0, 10) ?? "vi"}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const chartPoints = loaded
    .filter(({ s }) => s.hf_before != null)
    .map(({ ev, s }) => ({ x: Date.parse(ev.time), y: s.hf_before as number, tone: "danger" as const, title: `${dateTime(ev.time)} · HF ${hf(s.hf_before)}` }))
    .sort((a, b) => a.x - b.x);

  return (
    <PageShell
      title="Hồ sơ ví"
      subtitle="Các vụ thanh lý của một ví trong một cửa sổ thời gian. Không cần kết nối ví."
      actions={
        events.length > 0 ? (
          <Button kind="secondary" onClick={exportCsv}>
            Xuất CSV ↓
          </Button>
        ) : undefined
      }
    >
      <SearchBar path="/wallet" params={params} allowTx={false} connected={connected} submitLabel="Tra cứu ví" />

      {!params.address && (
        <Card className="search-state">
          <div>
            <strong>Nhập địa chỉ ví để bắt đầu</strong>
            <p>Hồ sơ gồm tổng nợ đã trả, thế chấp bị lấy, phần thưởng mất và HF lúc bị thanh lý của từng vụ.</p>
          </div>
        </Card>
      )}
      {lookup.status === "loading" && <Loading title="Đang quét các vụ thanh lý" note="Cửa sổ chưa quét trước đó có thể mất vài chục giây." />}
      {lookup.status === "error" && <ErrorState error={lookup.error} onRetry={lookup.retry} />}

      {lookup.status === "ok" && lookup.data.kind === "wallet" && (
        <>
          <div className="sample-data-line">
            <Badge tone="cyan">Dữ liệu thật</Badge>
            <span>
              Ví {shortAddr(lookup.data.address)} · {lookup.data.windowLabel} · {num(lookup.data.total, 0)} vụ
            </span>
          </div>

          {lookup.data.total === 0 ? (
            <Callout title="Không có vụ thanh lý nào trong cửa sổ này">
              Điều đó không có nghĩa là ví chưa từng bị thanh lý. Hãy thử cửa sổ khác.
            </Callout>
          ) : (
            <>
              <div className="metric-grid four">
                <Metric label="Tổng nợ đã trả" value={usd(sum((s) => s.debt_repaid_usd))} />
                <Metric label="Tài sản thế chấp bị lấy" value={usd(sum((s) => s.seized_usd))} />
                <Metric label="Tổng phần thưởng mất" value={usd(sum((s) => s.bonus_usd))} tone="warning" />
                <Metric label="Phần thưởng thừa" value={usd(sum((s) => s.excess_bonus_usd))} tone="danger" note="So với mức thanh lý tối thiểu" />
              </div>
              <p className="lx-legend">
                {allSettled ? "" : "Đang tính… "}Các con số trên tính từ {num(loaded.length, 0)}/{num(events.length, 0)} vụ đã có số liệu
                {pending > 0 ? ". Bấm “Tính thêm” bên dưới để thêm các vụ còn lại." : "."}
              </p>

              <Card className="section-card">
                <div className="chart-head">
                  <div>
                    <h2>Hệ số an toàn lúc bị thanh lý</h2>
                    <p>Mỗi điểm là một vụ thanh lý. Đây không phải hệ số theo dõi liên tục theo thời gian.</p>
                  </div>
                  <Badge tone="danger">{num(chartPoints.length, 0)} vụ</Badge>
                </div>
                {chartPoints.length > 1 ? (
                  <HfChart
                    points={chartPoints}
                    left={dateTime(new Date(chartPoints[0].x).toISOString())}
                    right={dateTime(new Date(chartPoints[chartPoints.length - 1].x).toISOString())}
                    label="Hệ số an toàn lúc bị thanh lý của từng vụ"
                  />
                ) : (
                  <p className="lx-legend">
                    {DASH} Cần ít nhất 2 vụ có số liệu để vẽ biểu đồ{loaded.length === 1 ? " (hiện mới có 1 vụ)" : ""}.
                  </p>
                )}
              </Card>

              <SectionTitle eyebrow="CÁC VỤ ĐÃ GHI NHẬN" title={`${num(lookup.data.total, 0)} sự kiện được tìm thấy`} />
              <Card className="table-card">
                <LiquidationTable events={lookup.data.events} summaries={summaries} />
              </Card>
              <ExcessLegend />
              {pending > 0 && (
                <div className="page-action">
                  <Button kind="secondary" onClick={more}>
                    Tính thêm {pending} vụ ({limit}/{events.length} đã tính)
                  </Button>
                </div>
              )}
              {lookup.data.truncated && (
                <div className="filter-feedback">
                  Có {num(lookup.data.total, 0)} vụ, chỉ hiển thị {num(lookup.data.events.length, 0)} vụ đầu tiên.
                </div>
              )}
              <div className="page-action">
                <Button kind="secondary" onClick={() => navigate("/simulate", { address: lookup.data.kind === "wallet" ? lookup.data.address : undefined })}>
                  Kiểm tra ví này trên Aave V4 →
                </Button>
              </div>
            </>
          )}
        </>
      )}
    </PageShell>
  );
}
