import { useId, useState, type KeyboardEvent, type ReactNode } from "react";
import { ApiFailure } from "./api";

export type Tone = "danger" | "warning" | "safe" | "cyan" | "violet" | "neutral";

export function Button({
  children,
  onClick,
  kind = "primary",
  className = "",
  disabled = false,
  type = "button",
}: {
  children: ReactNode;
  onClick?: () => void;
  kind?: "primary" | "secondary" | "ghost";
  className?: string;
  disabled?: boolean;
  type?: "button" | "submit";
}) {
  return (
    <button type={type} className={`btn btn-${kind} ${className}`} onClick={onClick} disabled={disabled}>
      {children}
    </button>
  );
}

export function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: Tone }) {
  return (
    <span className={`badge badge-${tone}`}>
      <span className="badge-dot" />
      {children}
    </span>
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`card ${className}`}>{children}</div>;
}

export function Metric({ label, value, tone = "neutral", note }: { label: ReactNode; value: string; tone?: Tone; note?: string }) {
  return (
    <Card className="metric">
      <div className="metric-label">{label}</div>
      <div className={`metric-value text-${tone}`}>{value}</div>
      {note && <div className="metric-note">{note}</div>}
    </Card>
  );
}

export function SectionTitle({ eyebrow, title, description }: { eyebrow?: string; title: string; description?: string }) {
  return (
    <div className="section-heading">
      {eyebrow && <div className="section-eyebrow">{eyebrow}</div>}
      <h2>{title}</h2>
      {description && <p>{description}</p>}
    </div>
  );
}

export function Field({
  placeholder,
  value,
  onChange,
  onEnter,
  label,
  invalid = false,
}: {
  placeholder: string;
  value: string;
  onChange: (value: string) => void;
  onEnter?: () => void;
  label: string;
  invalid?: boolean;
}) {
  return (
    <input
      className="field"
      aria-label={label}
      aria-invalid={invalid || undefined}
      placeholder={placeholder}
      value={value}
      spellCheck={false}
      autoComplete="off"
      onChange={(e) => onChange(e.target.value)}
      onKeyDown={(e) => e.key === "Enter" && onEnter?.()}
    />
  );
}

export function Select({
  children,
  value,
  onChange,
  label,
}: {
  children: ReactNode;
  value: string;
  onChange: (value: string) => void;
  label: string;
}) {
  return (
    <select className="field select" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      {children}
    </select>
  );
}

export function PageShell({
  title,
  subtitle,
  children,
  actions,
  className = "",
}: {
  title: ReactNode;
  subtitle: ReactNode;
  children: ReactNode;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <main className={`page ${className}`}>
      <div className="page-head">
        <div>
          <div className="section-eyebrow">PHÂN TÍCH AAVE · ETHEREUM</div>
          <h1>{title}</h1>
          <p>{subtitle}</p>
        </div>
        {actions}
      </div>
      {children}
    </main>
  );
}

export function Callout({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="callout">
      <div>
        <strong>{title}</strong>
        <p>{children}</p>
      </div>
      {action}
    </div>
  );
}

export function Loading({ title, note }: { title: string; note?: string }) {
  return (
    <Card className="search-state loading-state" >
      <span className="loader" />
      <div role="status">
        <strong>{title}</strong>
        {note && <p>{note}</p>}
      </div>
    </Card>
  );
}

export function ErrorState({ error, onRetry, title = "Không tải được dữ liệu" }: { error: ApiFailure; onRetry?: () => void; title?: string }) {
  const retryable = error.status === 0 || error.status >= 500;
  return (
    <Card className="search-state lx-error">
      <div role="alert">
        <strong>{title}</strong>
        <p>{error.message}</p>
      </div>
      {onRetry && retryable && (
        <Button kind="secondary" onClick={onRetry}>
          Thử lại
        </Button>
      )}
    </Card>
  );
}

/** Keyboard and click handlers that make a table row behave like a link. */
export function rowLink(open: () => void) {
  return {
    onClick: open,
    tabIndex: 0,
    role: "link",
    onKeyDown: (e: KeyboardEvent) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        open();
      }
    },
    className: "clickable",
  };
}

export function Slider({
  label,
  value,
  min,
  max,
  step = 1,
  display,
  onChange,
  onCommit,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  display: string;
  onChange: (v: number) => void;
  onCommit?: () => void;
}) {
  const id = useId();
  return (
    <label className="slider-control" htmlFor={id}>
      <span>
        <b>{label}</b>
        <strong>{display}</strong>
      </span>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        onPointerUp={onCommit}
        onKeyUp={onCommit}
      />
      <div>
        <small>{min}%</small>
        <small>{max > 0 ? `+${max}%` : `${max}%`}</small>
      </div>
    </label>
  );
}

export function ModalShell({ children, onClose }: { children: ReactNode; onClose: () => void }) {
  return (
    <div
      className="modal-overlay"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal" role="dialog" aria-modal="true">
        <button className="modal-close" onClick={onClose} aria-label="Đóng">
          ×
        </button>
        {children}
      </div>
    </div>
  );
}

// ---- Provenance: what kind of statement is this, and how can a reader check it? --------------

export type Kind = "observed" | "derived" | "assumed";

export const KIND_INFO: Record<Kind, { label: string; tone: Tone; help: string }> = {
  observed: { label: "Đọc từ chain", tone: "cyan", help: "Số do blockchain ghi lại hoặc trả về. Bạn có thể tự đọc lại." },
  derived: { label: "Suy ra bằng công thức", tone: "violet", help: "Tính từ số đọc từ chain bằng công thức nêu rõ. Bạn có thể tự tính lại." },
  assumed: { label: "Giả định", tone: "warning", help: "Phụ thuộc vào một giả định hoặc định nghĩa, không phải điều đã xảy ra." },
};

export function KindBadge({ kind }: { kind: Kind }) {
  const k = KIND_INFO[kind];
  return (
    <span title={k.help}>
      <Badge tone={k.tone}>{k.label}</Badge>
    </span>
  );
}

/** A shell command with a copy button. The text is also selectable by a single click. */
export function CopyCmd({ cmd, label, hint }: { cmd: string; label?: string; hint?: string }) {
  const [state, setState] = useState<"idle" | "done" | "failed">("idle");
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(cmd);
      setState("done");
    } catch {
      setState("failed");
    }
    window.setTimeout(() => setState("idle"), 2200);
  };
  return (
    <div className="lx-cmd">
      {label && <div className="lx-cmd-label">{label}</div>}
      <div className="lx-cmd-row">
        <pre>
          <code>{cmd}</code>
        </pre>
        <button type="button" onClick={copy} aria-label={`Sao chép lệnh${label ? `: ${label}` : ""}`}>
          {state === "done" ? "Đã sao chép" : state === "failed" ? "Hãy chọn và sao chép tay" : "Sao chép"}
        </button>
      </div>
      {hint && <div className="lx-cmd-hint">{hint}</div>}
    </div>
  );
}

export function Disclosure({ summary, children, open = false }: { summary: ReactNode; children: ReactNode; open?: boolean }) {
  return (
    <details className="lx-details" open={open}>
      <summary>{summary}</summary>
      <div className="lx-details-body">{children}</div>
    </details>
  );
}

export function ExtLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a className="lx-link" href={href} target="_blank" rel="noopener noreferrer">
      {children} ↗
    </a>
  );
}

export function scrollToId(id: string) {
  document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
}
