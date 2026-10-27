import { useId } from "react";
import { ZONE_LABEL, hfZones, type Zone } from "./explain";
import { hf as fmtHf } from "./format";
import type { Tone } from "./ui";

export interface ChartPoint {
  x: number;
  y: number;
  tone?: Tone;
  title?: string;
}

const W = 1000;
const H = 260;
const PAD = 14;

/**
 * Health factor over time, drawn from real points (no smoothing: a straight segment is what was
 * measured). The dashed line is HF = 1.0, the liquidation threshold. Highlighted points are drawn
 * as HTML dots so they stay round whatever the container's aspect ratio.
 */
export function HfChart({
  points,
  highlight = [],
  left,
  right,
  label,
}: {
  points: ChartPoint[];
  highlight?: ChartPoint[];
  left: string;
  right: string;
  label: string;
}) {
  const gradient = useId();
  const all = [...points, ...highlight];
  if (all.length === 0) return null;

  const xs = all.map((p) => p.x);
  const ys = all.map((p) => p.y);
  const xMin = Math.min(...xs);
  const xMax = Math.max(...xs);
  const rawMin = Math.min(...ys, 1);
  const rawMax = Math.max(...ys, 1);
  const span = rawMax - rawMin || 0.05;
  const yMin = rawMin - span * 0.12;
  const yMax = rawMax + span * 0.12;

  const px = (x: number) => (xMax === xMin ? 50 : ((x - xMin) / (xMax - xMin)) * 100);
  const py = (y: number) => 100 - ((y - yMin) / (yMax - yMin)) * 100;
  const sx = (x: number) => PAD + (px(x) / 100) * (W - 2 * PAD);
  const sy = (y: number) => PAD + (py(y) / 100) * (H - 2 * PAD);

  const line = points.map((p, i) => `${i ? "L" : "M"}${sx(p.x).toFixed(1)} ${sy(p.y).toFixed(1)}`).join(" ");
  const area = points.length > 1 ? `${line} L${sx(points[points.length - 1].x).toFixed(1)} ${H} L${sx(points[0].x).toFixed(1)} ${H}Z` : "";
  const thresholdY = sy(1);

  return (
    <>
    <div className="lx-chart" role="img" aria-label={label}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none">
        <defs>
          <linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#7c5cff" stopOpacity=".3" />
            <stop offset="100%" stopColor="#7c5cff" stopOpacity="0" />
          </linearGradient>
        </defs>
        {hfZones(yMin, yMax).map((z) => (
          <rect key={z.zone} x="0" width={W} y={sy(z.to)} height={Math.max(0, sy(z.from) - sy(z.to))} className={`lx-zone ${z.zone}`} />
        ))}
        <line x1="0" x2={W} y1={thresholdY} y2={thresholdY} className="lx-threshold" />
        {area && <path d={area} fill={`url(#${gradient})`} />}
        {points.length > 1 && <path d={line} className="lx-line" />}
      </svg>
      <span className="lx-axis-y top">{fmtHf(rawMax, 4)}</span>
      <span className="lx-axis-y bottom">{fmtHf(rawMin, 4)}</span>
      <span className="lx-threshold-label" style={{ top: `${(thresholdY / H) * 100}%` }}>
        Ngưỡng thanh lý · 1,0
      </span>
      {[...points.filter((p) => p.title), ...highlight].map((p, i) => (
        <i
          key={i}
          className={`lx-dot ${p.tone ?? "neutral"} ${highlight.includes(p) ? "big" : ""}`}
          style={{ left: `${(sx(p.x) / W) * 100}%`, top: `${(sy(p.y) / H) * 100}%` }}
          title={p.title}
        />
      ))}
      <div className="lx-axis-x">
        <span>{left}</span>
        <span>{right}</span>
      </div>
    </div>
    <div className="lx-zone-legend">
        {(Object.keys(ZONE_LABEL) as Zone[]).map((z) => (
          <span key={z}>
            <i className={`lx-zone-swatch ${z}`} />
            {ZONE_LABEL[z]}
          </span>
        ))}
    </div>
    </>
  );
}
