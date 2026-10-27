// Small hand-written SVG visuals for the plain-language views. Text stays in HTML (readable sizes);
// SVG only draws bars and lines.
import { useId, type ReactNode } from "react";
import { GLOSSARY, ZONE_TONE, barWidths, displayWidths, dotDomain, dotPos, hfZone, type Segment, type TermId } from "./explain";
import { hf, usd } from "./format";

/** A word with a short explanation on hover or keyboard focus. */
export function Term({ id, children }: { id: TermId; children?: ReactNode }) {
  const tip = useId();
  const g = GLOSSARY[id];
  return (
    <span className="lx-term" tabIndex={0} aria-describedby={tip}>
      {children ?? g.term}
      <span className="lx-term-tip" role="tooltip" id={tip}>
        <b>{g.term}.</b> {g.text}
      </span>
    </span>
  );
}

/**
 * Two columns: collateral x liquidation threshold vs debt. HF is their ratio; the weighted column
 * turns amber near 1 and red below 1. `scaleMax` lets two snapshots share one scale.
 */
export function Columns({
  weighted,
  debt,
  scaleMax,
  caption,
}: {
  weighted: number;
  debt: number;
  scaleMax?: number;
  caption?: ReactNode;
}) {
  const top = Math.max(scaleMax ?? 0, weighted, debt) || 1;
  const h = (v: number) => (Math.max(0, v) / top) * 100;
  const ratio = debt > 0 ? weighted / debt : null;
  const zone = hfZone(ratio) ?? "safe";
  const tone = ZONE_TONE[zone];
  return (
    <div className="lx-cols">
      <div className="lx-cols-plot" role="img" aria-label={`Thế chấp đã nhân ngưỡng ${usd(weighted, 0)}, nợ ${usd(debt, 0)}, hệ số ${hf(ratio, 3)}`}>
        <svg viewBox="0 0 100 100" preserveAspectRatio="none">
          <rect x="12" y={100 - h(weighted)} width="30" height={h(weighted)} rx="1.5" className={`lx-fill-${tone}`} />
          <rect x="58" y={100 - h(debt)} width="30" height={h(debt)} rx="1.5" className="lx-fill-debt" />
          <line x1="4" x2="96" y1={100 - h(debt)} y2={100 - h(debt)} className="lx-threshold" />
        </svg>
      </div>
      <div className="lx-cols-labels">
        <div>
          <span>
            Thế chấp × <Term id="lt">ngưỡng thanh lý</Term>
          </span>
          <b>{usd(weighted, 0)}</b>
        </div>
        <div>
          <span>Nợ</span>
          <b>{usd(debt, 0)}</b>
        </div>
      </div>
      <div className={`lx-cols-hf text-${tone}`}>
        <Term id="hf">Hệ số</Term> = {usd(weighted, 0)} ÷ {usd(debt, 0)} = <b>{hf(ratio, 3)}</b>
      </div>
      {caption && <p className="lx-cols-caption">{caption}</p>}
    </div>
  );
}

const SEG_CLASS: Record<Segment["key"], string> = { debt: "lx-fill-debt", liquidator: "lx-fill-warning", fee: "lx-fill-violet" };

/** Seized collateral as one stacked bar: debt repaid + liquidator's bonus + protocol fee. */
export function FlowBar({ segments, total, label }: { segments: Segment[]; total: number; label: string }) {
  const widths = displayWidths(segments.map((s) => s.share));
  let x = 0;
  return (
    <div className="lx-flow">
      <div className="lx-flow-total">
        <span>{label}</span>
        <b>{usd(total, 0)}</b>
      </div>
      <svg className="lx-flow-bar" viewBox="0 0 100 10" preserveAspectRatio="none" role="img" aria-label={segments.map((s) => `${s.label} ${usd(s.usd, 0)}`).join(", ")}>
        {segments.map((s, i) => {
          const r = <rect key={s.key} x={x} y="0" width={Math.max(0, widths[i] - (widths[i] > 0 ? 0.4 : 0))} height="10" className={SEG_CLASS[s.key]} />;
          x += widths[i];
          return r;
        })}
      </svg>
      <div className="lx-flow-legend">
        {segments.map((s) => (
          <div key={s.key}>
            <i className={`lx-swatch ${SEG_CLASS[s.key]}`} />
            <span>{s.label}</span>
            <b>{usd(s.usd, s.usd < 100 ? 2 : 0)}</b>
          </div>
        ))}
      </div>
    </div>
  );
}

/** Horizontal bars for a few amounts; log scale (and says so) when they differ a lot. */
export function CompareBars({ rows }: { rows: { label: ReactNode; value: number; text: string; tone: "cyan" | "violet" | "warning" }[] }) {
  const { log, widths } = barWidths(rows.map((r) => r.value));
  return (
    <div className="lx-bars">
      {rows.map((r, i) => (
        <div key={i} className="lx-bars-row">
          <span>{r.label}</span>
          <svg viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden>
            <rect x="0" y="0" width="100" height="10" className="lx-fill-track" />
            <rect x="0" y="0" width={widths[i]} height="10" className={`lx-fill-${r.tone}`} />
          </svg>
          <b>{r.text}</b>
        </div>
      ))}
      {log && <p className="lx-legend">Chênh lệch rất lớn nên thanh dùng thang logarit (mỗi nấc là gấp 10 lần); số bên phải là số thật.</p>}
    </div>
  );
}

/** One row per spoke: V3 dot -> V4 dot on a shared axis. */
export function DotPlot({
  rows,
  fmt,
  label,
}: {
  rows: { name: string; v3: number; v4: number; note?: string }[];
  fmt: (v: number) => string;
  label: string;
}) {
  const domain = dotDomain(rows.flatMap((r) => [r.v3, r.v4]));
  return (
    <div className="lx-dotplot" role="img" aria-label={label}>
      <div className="lx-dotplot-legend">
        <span>
          <i className="lx-dot neutral" /> V3 (thực tế)
        </span>
        <span>
          <i className="lx-dot violet" /> V4 (mô phỏng)
        </span>
      </div>
      {rows.map((r) => {
        const a = dotPos(r.v3, domain);
        const b = dotPos(r.v4, domain);
        const tone = r.v4 < r.v3 ? "safe" : r.v4 > r.v3 ? "danger" : "neutral";
        return (
          <div key={r.name} className="lx-dotplot-row">
            <span>
              <b>{r.name}</b>
              {r.note && <small>{r.note}</small>}
            </span>
            <div className="lx-dotplot-track">
              <svg viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden>
                <line x1={Math.min(a, b)} x2={Math.max(a, b)} y1="5" y2="5" className={`lx-dotplot-link ${tone}`} />
              </svg>
              <i className="lx-dot neutral" style={{ left: `${a}%` }} title={`V3 ${fmt(r.v3)}`} />
              <i className="lx-dot violet big-ish" style={{ left: `${b}%` }} title={`V4 ${fmt(r.v4)}`} />
            </div>
            <span className="lx-dotplot-values">
              {fmt(r.v3)} → <b>{fmt(r.v4)}</b>
            </span>
          </div>
        );
      })}
      <div className="lx-dotplot-axis">
        <span>{fmt(domain[0])}</span>
        <span>{fmt(domain[1])}</span>
      </div>
    </div>
  );
}
