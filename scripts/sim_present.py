"""Trình chiếu kết quả mô phỏng (HTML thuần + SVG, không cần thư viện vẽ).

Chạy: uv run python scripts/sim_present.py  → docs/trinh-chieu-mo-phong.html (mở bằng trình duyệt, ← → để chuyển trang).
Chỉ đọc kết quả hiệu chỉnh oct2025 (v1, v2, v3) và sự cố CAPO 10/03/2026. Không đọc gì của jan2026.
"""

import html
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
OUT = ROOT / "docs" / "trinh-chieu-mo-phong.html"

N_OBS, XB_OBS, REP_OBS = 916, 3_880_702, 122_257_883  # cohort oct2025 (prereg v1 §7)


def load(name):
    return json.loads((D / name).read_text())


def rows(grid):
    return list(grid.values()) if isinstance(grid, dict) else list(grid)


def L(r):
    if r["xb_sim"] <= 0:
        return math.inf
    return abs(math.log(r["n_sim"] / N_OBS)) + abs(math.log(r["xb_sim"] / XB_OBS))


def passes(r):
    return [abs(r["n_sim"] / N_OBS - 1) <= 0.25, abs(r["xb_sim"] / XB_OBS - 1) <= 0.35,
            abs(r["repaid_sim"] / REP_OBS - 1) <= 0.30, r["user_share"] >= 0.75]


v1, v2, v3 = load("sim_calib_oct2025.json"), load("sim_calib_v2_oct2025.json"), load("sim_calib_v3_oct2025.json")
capo = load("capo_mar2026.json")
g1, g2, g3 = rows(v1["grid"]), rows(v2["grid"]), rows(v3["grid"])
best = {"v1": min(g1, key=L), "v2": min(g2, key=L), "v3 (tạm 7/12)": min(g3, key=L)}
base = v2["baseline_v2"]
COL = {"v1": "#8aa0b8", "v2": "#4f8bd6", "v3 (tạm 7/12)": "#f0a030", "baseline": "#9a6ad6", "thật": "#3cb371"}


def bars(title, key, obs, tol, fmt):
    """Biểu đồ cột: 3 phiên bản + baseline, vạch xanh = thật, dải xanh nhạt = sai số chấp nhận."""
    items = [(k, r[key]) for k, r in best.items()] + [("baseline", base[key])]
    w, h, pad = 460, 260, 40
    top = max(max(v for _, v in items), obs * (1 + tol)) * 1.1
    y = lambda v: h - pad - (h - 2 * pad) * v / top
    bw = (w - 2 * pad) / len(items) * 0.6
    s = [f'<svg viewBox="0 0 {w} {h}" class="chart"><text x="{w/2}" y="18" class="t">{title}</text>',
         (f'<rect x="{pad}" y="{y(obs*(1+tol))}" width="{w-2*pad}" height="{y(obs*(1-tol))-y(obs*(1+tol))}" '
         f'fill="#3cb371" opacity="0.15"/>'),
         f'<line x1="{pad}" x2="{w-pad}" y1="{y(obs)}" y2="{y(obs)}" stroke="#3cb371" stroke-width="2"/>',
         f'<text x="{w-pad}" y="{y(obs)-4}" class="s" text-anchor="end" fill="#3cb371">thật: {fmt(obs)}</text>']
    for i, (k, v) in enumerate(items):
        x = pad + (w - 2 * pad) / len(items) * (i + 0.2)
        s.append(f'<rect x="{x}" y="{y(v)}" width="{bw}" height="{h-pad-y(v)}" fill="{COL[k]}"/>')
        s.append(f'<text x="{x+bw/2}" y="{y(v)-4}" class="s" text-anchor="middle">{fmt(v)}</text>')
        s.append(f'<text x="{x+bw/2}" y="{h-pad+16}" class="s" text-anchor="middle">{html.escape(k)}</text>')
    return "".join(s) + "</svg>"


def scatter():
    """Mọi tổ hợp đã chạy: số vụ (x) vs excess (y); hộp xanh = vùng ĐẠT 2 tiêu chí này."""
    w, h, pad = 720, 420, 55
    xs, ys = (0, 1150), (0, 7.2e6)
    X = lambda v: pad + (w - 2 * pad) * (v - xs[0]) / (xs[1] - xs[0])
    Y = lambda v: h - pad - (h - 2 * pad) * (v - ys[0]) / (ys[1] - ys[0])
    s = [f'<svg viewBox="0 0 {w} {h}" class="chart big">',
         (f'<rect x="{X(N_OBS*.75)}" y="{Y(XB_OBS*1.35)}" width="{X(N_OBS*1.25)-X(N_OBS*.75)}" '
         f'height="{Y(XB_OBS*.65)-Y(XB_OBS*1.35)}" fill="#3cb371" opacity="0.18" stroke="#3cb371"/>'),
         f'<text x="{X(N_OBS*.75)+4}" y="{Y(XB_OBS*1.35)+14}" class="s" fill="#3cb371">vùng ĐẠT</text>',
         f'<line x1="{pad}" y1="{h-pad}" x2="{w-pad}" y2="{h-pad}" stroke="#888"/>',
         f'<line x1="{pad}" y1="{pad}" x2="{pad}" y2="{h-pad}" stroke="#888"/>',
         f'<text x="{w/2}" y="{h-12}" class="s" text-anchor="middle">số vụ thanh lý mô phỏng (thật 916)</text>',
         (f'<text x="16" y="{h/2}" class="s" transform="rotate(-90 16 {h/2})" text-anchor="middle">'
         f'excess bonus XB (USD, thật $3.88M)</text>')]
    for v in range(0, 1151, 250):
        s.append(f'<text x="{X(v)}" y="{h-pad+15}" class="s" text-anchor="middle">{v}</text>')
    for v in range(0, 8, 2):
        s.append(f'<text x="{pad-6}" y="{Y(v*1e6)+4}" class="s" text-anchor="end">${v}M</text>')
    for k, g in (("v1", g1), ("v2", g2), ("v3 (tạm 7/12)", g3)):
        for r in g:
            if r["xb_sim"] > 0:
                s.append(f'<circle cx="{X(r["n_sim"])}" cy="{Y(r["xb_sim"])}" r="4.5" fill="{COL[k]}" opacity="0.8"/>')
    s.append(f'<rect x="{X(base["n_sim"])-6}" y="{Y(base["xb_sim"])-6}" width="12" height="12" fill="{COL["baseline"]}"/>')
    s.append(f'<path d="M{X(N_OBS)-9},{Y(XB_OBS)} L{X(N_OBS)},{Y(XB_OBS)-9} L{X(N_OBS)+9},{Y(XB_OBS)} '
             f'L{X(N_OBS)},{Y(XB_OBS)+9}Z" fill="{COL["thật"]}"/>')
    lg = [("v1 (48 tổ hợp)", "v1"), ("v2 (60)", "v2"), ("v3 (7/12, tạm)", "v3 (tạm 7/12)"),
          ("baseline (không agent)", "baseline"), ("thực tế", "thật")]
    for i, (t, k) in enumerate(lg):
        s.append(f'<circle cx="{w-200}" cy="{pad+i*18}" r="5" fill="{COL[k]}"/>'
                 f'<text x="{w-190}" y="{pad+i*18+4}" class="s">{t}</text>')
    return "".join(s) + "</svg>"


def capo_chart():
    """22 vụ CAPO: HF theo giá oracle (đỏ, < 1 → bị thanh lý) và HF theo tỷ giá thật (xanh, ≥ 1 → lẽ ra an toàn)."""
    cs = sorted(capo, key=lambda c: c["hf_as_priced"])
    w, h, pad = 720, 400, 50
    lo, hi = 0.965, 1.035
    X = lambda v: pad + (w - 2 * pad) * (v - lo) / (hi - lo)
    row = (h - 2 * pad) / len(cs)
    s = [f'<svg viewBox="0 0 {w} {h}" class="chart big">',
         f'<line x1="{X(1)}" x2="{X(1)}" y1="{pad-10}" y2="{h-pad}" stroke="#ddd" stroke-dasharray="4"/>',
         f'<text x="{X(1)}" y="{pad-16}" class="s" text-anchor="middle">HF = 1 (ngưỡng thanh lý)</text>',
         f'<text x="{w/2}" y="{h-12}" class="s" text-anchor="middle">Health Factor</text>']
    for v in (0.97, 0.98, 0.99, 1.0, 1.01, 1.02, 1.03):
        s.append(f'<text x="{X(v)}" y="{h-pad+15}" class="s" text-anchor="middle">{v:.2f}</text>')
    for i, c in enumerate(cs):
        yy = pad + row * (i + 0.5)
        s.append(f'<line x1="{X(c["hf_as_priced"])}" x2="{X(c["hf_corrected"])}" y1="{yy}" y2="{yy}" stroke="#666"/>'
                 f'<circle cx="{X(c["hf_as_priced"])}" cy="{yy}" r="4" fill="#e05555"/>'
                 f'<circle cx="{X(c["hf_corrected"])}" cy="{yy}" r="4" fill="#3cb371"/>')
    s.append(f'<circle cx="{w-210}" cy="{pad}" r="5" fill="#e05555"/><text x="{w-200}" y="{pad+4}" class="s">'
             f'HF theo giá oracle (sai)</text><circle cx="{w-210}" cy="{pad+18}" r="5" fill="#3cb371"/>'
             f'<text x="{w-200}" y="{pad+22}" class="s">HF theo tỷ giá thật</text>')
    return "".join(s) + "</svg>"


def tick(ok):
    return '<span class="ok">✓</span>' if ok else '<span class="no">✗</span>'


def table():
    head = ("<tr><th>Phiên bản (tổ hợp tốt nhất)</th><th>Số vụ</th><th>Excess XB</th><th>Nợ trả</th>"
            "<th>User ≥1 lần</th><th>Điểm lệch L</th></tr>")
    tr = [head, (f"<tr class='obs'><td>Thực tế (đợt 10/2025)</td><td>{N_OBS}</td><td>$3.88M</td><td>$122.3M</td>"
          "<td>≥ 75%</td><td>0</td></tr>")]
    for k, r in [*best.items(), ("baseline (mô hình đơn giản)", base)]:
        p = passes(r)
        tr.append(f"<tr><td>{html.escape(k)}</td><td>{r['n_sim']} {tick(p[0])}</td>"
                  f"<td>${r['xb_sim']/1e6:.2f}M {tick(p[1])}</td><td>${r['repaid_sim']/1e6:.1f}M {tick(p[2])}</td>"
                  f"<td>{r['user_share']:.1%} {tick(p[3])}</td><td>{L(r):.3f}</td></tr>")
    return "<table>" + "".join(tr) + "</table>"


money = lambda v: f"${v/1e6:.1f}M"
n_capo = sum(c["wrongful"] for c in capo)
rep_capo = sum(c["repaid_usd"] for c in capo if c["wrongful"])
bon_capo = sum(c["bonus_usd"] for c in capo if c["wrongful"])

SLIDES = [
    ("Mô phỏng thanh lý Aave V3 – kết quả",
     ("<p class='lead'>Diễn lại đợt sập 10/2025 trên 619 vị thế thật, so với những gì thật sự xảy ra trên chain.</p>"
     "<p>Dữ liệu thật: vị thế người vay · giá oracle theo từng block · thanh khoản Uniswap · hành vi 8 nhóm bot.</p>"
     "<p class='muted'>Không phải tư vấn đầu tư. Nhấn ← → để chuyển trang.</p>")),
    ("Ba phiên bản mô hình",
     ("<table><tr><th></th><th>v1</th><th>v2</th><th>v3</th></tr>"
     "<tr><td>Đồng hồ</td><td>lưới 5 phút</td><td>từng block oracle</td><td>từng block oracle</td></tr>"
     "<tr><td>Liquidator</td><td>1, lấy hết hoặc bỏ</td><td>1, biết thu nhỏ lệnh</td><td>8 nhóm cạnh tranh</td></tr>"
     "<tr><td>Tham số bot</td><td>giả định</td><td>giả định</td><td>đo từ bot thật</td></tr></table>"
     "<p>Mỗi phiên bản: đăng ký trước (prereg) → hiệu chỉnh đúng MỘT lần trên đợt 10/2025.</p>")),
    ("So với thực tế: số liệu chính", table() + f"<p class='muted'>{html.escape(v3['gate_label'])}. "
     "v3 mới chạy 7/12 tổ hợp.</p>"),
    ("So với thực tế: từng tiêu chí",
     "<div class='row'>" + bars("Số vụ thanh lý", "n_sim", N_OBS, 0.25, lambda v: f"{v:.0f}")
     + bars("Excess (thanh lý quá tay)", "xb_sim", XB_OBS, 0.35, money)
     + bars("Tổng nợ bị trả", "repaid_sim", REP_OBS, 0.30, money) + "</div>"
     "<p>Dải xanh = sai số chấp nhận. v1, v2 thiếu số vụ; v3 đủ số vụ nhưng excess quá cao.</p>"),
    ("Toàn bộ tổ hợp đã chạy", scatter()
     + "<p>Chưa có tổ hợp nào lọt vùng ĐẠT. v3 dịch sang phải (đủ số vụ) nhưng lên cao (lấy quá tay).</p>"),
    ("Thanh lý oan: sự cố oracle CAPO 10/03/2026", capo_chart()
     + f"<p><b>{n_capo} vụ thanh lý oan</b> (wstETH): oracle báo thấp ~2.85% → HF &lt; 1 dù thật ra an toàn. "
     f"Nợ bị trả {money(rep_capo)}, người vay mất bonus ${bon_capo/1e3:.0f}K. 0 báo nhầm trên 134 lần kiểm.</p>"),
    ("Kết luận",
     ("<ul><li>Engine khớp chain tới từng wei; dữ liệu giá, thanh khoản, bot đều đã kiểm chứng.</li>"
     "<li>Chưa phiên bản nào tái tạo được đợt sập 10/2025 → chưa trả lời câu hỏi chính.</li>"
     "<li>Phát hiện phụ: bot trả ~65–75% bonus làm phí ưu tiên (cạnh tranh đốt lợi nhuận); oracle SVR trễ 60 s.</li>"
     "<li>Thanh lý oan (CAPO) phát hiện được rõ ràng, không cần mô phỏng hành vi.</li>"
     "<li>Còn lại: 5/12 tổ hợp v3; tập kiểm định 01–02/2026 vẫn chưa động tới.</li></ul>")),
]

CSS = """body{margin:0;font-family:-apple-system,Segoe UI,Arial;background:#14161a;color:#e8e8e8}
.slide{display:none;padding:36px 56px;height:100vh;box-sizing:border-box}.slide.on{display:block}
h1{font-size:30px;margin:0 0 18px;color:#fff}.lead{font-size:22px}.muted{color:#9aa}p,li{font-size:17px;line-height:1.5}
table{border-collapse:collapse;margin:10px 0;font-size:16px}td,th{border:1px solid #333;padding:7px 12px}
th{background:#222}.obs td{background:#1d3324}.ok{color:#3cb371;font-weight:bold}.no{color:#e05555;font-weight:bold}
.row{display:flex;gap:10px;flex-wrap:wrap}.chart{width:440px;background:#1b1e23;border-radius:8px}
.chart.big{width:820px}.t{fill:#fff;font-size:14px;text-anchor:middle}.s{fill:#ccc;font-size:11px}
.nav{position:fixed;bottom:14px;right:24px;color:#777;font-size:13px}"""

JS = """let i=0;const s=document.querySelectorAll('.slide');function show(){s.forEach((e,k)=>e.classList.toggle('on',k==i));
document.getElementById('n').textContent=(i+1)+' / '+s.length}document.addEventListener('keydown',e=>{
if(e.key=='ArrowRight'||e.key==' ')i=Math.min(i+1,s.length-1);if(e.key=='ArrowLeft')i=Math.max(i-1,0);show()});
document.addEventListener('click',()=>{i=Math.min(i+1,s.length-1);show()});show()"""

body = "".join(f"<section class='slide'><h1>{html.escape(t)}</h1>{c}</section>" for t, c in SLIDES)
OUT.write_text(f"<!doctype html><html lang='vi'><head><meta charset='utf-8'><title>Mô phỏng thanh lý</title>"
               f"<style>{CSS}</style></head><body>{body}<div class='nav' id='n'></div><script>{JS}</script>"
               f"</body></html>", encoding="utf-8")
print(f"Ghi {OUT} ({len(SLIDES)} trang)")
