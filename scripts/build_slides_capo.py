"""Dựng bộ slide PowerPoint "Mô phỏng thanh lý oan do Oracle CAPO (10/03/2026)".

Chạy: uv run python scripts/build_slides_capo.py   (cần extra mesa: uv sync --extra dev --extra mesa)
Đầu ra: docs/slide-capo-nhom4.pptx. Nội dung: docs/noi-dung-slide-capo.md. Hình: mesa_capo/*.png (chạy mesa trước).
"""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "slide-capo-nhom4.pptx"
IMG_MESA, IMG_SWEEP = ROOT / "mesa_capo" / "capo_mesa.png", ROOT / "mesa_capo" / "capo_sweep.png"

TEAL, NAVY, BROWN, RED = RGBColor(0x0E, 0x7C, 0x7B), RGBColor(0x1B, 0x21, 0x40), RGBColor(0xA8, 0x59, 0x0F), \
    RGBColor(0xD6, 0x3B, 0x3B)
CARD, GREY, WHITE = RGBColor(0xEE, 0xF3, 0xF5), RGBColor(0x5A, 0x63, 0x70), RGBColor(0xFF, 0xFF, 0xFF)
FONT = "Arial"

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]


def text(slide, x, y, w, h, s, size=18, color=NAVY, bold=False, align=PP_ALIGN.LEFT):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, line in enumerate(s.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        r = p.add_run()
        r.text = line
        r.font.size, r.font.bold, r.font.name = Pt(size), bold, FONT
        r.font.color.rgb = color
    return tb


def bullets(slide, x, y, w, h, items, size=17):
    """items: chuỗi; chuỗi bắt đầu bằng '- ' là ý con; '**' đầu dòng tô đậm cả dòng."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, it in enumerate(items):
        sub = it.startswith("- ")
        it = it[2:] if sub else it
        bold = it.startswith("**")
        it = it.strip("*")
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(6)
        r = p.add_run()
        r.text = ("      – " if sub else "•  ") + it
        r.font.size, r.font.name, r.font.bold = Pt(size - 2 if sub else size), FONT, bold
        r.font.color.rgb = GREY if sub else NAVY
    return tb


def header(slide, kicker, title):
    text(slide, 0.6, 0.35, 12, 0.4, kicker, 13, TEAL, True)
    text(slide, 0.6, 0.7, 12.2, 0.9, title, 32, NAVY, True)


def card(slide, x, y, w, h, big, small, big_color=TEAL):
    sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid()
    sh.fill.fore_color.rgb = CARD
    sh.line.fill.background()
    sh.adjustments[0] = 0.08
    text(slide, x + 0.25, y + 0.15, w - 0.5, 0.8, big, 30, big_color, True)
    text(slide, x + 0.25, y + 0.95, w - 0.5, h - 1.0, small, 15, NAVY)


def flow(slide, y, steps, h=1.15, color=NAVY):
    """Hộp nối nhau bằng mũi tên."""
    n, gap = len(steps), 0.35
    w = (12.1 - gap * (n - 1)) / n
    for i, s in enumerate(steps):
        x = 0.6 + i * (w + gap)
        box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        box.fill.solid()
        box.fill.fore_color.rgb = WHITE
        box.line.color.rgb = NAVY
        box.line.width = Pt(1)
        box.adjustments[0] = 0.1
        text(slide, x + 0.1, y + 0.1, w - 0.2, h - 0.2, s, 14, color, True)
        if i < n - 1:
            ln = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x + w), Inches(y + h / 2),
                                            Inches(x + w + gap), Inches(y + h / 2))
            ln.line.color.rgb = NAVY
            ln.line.width = Pt(1.5)
            ln.line._get_or_add_ln().append(_arrow_end())


def _arrow_end():
    from lxml import etree
    from pptx.oxml.ns import qn
    e = etree.Element(qn("a:tailEnd"))
    e.set("type", "triangle")
    return e


def table(slide, x, y, w, rows, col_w=None, size=13, row_h=0.42, highlight=None):
    nr, nc = len(rows), len(rows[0])
    gt = slide.shapes.add_table(nr, nc, Inches(x), Inches(y), Inches(w), Inches(row_h * nr)).table
    if col_w:
        for j, cw in enumerate(col_w):
            gt.columns[j].width = Emu(int(Inches(w) * cw / sum(col_w)))
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            c = gt.cell(i, j)
            c.text = str(v)
            c.fill.solid()
            c.fill.fore_color.rgb = TEAL if i == 0 else (RGBColor(0xDD, 0xF0, 0xE6) if highlight and i in highlight
                                                          else (CARD if i % 2 else WHITE))
            for p in c.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size, r.font.name = Pt(size), FONT
                    r.font.bold = i == 0
                    r.font.color.rgb = WHITE if i == 0 else NAVY
    return gt


def note(slide, s, y=6.75, color=BROWN, size=14):
    text(slide, 0.6, y, 12.2, 0.6, s, size, color, True)


def new(kicker=None, title=None):
    s = prs.slides.add_slide(BLANK)
    if title:
        header(s, kicker, title)
    return s


# ---------------- 1. Bìa ----------------
s = new()
text(s, 0.6, 1.0, 12.1, 0.6, "NHÓM 4", 30, TEAL, True, PP_ALIGN.CENTER)
text(s, 0.6, 1.9, 12.1, 1.6, "Mô phỏng thanh lý oan do Oracle CAPO\n(10/03/2026) của Aave", 40, NAVY, True,
     PP_ALIGN.CENTER)
text(s, 0.6, 3.75, 12.1, 0.5, "Phát hiện on-chain · Mô phỏng đa tác nhân (Mesa) · Phân tích độ nhạy", 18, GREY,
     align=PP_ALIGN.CENTER)
for i, name in enumerate(["Nguyễn Thị Thuỷ Tiên", "Nguyễn Quốc Bảo", "Lê Thị Lan Anh"]):
    x = 0.9 + i * 4.0
    text(s, x, 5.0, 3.5, 0.4, f"0{i + 1}", 16, TEAL, True, PP_ALIGN.CENTER)
    text(s, x, 5.5, 3.5, 0.5, name, 22, BROWN, True, PP_ALIGN.CENTER)

# ---------------- 2. Giới thiệu bài toán ----------------
s = new("01 / GIỚI THIỆU BÀI TOÁN", "Sự cố oracle CAPO trên Aave V3 – 10/03/2026")
card(s, 0.6, 1.75, 3.9, 1.6, "22 vụ", "thanh lý oan (đáng lẽ không bị thanh lý)")
card(s, 4.72, 1.75, 3.9, 1.6, "21,0 triệu USD", "nợ bị trả (quy mô giao dịch, không phải lỗ ròng)")
card(s, 8.84, 1.75, 3.9, 1.6, "210.000 USD", "bonus người vay mất (trả cho người thanh lý)")
bullets(s, 0.6, 3.6, 12.2, 2.6, [
    "Aave V3: gửi thế chấp để vay; khi Health Factor (HF) < 1 bất kỳ ai cũng được thanh lý và nhận thưởng (bonus).",
    "Oracle báo giá wstETH thấp hơn giá thật 2,84% (đo được trong khoảng block 24.626.631 → 24.627.823, hồi lại trước 24.628.121; điểm bắt đầu lệch chính xác chưa xác định); 22 vụ thanh lý xảy ra trong 8 block 24.626.860 → 24.626.867.",
    "- HF theo giá oracle 0,973–0,9995 (< 1) nhưng HF theo giá thật 1,002–1,029 (an toàn).",
    ("**Câu hỏi: (1) phát hiện được thanh lý oan đáng tin không? (2) tái hiện sự cố bằng mô hình đa tác nhân? "
    "(3) oracle lệch bao nhiêu thì thiệt hại thế nào?"),
])
note(s, "Thanh lý oan = đáng lẽ không bị thanh lý  ·  Thanh lý quá mức = bị thanh lý nhiều hơn mức cần (bài toán khác)")

# ---------------- 3. CAPO là gì ----------------
s = new("02 / BỐI CẢNH", "CAPO là gì và vì sao gây thanh lý oan")
bullets(s, 0.6, 1.7, 12.2, 2.4, [
    "wstETH là token staking: giá = tỷ giá (1 wstETH đổi bao nhiêu ETH) × giá ETH; tỷ giá tăng dần nhờ thưởng staking.",
    "CAPO (Correlated-Assets Price Oracle) đặt TRẦN cho tốc độ tăng của tỷ giá – chống bơm tỷ giá để vay quá mức.",
    "Trong sự cố: tỷ giá oracle dùng 1,19395, tỷ giá thật của token 1,22885 → giá oracle thấp hơn 2,84%.",
])
flow(s, 4.3, ["Tỷ giá oracle bị chặn thấp hơn thật 2,84%", "Giá trị thế chấp wstETH bị tính thấp",
              "HF < 1 dù vị thế thật ra an toàn", "Bot thanh lý, người vay mất bonus"], h=1.3, color=BROWN)
note(s, "Nguyên nhân kỹ thuật cụ thể khiến tỷ giá bị chặn sai: chưa phân tích trong đề tài.", 6.3, GREY, 13)

# ---------------- 4. Phương pháp ----------------
s = new("03 / PHƯƠNG PHÁP SỬ DỤNG", "Ba bước: phát hiện – mô phỏng – độ nhạy")
flow(s, 1.8, ["1. PHÁT HIỆN (on-chain)\nĐọc giá oracle + tỷ giá thật từ hợp đồng token, tính HF theo cả hai",
              "2. MÔ PHỎNG ĐA TÁC NHÂN\nMesa 3.x: Oracle – Borrower – Liquidator, mỗi bước = 1 block",
              "3. ĐỘ NHẠY\nQuét độ lệch oracle 0% → −6%: số ví bị oan, bonus mất"], h=1.9)
bullets(s, 0.6, 4.1, 12.2, 2.4, [
    "Dữ liệu: sự kiện thanh lý Aave V3 Core trên Ethereum, giá AaveOracle, tỷ giá wstETH (getStETHByWstETH).",
    "Công cụ: Python, Mesa 3.5 (Agent, Model, DataCollector), pandas, matplotlib.",
    "Luật thanh lý lấy từ engine Aave do nhóm viết lại, đã đối chiếu với chain (200/200 ca V3).",
    "Mô phỏng chạy off-chain: không tốn gas, không đụng tài sản thật.",
])

# ---------------- 5. Cơ sở lý thuyết ----------------
s = new("04 / CƠ SỞ LÝ THUYẾT", "Health Factor, luật thanh lý và mô hình đa tác nhân")
card(s, 0.6, 1.7, 6.0, 1.5, "HF = Σ(thế chấp × giá × LT) / nợ",
     "LT = ngưỡng thanh lý. HF < 1 → vị thế được phép thanh lý.", NAVY)
card(s, 6.85, 1.7, 5.9, 1.5, "HF_oracle < 1 ≤ HF_thật",
     "Định nghĩa thanh lý OAN: oracle nói phải thanh lý, giá thật nói an toàn.", RED)
bullets(s, 0.6, 3.45, 6.1, 3.0, [
    "**Luật thanh lý Aave V3:",
    "- Mỗi lần trả tối đa 50% nợ (close factor); 100% nếu HF ≤ 0,95 hoặc vị thế < 2.000 USD.",
    "- Người thanh lý nhận thế chấp = nợ trả × (1 + bonus).",
    "**Quy tắc phát hiện:",
    "- Cảnh báo khi |tỷ giá oracle − tỷ giá thật| / tỷ giá thật > 0,10%.",
], 16)
bullets(s, 6.85, 3.45, 5.9, 3.0, [
    "**Mô phỏng đa tác nhân (ABM):",
    "- Nhiều tác nhân, mỗi tác nhân hành động theo luật đơn giản của riêng mình.",
    "- Kết quả tổng thể (số vụ, thiệt hại) nổi lên từ tương tác.",
    "**Mesa 3.x:",
    "- Agent.step(), Model.step(), DataCollector ghi dữ liệu mỗi bước; seed cố định để tái lập.",
], 16)

# ---------------- 6. Điều kiện ban đầu ----------------
s = new("05 / ĐIỀU KIỆN BAN ĐẦU", "Trạng thái xuất phát của mô phỏng")
bullets(s, 0.6, 1.7, 7.2, 4.8, [
    "Thời điểm: ngay trước vụ thanh lý đầu, block 24.626.859; chạy 8 bước = 8 block (24.626.860 → 24.626.867).",
    "22 Borrower dựng từ 22 vụ thật: thế chấp wstETH, nợ WETH.",
    "- Nợ suy từ nợ đã trả và close factor; thế chấp C = HF_oracle × nợ / LT.",
    "- Thế chấp theo giá thật = C / (1 + ε) → HF thật (sai số tái tạo ≤ 0,03%).",
    "- 19 vị thế eMode (nhóm tương quan ETH, bonus 1%), 3 vị thế thường (bonus 6%).",
    "Oracle: ε = 0 ngoài cửa sổ sự cố, ε = −2,84% trong cửa sổ.",
    "3 Liquidator; mọi bộ đếm (số vụ, nợ trả, bonus mất) bắt đầu từ 0.",
], 16)
flow_y = 1.75
for i, (t, c) in enumerate([("Oracle", "giá wstETH = tỷ giá thật × (1 + ε)"),
                            ("Borrower × 22", "tính HF_oracle và HF_thật"),
                            ("Liquidator × 3", "thanh lý khi HF_oracle < 1"),
                            ("DataCollector", "ghi số vụ, số vụ oan, nợ trả, bonus mất")]):
    card(s, 8.1, flow_y + i * 1.2, 4.65, 1.05, t, c)

# ---------------- 7. Các tham số ----------------
s = new("06 / CÁC THAM SỐ", "Tham số mô hình và nguồn gốc")
table(s, 0.6, 1.6, 12.1, [
    ["Tham số", "Giá trị", "Nguồn"],
    ["Tỷ giá thật wstETH/stETH", "1,22885", "hợp đồng token (getStETHByWstETH)"],
    ["Tỷ giá oracle trong sự cố", "1,19395 → ε = −2,84%", "AaveOracle"],
    ["Giá ETH", "2.062,71 USD", "suy từ vụ thanh lý thật đầu tiên"],
    ["eMode: LT / bonus", "95% / 1%", "đọc từ chain (Aave V3 Core)"],
    ["Ngoài eMode: LT / bonus", "81% / 6%", "LT theo tài liệu Aave (chưa đối chiếu chain)"],
    ["Close factor", "50%; 100% khi HF ≤ 0,95", "luật Aave V3"],
    ["Ngưỡng vị thế nhỏ", "2.000 USD", "luật Aave V3"],
    ["Số liquidator / sức xử lý", "3 bot / 6 vị thế mỗi block", "giả định của mô hình"],
    ["Bước thời gian", "1 bước = 1 block", "thiết kế"],
    ["Seed ngẫu nhiên", "1 (độ nhạy: 5 seed)", "thiết kế"],
    ["Độ lệch oracle khi quét", "0; −0,5; −1; −2; −2,84; −4; −6%", "thí nghiệm"],
], col_w=[3.2, 3.6, 4.2], size=14, row_h=0.43)

# ---------------- 8. Kết quả: tái hiện ----------------
s = new("07 / KẾT QUẢ", "Tái hiện sự cố CAPO ngày 10/03/2026")
table(s, 0.6, 1.6, 5.4, [
    ["", "Mô hình", "Thực tế"],
    ["Vụ thanh lý oan", "22", "22"],
    ["Nợ bị trả", "21,01 tr USD", "21,01 tr USD"],
    ["Bonus người vay mất", "210.145 USD", "210.145 USD"],
], col_w=[2.2, 1.6, 1.6], size=15, row_h=0.5)
bullets(s, 0.6, 3.85, 5.5, 2.8, [
    "Bộ phát hiện: 22/22 vụ; 0 báo nhầm trên 134 lần kiểm ở các giai đoạn khác.",
    ("Thời điểm CHƯA khớp: mô hình xử lý 18 vụ ngay block đầu (18,2 tr USD); thật block đầu chỉ 1 vụ "
    "(13,0 tr USD), các vụ rải trên 5 block."),
], 15)
if IMG_MESA.exists():
    s.shapes.add_picture(str(IMG_MESA), Inches(6.25), Inches(1.6), width=Inches(6.6))
note(s, "Lưu ý: khớp tổng là do 22 vị thế được dựng ngược từ chính 22 vụ thật → kiểm tra nhất quán, chưa phải "
        "kiểm chứng độc lập.", 6.55, RED, 14)

# ---------------- 9. Kết quả: độ nhạy ----------------
s = new("07 / KẾT QUẢ", "Độ nhạy theo độ lệch oracle")
if IMG_SWEEP.exists():
    s.shapes.add_picture(str(IMG_SWEEP), Inches(1.4), Inches(1.5), width=Inches(10.5))
table(s, 0.6, 5.15, 12.1, [
    ["Oracle thấp hơn giá thật", "0%", "0,5%", "1%", "2%", "2,84%", "4%", "6%"],
    ["Số ví bị thanh lý oan", "0", "2", "4", "8", "22", "22", "22"],
    ["Bonus người vay mất (USD)", "0", "6", "6", "28K", "210K", "224K", "400K"],
], col_w=[3.3, 1.2, 1.2, 1.2, 1.2, 1.3, 1.2, 1.2], size=14, row_h=0.4)
note(s, "Thiệt hại tăng nhanh khi lệch > 2%. Từ 4% số ví dừng ở 22 vì mô hình chỉ có 22 ví → đây là CẬN DƯỚI.",
     6.55, BROWN, 14)

# ---------------- 10. Thảo luận ----------------
s = new("08 / THẢO LUẬN", "Độ tin cậy, hạn chế và vai trò của AI")
bullets(s, 0.6, 1.7, 6.2, 4.9, [
    "**Hạn chế",
    ("- Khớp 22 vụ là kiểm tra nhất quán; muốn kiểm chứng độc lập phải nạp MỌI ví thế chấp wstETH "
    "(~213 GB BigQuery + ~2 giờ đọc chain) – chưa làm."),
    "- Chưa mô hình độ trễ và cạnh tranh của bot thật → thanh lý dồn vào block đầu.",
    "- Số thực (không khớp tới wei), 1 tài sản, 1 sự cố; LT 81% của 3 vị thế chưa đối chiếu chain.",
    "**Nền tảng đáng tin",
    "- Engine luật Aave khớp chain: V3 200/200, V4 235/235, HF V4 297/297.",
], 15)
bullets(s, 7.0, 1.7, 5.8, 4.9, [
    "**AI hỗ trợ code – nhóm kiểm chứng",
    "- Bỏ số liệu mẫu không căn cứ (68,4%), dùng số đo thật (90–98%).",
    "- Sửa sai làm tròn khi code V3 trên GitHub khác bản mainnet.",
    "- Chia nhỏ việc khi AI bị timeout; mọi số có test và nguồn.",
    "**Nghiên cứu mở rộng (chưa kết luận)",
    "- Mô hình ABM + Monte Carlo cho thanh lý quá mức (8 loại bot, 916 vụ 10/2025): hiệu chỉnh chưa đạt.",
], 15)

# ---------------- 11. Kết luận ----------------
s = new("09 / KẾT LUẬN", "Kết luận")
bullets(s, 0.6, 1.7, 12.2, 4.6, [
    "Sự cố CAPO 10/03/2026 gây 22 vụ thanh lý oan: 21 triệu USD nợ bị trả, người vay mất 210 nghìn USD bonus.",
    "So giá oracle với tỷ giá thật của token phát hiện đủ 22/22 vụ, 0 báo nhầm trên 134 lần kiểm.",
    "Mô hình Mesa Oracle – Borrower – Liquidator tái hiện đúng quy mô sự cố; chưa khớp thời điểm.",
    "Thiệt hại tăng mạnh khi oracle lệch > 2%: độ lệch nhỏ cũng đủ gây thanh lý oan cho vị thế sát ngưỡng.",
    "Hướng tiếp: nạp toàn bộ ví wstETH để kiểm chứng độc lập; mô hình độ trễ bot; mở rộng sang tài sản và sự cố khác.",
], 19)

# ---------------- 12. Cảm ơn ----------------
s = new()
text(s, 0.6, 2.8, 12.1, 1.2, "THANK YOU", 54, TEAL, True, PP_ALIGN.CENTER)
text(s, 0.6, 4.1, 12.1, 0.6, "Nhóm 4 · Không phải tư vấn đầu tư", 18, GREY, align=PP_ALIGN.CENTER)

prs.save(OUT)
print(f"Ghi {OUT} ({len(prs.slides)} slide)")
