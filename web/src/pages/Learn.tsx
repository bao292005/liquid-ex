import { useState } from "react";
import { introScenario, type IntroInput } from "../explain";
import { hf, num, pct, usd } from "../format";
import { navigate } from "../router";
import { SAMPLE_CASE } from "../samples";
import { Columns, FlowBar, Term } from "../story";
import { Badge, Button, Card, PageShell, SectionTitle, Slider } from "../ui";
import { caseParams } from "./Home";

/** A made-up position, chosen so a ~20% drop crosses HF 1 and a ~25% drop crosses 0.95. */
const EXAMPLE: Omit<IntroInput, "dropPct"> = { units: 10, price: 3000, threshold: 0.825, debtUsd: 20000, bonus: 0.05 };

const CONCEPTS: { id: "hf" | "lt" | "cf" | "bonus"; title: string; body: string }[] = [
  {
    id: "hf",
    title: "Hệ số an toàn (HF)",
    body: "Thế chấp đã nhân ngưỡng chia cho nợ. Trên 1,0: an toàn. Dưới 1,0: ai cũng được quyền thanh lý ví bạn. Giá thế chấp giảm hoặc giá khoản vay tăng đều làm hệ số giảm.",
  },
  {
    id: "lt",
    title: "Ngưỡng thanh lý",
    body: "Không phải toàn bộ thế chấp được tính để đỡ nợ. Với ngưỡng 82,5%, thế chấp $100 chỉ đỡ được $82,5 nợ. Mỗi tài sản có ngưỡng riêng.",
  },
  {
    id: "cf",
    title: "Close factor: 50% hay 100%",
    body: "Mỗi lần thanh lý chỉ được trả tối đa một phần nợ. Aave V3: tới 50% khi hệ số còn trên 0,95; tới 100% khi hệ số từ 0,95 trở xuống hoặc khoản nhỏ dưới $2.000.",
  },
  {
    id: "bonus",
    title: "Thưởng thanh lý",
    body: "Người thanh lý trả nợ hộ bạn và lấy lại thế chấp nhiều hơn số đã trả (thường thêm 4–10%). Phần thêm đó là thiệt hại của bạn; nợ được trả thì không phải thiệt hại.",
  },
];

export default function Learn() {
  const [drop, setDrop] = useState(0);
  const r = introScenario({ ...EXAMPLE, dropPct: drop });
  const start = introScenario({ ...EXAMPLE, dropPct: 0 });

  return (
    <PageShell title="Thanh lý là gì?" subtitle="Giải thích bằng một ví dụ tự đặt. Kéo thanh trượt để xem điều gì xảy ra khi giá thế chấp giảm.">
      <Card className="detail-panel lx-learn">
        <div className="lx-learn-head">
          <SectionTitle
            eyebrow="VÍ DỤ (SỐ TỰ ĐẶT, KHÔNG PHẢI DỮ LIỆU THẬT)"
            title={`Bạn gửi ${num(EXAMPLE.units, 0)} ETH (giá ${usd(EXAMPLE.price, 0)}) và vay ${usd(EXAMPLE.debtUsd, 0)} USDC`}
            description={`Ngưỡng thanh lý của ETH trong ví dụ là ${pct(EXAMPLE.threshold * 100, 1)}, thưởng thanh lý ${pct(EXAMPLE.bonus * 100, 0)}. Hệ số ban đầu ${hf(start.hf, 3)}: giá ETH giảm khoảng ${pct(start.breakEvenDropPct, 1)} là hệ số chạm 1,0.`}
          />
          <Badge tone="warning">Ví dụ</Badge>
        </div>

        <div className="lx-learn-grid">
          <div>
            <Slider
              label="Giá ETH giảm"
              value={-drop}
              min={-50}
              max={0}
              display={`−${drop}% · ${usd(r.priceNow, 0)}`}
              onChange={(v) => setDrop(-v)}
            />
            <div className={`lx-learn-hf text-${r.liquidatable ? "danger" : r.hf < 1.1 ? "warning" : "safe"}`}>
              <span>
                <Term id="hf">Hệ số an toàn</Term>
              </span>
              <strong>{hf(r.hf, 3)}</strong>
              <Badge tone={r.liquidatable ? "danger" : r.hf < 1.1 ? "warning" : "safe"}>
                {r.liquidatable ? "Dưới 1,0: có thể bị thanh lý" : r.hf < 1.1 ? "Sát ngưỡng" : "An toàn"}
              </Badge>
            </div>
            <p className="lx-legend">
              Thế chấp bây giờ trị giá <b>{usd(r.collateralUsd, 0)}</b>, nhưng chỉ <b>{usd(r.weightedUsd, 0)}</b> (×{pct(EXAMPLE.threshold * 100, 1)}) được tính để đỡ khoản nợ{" "}
              <b>{usd(EXAMPLE.debtUsd, 0)}</b>. Khi cột trái thấp hơn vạch đứt (mức nợ), hệ số xuống dưới 1,0.
            </p>
          </div>
          <Columns weighted={r.weightedUsd} debt={EXAMPLE.debtUsd} scaleMax={start.weightedUsd} />
        </div>

        {r.liquidatable ? (
          <div className="lx-learn-liq">
            <h3>Người thanh lý vào cuộc</h3>
            <p className="lx-legend">
              Hệ số {hf(r.hf, 3)} {r.closeFactor === 0.5 ? "còn trên 0,95, nên chỉ được trả tối đa 50% nợ" : "đã từ 0,95 trở xuống, nên được trả tới 100% nợ"} (
              <Term id="cf">close factor</Term>). Người thanh lý trả <b>{usd(r.repaidUsd, 0)}</b> nợ hộ bạn và lấy <b>{usd(r.seizedUsd, 0)}</b> ETH của bạn, tức thêm{" "}
              <b className="text-warning">{usd(r.bonusUsd, 0)}</b> <Term id="bonus">thưởng thanh lý</Term>.
            </p>
            <FlowBar
              label="Thế chấp bị lấy"
              total={r.seizedUsd}
              segments={[
                { key: "debt", label: "Nợ được trả hộ", usd: r.repaidUsd, share: r.repaidUsd / r.seizedUsd },
                { key: "liquidator", label: "Thưởng người thanh lý (bạn mất)", usd: r.bonusUsd, share: r.bonusUsd / r.seizedUsd },
              ]}
            />
            <p className="lx-legend">
              Sau thanh lý: {r.hfAfter == null ? "nợ đã được trả hết" : <>hệ số còn <b>{hf(r.hfAfter, 3)}</b></>}. Bạn giữ phần thế chấp còn lại; khoản đã vay vẫn là của bạn.
              Ví dụ này bỏ qua phí giao thức (một phần nhỏ của thưởng).
            </p>
          </div>
        ) : (
          <p className="lx-learn-calm lx-legend">Kéo thanh trượt quá khoảng −{num(start.breakEvenDropPct, 0)}% để thấy một vụ thanh lý.</p>
        )}
      </Card>

      <div className="section-row">
        <SectionTitle eyebrow="BỐN KHÁI NIỆM" title="Đủ để đọc một vụ thanh lý thật" />
      </div>
      <div className="lx-concepts">
        {CONCEPTS.map((c) => (
          <Card className="lx-card" key={c.id}>
            <h3>{c.title}</h3>
            <p>{c.body}</p>
          </Card>
        ))}
      </div>

      <div className="callout">
        <div>
          <strong>Xem một vụ thật theo đúng bốn bước này</strong>
          <p>Trước đó · cú sốc giá · thanh lý · lẽ ra có thể khác.</p>
        </div>
        <Button kind="secondary" onClick={() => navigate("/case", caseParams(SAMPLE_CASE))}>
          Mở ca ví dụ →
        </Button>
      </div>
    </PageShell>
  );
}
