import type { CaseDetail, Evidence, RuleInfo } from "../api";
import { amount, changePct, hf, num, pct, times, usd } from "../format";
import { Badge, Card, ExtLink, KindBadge } from "../ui";

export interface PriceMove {
  symbol: string;
  prev: number;
  now: number;
  pct: number | null;
}

/** Assets whose oracle price differs between the end of the previous block and the transaction. */
export function priceMoves(ev: Evidence | null): PriceMove[] {
  if (!ev) return [];
  const seen = new Set<string>();
  const out: PriceMove[] = [];
  for (const r of ev.ledger.rows) {
    if (!r.price.changed || r.price.prev_usd == null || seen.has(r.symbol)) continue;
    seen.add(r.symbol);
    out.push({ symbol: r.symbol, prev: r.price.prev_usd, now: r.price.tx_usd, pct: changePct(r.price.prev_usd, r.price.tx_usd) });
  }
  return out;
}

const REASON: Record<RuleInfo["reason"], string> = {
  half: "Hệ số trên 0,95 và cả thế chấp lẫn nợ của cặp tài sản này đều từ $2.000 trở lên, nên luật V3 chỉ cho trả tối đa 50% tổng nợ của ví.",
  full_low_hf: "Hệ số từ 0,95 trở xuống, nên luật V3 cho trả toàn bộ khoản nợ của tài sản này.",
  full_small: "Thế chấp hoặc nợ của cặp tài sản này dưới $2.000, nên luật V3 cho trả toàn bộ khoản nợ của tài sản này.",
};

function Check({ ok, children }: { ok: boolean; children: React.ReactNode }) {
  return (
    <li className={ok ? "ok" : "no"}>
      <b aria-hidden>{ok ? "✓" : "✗"}</b> {children}
    </li>
  );
}

/** Where the actual repayment sits between "enough to restore HF 1.0" and "most the rules allow". */
export function RuleScale({ rule }: { rule: RuleInfo }) {
  const top = Math.max(rule.actual, rule.max_allowed) || 1;
  const at = (v: number) => `${Math.min(100, Math.max(0, (v / top) * 100))}%`;
  const i = rule.inputs;
  return (
    <div className="lx-scale-block">
      <div className="lx-scale" role="img" aria-label="Mức nợ tối thiểu, nợ thực trả và mức tối đa luật cho phép">
        <div className="lx-scale-fill" style={{ width: at(rule.actual) }} />
        {rule.minimum != null && <i className="tick min" style={{ left: at(rule.minimum) }} />}
        <i className="tick max" style={{ left: at(rule.max_allowed) }} />
      </div>
      <div className="lx-scale-legend">
        {rule.minimum != null && (
          <div>
            <i className="dot min" />
            <span>Mức tối thiểu để hệ số về đúng 1,0</span>
            <b>
              {amount(rule.minimum)} {rule.symbol}
            </b>
          </div>
        )}
        <div>
          <i className="dot actual" />
          <span>Người thanh lý đã trả</span>
          <b>
            {amount(rule.actual)} {rule.symbol}
          </b>
        </div>
        <div>
          <i className="dot max" />
          <span>Luật V3 cho phép tối đa ({rule.regime === "50%" ? "50% tổng nợ" : "toàn bộ nợ của tài sản này"})</span>
          <b>
            {amount(rule.max_allowed)} {rule.symbol}
          </b>
        </div>
      </div>
      <p className="lx-legend">
        {rule.actual_share_of_max != null && (
          <>
            Người thanh lý đã trả <b>{pct(rule.actual_share_of_max * 100, 2)}</b> mức tối đa mà luật cho phép
            {rule.minimum != null && <> và gấp {times(rule.actual / rule.minimum)} mức tối thiểu</>}.{" "}
          </>
        )}
        {REASON[rule.reason]}
      </p>
      <ul className="lx-checks-list">
        <Check ok={i.hf_above_095}>
          Hệ số {num(i.hf, 5)} {i.hf_above_095 ? "cao hơn" : "không cao hơn"} 0,95
        </Check>
        <Check ok={i.collateral_at_least_2000}>
          Thế chấp của cặp này {usd(i.reserve_collateral_usd, 0)} {i.collateral_at_least_2000 ? "từ" : "dưới"} $2.000
        </Check>
        <Check ok={i.debt_at_least_2000}>
          Nợ của cặp này {usd(i.reserve_debt_usd, 0)} {i.debt_at_least_2000 ? "từ" : "dưới"} $2.000
        </Check>
      </ul>
      <p className="lx-legend">
        Quy tắc đọc từ{" "}
        <ExtLink href="https://aave.com/help/borrowing/liquidations">trang trợ giúp của Aave</ExtLink>: “Up to 50% of total debt can be liquidated when the health factor is above 0.95”
        và “Up to 100% of debt can be liquidated when the health factor is 0.95 or below”. Mức tối đa ở đây chỉ tính giới hạn của hệ số close factor; còn có giới hạn thứ hai là số thế
        chấp mà ví có.
      </p>
    </div>
  );
}

/** What each side of the same transaction gained or lost. */
export function Parties({ p, d }: { p: Evidence["parties"]; d: CaseDetail }) {
  const g = p.liquidator.gas;
  return (
    <div>
      <p className="lx-legend">
        Cùng một giao dịch, nhìn từ ba phía. Thế chấp bị lấy {usd(p.borrower.collateral_lost_usd)} = nợ được xóa {usd(p.borrower.debt_removed_usd)} + phần thưởng{" "}
        {usd(p.borrower.bonus_lost_usd)}; phần thưởng này chia cho người thanh lý {usd(d.waterfall.liquidator_bonus_usd)} và giao thức {usd(p.protocol.fee_usd)}.
      </p>
      <div className="lx-parties">
        <Card className="lx-card">
          <h3>Người vay</h3>
          <ul>
            <li>
              Mất thế chấp trị giá <b>{usd(p.borrower.collateral_lost_usd)}</b>
            </li>
            <li>
              Được xóa nợ trị giá <b>{usd(p.borrower.debt_removed_usd)}</b>
            </li>
            <li>
              Chênh lệch (phần thưởng) <b>{usd(p.borrower.bonus_lost_usd)}</b>
            </li>
            <li>
              Hệ số: {hf(p.borrower.hf_before)} → {p.borrower.hf_after == null ? "hết nợ" : hf(p.borrower.hf_after)}
            </li>
          </ul>
        </Card>
        <Card className="lx-card">
          <h3>Người thanh lý</h3>
          <ul>
            <li>
              Nhận phần thưởng <b>{usd(p.liquidator.gross_bonus_usd)}</b> (đã trừ phí giao thức)
            </li>
            {g.available && (
              <li>
                Phí gas của giao dịch <b>{usd(g.cost_usd)}</b> ({num(g.gas_used, 0)} gas × {num(g.gas_price_gwei, 3)} gwei)
                {g.events_in_tx != null && g.events_in_tx > 1 && ` · giao dịch có ${g.events_in_tx} vụ thanh lý nên phí gas dùng chung`}
              </li>
            )}
            {p.liquidator.net_after_gas_usd != null && (
              <li>
                Còn lại sau gas <b>{usd(p.liquidator.net_after_gas_usd)}</b>
              </li>
            )}
          </ul>
          <p className="lx-card-note">{p.liquidator.note}</p>
        </Card>
        <Card className="lx-card">
          <h3>Giao thức Aave</h3>
          <ul>
            <li>
              Thu phí <b>{usd(p.protocol.fee_usd)}</b>
            </li>
            <li>
              Tỉ lệ thế chấp / nợ trước thanh lý: <b>{num(p.protocol.collateral_ratio, 3)}</b>
            </li>
            <li>
              {p.protocol.bad_debt ? (
                <Badge tone="danger">Có nợ xấu</Badge>
              ) : (
                <>
                  Không phát sinh nợ xấu <span className="lx-muted">(vẫn còn thế chấp sau thanh lý)</span>
                </>
              )}
            </li>
          </ul>
        </Card>
      </div>
    </div>
  );
}

/** Three outside sources, quoted verbatim, that disagree about whether the rule is a problem. */
export function Perspectives({ sources }: { sources: Evidence["sources"] }) {
  return (
    <div className="lx-section">
      <div className="section-heading">
        <div className="section-eyebrow">CÁC GÓC NHÌN KHÁC NHAU</div>
        <h2>Cùng một cơ chế, đánh giá của chính Aave và các bên phân tích</h2>
        <p>
          Phần “thanh lý thừa” là hệ quả của luật close factor, không phải lỗi của ai. Dưới đây là ba nguồn bên ngoài, trích nguyên văn bằng tiếng Anh. Đã đọc ngày {sources.checked_on}; hãy mở liên kết để
          tự đối chiếu.
        </p>
      </div>
      <div className="lx-quotes">
        {sources.items.map((s) => (
          <Card className="lx-card" key={s.id}>
            <Badge tone={s.id === "chaoslabs-v4" ? "warning" : s.id === "aave-help" ? "neutral" : "cyan"}>{s.side}</Badge>
            <h3>{s.title}</h3>
            {s.quotes.map((q) => (
              <blockquote key={q} lang="en">
                “{q}”
              </blockquote>
            ))}
            <ExtLink href={s.url}>Mở nguồn</ExtLink>
          </Card>
        ))}
      </div>
    </div>
  );
}

export function SeeEvidence({ onOpen, children = "Xem bằng chứng" }: { onOpen: () => void; children?: React.ReactNode }) {
  return (
    <button type="button" className="lx-link" onClick={onOpen}>
      {children} →
    </button>
  );
}

export { KindBadge };
