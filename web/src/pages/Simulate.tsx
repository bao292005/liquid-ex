import { useEffect, useRef, useState } from "react";
import { api, type Simulation, type V4Holding, type V4Position } from "../api";
import { DASH, amount, exact, hf, isAddress, num, pct, shortAddr, usd } from "../format";
import { useAsync } from "../hooks";
import { href, navigate, useRoute } from "../router";
import { parseMoves, parseTarget, restrictMoves, serializeMoves } from "../simulateParams";
import { SAMPLE_V4_WALLET } from "../samples";
import { Badge, Button, Callout, Card, CopyCmd, Disclosure, ErrorState, ExtLink, Field, KindBadge, Loading, Metric, PageShell, SectionTitle, Select, Slider } from "../ui";
import { Term } from "../story";
import { RescueTable } from "./Case";

const TARGETS = ["1.0", "1.1", "1.2", "1.5", "2.0"];
const DEFAULT_TARGET = "1.2";

function delay(ms: number, signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    const t = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => {
      clearTimeout(t);
      reject(new DOMException("aborted", "AbortError"));
    });
  });
}

export default function Simulate({ connected }: { connected: string }) {
  const { params } = useRoute();
  const address = params.address ?? "";
  const wallet = useAsync(address ? (s) => api.v4Wallet(address, s) : null, [address]);
  const [query, setQuery] = useState(address);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    setQuery(address);
    setProblem("");
  }, [address]);

  const read = (value: string) => {
    if (!isAddress(value)) return setProblem("Địa chỉ ví chưa đúng: cần 0x và 40 ký tự hex.");
    navigate("/simulate", { address: value.trim() });
  };

  const positions = wallet.status === "ok" ? wallet.data.positions : [];
  const pos = positions.find((p) => p.spoke === params.spoke) ?? positions[0];

  return (
    <PageShell
      title="Mô phỏng kịch bản trên Aave V4"
      subtitle="Đọc vị thế thật của một ví trên Aave V4, rồi kéo giá để xem hệ số an toàn và chuyện gì xảy ra nếu bị thanh lý. Chỉ đọc dữ liệu công khai."
    >
      <div className="card filter-bar lx-lookup">
        <Field
          label="Địa chỉ ví"
          placeholder="Địa chỉ ví · 0x..."
          value={query}
          onChange={(v) => {
            setQuery(v);
            setProblem("");
          }}
          onEnter={() => read(query)}
          invalid={Boolean(problem)}
        />
        <Button onClick={() => read(query)}>Đọc vị thế</Button>
        {connected && (
          <button className="lx-link" onClick={() => setQuery(connected)}>
            Dùng địa chỉ đang chọn trong ví
          </button>
        )}
        <button className="lx-link" onClick={() => read(SAMPLE_V4_WALLET)}>
          Thử một ví thật làm ví dụ
        </button>
      </div>
      {problem && <div className="filter-feedback error">{problem}</div>}

      {!address && (
        <Card className="search-state">
          <div>
            <strong>Nhập địa chỉ ví để bắt đầu</strong>
            <p>
              Công cụ đọc ví ở cả 13 thị trường con của Aave V4 (mất vài giây đến vài chục giây) và chỉ hiện những nơi ví có vị thế.
              Không cần kết nối ví, không gửi giao dịch.
            </p>
          </div>
        </Card>
      )}
      {wallet.status === "loading" && <Loading title="Đang đọc vị thế trên 13 thị trường con" note="Mỗi thị trường con cần vài chục lần hỏi blockchain; lần đầu có thể mất tới nửa phút." />}
      {wallet.status === "error" && <ErrorState error={wallet.error} onRetry={wallet.retry} />}

      {wallet.status === "ok" && (
        <>
          <p className="lx-legend">
            Dữ liệu đọc ở khối <b>{num(wallet.data.block, 0)}</b> cho ví {shortAddr(wallet.data.address)}. Giá và lãi vẫn thay đổi sau khối này, nên hãy đọc lại ngay trước khi
            hành động.
          </p>
          {positions.length === 0 && (
            <Callout title="Ví này không có vị thế nào trên Aave V4">Ví chưa gửi hay vay ở thị trường con nào của V4 tại khối đã đọc.</Callout>
          )}
          {positions.length > 1 && (
            <div className="subtabs" role="tablist">
              {positions.map((p, i) => (
                <button
                  key={p.spoke}
                  role="tab"
                  aria-selected={p.spoke === pos?.spoke}
                  className={p.spoke === pos?.spoke ? "active" : ""}
                  onClick={() => navigate("/simulate", { address, spoke: p.spoke }, { replace: true })}
                >
                  <span>0{i + 1}</span>
                  {p.spoke}
                </button>
              ))}
            </div>
          )}
          {pos && (
            <Panel
              key={`${address}|${pos.spoke}|${pos.block}`}
              address={wallet.data.address}
              urlAddress={address}
              pos={pos}
              initMove={params.move}
              initTarget={params.target}
            />
          )}
        </>
      )}
    </PageShell>
  );
}

function hfBand(v: number | null): string {
  if (v == null) return "";
  if (v < 1) return "Hệ số dưới 1,0: ví có thể bị thanh lý ngay bây giờ.";
  if (v < 1.1) return "Hệ số rất sát ngưỡng (dưới 1,1): một biến động nhỏ của giá là đủ để bị thanh lý.";
  if (v < 1.3) return "Hệ số từ 1,1 đến dưới 1,3: còn đệm, nhưng nên theo dõi nếu thị trường biến động mạnh.";
  return "Hệ số từ 1,3 trở lên: đệm khá rộng so với biến động thông thường.";
}

function Panel({ address, urlAddress, pos, initMove, initTarget }: { address: string; urlAddress: string; pos: V4Position; initMove?: string; initTarget?: string }) {
  const reserves = [...new Map(pos.holdings.map((h) => [h.reserve_id, h])).values()];
  const [moves, setMoves] = useState<Record<number, number>>(() =>
    restrictMoves(parseMoves(initMove), reserves.map((h) => h.reserve_id)),
  );
  const [target, setTarget] = useState(() => parseTarget(initTarget) ?? DEFAULT_TARGET);
  const active = Object.fromEntries(Object.entries(moves).filter(([, v]) => v !== 0));
  const canSimulate = pos.verified && pos.has_debt;
  const moveParam = serializeMoves(moves);
  const targetOptions = TARGETS.includes(target) ? TARGETS : [...TARGETS, target].sort((a, b) => Number(a) - Number(b));

  // Keep the URL in step with the sliders (replace: no extra history entries). Uses the address exactly as it is
  // in the URL, so the wallet is not re-read.
  useEffect(() => {
    const next = { address: urlAddress, spoke: pos.spoke, move: moveParam || undefined, target: target === DEFAULT_TARGET ? undefined : target };
    if (window.location.hash === href("/simulate", next)) return;
    navigate("/simulate", next, { replace: true });
  }, [moveParam, target, urlAddress, pos.spoke]);

  const askCopilot = () =>
    navigate("/chat", { from: "simulate", address: urlAddress, spoke: pos.spoke, move: moveParam || undefined, target });

  const sim = useAsync<Simulation>(
    canSimulate
      ? async (signal) => {
          await delay(250, signal); // wait for the slider to settle
          return api.simulate({ address, spoke: pos.spoke, block: pos.block, moves: active, target_hf: Number(target) }, signal);
        }
      : null,
    [address, pos.spoke, pos.block, JSON.stringify(active), target, canSimulate],
  );
  const last = useRef<Simulation | null>(null);
  if (sim.status === "ok") last.current = sim.data;
  const shown = sim.status === "ok" ? sim.data : last.current;
  const scenarioHf = shown?.hf_scenario ?? pos.hf;
  const unsafe = shown ? shown.liquidatable : false;

  const preset = (drop: number) =>
    setMoves(Object.fromEntries(pos.holdings.filter((h) => h.role === "collateral").map((h) => [h.reserve_id, -drop])));

  const exportScenario = () => {
    const payload = JSON.stringify({ address, spoke: pos.spoke, block: pos.block, moves: active, target_hf: Number(target), result: shown }, null, 2);
    const url = URL.createObjectURL(new Blob([payload], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `kich-ban-${pos.spoke}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <>
      {!pos.verified && (
        <div className="lx-alert danger" role="alert">
          <strong>Số tính ở đây lệch với số hợp đồng báo cho ví này</strong>
          <p>Vì vậy công cụ không đưa ra khuyến nghị hay mô phỏng cho thị trường con này. Chi tiết hiển thị bên dưới chỉ để tham khảo.</p>
        </div>
      )}
      {pos.has_premium && (
        <div className="lx-alert warning" role="status">
          <strong>Khoản nợ có phí rủi ro (premium)</strong>
          <p>
            Phần mô phỏng thanh lý khi có premium chưa từng được kiểm chứng bằng dữ liệu thật (cả 235 sự kiện thanh lý V4 đã kiểm chứng đều không có premium). Hãy xem kết quả thanh lý như ước lượng thô.
          </p>
        </div>
      )}
      <div className="metric-grid four">
        <Metric label={<><Term id="hf">Hệ số an toàn</Term> hiện tại</>} value={hf(pos.hf, 3)} tone={pos.hf != null && pos.hf < 1.1 ? "warning" : "neutral"} note={pos.verified ? "Đã khớp từng chữ số với hợp đồng" : "Chưa khớp hợp đồng"} />
        <Metric label="Thế chấp" value={usd(pos.collateral_usd)} />
        <Metric label="Nợ" value={usd(pos.debt_usd)} />
        <Metric label={<>Mục tiêu của <Term id="spoke">thị trường con</Term></>} value={hf(pos.target_hf, 3)} note="Hệ số mà V4 đưa ví về nếu thanh lý" />
      </div>

      {!pos.has_debt ? (
        <Callout title="Chưa vay ở thị trường con này">Ví không có khoản nợ ở đây nên không có rủi ro bị thanh lý.</Callout>
      ) : (
        <>
          <p className="lx-legend">
            {hfBand(pos.hf)} Các mốc 1,1 và 1,3 là quy ước của công cụ, không phải quy định của Aave; ngưỡng thanh lý thật là 1,0.{" "}
            {pos.fall.status === "safe" && pos.fall.change_pct != null && (
              <>
                Nếu <b>toàn bộ thế chấp</b> cùng giảm khoảng <b>{pct(Math.abs(pos.fall.change_pct))}</b> so với giá hiện tại, hệ số xuống dưới 1,0.{" "}
              </>
            )}
            {pos.rises.map((r) => (
              <span key={r.symbol}>
                Nếu giá <b>{r.symbol}</b> (khoản nợ) tăng khoảng <b>{pct(r.change_pct)}</b> thì cũng bị thanh lý.{" "}
              </span>
            ))}
          </p>

          {canSimulate && (
            <div className="sim-layout">
              <Card className="sim-controls">
                <SectionTitle eyebrow="ĐẦU VÀO KỊCH BẢN" title="Đổi giá từng tài sản" />
                <div className="lx-presets">
                  {[10, 20, 30, 50].map((d) => (
                    <Button key={d} kind="secondary" onClick={() => preset(d)}>
                      Thế chấp −{d}%
                    </Button>
                  ))}
                  <Button kind="secondary" onClick={() => setMoves({})}>
                    Đặt lại
                  </Button>
                </div>
                {reserves.map((h: V4Holding) => {
                  const v = moves[h.reserve_id] ?? 0;
                  return (
                    <Slider
                      key={h.reserve_id}
                      label={`${h.symbol} · ${h.role === "debt" ? "khoản nợ" : "thế chấp"}`}
                      value={v}
                      min={-80}
                      max={100}
                      display={`${v > 0 ? "+" : ""}${v}% · ${usd(h.price_usd * (1 + v / 100), h.price_usd < 10 ? 4 : 2)}`}
                      onChange={(x) => setMoves((m) => ({ ...m, [h.reserve_id]: x }))}
                    />
                  );
                })}
                <div className="control-divider" />
                <label className="control-label">
                  <span>HF mục tiêu khi nạp thêm hoặc trả bớt</span>
                  <Select label="HF mục tiêu" value={target} onChange={setTarget}>
                    {targetOptions.map((t) => (
                      <option key={t} value={t}>
                        {t.replace(".", ",")}
                      </option>
                    ))}
                  </Select>
                </label>
              </Card>

              <div className="sim-results" aria-busy={sim.status === "loading"}>
                <Card className={`hf-card ${unsafe ? "danger" : "safe"}`}>
                  <span>
                    HỆ SỐ AN TOÀN THEO KỊCH BẢN <KindBadge kind="assumed" />
                  </span>
                  <strong style={{ opacity: sim.status === "loading" ? 0.55 : 1 }}>{hf(scenarioHf, 4)}</strong>
                  <div>
                    <Badge tone={unsafe ? "danger" : "safe"}>{unsafe ? "Bị thanh lý" : "An toàn"}</Badge>
                    <small>Hiện tại: {hf(pos.hf, 4)}</small>
                  </div>
                </Card>

                {sim.status === "error" && <ErrorState error={sim.error} onRetry={sim.retry} title="Không tính được kịch bản" />}

                {shown?.liquidation && "error" in shown.liquidation && (
                  <div className="lx-alert warning">
                    <strong>Không mô phỏng được thanh lý</strong>
                    <p>{shown.liquidation.error}</p>
                  </div>
                )}
                {shown?.liquidation && !("error" in shown.liquidation) && <LiquidationCard l={shown.liquidation} />}

                {shown && shown.rescue.length > 0 && (
                  <Card className="scenario-table">
                    <h3>Cần làm gì để đạt hệ số {target.replace(".", ",")}</h3>
                    <RescueTable rows={shown.rescue} />
                    <p className="lx-legend">
                      Mỗi hàng là một cách riêng lẻ, tính theo giá của kịch bản. Chưa tính giới hạn nạp/vay của thị trường, số dư ví của bạn hay việc giá tiếp tục đổi, nên nên để dư một chút.
                    </p>
                  </Card>
                )}
                {shown && shown.rescue.length === 0 && !unsafe && sim.status === "ok" && (
                  <Card className="v4-simulation-note">
                    <p>Hệ số của kịch bản đã đạt mức mục tiêu {target.replace(".", ",")}, không cần làm gì thêm.</p>
                  </Card>
                )}
                {sim.status === "loading" && !shown && <Loading title="Đang tính kịch bản" />}
                <Button className="full" kind="secondary" onClick={exportScenario} disabled={!shown}>
                  Xuất kịch bản →
                </Button>
                <Button className="full" kind="secondary" onClick={askCopilot}>
                  Hỏi Copilot về kịch bản này
                </Button>
              </div>
            </div>
          )}
        </>
      )}

      <SectionTitle eyebrow="VỊ THẾ HIỆN TẠI" title="Ví đang có gì" />
      <div className="lx-kindrow">
        <KindBadge kind="observed" />
        <span className="lx-muted">Đọc trực tiếp từ hợp đồng Aave V4 ở khối {num(pos.block, 0)}</span>
      </div>
      <Card className="table-card">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Tài sản</th>
                <th>Vai trò</th>
                <th>Số lượng</th>
                <th>Giá trị</th>
                <th>Giá</th>
                <th>Hệ số thế chấp</th>
              </tr>
            </thead>
            <tbody>
              {pos.holdings.map((h, i) => (
                <tr key={i}>
                  <td>
                    <strong>{h.symbol}</strong>
                  </td>
                  <td>{h.role === "collateral" ? "Thế chấp" : "Đang vay"}</td>
                  <td>{amount(h.amount)}</td>
                  <td>{usd(h.usd)}</td>
                  <td>{usd(h.price_usd, h.price_usd < 10 ? 4 : 2)}</td>
                  <td>{h.collateral_factor == null ? DASH : pct(h.collateral_factor, 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      {pos.evidence && <VerifyPanel pos={pos} ev={pos.evidence} />}
      <p className="lx-legend">Chỉ hiện các tài sản có số dư. Một tài sản có thể được bật làm thế chấp mà số dư bằng 0 (thường gặp ở ví từng bị thanh lý); đổi giá nó không ảnh hưởng gì.</p>
    </>
  );
}

function LiquidationCard({ l }: { l: Extract<NonNullable<Simulation["liquidation"]>, { debt_repaid: number }> }) {
  return (
    <Card className="lx-card">
      <h3>Nếu bị thanh lý trong kịch bản này</h3>
      <p>
        Người thanh lý trả <b>{amount(l.debt_repaid)}</b> {l.debt_symbol} nợ và lấy <b>{amount(l.collateral_removed)}</b> {l.collateral_symbol} thế chấp (khoảng{" "}
        {usd(l.collateral_usd)}), tức <Term id="bonus">thưởng thanh lý</Term> khoảng <b>{pct(l.bonus_pct)}</b>.{" "}
        {l.bad_debt
          ? ""
          : l.fully_closed
            ? "Toàn bộ nợ được trả hết."
            : `Sau đó hệ số an toàn còn ${hf(l.hf_after, 3)}.`}
      </p>
      {l.bad_debt && (
        <div className="lx-alert danger" role="alert">
          <strong>Có nợ xấu</strong>
          <p>
            Thế chấp bị lấy hết mà nợ vẫn còn khoảng <b>{usd(l.unpaid_usd)}</b>: phần này thành nợ xấu, không ai trả và giao thức chịu lỗ.
          </p>
        </div>
      )}
      <p className="lx-legend">Mô phỏng cho cặp lớn nhất ({l.collateral_symbol} làm thế chấp, {l.debt_symbol} làm nợ). Người thanh lý thực tế có thể chọn cặp khác.</p>
    </Card>
  );
}


/** The spoke's own numbers next to ours, digit for digit, and the commands to read them again. */
function VerifyPanel({ pos, ev }: { pos: V4Position; ev: NonNullable<V4Position["evidence"]> }) {
  const allEqual = ev.compare?.every((c) => c.equal) ?? false;
  return (
    <div className="lx-section">
      <div className="lx-block-head">
        <SectionTitle eyebrow="KIỂM CHỨNG VÍ NÀY" title="Số của chính spoke so với số công cụ tự tính" />
        <KindBadge kind="observed" />
      </div>
      <p className="lx-legend">
        Cột trái là số mà hợp đồng spoke <ExtLink href={ev.spoke_url}>{shortAddr(ev.spoke_address)}</ExtLink> tự trả về cho ví này ở khối {num(ev.block, 0)}. Cột phải là số công cụ tự tính từ số dư, giá và hệ số
        thế chấp. Mọi phần “thử kịch bản” bên trên chỉ dùng được khi hai cột trùng từng chữ số.
      </p>
      {ev.compare ? (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Đại lượng</th>
                <th>Do spoke báo</th>
                <th>Công cụ tự tính</th>
                <th>Khớp</th>
              </tr>
            </thead>
            <tbody>
              {ev.compare.map((c) => (
                <tr key={c.label}>
                  <td>{c.label}</td>
                  <td className="lx-mono">{exact(c.chain_raw, c.decimals)}</td>
                  <td className="lx-mono">{exact(c.local_raw, c.decimals)}</td>
                  <td>
                    <Badge tone={c.equal ? "safe" : "danger"}>{c.equal ? "Trùng" : "Lệch"}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="lx-legend">Chưa có số của spoke để đối chiếu.</p>
      )}
      {!allEqual && ev.compare && (
        <div className="lx-alert danger" role="alert">
          <strong>Có lệch giữa số của spoke và số công cụ tự tính</strong>
          <p>Đừng dựa vào các phần mô phỏng cho thị trường con này.</p>
        </div>
      )}
      <Disclosure summary="Số thô của từng tài sản (cổ phần, giá)">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Tài sản</th>
                <th>Cổ phần gửi vào</th>
                <th>Nợ gốc (cổ phần)</th>
                <th>Premium (cổ phần)</th>
                <th>Giá (8 chữ số thập phân)</th>
                <th>Hệ số thế chấp</th>
              </tr>
            </thead>
            <tbody>
              {ev.holdings.map((h) => (
                <tr key={h.reserve_id}>
                  <td>
                    <strong>{h.symbol}</strong>
                    <div className="lx-muted">reserve {h.reserve_id}</div>
                  </td>
                  <td className="lx-mono">{h.supplied_shares}</td>
                  <td className="lx-mono">{h.drawn_shares}</td>
                  <td className="lx-mono">{h.premium_shares}</td>
                  <td className="lx-mono">{exact(h.price_raw, 8)}</td>
                  <td>{h.collateral_factor_bps ? pct(h.collateral_factor_bps / 100, 0) : DASH}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Disclosure>
      <Disclosure summary="Lệnh để tự đọc lại, không qua công cụ này">
        <p className="lx-legend">
          Dùng <b>cast</b> của Foundry và đặt <code>RPC_URL</code> là một nút Ethereum có dữ liệu lịch sử. Etherscan cũng cho đọc hàm <code>getUserAccountData</code> của spoke, nhưng chỉ ở khối mới nhất, nên số sẽ
          khác khối {num(ev.block, 0)} một chút nếu giá đã đổi.
        </p>
        {ev.commands.map((c) => (
          <CopyCmd key={c.id} label={c.label} cmd={c.cmd} hint={c.why} />
        ))}
      </Disclosure>
      <p className="lx-legend">
        Nhãn <b>Giả định</b> ở các phần mô phỏng cho biết đó là kịch bản “nếu giá đổi như vậy”, không phải điều đã xảy ra. Phần mô phỏng thanh lý áp dụng đúng công thức của hợp đồng V4 (đã trùng 235/235 sự kiện thanh lý thật) và
        chọn cặp lớn nhất; người thanh lý thực tế có thể chọn cặp khác.
      </p>
    </div>
  );
}
