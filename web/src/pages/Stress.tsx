import { useEffect, useState } from "react";
import { HfChart } from "../charts";
import { DEFAULT_SAMPLE, SAMPLE_IDS, SAMPLE_LABEL, SCENARIOS, stress, type SampleId, type ScenarioId, type StressResponse, type StressRun } from "../copilot/stressApi";
import { hasSubject, missingWarning, parseStressParams, splitRuns, spokeRows, stressParams, summarizeRun, type SpokeRow, type StressInput } from "../copilot/stressView";
import { DASH, hf, isAddress, num, pct, shortAddr, usd } from "../format";
import { useAsync } from "../hooks";
import { navigate, useRoute } from "../router";
import { CompareBars } from "../story";
import { Badge, Button, Card, Disclosure, ErrorState, KindBadge, Loading, Metric, PageShell, Select } from "../ui";
import "./Stress.css";

export default function Stress() {
  const { params } = useRoute();
  const input = parseStressParams(params);
  const [query, setQuery] = useState(input.address ?? "");
  const [problem, setProblem] = useState("");
  useEffect(() => {
    setQuery(input.address ?? "");
    setProblem("");
  }, [input.address]);

  const go = (next: StressInput) => navigate("/stress", stressParams(next));
  const runAddress = () => {
    if (!isAddress(query)) return setProblem("Địa chỉ ví chưa đúng: cần 0x và 40 ký tự hex.");
    go({ ...input, address: query.trim(), sample: undefined });
  };

  const key = JSON.stringify(stressParams(input));
  const result = useAsync(
    hasSubject(input)
      ? (signal) =>
          stress({ address: input.address, sample: input.sample, scenario: input.scenario, spoke: input.spoke, compare_spokes: input.compare || undefined }, signal)
      : null,
    [key],
  );

  return (
    <PageShell
      title="Stress test: vị thế qua một đợt sập thật"
      subtitle="Chạy một vị thế Aave V4 qua hình dạng giá của đợt sập 10/2025 hoặc 01–02/2026 và xem vị thế có bị thanh lý không. Đây là mô phỏng, không phải điều đã xảy ra với ví."
    >
      <Card className="sx-controls">
        <div className="sx-row">
          <input
            className="field"
            aria-label="Địa chỉ ví"
            placeholder="Địa chỉ ví · 0x..."
            value={query}
            spellCheck={false}
            autoComplete="off"
            aria-invalid={Boolean(problem) || undefined}
            onChange={(e) => {
              setQuery(e.target.value);
              setProblem("");
            }}
            onKeyDown={(e) => e.key === "Enter" && runAddress()}
          />
          <Button onClick={runAddress}>Chạy stress test</Button>
          <button className="lx-link" onClick={() => go({ ...input, address: undefined, sample: input.sample ?? DEFAULT_SAMPLE, spoke: undefined })}>
            Dùng vị thế mẫu
          </button>
        </div>
        {input.sample && (
          <Select label="Vị thế mẫu" value={input.sample} onChange={(v) => go({ ...input, sample: v as SampleId })}>
            {SAMPLE_IDS.map((id) => (
              <option key={id} value={id}>
                {SAMPLE_LABEL[id]}
              </option>
            ))}
          </Select>
        )}
        <div className="sx-row" role="group" aria-label="Kịch bản">
          {SCENARIOS.map((s) => (
            <Button key={s.id} kind={s.id === input.scenario ? "primary" : "secondary"} onClick={() => go({ ...input, scenario: s.id as ScenarioId })}>
              {s.label}
            </Button>
          ))}
          <label className="sx-check">
            <input type="checkbox" checked={input.compare} onChange={(e) => go({ ...input, compare: e.target.checked })} />
            So sánh với các thị trường con khác
          </label>
        </div>
      </Card>
      {problem && <div className="filter-feedback error">{problem}</div>}

      {!hasSubject(input) && (
        <Card className="search-state">
          <div>
            <strong>Nhập địa chỉ ví hoặc dùng vị thế mẫu</strong>
            <p>Chỉ đọc dữ liệu công khai, không cần kết nối ví. Ví V3 chưa được hỗ trợ ở trang này.</p>
          </div>
        </Card>
      )}
      {result.status === "loading" && <Loading title="Đang chạy vị thế qua đường giá" note="Đọc vị thế rồi chạy từng điểm giá; ví thật có thể mất vài chục giây." />}
      {result.status === "error" && <ErrorState error={result.error} onRetry={result.retry} title="Không chạy được stress test" />}
      {result.status === "ok" && <Result key={key} data={result.data} input={input} />}
    </PageShell>
  );
}

function Result({ data, input }: { data: StressResponse; input: StressInput }) {
  const { own, assumed, base } = splitRuns(data.runs, data.sample != null);
  const [pick, setPick] = useState(Math.max(0, base ? own.indexOf(base) : 0));
  const shown = own[pick] ?? base;
  const warn = missingWarning(data.scenario.missing_value_pct);
  const sum = shown ? summarizeRun(shown) : null;
  const rows = spokeRows(base, assumed);
  return (
    <>
      <p className="lx-legend">
        {data.sample ? <b>{SAMPLE_LABEL[data.sample as SampleId] ?? data.sample}</b> : <b>Ví {shortAddr(data.address ?? "")}</b>}
        {data.block != null && <> đọc ở block {num(data.block, 0)}</>} · {own.length} vị thế · {num(data.scenario.n_points, 0)} điểm giá, block {num(data.scenario.start_block, 0)}–
        {num(data.scenario.end_block, 0)}
        {shown && <> · <KindBadge kind={shown.label_kind} /></>}
      </p>
      {own.length > 1 && (
        <div className="subtabs" role="tablist">
          {own.map((r, i) => (
            <button key={r.spoke} role="tab" aria-selected={i === pick} className={i === pick ? "active" : ""} onClick={() => setPick(i)}>
              <span>0{i + 1}</span>
              {r.spoke}
            </button>
          ))}
        </div>
      )}
      {warn && (
        <div className="sx-warn" role="alert">
          <strong>Cảnh báo</strong>
          <p>{warn}</p>
        </div>
      )}
      <p className="sx-missing">
        <b>{pct(data.scenario.missing_value_pct, 1)}</b> giá trị vị thế không có đường giá (giữ nguyên giá).
        {data.scenario.assets_missing.length > 0 && <> Tài sản thiếu: {data.scenario.assets_missing.join(", ")}.</>}
      </p>
      {sum && sum.chart.length > 0 && (
        <Card className="sx-chart">
          <HfChart
            points={sum.chart}
            highlight={sum.marks}
            left={`Block ${num(data.scenario.start_block, 0)}`}
            right={`Block ${num(data.scenario.end_block, 0)}`}
            label={`Hệ số an toàn qua đợt sập, thấp nhất ${hf(sum.minHf, 3)}`}
          />
        </Card>
      )}
      {shown && sum && (
        <>
          <div className="metric-grid four">
            <Metric label="Số lần thanh lý" value={num(sum.nLiquidations, 0)} tone={sum.nLiquidations > 0 ? "danger" : "safe"} />
            <Metric label="Thưởng mất (gồm phí)" value={usd(sum.bonusLost, 0)} />
            <Metric label="Hệ số thấp nhất" value={hf(sum.minHf, 3)} />
            <Metric label="Thanh lý đầu tiên" value={sum.firstEvent ? `Block ${num(sum.firstEvent.block, 0)}` : "Không bị thanh lý"} />
          </div>
          <EventsTable run={shown} />
        </>
      )}
      {base && rows.length > 0 && <SpokeCompare base={base} rows={rows} />}
      <Disclosure summary="Giả định & giới hạn" open>
        <ul className="sx-list">
          {data.assumptions.map((a) => (
            <li key={a}>{a}</li>
          ))}
          {data.limits.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      </Disclosure>
      <div className="sx-ask">
        <Button
          kind="secondary"
          onClick={() => navigate("/chat", { from: "stress", address: input.address, sample: input.sample, scenario: input.scenario })}
        >
          Hỏi Copilot về kết quả này
        </Button>
      </div>
    </>
  );
}

const FLAG_LABEL: Record<string, string> = {
  premium_unverified: "Có risk premium, chưa kiểm chứng với chain",
  bad_debt: "Có nợ xấu",
  matched_by_symbol: "Ghép tài sản theo ký hiệu",
  missing_value_over_20pct: "Hơn 20% giá trị thiếu đường giá",
  assumed: "Giả định",
};

function EventsTable({ run }: { run: StressRun }) {
  if (run.events.length === 0) {
    return <p className="lx-legend">Theo đường giá này, vị thế không bị thanh lý lần nào ở thị trường con {run.spoke}.</p>;
  }
  return (
    <Card className="table-card sx-events">
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th>Block</th>
              <th>Thế chấp bị lấy</th>
              <th>Nợ được trả</th>
              <th>Hệ số trước → sau</th>
              <th>Thưởng (gồm phí)</th>
              <th>Phí giao thức</th>
            </tr>
          </thead>
          <tbody>
            {run.events.map((e) => (
              <tr key={`${e.block}:${e.k}`}>
                <td>{e.k + 1}</td>
                <td>{num(e.block, 0)}</td>
                <td>
                  {usd(e.collateral_seized_usd, 0)} {e.collateral}
                </td>
                <td>
                  {usd(e.debt_repaid_usd, 0)} {e.debt}
                </td>
                <td>
                  {hf(e.hf_before, 3)} → {hf(e.hf_after, 3)}
                  {e.bad_debt && <Badge tone="danger">Nợ xấu {usd(e.unpaid_usd, 0)}</Badge>}
                </td>
                <td>{usd(e.bonus_usd, 0)}</td>
                <td>{usd(e.protocol_fee_usd, 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {(run.flags.length > 0 || run.stop_reasons.length > 0) && (
        <div className="sx-flags">
          {run.flags.map((f) => (
            <Badge key={f} tone="warning">
              {FLAG_LABEL[f] ?? f}
            </Badge>
          ))}
          {run.stop_reasons.map((s, i) => (
            <span key={i}>
              Dừng ở block {s.block == null ? DASH : num(s.block, 0)}: <code>{s.reason}</code>
            </span>
          ))}
        </div>
      )}
    </Card>
  );
}

function SpokeCompare({ base, rows }: { base: StressRun; rows: SpokeRow[] }) {
  const all = [
    { label: <>{base.spoke} (vị thế)</>, value: base.totals.bonus_lost_usd, text: usd(base.totals.bonus_lost_usd, 0), tone: "violet" as const },
    ...rows.map((r) => ({
      label: (
        <>
          {r.name} <KindBadge kind="assumed" />
        </>
      ),
      value: r.value,
      text: `${usd(r.value, 0)} · ${r.trend} so với vị thế`,
      tone: "warning" as const,
    })),
  ];
  return (
    <section className="sx-compare">
      <h3>Thưởng mất nếu cùng vị thế nằm ở thị trường con khác</h3>
      <p className="lx-legend">
        Đây là giả định: tham số của thị trường con khác áp lên vị thế này. Chênh dưới 1% coi là ngang. Chỉ là số liệu để so, không kết luận nơi nào tốt hơn.
      </p>
      <CompareBars rows={all} />
    </section>
  );
}
