import { useRef, useState } from "react";
import { api, isAbort } from "../api";
import { dateSpan, isAddress, isTx, num, usdShort } from "../format";
import { useMeta } from "../hooks";
import { navigate } from "../router";
import { INCIDENT_CASE, SAMPLE_CASE } from "../samples";
import { Badge, Button, Callout, Card, Field, SectionTitle } from "../ui";

type Status = "idle" | "invalid" | "loading" | "error";

const EVENT_TITLE: Record<string, string> = {
  oct2025: "Làn sóng tháng 10/2025",
  dec2025: "Giai đoạn yên tĩnh",
  jan2026: "Đợt thanh lý đầu năm 2026",
};
const EVENT_ORDER = ["oct2025", "dec2025", "jan2026"];

export const caseParams = (c: { tx: string; user?: string; logIndex?: number }, extra: Record<string, string> = {}) => ({
  tx: c.tx,
  user: c.user,
  log: c.logIndex === undefined ? undefined : String(c.logIndex),
  ...extra,
});

export default function Home({ connected }: { connected: string }) {
  const meta = useMeta();
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<Status>("idle");
  const [message, setMessage] = useState("");
  const controller = useRef<AbortController | null>(null);

  const run = async () => {
    const q = query.trim();
    controller.current?.abort();
    if (isTx(q)) {
      const c = new AbortController();
      controller.current = c;
      setStatus("loading");
      try {
        const r = await api.txEvents(q, c.signal);
        if (r.events.length === 1) {
          const ev = r.events[0];
          navigate("/case", { tx: r.tx, user: ev.user, log: String(ev.log_index) });
        } else {
          navigate("/lookup", { tx: r.tx });
        }
      } catch (e) {
        if (isAbort(e)) return;
        setStatus("error");
        setMessage(e instanceof Error ? e.message : "Đã xảy ra lỗi.");
      }
      return;
    }
    if (isAddress(q)) {
      navigate("/lookup", { address: q, window: "jan2026" });
      return;
    }
    setStatus("invalid");
  };

  const windows = meta.status === "ok" ? meta.data.windows.filter((w) => EVENT_ORDER.includes(w.id)) : [];
  windows.sort((a, b) => EVENT_ORDER.indexOf(a.id) - EVENT_ORDER.indexOf(b.id));

  return (
    <main>
      <section className="hero">
        <Badge tone="cyan">AAVE · ETHEREUM</Badge>
        <h1 className="home-title">
          Vì sao tài sản của bạn <span>bị thanh lý?</span>
        </h1>
        <p className="hero-description">Dán mã giao dịch thanh lý hoặc địa chỉ ví để xem nguyên nhân, dòng tiền và phần bị lấy thừa.</p>
        <div className={`search-card ${status === "invalid" ? "has-error" : ""}`}>
          <Field
            label="Địa chỉ ví hoặc mã giao dịch"
            placeholder="Địa chỉ ví hoặc mã giao dịch · 0x..."
            value={query}
            onChange={(v) => {
              controller.current?.abort();
              setQuery(v);
              setStatus("idle");
            }}
            onEnter={run}
            invalid={status === "invalid"}
          />
          <Button onClick={run}>{status === "loading" ? "Đang tìm..." : "Phân tích thanh lý"}</Button>
        </div>
        <div className="search-meta">
          <span className={status === "invalid" ? "search-error visible" : "search-error"} role="alert">
            Cần mã giao dịch (0x + 64 ký tự) hoặc địa chỉ ví (0x + 40 ký tự).
          </span>
          <span>
            {connected && (
              <button onClick={() => setQuery(connected)} style={{ marginRight: 16 }}>
                Dùng địa chỉ đang chọn trong ví
              </button>
            )}
            <button onClick={() => navigate("/learn")} style={{ marginRight: 16 }}>
              Mới làm quen? Thanh lý là gì
            </button>
            <button onClick={() => navigate("/case", caseParams(SAMPLE_CASE))}>Xem một ca thật làm ví dụ</button>
          </span>
        </div>
        {status === "loading" && (
          <Card className="search-state loading-state">
            <span className="loader" />
            <div role="status">
              <strong>Đang đọc giao dịch</strong>
              <p>Kiểm tra sự kiện thanh lý trên Ethereum...</p>
            </div>
          </Card>
        )}
        {status === "error" && (
          <Card className="search-state lx-error">
            <div role="alert">
              <strong>Không mở được giao dịch</strong>
              <p>{message}</p>
            </div>
            <Button kind="secondary" onClick={() => navigate("/case", caseParams(SAMPLE_CASE))}>
              Xem ca ví dụ
            </Button>
          </Card>
        )}
      </section>

      <section className="content landing-content">
        <Callout
          title="Chưa rõ thanh lý là gì?"
          action={
            <Button kind="secondary" onClick={() => navigate("/learn")}>
              Xem giải thích bằng hình →
            </Button>
          }
        >
          Kéo thử giá thế chấp và xem hệ số an toàn, người thanh lý và phần thưởng hoạt động ra sao, với một ví dụ tự đặt.
        </Callout>
        <div className="new-user-guide">
          <span>Bắt đầu nhanh</span>
          <div>
            <b>01</b>Dán mã 0x
          </div>
          <i>→</i>
          <div>
            <b>02</b>Chọn một vụ
          </div>
          <i>→</i>
          <div>
            <b>03</b>Xem dòng tiền
          </div>
        </div>

        <div className="explore-grid">
          <button onClick={() => navigate("/case", caseParams(SAMPLE_CASE))}>
            <span>01</span>
            <strong>Nguyên nhân thanh lý</strong>
            <small>Giá, nguồn giá và hệ số an toàn</small>
            <b>Xem ca ví dụ →</b>
          </button>
          <button onClick={() => navigate("/case", caseParams(SAMPLE_CASE, { tab: "flow" }))}>
            <span>02</span>
            <strong>Dòng tiền</strong>
            <small>Nợ trả, tài sản bị lấy và phần thưởng</small>
            <b>Xem ca ví dụ →</b>
          </button>
          <button onClick={() => navigate("/simulate")}>
            <span>03</span>
            <strong>Thử kịch bản trên Aave V4</strong>
            <small>Đọc ví thật, kéo giá, xem hệ số an toàn</small>
            <b>Mở mô phỏng →</b>
          </button>
        </div>

        <div className="section-row featured-heading">
          <SectionTitle eyebrow="DỮ LIỆU THEO GIAI ĐOẠN" title="Ba giai đoạn đã được phân tích" />
        </div>
        <div className="event-grid">
          {windows.map((w) => (
            <Card className="event-card" key={w.id}>
              <div className="event-time">{dateSpan(w.start, w.end)}</div>
              <h3>{EVENT_TITLE[w.id] ?? w.label}</h3>
              <div className="event-metrics">
                <div>
                  <strong>{w.study ? num(w.study.cases, 0) : "—"}</strong>
                  <span>số vụ</span>
                </div>
                <div>
                  <strong>{w.study ? usdShort(w.study.repaid_usd) : "—"}</strong>
                  <span>nợ đã trả</span>
                </div>
              </div>
              <Button kind="ghost" onClick={() => navigate("/lookup", { window: w.id })}>
                Tra cứu trong giai đoạn này →
              </Button>
            </Card>
          ))}
          {meta.status === "loading" && <Card className="event-card">Đang tải...</Card>}
          {meta.status === "error" && <Card className="event-card lx-error">{meta.error.message}</Card>}
        </div>

        <Callout
          title="Một ca đáng xem: oracle báo sai giá (10/03/2026)"
          action={
            <Button kind="secondary" onClick={() => navigate("/case", caseParams(INCIDENT_CASE))}>
              Mở ca này →
            </Button>
          }
        >
          Trong khoảng 5 giờ, giá wstETH bị báo thấp hơn tỉ giá thật 2,85% và 22 ví bị thanh lý oan.
        </Callout>

        <div className="data-note">
          <span>Ghi chú dữ liệu</span>
          <p>
            Số vụ là số đã phân tích, đã loại các vụ lặp lại của cùng một ví trong cùng một khối. Mỗi lần tra cứu chỉ kiểm tra
            một cửa sổ thời gian.
          </p>
        </div>
      </section>
    </main>
  );
}
