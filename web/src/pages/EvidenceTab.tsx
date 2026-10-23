import type { ReactNode } from "react";
import type { CaseDetail, Evidence, LedgerRow } from "../api";
import { DASH, amount, changePct, exact, hf, num, pct, shortAddr, signedPctText, usd } from "../format";
import type { Async } from "../hooks";
import { Badge, Button, CopyCmd, Disclosure, ErrorState, ExtLink, KindBadge, Loading, SectionTitle, scrollToId, type Kind } from "../ui";
import { priceMoves } from "./CaseParts";

function Block({ id, kind, eyebrow, title, children }: { id: string; kind: Kind; eyebrow: string; title: string; children: ReactNode }) {
  return (
    <section id={id} className="lx-section lx-evidence-block">
      <div className="lx-block-head">
        <SectionTitle eyebrow={eyebrow} title={title} />
        <KindBadge kind={kind} />
      </div>
      {children}
    </section>
  );
}

const symbolOf = (ev: Evidence, role: string) =>
  role === "debt_paid" ? ev.event.debt_to_cover.symbol : role === "collateral_to_liquidator" ? ev.event.collateral_amount.symbol : `a${ev.event.collateral_amount.symbol}`;

export function EvidenceTab({ detail, state, onRetry }: { detail: CaseDetail; state: Async<Evidence>; onRetry: () => void }) {
  if (state.status === "loading" || state.status === "idle")
    return <Loading title="Đang thu thập bằng chứng" note="Đọc giá cuối khối trước, tự tính lại hệ số và đối chiếu với lệnh chuyển token. Lần đầu có thể mất vài giây." />;
  if (state.status === "error") return <ErrorState error={state.error} onRetry={onRetry} title="Không tải được bằng chứng" />;
  return <Body d={detail} ev={state.data} />;
}

function Body({ d, ev }: { d: CaseDetail; ev: Evidence }) {
  const moves = priceMoves(ev);
  const sc = ev.selfcheck;
  const legsOk = ev.transfers.filter((t) => t.equal).length;
  const best = d.rescue.find((r) => r.reachable);

  const claims: { text: ReactNode; kind: Kind; basis: ReactNode; to: string }[] = [
    {
      text: (
        <>
          Người thanh lý trả {exact(ev.event.debt_to_cover.raw, ev.event.debt_to_cover.decimals)} {ev.event.debt_to_cover.symbol} nợ và nhận{" "}
          {exact(ev.event.collateral_amount.raw, ev.event.collateral_amount.decimals)} {ev.event.collateral_amount.symbol} thế chấp
        </>
      ),
      kind: "observed",
      basis: `Sự kiện LiquidationCall (log ${ev.event.log_index}); ${legsOk}/${ev.transfers.length} lệnh chuyển token trùng số`,
      to: "ev-event",
    },
    {
      text: <>Hệ số an toàn cuối khối {num(ev.block_before, 0)}: {sc.available ? exact(sc.chain_raw, 18) : DASH}</>,
      kind: "observed",
      basis: sc.available ? `Hàm getUserAccountData của Aave; công thức của công cụ ${sc.equal ? "ra đúng cùng số" : "KHÔNG ra cùng số"}` : `Chưa tự đối chiếu được: ${sc.reason ?? "không rõ lý do"}`,
      to: "ev-selfcheck",
    },
    {
      text: <>Hệ số lúc giao dịch: {hf(d.hf.at_tx)}</>,
      kind: "derived",
      basis: "Tính từ sổ cái ở dưới; giá lấy từ call trace của giao dịch",
      to: "ev-ledger",
    },
    {
      text: moves.length ? <>Giá {moves.map((m) => m.symbol).join(", ")} đã đổi trong cùng khối, trước lệnh thanh lý</> : <>Không tài sản nào đổi giá trong cùng khối</>,
      kind: "derived",
      basis: "So giá cuối khối trước với giá mà giao dịch dùng",
      to: "ev-prices",
    },
    {
      text: <>Mức nợ tối thiểu để hệ số về 1,0: {amount(ev.rule.minimum)} {ev.rule.symbol}</>,
      kind: "derived",
      basis: "Công thức Aave, tìm số nhỏ nhất đưa hệ số về đúng 1,0",
      to: "ev-rule",
    },
    {
      text: <>Phần thưởng tính trên phần nợ vượt mức tối thiểu: {usd(d.excess.excess_bonus_usd)}</>,
      kind: "assumed",
      basis: "Phụ thuộc vào việc coi “đủ” là đưa hệ số về đúng 1,0; không có nghĩa người thanh lý làm sai luật",
      to: "ev-rule",
    },
    ...(best
      ? [
          {
            text: (
              <>
                {best.kind === "top_up" ? "Nạp thêm" : "Trả bớt"} khoảng {usd(best.amount_usd)} là đủ để tránh thanh lý
              </>
            ),
            kind: "assumed" as Kind,
            basis: "Giả định giữ nguyên mọi thứ khác; bỏ qua giới hạn của thị trường và số dư ví",
            to: "ev-limits",
          },
        ]
      : []),
    {
      text: <>Kết quả khi đặt cùng vị thế vào luật Aave V4</>,
      kind: "assumed",
      basis: "Mô phỏng: chưa có dữ liệu V4 thật để đối chiếu cách ánh xạ vị thế V3 sang V4",
      to: "ev-limits",
    },
  ];

  const prices = new Map<string, LedgerRow>();
  for (const r of ev.ledger.rows) if (!prices.has(r.symbol)) prices.set(r.symbol, r);

  return (
    <div className="lx-evidence">
      <SectionTitle
        eyebrow="KIỂM CHỨNG"
        title="Đừng tin chúng tôi, hãy tự kiểm tra"
        description="Mỗi kết luận trên trang này được gắn nhãn cho biết nó là số đọc thẳng từ blockchain, kết quả suy ra bằng công thức, hay chỉ là giả định. Ở dưới là dữ liệu thô, công thức và lệnh để bạn tự làm lại."
      />

      <div className="lx-kind-legend">
        <div>
          <KindBadge kind="observed" /> <span>Số do blockchain ghi lại hoặc trả về. Bạn đọc lại được bằng Etherscan hoặc một lệnh.</span>
        </div>
        <div>
          <KindBadge kind="derived" /> <span>Tính từ các số đọc từ chain bằng công thức nêu rõ. Bạn tính lại được bằng máy tính.</span>
        </div>
        <div>
          <KindBadge kind="assumed" /> <span>Phụ thuộc vào một định nghĩa hoặc giả định. Đây không phải điều đã xảy ra.</span>
        </div>
      </div>

      <div className="lx-steps">
        <h3>Kiểm tra nhanh mà không cần công cụ nào, chỉ cần Etherscan</h3>
        <ol>
          <li>
            Mở <ExtLink href={ev.event.tx_url}>giao dịch trên Etherscan</ExtLink>, chọn tab <b>Logs</b>, tìm sự kiện <b>LiquidationCall</b> (log {ev.event.log_index}). Số nợ trả và thế chấp nhận phải trùng với
            bảng “Số liệu gốc” bên dưới.
          </li>
          <li>
            Trong cùng giao dịch, mở danh sách <b>ERC-20 Tokens Transferred</b> và đối chiếu ba lệnh chuyển token.
          </li>
          <li>
            Mở <ExtLink href={ev.event.block_url}>khối {num(ev.event.block, 0)}</ExtLink> để xem các giao dịch đứng trước lệnh thanh lý trong cùng khối: nơi thường có lần cập nhật giá oracle.
          </li>
        </ol>
        <p className="lx-legend">
          Etherscan không cho đọc trạng thái ở một khối trong quá khứ, nên các phần còn lại (số dư, hệ số an toàn, giá cuối khối trước) cần lệnh ở mục “Lệnh để tự chạy”, hoặc tự tính tay bằng sổ cái.
        </p>
      </div>

      <section className="lx-section">
        <SectionTitle eyebrow="BẢN ĐỒ BẰNG CHỨNG" title="Mỗi kết luận dựa vào đâu" />
        <div className="table-wrap">
          <table className="lx-claims">
            <thead>
              <tr>
                <th>Kết luận</th>
                <th>Loại</th>
                <th>Dựa vào</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {claims.map((c, i) => (
                <tr key={i}>
                  <td>{c.text}</td>
                  <td>
                    <KindBadge kind={c.kind} />
                  </td>
                  <td className="lx-muted">{c.basis}</td>
                  <td>
                    <button type="button" className="lx-link" onClick={() => scrollToId(c.to)}>
                      Xem ↓
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <Block id="ev-event" kind="observed" eyebrow="1 · SỐ LIỆU GỐC" title="Sự kiện thanh lý và các lệnh chuyển token">
        <p className="lx-legend">
          Cột giữa là số nằm trong sự kiện <b>LiquidationCall</b> mà công cụ đã dùng. Cột bên phải là số trong các lệnh <b>Transfer</b> của chính các hợp đồng token, độc lập với sự kiện. Hai cột phải trùng từng
          chữ số.
        </p>
        <div className="table-wrap">
          <table className="lx-transfers">
            <thead>
              <tr>
                <th>Khoản</th>
                <th>Theo sự kiện / công thức (số nguyên, theo đơn vị nhỏ nhất)</th>
                <th>Theo lệnh chuyển token trên chain</th>
                <th>Từ → đến</th>
                <th>Khớp</th>
              </tr>
            </thead>
            <tbody>
              {ev.transfers.map((t) => (
                <tr key={t.role}>
                  <td>
                    {t.label}
                    <div className="lx-muted">
                      <ExtLink href={t.token_url}>hợp đồng token</ExtLink>
                    </div>
                  </td>
                  <td className="lx-mono">
                    {exact(t.expected_raw, t.decimals)} {symbolOf(ev, t.role)}
                    <div className="lx-muted">{t.expected_raw}</div>
                  </td>
                  <td className="lx-mono">
                    {t.found ? (
                      <>
                        {exact(t.found_raw, t.decimals)} {symbolOf(ev, t.role)}
                        <div className="lx-muted">{t.found_raw}</div>
                      </>
                    ) : (
                      DASH
                    )}
                  </td>
                  <td className="lx-muted">{t.found ? `${shortAddr(t.from ?? "")} → ${shortAddr(t.to ?? "")}` : DASH}</td>
                  <td>
                    <Badge tone={t.equal ? "safe" : "danger"}>{t.equal ? "Trùng" : t.found ? "Lệch" : "Không thấy"}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <ul className="lx-links">
          <li>
            <ExtLink href={ev.event.tx_url}>Giao dịch</ExtLink>
          </li>
          <li>
            Ví bị thanh lý: <ExtLink href={ev.event.user_url}>{shortAddr(ev.event.user)}</ExtLink>
          </li>
          <li>
            Người thanh lý: <ExtLink href={ev.event.liquidator_url}>{shortAddr(ev.event.liquidator)}</ExtLink>
          </li>
          <li>
            Hợp đồng Pool: <ExtLink href={ev.event.pool_url}>{shortAddr(ev.event.pool)}</ExtLink>
          </li>
        </ul>
      </Block>

      <Block id="ev-ledger" kind="derived" eyebrow="2 · SỔ CÁI VỊ THẾ" title="Mọi số đầu vào của hệ số an toàn">
        <p className="lx-legend">
          Hệ số an toàn = <b>Σ (giá trị thế chấp × ngưỡng thanh lý) ÷ Σ giá trị nợ</b>. Số dư thô đọc ở khối {num(ev.block_before, 0)}, chỉ số lãi và ngưỡng đọc ở khối {num(ev.event.block, 0)}, giá là giá mà
          giao dịch dùng. Số dư = số dư thô × chỉ số lãi ÷ 10²⁷ (thế chấp làm tròn xuống, nợ làm tròn lên). Mở từng dòng để lấy lệnh đọc lại.
        </p>
        <div className="table-wrap">
          <table className="lx-ledger">
            <thead>
              <tr>
                <th>Tài sản</th>
                <th>Số dư thô</th>
                <th>Chỉ số lãi</th>
                <th>Số dư</th>
                <th>Giá (8 chữ số thập phân) · ngưỡng</th>
                <th>Giá trị · có trọng số</th>
              </tr>
            </thead>
            <tbody>
              {ev.ledger.rows.map((r) => (
                <tr key={`${r.symbol}-${r.role}`}>
                  <td>
                    <strong>{r.symbol}</strong>
                    <div>
                      <Badge tone={r.role === "collateral" ? "cyan" : "warning"}>{r.role === "collateral" ? "Thế chấp" : "Nợ"}</Badge>
                    </div>
                  </td>
                  <td className="lx-mono">{r.scaled.raw}</td>
                  <td className="lx-mono">{r.index.raw}</td>
                  <td className="lx-mono">
                    {exact(r.balance.raw, r.decimals)}
                    <div className="lx-muted">làm tròn {r.balance.rounding}</div>
                  </td>
                  <td className="lx-mono">
                    {exact(r.price.tx_raw, 8)}
                    <div className="lx-muted">{r.threshold ? `ngưỡng ${pct(r.threshold.bps / 100, 0)}${r.threshold.source === "emode" ? " (eMode)" : ""}` : "nợ, không có ngưỡng"}</div>
                  </td>
                  <td>
                    {usd(r.value_usd)}
                    <div className="lx-muted">{r.weighted_usd == null ? "không tính vào tử số" : `có trọng số ${usd(r.weighted_usd)}`}</div>
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <td colSpan={5}>
                  <b>Tổng</b>
                </td>
                <td>
                  <b>{usd(ev.ledger.totals.debt_usd)}</b> nợ
                  <div className="lx-muted">
                    <b>{usd(ev.ledger.totals.weighted_usd)}</b> có trọng số
                  </div>
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
        <div className="lx-byhand">
          <div>Tính tay</div>
          <b>
            {usd(ev.ledger.totals.weighted_usd)} ÷ {usd(ev.ledger.totals.debt_usd)} = {num(ev.ledger.totals.weighted_usd / ev.ledger.totals.debt_usd, 5)}
          </b>
          <div className="lx-muted">
            Công cụ: {exact(ev.ledger.totals.hf_raw, 18)} (số nguyên {ev.ledger.totals.hf_raw}). Chênh nhỏ giữa hai cách chỉ do làm tròn từng bước trong hợp đồng.
          </div>
        </div>
        {ev.ledger.rows.map((r) => (
          <Disclosure key={`cmd-${r.symbol}-${r.role}`} summary={`Lệnh để tự đọc lại các số của ${r.symbol} (${r.role === "collateral" ? "thế chấp" : "nợ"})`}>
            <CopyCmd label={`Số dư thô, khối ${num(r.scaled.block, 0)}`} cmd={r.scaled.cmd} hint="Kết quả phải bằng cột Số dư thô." />
            <CopyCmd label={`Chỉ số lãi, khối ${num(r.index.block, 0)}`} cmd={r.index.cmd} hint="Kết quả phải bằng cột Chỉ số lãi." />
            {r.threshold && (
              <CopyCmd label="Ngưỡng thanh lý" cmd={r.threshold.cmd} hint="Giá trị thứ 3 trong kết quả là ngưỡng thanh lý, đơn vị bps (8300 nghĩa là 83%)." />
            )}
          </Disclosure>
        ))}
      </Block>

      <Block id="ev-selfcheck" kind="observed" eyebrow="3 · TỰ ĐỐI CHIẾU" title="Công thức của chúng tôi có ra đúng số của Aave không?">
        {sc.available ? (
          <>
            <div className="lx-sidebyside">
              <div>
                <span>Do chính Aave báo (getUserAccountData, khối {num(sc.block, 0)})</span>
                <b className="lx-mono">{exact(sc.chain_raw, 18)}</b>
              </div>
              <div>
                <span>Công cụ tự tính từ số dư, giá và ngưỡng cùng thời điểm</span>
                <b className="lx-mono">{exact(sc.engine_raw, 18)}</b>
              </div>
              <Badge tone={sc.equal ? "safe" : "danger"}>{sc.equal ? "Trùng từng chữ số" : "KHÔNG trùng"}</Badge>
            </div>
            <p className="lx-legend">
              Phép kiểm tra này chạy lại mỗi lần bạn mở trang, dùng giá cuối khối trước (không phải giá trong giao dịch). Công thức đã được thử trên 200 vụ thanh lý thật trước đó và trùng cả 200.
              {!sc.equal && " Lần này KHÔNG trùng: đừng dựa vào các kết luận cho vụ này."}
            </p>
            <CopyCmd label="Tự chạy lại" cmd={sc.cmd} hint="Giá trị thứ 6 trong kết quả là hệ số an toàn, đơn vị 1e18." />
          </>
        ) : (
          <>
            <p className="lx-legend">Chưa tự đối chiếu được hệ số cuối khối trước với Aave cho vụ này: {sc.reason ?? "không rõ lý do"}.</p>
            <CopyCmd label="Số do Aave báo, bạn có thể tự đọc" cmd={sc.cmd} />
          </>
        )}
      </Block>

      <Block id="ev-prices" kind="derived" eyebrow="4 · GIÁ ORACLE" title="Giá cuối khối trước và giá mà giao dịch dùng">
        <p className="lx-legend">
          {moves.length
            ? `Giá ${moves.map((m) => m.symbol).join(", ")} khác nhau giữa hai thời điểm: đã có lần cập nhật giá trong cùng khối, trước lệnh thanh lý.`
            : "Giá của mọi tài sản giống nhau ở hai thời điểm: không có lần cập nhật giá nào trong cùng khối trước lệnh thanh lý."}{" "}
          Giá lúc giao dịch lấy từ call trace (xem mục “Lệnh để tự chạy”); giá cuối khối trước đọc trực tiếp bằng lệnh bên dưới.
        </p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Tài sản</th>
                <th>Cuối khối {num(ev.block_before, 0)}</th>
                <th>Giá giao dịch dùng</th>
                <th>Thay đổi</th>
              </tr>
            </thead>
            <tbody>
              {[...prices.values()].map((r) => {
                const change = changePct(r.price.prev_usd, r.price.tx_usd);
                return (
                  <tr key={r.symbol}>
                    <td>
                      <strong>{r.symbol}</strong>
                    </td>
                    <td className="lx-mono">{r.price.prev_raw ? exact(r.price.prev_raw, 8) : DASH}</td>
                    <td className="lx-mono">{exact(r.price.tx_raw, 8)}</td>
                    <td className={r.price.changed ? "text-warning" : "lx-muted"}>{r.price.changed ? signedPctText(change) : "không đổi"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {[...prices.values()].map((r) => (
          <CopyCmd key={`p-${r.symbol}`} label={`Giá ${r.symbol} cuối khối ${num(ev.block_before, 0)}`} cmd={r.price.prev_cmd} hint="Kết quả là giá với 8 chữ số thập phân." />
        ))}
        <p className="lx-legend">
          Oracle: <ExtLink href={ev.prices.oracle_url}>AaveOracle</ExtLink>
        </p>
      </Block>

      <Block id="ev-rule" kind="derived" eyebrow="5 · MỨC TỐI THIỂU" title="Cách tính mức nợ tối thiểu và phần vượt">
        <p className="lx-legend">
          Mức tối thiểu là số nợ nhỏ nhất mà nếu trả (kèm thưởng và phí đúng luật) thì hệ số an toàn của ví lên đúng 1,0. Công cụ tìm nó bằng cách thử và kiểm tra lại bằng cùng công thức hệ số ở mục 2. Nó là
          một <b>giả định</b> về thế nào là “đủ”: Aave V4 chủ ý nhắm mức cao hơn 1,0, và người thanh lý có thể muốn một khoảng đệm. Giải thích đầy đủ nằm ở thẻ Tóm tắt.
        </p>
        <ul className="lx-links">
          <li>
            Nợ tối thiểu: <b>{amount(ev.rule.minimum)}</b> {ev.rule.symbol}
          </li>
          <li>
            Nợ thực trả: <b>{amount(ev.rule.actual)}</b> {ev.rule.symbol}
          </li>
          <li>
            Mức tối đa luật cho phép: <b>{amount(ev.rule.max_allowed)}</b> {ev.rule.symbol}
          </li>
        </ul>
      </Block>

      <Block id="ev-commands" kind="observed" eyebrow="6 · LỆNH ĐỂ TỰ CHẠY" title="Làm lại độc lập, không qua công cụ này">
        <p className="lx-legend">
          Các lệnh dùng <b>cast</b> của bộ công cụ Foundry. Đặt biến <code>RPC_URL</code> là địa chỉ một nút Ethereum có dữ liệu lịch sử (archive); riêng lệnh trace cần nút hỗ trợ <code>debug_traceTransaction</code>. Kết
          quả của bạn phải trùng với các bảng ở trên.
        </p>
        {ev.commands.map((c) => (
          <CopyCmd key={c.id} label={c.label} cmd={c.cmd} hint={c.why} />
        ))}
      </Block>

      <Block id="ev-limits" kind="assumed" eyebrow="7 · GIỚI HẠN" title="Điều chưa chắc chắn hoặc chưa tính">
        <ul className="lx-limits">
          {ev.limits.map((l, i) => (
            <li key={i}>{l}</li>
          ))}
        </ul>
        <div className="lx-actions">
          <Button kind="secondary" onClick={() => scrollToId("ev-event")}>
            Lên đầu bảng bằng chứng ↑
          </Button>
        </div>
      </Block>
    </div>
  );
}
