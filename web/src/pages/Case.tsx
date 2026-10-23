import { api, type CapoReport, type CaseDetail, type CaseRef, type CaseV4, type Evidence, type RescueOption, type Timeline, type V4Spoke } from "../api";
import { HfChart } from "../charts";
import { DASH, amount, dateTime, etherscanAddress, etherscanTx, hf, num, pct, shortAddr, signedPctText, times, usd } from "../format";
import { useAsync, type Async, type Retryable } from "../hooks";
import { navigate, useRoute } from "../router";
import { Badge, Button, Callout, Card, ErrorState, KindBadge, Loading, PageShell, SectionTitle, type Kind, type Tone } from "../ui";
import { Parties, Perspectives, RuleScale, SeeEvidence, priceMoves } from "./CaseParts";
import { EvidenceTab } from "./EvidenceTab";

type Tab = "summary" | "flow" | "v4" | "evidence";
const TABS: { id: Tab; label: string }[] = [
  { id: "summary", label: "Tóm tắt" },
  { id: "flow", label: "Tài sản & dòng tiền" },
  { id: "v4", label: "So sánh V3/V4" },
  { id: "evidence", label: "Kiểm chứng" },
];

const openExternal = (url: string) => window.open(url, "_blank", "noopener,noreferrer");

export default function Case() {
  const { params } = useRoute();
  const tab: Tab = TABS.some((t) => t.id === params.tab) ? (params.tab as Tab) : "summary";
  const ref: CaseRef | null = params.tx
    ? { tx: params.tx, user: params.user, logIndex: params.log !== undefined ? Number(params.log) : undefined }
    : null;

  const detail = useAsync(ref ? (s) => api.caseDetail(ref, s) : null, [params.tx, params.user, params.log]);
  const loaded = detail.status === "ok" ? detail.data : null;
  const timeline = useAsync(loaded ? (s) => api.timeline(loaded.user, loaded.block, s) : null, [loaded?.tx, loaded?.log_index]);
  const evidence = useAsync(ref && loaded ? (s) => api.caseEvidence(ref, s) : null, [loaded?.tx, loaded?.log_index]);
  const v4 = useAsync(ref && loaded && tab === "v4" ? (s) => api.caseV4(ref, s) : null, [loaded?.tx, loaded?.log_index, tab]);

  if (!ref) {
    return (
      <PageShell title="Chi tiết vụ thanh lý" subtitle="Chưa chọn vụ nào.">
        <Card className="search-state">
          <div>
            <strong>Chưa có mã giao dịch</strong>
            <p>Quay về trang chủ để dán mã giao dịch hoặc chọn một vụ trong danh sách tra cứu.</p>
          </div>
          <Button kind="secondary" onClick={() => navigate("/")}>
            Về trang chủ
          </Button>
        </Card>
      </PageShell>
    );
  }

  const setTab = (t: Tab) => navigate("/case", { ...params, tab: t }, { replace: true });
  const goEvidence = () => {
    setTab("evidence");
    window.scrollTo({ top: 0 });
  };

  return (
    <PageShell
      className="case-page"
      title={loaded ? `Vụ thanh lý · Khối ${num(loaded.block, 0)}` : "Vụ thanh lý"}
      subtitle={
        loaded ? (
          <>
            <a className="lx-link" href="#/">
              Tra cứu
            </a>{" "}
            ›{" "}
            <a className="lx-link" href={etherscanAddress(loaded.user)} target="_blank" rel="noopener noreferrer">
              Ví {shortAddr(loaded.user)}
            </a>{" "}
            › Khối {num(loaded.block, 0)} · {dateTime(loaded.time)}
          </>
        ) : (
          "Đang đọc dữ liệu từ blockchain"
        )
      }
      actions={
        loaded ? (
          <Button kind="secondary" onClick={() => openExternal(etherscanTx(loaded.tx))}>
            Xem trên Etherscan ↗
          </Button>
        ) : undefined
      }
    >
      {detail.status === "loading" && (
        <Loading title="Đang dựng lại vị thế" note="Đọc giao dịch, giá mà giao dịch thực sự thấy và số dư ở khối trước. Lần đầu có thể mất vài giây." />
      )}
      {detail.status === "error" && <ErrorState error={detail.error} onRetry={detail.retry} />}

      {loaded && (
        <>
          <OracleAlerts reports={loaded.capo} />
          <div className="case-metrics">
            <Card className="case-loss">
              <span>Phần thưởng thanh lý (người vay chịu)</span>
              <strong>{usd(loaded.waterfall.bonus_usd)}</strong>
              <small>
                = thế chấp bị lấy − nợ được xóa · người thanh lý giữ {usd(loaded.waterfall.liquidator_bonus_usd, 0)}, phí giao thức {usd(loaded.waterfall.protocol_fee_usd, 0)}
              </small>
            </Card>
            <Card className="case-hf">
              <span>Hệ số an toàn lúc thanh lý</span>
              <strong>{hf(loaded.hf.at_tx)}</strong>
              <small>{loaded.hf.at_tx != null && loaded.hf.at_tx < 1 ? "Dưới ngưỡng 1,0" : "Trên ngưỡng 1,0"}</small>
            </Card>
            <Card className="case-hf">
              <span>Nợ trả so với mức tối thiểu</span>
              <strong>{loaded.excess.reachable ? times(loaded.excess.ratio) : DASH}</strong>
              <small>{loaded.excess.reachable ? "Mức tối thiểu đưa hệ số về đúng 1,0" : "Không thể cứu bằng thanh lý"}</small>
            </Card>
          </div>

          <div className="subtabs" role="tablist">
            {TABS.map((t, i) => (
              <button key={t.id} role="tab" aria-selected={tab === t.id} className={tab === t.id ? "active" : ""} onClick={() => setTab(t.id)}>
                <span>0{i + 1}</span>
                {t.label}
              </button>
            ))}
          </div>

          <Card className="detail-panel">
            {tab === "summary" && <Summary d={loaded} timeline={timeline} evidence={evidence} goEvidence={goEvidence} />}
            {tab === "flow" && <Flow d={loaded} evidence={evidence} goEvidence={goEvidence} />}
            {tab === "v4" && <V4Tab state={v4} onRetry={v4.retry} goEvidence={goEvidence} />}
            {tab === "evidence" && <EvidenceTab detail={loaded} state={evidence} onRetry={evidence.retry} />}
          </Card>
        </>
      )}
    </PageShell>
  );
}

function OracleAlerts({ reports }: { reports: CapoReport[] }) {
  return (
    <>
      {reports
        .filter((r) => r.anomalous)
        .map((r) => (
          <div key={r.symbol} className={`lx-alert ${r.wrongful ? "danger" : "warning"}`} role="alert">
            <strong>{r.wrongful ? "Vụ thanh lý này có thể là oan: oracle báo sai giá" : `Lưu ý: giá ${r.symbol} do oracle báo bị lệch`}</strong>
            <p>
              Oracle định giá {r.symbol} {r.deviation_pct < 0 ? "thấp" : "cao"} hơn tỉ giá thật của chính token này {pct(Math.abs(r.deviation_pct))} (oracle{" "}
              {num(r.oracle_ratio, 5)} so với thật {num(r.true_ratio, 5)}). Theo giá oracle, hệ số an toàn là <b>{hf(r.hf_as_priced)}</b>; nếu định giá đúng tỉ giá thật, hệ số sẽ là{" "}
              <b>{hf(r.hf_corrected)}</b>
              {r.wrongful ? " (còn an toàn)." : ", vẫn dưới 1,0, nên lệch giá không phải nguyên nhân duy nhất."}
            </p>
          </div>
        ))}
    </>
  );
}

const priceText = (v: number) => usd(v, v < 10 ? 4 : 2);

function Head({ kind, eyebrow, title, description }: { kind: Kind; eyebrow: string; title: string; description?: string }) {
  return (
    <div className="lx-block-head">
      <SectionTitle eyebrow={eyebrow} title={title} description={description} />
      <KindBadge kind={kind} />
    </div>
  );
}

function Summary({
  d,
  timeline,
  evidence,
  goEvidence,
}: {
  d: CaseDetail;
  timeline: ReturnType<typeof useAsync<Timeline>>;
  evidence: Retryable<Evidence>;
  goEvidence: () => void;
}) {
  const ev = evidence.status === "ok" ? evidence.data : null;
  const moves = priceMoves(ev);
  const moveText = moves.map((m) => `${m.symbol} ${priceText(m.prev)} → ${priceText(m.now)} (${signedPctText(m.pct)})`).join("; ");
  const prev = d.hf.previous_block;
  const atTx = d.hf.at_tx;
  const belowBlocks = timeline.status === "ok" ? timeline.data.below_one_blocks : null;
  const steps: { tone: string; title: string; note: string }[] = [
    { tone: "done", title: `Cuối khối ${num(d.block - 1, 0)}`, note: `Hệ số an toàn ${hf(prev)}` },
    ...(d.oracle_moved_in_block
      ? [{ tone: "warning", title: "Giá đổi trong cùng khối", note: moves.length ? `${moves.map((m) => m.symbol).join(", ")} · hệ số còn ${hf(atTx)}` : `Hệ số giảm xuống ${hf(atTx)}` }]
      : []),
    { tone: "danger", title: "Thanh lý được kích hoạt", note: `Khối ${num(d.block, 0)}` },
    { tone: "done", title: "Sau thanh lý", note: d.hf.after_actual == null ? "Nợ được trả hết" : `Hệ số ${hf(d.hf.after_actual)}` },
  ];

  return (
    <div className="summary-tab">
      <SectionTitle
        eyebrow="TÓM TẮT SỰ KIỆN"
        title={atTx != null && atTx < 1 ? `Hệ số an toàn còn ${hf(atTx)}, dưới ngưỡng 1,0` : `Hệ số an toàn ${hf(atTx)}`}
        description={`Người thanh lý trả ${amount(d.debt.amount)} ${d.debt.symbol} nợ và nhận ${amount(d.collateral.seized_amount)} ${d.collateral.symbol} thế chấp (đã gồm phí giao thức).`}
      />
      <div className="event-summary">
        <div>
          <span>Tài sản thế chấp</span>
          <strong>{d.collateral.symbol}</strong>
        </div>
        <div>
          <span>Khoản vay</span>
          <strong>{d.debt.symbol}</strong>
        </div>
        <div>
          <span>Thời điểm</span>
          <strong>{dateTime(d.time)}</strong>
        </div>
        <div>
          <span>Giá trị thế chấp bị lấy</span>
          <strong className="text-warning">{usd(d.waterfall.seized_usd)}</strong>
        </div>
      </div>

      <div className="event-timeline">
        {steps.map((s, i) => (
          <div key={i} className={s.tone}>
            <i>{String(i + 1).padStart(2, "0")}</i>
            <span>
              <b>{s.title}</b>
              <small>{s.note}</small>
            </span>
          </div>
        ))}
      </div>

      <div className="cause-card">
        <div className="lx-cause-head">
          <span>NGUYÊN NHÂN</span>
          <KindBadge kind="derived" />
          <SeeEvidence onOpen={goEvidence}>Xem bằng chứng</SeeEvidence>
        </div>
        <strong>
          {d.oracle_moved_in_block
            ? moves.length
              ? `Hệ số xuống dưới 1,0 sau khi giá ${moves.map((m) => m.symbol).join(", ")} đổi trong cùng khối`
              : "Hệ số xuống dưới 1,0 sau một lần cập nhật giá trong cùng khối"
            : "Hệ số đã nằm dưới 1,0 từ trước khi bị thanh lý"}
        </strong>
        <p>
          {d.oracle_moved_in_block
            ? `Hệ số do Aave báo cuối khối trước là ${hf(prev)} (an toàn). Trong cùng khối, trước lệnh thanh lý, ${moves.length ? `giá đã đổi: ${moveText}. ` : "giá oracle đã đổi. "}Tính lại với giá mà giao dịch dùng, hệ số của ví là ${hf(atTx)}. Chỉ nhìn trạng thái cuối khối trước thì vị thế trông vẫn an toàn.`
            : `Hệ số đã ở mức ${hf(prev)} ngay cuối khối trước.`}
          {belowBlocks != null && ` Vị thế đã dưới 1,0 khoảng ${belowBlocks} khối (≈ ${belowBlocks * 12} giây) trước khi bị thanh lý.`}
        </p>
        <p className="lx-cause-note">
          Đây là suy luận từ hai lần đọc giá (cuối khối trước và lúc giao dịch), không phải điều hợp đồng tự ghi lại. Bảng giá và lệnh để bạn tự đọc lại nằm ở thẻ Kiểm chứng.
        </p>
        <div>
          <b>{hf(prev)}</b>
          <i>→</i>
          <b className="text-danger">{hf(atTx)}</b>
        </div>
      </div>

      <div className="chart-head">
        <div>
          <h3>Hệ số an toàn trước khi bị thanh lý</h3>
          <p>40 mốc cách nhau 5 khối (khoảng 40 phút)</p>
        </div>
      </div>
      <TimelineChart d={d} state={timeline} />

      <ExcessSection d={d} evidence={evidence} goEvidence={goEvidence} />
      {ev && <Perspectives sources={ev.sources} />}
      <RescueSection d={d} />
    </div>
  );
}

function TimelineChart({ d, state }: { d: CaseDetail; state: ReturnType<typeof useAsync<Timeline>> }) {
  if (state.status === "loading" || state.status === "idle") return <Loading title="Đang đọc hệ số của 40 khối trước" note="Mỗi mốc là một lần hỏi blockchain." />;
  if (state.status === "error") return <ErrorState error={state.error} onRetry={state.retry} title="Không vẽ được biểu đồ hệ số" />;
  const pts = state.data.points.filter((p) => p.hf != null).map((p) => ({ x: -p.blocks_before, y: p.hf as number }));
  const far = state.data.points.length ? Math.max(...state.data.points.map((p) => p.blocks_before)) : 0;
  return (
    <>
      <HfChart
        points={pts}
        highlight={d.hf.at_tx != null ? [{ x: 0, y: d.hf.at_tx, tone: "danger", title: `Hệ số lúc thanh lý ${hf(d.hf.at_tx)}` }] : []}
        left={`Khối N−${far}`}
        right="Khối N · thanh lý"
        label="Hệ số an toàn của ví trong 40 khối trước khi bị thanh lý"
      />
      <p className="lx-legend">Các điểm là hệ số cuối mỗi khối. Chấm đỏ là hệ số mà giao dịch thanh lý thực sự thấy, có tính cả lần cập nhật giá trong cùng khối.</p>
    </>
  );
}

function ExcessSection({ d, evidence, goEvidence }: { d: CaseDetail; evidence: Retryable<Evidence>; goEvidence: () => void }) {
  const x = d.excess;
  return (
    <div className="lx-section">
      <Head
        kind="derived"
        eyebrow="SO VỚI MỨC TỐI THIỂU"
        title={x.reachable ? `Đã trả gấp ${times(x.ratio)} mức nợ tối thiểu để đưa hệ số về 1,0` : "Thanh lý không thể đưa vị thế về an toàn"}
        description={
          x.reachable
            ? "Mức tối thiểu là lượng nợ ít nhất cần trả để hệ số an toàn về đúng 1,0. Đây là một thước đo để mô tả, không phải kết luận ai đúng ai sai: xem luật và các góc nhìn bên dưới."
            : "Ngay cả khi lấy hết thế chấp, hệ số vẫn không lên tới 1,0: vị thế mất khả năng thanh toán."
        }
      />
      {x.reachable && (
        <>
          <div className="money-table compact-money">
            <div>
              <span>Nợ tối thiểu để hệ số về 1,0</span>
              <strong>
                {amount(x.minimum_debt)} {d.debt.symbol}
              </strong>
            </div>
            <div>
              <span>Nợ thực tế đã trả</span>
              <strong>
                {amount(x.actual_debt)} {d.debt.symbol}
              </strong>
            </div>
            <div>
              <span>Phần thưởng tính trên phần nợ vượt mức tối thiểu</span>
              <strong className="text-warning">{usd(x.excess_bonus_usd)}</strong>
            </div>
            <div>
              <span>Thế chấp bán kèm phần nợ vượt đó (đã đổi lấy việc xóa nợ cùng giá trị)</span>
              <strong>{usd(x.excess_collateral_usd)}</strong>
            </div>
            <div>
              <span>Hệ số sau thanh lý: thực tế / nếu chỉ trả mức tối thiểu</span>
              <strong>
                {d.hf.after_actual == null ? "hết nợ" : hf(d.hf.after_actual)} / {hf(d.hf.after_minimum)}
              </strong>
            </div>
          </div>
          {evidence.status === "ok" && <RuleScale rule={evidence.data.rule} />}
          {evidence.status === "loading" && <Loading title="Đang đọc luật áp dụng cho vụ này" />}
          {evidence.status === "error" && <ErrorState error={evidence.error} onRetry={evidence.retry} title="Không tải được phần luật" />}
          <p className="lx-legend">
            <b>Hai cách đọc cùng một con số.</b> Từ phía người vay: phần thưởng tính trên phần nợ vượt mức tối thiểu là giá trị họ phải nhượng thêm. Từ phía luật: người thanh lý trả trong giới hạn được phép, và mức tối
            thiểu đưa hệ số về đúng 1,0 sẽ để vị thế đứng sát ngưỡng, có thể bị thanh lý lại ngay. Aave V4 chủ ý nhắm hệ số cao hơn 1,0 vì lý do này.{" "}
            <SeeEvidence onOpen={goEvidence}>Xem dữ liệu và cách tính</SeeEvidence>
          </p>
        </>
      )}
    </div>
  );
}

function RescueSection({ d }: { d: CaseDetail }) {
  const options = d.rescue.filter((r) => r.reachable);
  const best = options[0];
  return (
    <div className="lx-section">
      <Head
        kind="assumed"
        eyebrow="CÓ THỂ TRÁNH ĐƯỢC KHÔNG?"
        title={best ? `Chỉ cần ${best.kind === "top_up" ? "nạp thêm" : "trả bớt"} khoảng ${usd(best.amount_usd)}` : "Không có cách đơn lẻ nào đưa hệ số về 1,0"}
        description="Mỗi hàng là một cách riêng lẻ, tính tại đúng thời điểm giao dịch (đáy của đợt giảm giá). Người hành động sớm hơn sẽ cần ít hơn."
      />
      {options.length > 0 && <RescueTable rows={d.rescue} />}
      <p className="lx-legend">
        Tiền nạp thêm vẫn là của người vay, còn phần thưởng là giá trị mất đi, nên đây không phải phép so sánh chi phí. Chưa tính giới hạn nạp/vay của thị
        trường và số dư ví của người vay.
      </p>
    </div>
  );
}

export function RescueTable({ rows }: { rows: RescueOption[] }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Hành động</th>
            <th>Tài sản</th>
            <th>Số lượng tối thiểu</th>
            <th>Giá trị</th>
            <th>Hệ số sau đó</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              <td>{r.kind === "top_up" ? "Nạp thêm thế chấp" : "Trả bớt nợ"}</td>
              <td>
                <strong>{r.symbol}</strong>
              </td>
              <td>{r.reachable ? amount(r.amount) : DASH}</td>
              <td>{r.reachable ? usd(r.amount_usd) : DASH}</td>
              <td className="mono">{r.reachable ? hf(r.hf_after, 3) : (r.note || DASH)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Flow({ d, evidence, goEvidence }: { d: CaseDetail; evidence: Retryable<Evidence>; goEvidence: () => void }) {
  const w = d.waterfall;
  const v = d.verification;
  const check = (label: string, ok: boolean | null | undefined, na: string): { label: string; tone: Tone; text: string } =>
    ok == null ? { label, tone: "neutral", text: na } : { label, tone: ok ? "safe" : "danger", text: ok ? "Khớp" : "Không khớp" };
  const checks = v.available
    ? [
        check("Nợ đã được chuyển vào giao thức", v.debt_paid, "Không áp dụng"),
        check("Thế chấp đã đến tay người thanh lý", v.collateral_received, "Nhận dưới dạng aToken, không có lệnh chuyển token gốc"),
        check("Phí giao thức đã được chuyển", v.protocol_fee_moved, "Tài sản này không thu phí"),
        check("Công thức của công cụ khớp sự kiện từng wei", v.engine_matches_event, "Không áp dụng"),
      ]
    : [];
  return (
    <div className="asset-flow">
      <SectionTitle
        eyebrow="TÀI SẢN BỊ BÁN"
        title={`${d.collateral.symbol} được đổi để hoàn trả khoản vay ${d.debt.symbol}`}
        description="Số liệu lấy từ sự kiện thanh lý và các lệnh chuyển token trong cùng giao dịch."
      />
      <div className="asset-flow-grid">
        <Card>
          <span>Tài sản bị bán</span>
          <strong>{d.collateral.symbol}</strong>
          <small>
            Số lượng: {amount(d.collateral.seized_amount)} (gồm phí giao thức)
          </small>
          <b>{usd(w.seized_usd)}</b>
        </Card>
        <div className="flow-arrow">→</div>
        <Card>
          <span>Nợ được hoàn trả</span>
          <strong>{d.debt.symbol}</strong>
          <small>Số lượng: {amount(d.debt.amount)}. Người thanh lý trả vào giao thức</small>
          <b>{usd(w.debt_repaid_usd)}</b>
        </Card>
      </div>
      <div className="money-table compact-money">
        <div>
          <span>Giá trị thế chấp bị lấy</span>
          <strong>{usd(w.seized_usd)}</strong>
        </div>
        <div>
          <span>Nợ được hoàn trả</span>
          <strong>{usd(w.debt_repaid_usd)}</strong>
        </div>
        <div>
          <span>Phần thưởng thanh lý (thiệt hại của người vay)</span>
          <strong className="text-warning">{usd(w.bonus_usd)}</strong>
        </div>
        <div>
          <span>Trong đó phí giao thức</span>
          <strong>{usd(w.protocol_fee_usd)}</strong>
        </div>
        <div>
          <span>Trong đó người thanh lý giữ</span>
          <strong>{usd(w.liquidator_bonus_usd)}</strong>
        </div>
      </div>

      <div className="lx-section">
        <Head kind="derived" eyebrow="CÁC BÊN" title="Ai được và mất gì trong cùng một giao dịch" />
        {evidence.status === "ok" && <Parties p={evidence.data.parties} d={d} />}
        {evidence.status === "loading" && <Loading title="Đang đọc phí gas và dữ liệu giao dịch" />}
        {evidence.status === "error" && <ErrorState error={evidence.error} onRetry={evidence.retry} title="Không tải được phần các bên" />}
      </div>

      <div className="lx-section">
        <SectionTitle eyebrow="ĐỐI CHIẾU VỚI BLOCKCHAIN" title="Các con số trên có khớp với lệnh chuyển token thật không?" />
        <p className="lx-legend">
          <SeeEvidence onOpen={goEvidence}>Xem số liệu gốc từng chữ số và các lệnh để tự đối chiếu</SeeEvidence>
        </p>
        {v.available ? (
          <div className="lx-checks">
            {checks.map((c) => (
              <div key={c.label}>
                <span>{c.label}</span>
                <Badge tone={c.tone}>{c.text}</Badge>
              </div>
            ))}
          </div>
        ) : (
          <p className="lx-muted">Chưa đối chiếu được lúc này (không đọc được biên nhận giao dịch).</p>
        )}
      </div>
      <Callout title="Chênh lệch giá trị là động lực thanh lý">
        Người thanh lý nhận thế chấp có giá trị cao hơn phần nợ họ hoàn trả; phần chênh là phần thưởng.
      </Callout>
    </div>
  );
}

/** "ngang" when the difference is within `tol`; a tiny gap is not a direction. */
const trend = (v4: number | null | undefined, v3: number | null | undefined, tol: number) =>
  v4 == null || v3 == null ? "không so được" : Math.abs(v4 - v3) <= tol ? "ngang" : v4 < v3 ? "thấp hơn" : "cao hơn";
const RATE_TOL = 0.05; // percentage points
const LOSS_TOL = 0.01; // share of the V3 amount
const rateTrend = (s: V4Spoke) => trend(s.rate_v4_pct, s.rate_v3_pct, RATE_TOL);
const lossTrend = (s: V4Spoke) => trend(s.loss_v4_usd, s.loss_v3_usd, LOSS_TOL * Math.abs(s.loss_v3_usd ?? 0));

function Pair({ a, b, fmt }: { a: number | null | undefined; b: number | null | undefined; fmt: (v: number | null | undefined) => string }) {
  return (
    <span className="lx-pair">
      <span>{fmt(a)}</span>
      <i>→</i>
      <b>{fmt(b)}</b>
    </span>
  );
}

function V4Tab({ state, onRetry, goEvidence }: { state: Async<CaseV4>; onRetry: () => void; goEvidence: () => void }) {
  if (state.status === "loading" || state.status === "idle") return <Loading title="Đang mô phỏng trên các thị trường V4" />;
  if (state.status === "error") return <ErrorState error={state.error} onRetry={onRetry} />;
  const { collateral, spokes } = state.data;
  const ok = spokes.filter((s): s is V4Spoke => !s.skipped);
  const count = (pick: (s: V4Spoke) => string, word: string) => ok.filter((s) => pick(s) === word).length;
  const disagree = ok.some((s) => rateTrend(s) !== lossTrend(s));
  return (
    <div className="v4-comparison">
      <Head
        kind="assumed"
        eyebrow="MÔ PHỎNG AAVE V4"
        title="Cùng vị thế, luật của từng thị trường con V4"
        description={`Mô phỏng đặt vị thế này vào luật của mọi thị trường con (spoke) của V4 nhận ${collateral} làm thế chấp. Đây là kịch bản giả định, không phải điều đã xảy ra, và bảng dưới không đưa ra phán quyết “tốt hơn” hay “kém hơn” vì mỗi thước đo cho một bức tranh khác nhau.`}
      />
      {spokes.length === 0 ? (
        <p className="lx-muted">Chưa có thị trường con V4 nào nhận {collateral} làm thế chấp.</p>
      ) : (
        <div className="table-wrap v4-table">
          <table>
            <thead>
              <tr>
                <th>Thị trường con</th>
                <th>Nợ bị trả (V3 → V4)</th>
                <th>Tỉ lệ thưởng (V3 → V4)</th>
                <th>Hệ số sau thanh lý (V3 → V4)</th>
                <th>Tổng phần thưởng (V3 → V4)</th>
              </tr>
            </thead>
            <tbody>
              {spokes.map((s) =>
                s.skipped ? (
                  <tr key={s.spoke}>
                    <td>
                      <strong>{s.spoke}</strong>
                    </td>
                    <td colSpan={4} className="lx-muted">
                      Không mô phỏng được: {s.skipped}
                    </td>
                  </tr>
                ) : (
                  <tr key={s.spoke}>
                    <td>
                      <strong>{s.spoke}</strong>
                      {s.target_hf != null && <div className="lx-muted">mục tiêu hệ số {hf(s.target_hf, 3)}</div>}
                    </td>
                    <td>
                      <Pair a={s.debt_v3_usd} b={s.debt_v4_usd} fmt={(v) => usd(v, 0)} />
                      <div className="lx-muted">{s.debt_ratio == null ? DASH : `V4 gấp ${times(s.debt_ratio)}`}</div>
                    </td>
                    <td>
                      <Pair a={s.rate_v3_pct} b={s.rate_v4_pct} fmt={(v) => pct(v)} />
                      <div className="lx-muted">{rateTrend(s)}</div>
                    </td>
                    <td>
                      <Pair a={s.hf_after_v3} b={s.hf_after_v4} fmt={(v) => (v == null ? "hết nợ" : hf(v, 3))} />
                    </td>
                    <td>
                      <Pair a={s.loss_v3_usd} b={s.loss_v4_usd} fmt={(v) => usd(v)} />
                      <div className="lx-muted">{lossTrend(s)}</div>
                    </td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </div>
      )}
      {ok.length > 0 && (
        <Callout title={disagree ? "Các thước đo cho kết quả khác nhau" : "Các thước đo cho cùng một chiều"}>
          Theo <b>tỉ lệ thưởng</b> (chênh dưới {num(RATE_TOL, 2)} điểm phần trăm coi là ngang): V4 thấp hơn V3 ở {count(rateTrend, "thấp hơn")}, ngang ở {count(rateTrend, "ngang")}, cao hơn ở{" "}
          {count(rateTrend, "cao hơn")} trong {ok.length} thị trường con. Theo <b>tổng số tiền thưởng</b> (chênh dưới 1% coi là ngang): thấp hơn ở {count(lossTrend, "thấp hơn")}, ngang ở{" "}
          {count(lossTrend, "ngang")}, cao hơn ở {count(lossTrend, "cao hơn")}.
          {disagree
            ? " Hai thước đo lệch nhau vì V4 trả nhiều nợ hơn V3 mỗi lần gọi, nên cùng tỉ lệ thưởng vẫn cho tổng tiền thưởng lớn hơn. Hệ số sau thanh lý cho biết vị thế an toàn đến đâu sau đó. Mỗi thước đo trả lời một câu hỏi khác nhau."
            : ""}{" "}
          Phép ánh xạ vị thế V3 sang V4 là một giả định chưa được kiểm chứng (không có premium debt, giá cổ phần hub 1:1).{" "}
          <SeeEvidence onOpen={goEvidence}>Xem giới hạn</SeeEvidence>
        </Callout>
      )}
    </div>
  );
}
