import { shortAddr, shortTx, num } from "../format";
import { href, navigate, useRoute } from "../router";
import { Badge, Button, Callout, Card, ErrorState, Loading, PageShell } from "../ui";
import { ExcessLegend, LiquidationTable, PAGE, SearchBar, useLookup, useRows } from "./shared";

export default function Lookup({ connected }: { connected: string }) {
  const { params } = useRoute();
  const lookup = useLookup(params);
  const { events, summaries, limit, more } = useRows(lookup, `${params.tx}|${params.address}|${params.window}|${params.days}`);
  const asked = Boolean(params.tx || params.address);
  const pending = events.length > limit ? Math.min(PAGE, events.length - limit) : 0;

  return (
    <PageShell
      title="Tra cứu thanh lý"
      subtitle="Dữ liệu thật từ Aave V3 Core. Chọn một vụ để xem nguyên nhân, dòng tiền và phần bị lấy thừa."
    >
      <SearchBar path="/lookup" params={params} allowTx connected={connected} submitLabel="Phân tích →" />

      {!asked && (
        <Card className="search-state">
          <div>
            <strong>Chưa có truy vấn</strong>
            <p>Nhập địa chỉ ví hoặc mã giao dịch ở trên, hoặc quay về trang chủ để xem các giai đoạn đã phân tích.</p>
          </div>
          <Button kind="secondary" onClick={() => navigate("/")}>
            Về trang chủ
          </Button>
        </Card>
      )}

      {lookup.status === "loading" && (
        <Loading
          title="Đang quét các vụ thanh lý"
          note="Các cửa sổ đã quét trước đó trả về gần như tức thì; cửa sổ mới có thể mất vài chục giây."
        />
      )}
      {lookup.status === "error" && <ErrorState error={lookup.error} onRetry={lookup.retry} />}

      {lookup.status === "ok" && (
        <>
          <div className="result-head">
            <div>
              <h2>{lookup.data.total === 0 ? "Không có vụ thanh lý nào" : `${num(lookup.data.total, 0)} vụ thanh lý`}</h2>
              <p>
                {lookup.data.kind === "wallet"
                  ? `Ví ${shortAddr(lookup.data.address)} · ${lookup.data.windowLabel} · khối ${num(lookup.data.from, 0)}–${num(lookup.data.to, 0)}`
                  : `Giao dịch ${shortTx(lookup.data.tx)}`}
              </p>
            </div>
            <Badge tone="cyan">Dữ liệu thật · Ethereum</Badge>
          </div>

          {lookup.data.events.length > 0 && (
            <Card className="table-card">
              <LiquidationTable events={lookup.data.events} summaries={summaries} />
            </Card>
          )}
          {lookup.data.events.length > 0 && <ExcessLegend />}
          {pending > 0 && (
            <div className="page-action">
              <Button kind="secondary" onClick={more}>
                Tính số liệu cho {pending} vụ tiếp theo ({limit}/{events.length} đã tính)
              </Button>
            </div>
          )}
          {lookup.data.truncated && (
            <div className="filter-feedback">
              Có {num(lookup.data.total, 0)} vụ, chỉ hiển thị {num(lookup.data.events.length, 0)} vụ đầu tiên.
            </div>
          )}

          <Callout
            title={lookup.data.total === 0 ? "Không thấy vụ thanh lý nào trong cửa sổ này" : "Không thấy sự kiện bạn đang tìm?"}
            action={
              lookup.data.kind === "wallet" ? (
                <Button
                  kind="secondary"
                  onClick={() => navigate("/wallet", { address: lookup.data.kind === "wallet" ? lookup.data.address : "", window: params.window, days: params.days })}
                >
                  Xem hồ sơ ví →
                </Button>
              ) : undefined
            }
          >
            Không có vụ thanh lý trong cửa sổ này không có nghĩa là ví chưa từng bị thanh lý. Hãy thử cửa sổ thời gian khác.{" "}
            <a className="lx-link" href={href("/")}>
              Về trang chủ
            </a>
          </Callout>
        </>
      )}
    </PageShell>
  );
}
