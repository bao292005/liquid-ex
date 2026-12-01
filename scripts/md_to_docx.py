"""Chuyển markdown đơn giản (tiêu đề, bảng, danh sách, code, trích dẫn) sang HTML rồi .docx bằng textutil (macOS).

Chạy: uv run python scripts/md_to_docx.py docs/bao-cao-mesa-capo.md docs/bao-cao-mesa-capo.docx
Chỉ dùng thư viện chuẩn + lệnh textutil có sẵn trên macOS.
"""

import html
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def inline(t):
    t = html.escape(t)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
    return t


def convert(lines):
    out = [('<html><head><meta charset="utf-8"><style>'
           'body{font-family:"Times New Roman";font-size:13pt;line-height:1.5}'
           'table{border-collapse:collapse}td,th{border:1px solid #000;padding:4px}th{background:#ddd}'
           'code,pre{font-family:Courier;font-size:11pt}h1,h2,h3,h4{font-family:"Times New Roman"}'
           '</style></head><body>')]
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("```"):
            i += 1
            block = []
            while i < len(lines) and not lines[i].startswith("```"):
                block.append(html.escape(lines[i]))
                i += 1
            out.append("<pre>" + "\n".join(block) + "</pre>")
        elif ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            out.append("<table>")
            for r, cells in enumerate(rows):
                tag = "th" if r == 0 else "td"
                out.append("<tr>" + "".join(f"<{tag}>{inline(c)}</{tag}>" for c in cells) + "</tr>")
            out.append("</table><p></p>")
            continue
        elif m := re.match(r"(#+) (.*)", ln):
            n = len(m.group(1))
            out.append(f"<h{n}>{inline(m.group(2))}</h{n}>")
        elif ln.strip() == "---":
            out.append("<br>")
        elif ln.startswith(">"):
            out.append(f"<p><i>{inline(ln.lstrip('> '))}</i></p>")
        elif m := re.match(r"(\s*)(- |\d+\. )(.*)", ln):
            text, num = m.group(3), m.group(2).strip()
            while i + 1 < len(lines) and re.match(r"\s{2,}\S", lines[i + 1]) and \
                    not re.match(r"\s*(- |\d+\. )", lines[i + 1]):
                i += 1
                text += " " + lines[i].strip()
            mark = "•" if num == "-" else num
            indent = 20 + len(m.group(1)) * 10
            out.append(f'<p style="margin-left:{indent}px">{mark} {inline(text)}</p>')
        elif ln.strip():
            text = ln
            while i + 1 < len(lines) and lines[i + 1].strip() and \
                    not re.match(r"(#|\||- |>|```|\d+\. )", lines[i + 1].lstrip()) and lines[i + 1].strip() != "---":
                i += 1
                text += " " + lines[i]
            out.append(f"<p>{inline(text)}</p>")
        i += 1
    out.append("</body></html>")
    return "\n".join(out)


ROOT = Path(__file__).resolve().parents[1]
DRAWING = (
    '<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
    '<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{n}" name="Hinh{n}"/>'
    '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
    '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
    '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
    '<pic:nvPicPr><pic:cNvPr id="{n}" name="{name}"/><pic:cNvPicPr/></pic:nvPicPr>'
    '<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
    '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"/></pic:spPr>'
    '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'
    '<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr><w:rFonts w:ascii="Times New Roman" '
    'w:hAnsi="Times New Roman"/><w:i/><w:sz w:val="24"/></w:rPr><w:t xml:space="preserve">{cap}</w:t></w:r></w:p>'
)


def png_size(path):
    """(rộng, cao) pixel đọc từ header PNG."""
    import struct
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


def chen_hinh(docx):
    """Thay đoạn '[Chèn Hình X: `đường_dẫn.png` – chú thích]' bằng ảnh thật + chú thích (chỉ thư viện chuẩn)."""
    import zipfile
    src = zipfile.ZipFile(docx)
    files = {n: src.read(n) for n in src.namelist()}
    src.close()
    doc = files["word/document.xml"].decode("utf-8")
    rels = files["word/_rels/document.xml.rels"].decode("utf-8")
    ct = files["[Content_Types].xml"].decode("utf-8")
    if 'Extension="png"' not in ct:
        ct = ct.replace("</Types>", '<Default Extension="png" ContentType="image/png"/></Types>')
    if "xmlns:wp=" not in doc:
        doc = doc.replace("<w:document ", '<w:document xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/'
                          'wordprocessingDrawing" ', 1)
    if "xmlns:r=" not in doc:
        doc = doc.replace("<w:document ", '<w:document xmlns:r="http://schemas.openxmlformats.org/officeDocument/'
                          '2006/relationships" ', 1)
    n = 0
    for para in re.findall(r"<w:p>(?:(?!</w:p>).)*Chèn Hình(?:(?!</w:p>).)*</w:p>", doc, flags=re.DOTALL):
        text = html.unescape("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", para)))
        m = re.search(r"Chèn Hình ([\d.]+): ?(\S+\.png) – (.*)\]", text)
        if not m:
            continue
        n += 1
        so, rel_path, cap = m.groups()
        img = ROOT / rel_path
        w, h = png_size(img)
        cx = int(6.0 * 914400)
        cy = int(cx * h / w)
        rid = f"rIdHinh{n}"
        files[f"word/media/hinh{n}.png"] = img.read_bytes()
        rels = rels.replace("</Relationships>", f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/'
                            f'officeDocument/2006/relationships/image" Target="media/hinh{n}.png"/></Relationships>')
        doc = doc.replace(para, DRAWING.format(cx=cx, cy=cy, n=100 + n, name=f"hinh{n}.png", rid=rid,
                                               cap=html.escape(f"Hình {so}. {cap}")), 1)
    files["word/document.xml"] = doc.encode("utf-8")
    files["word/_rels/document.xml.rels"] = rels.encode("utf-8")
    files["[Content_Types].xml"] = ct.encode("utf-8")
    with zipfile.ZipFile(docx, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return n


def main(src, dst):
    page = convert(Path(src).read_text(encoding="utf-8").splitlines())
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
        f.write(page)
    subprocess.run(["textutil", "-convert", "docx", "-inputencoding", "UTF-8", f.name, "-output", dst], check=True)
    print(f"Ghi {dst} (chèn {chen_hinh(dst)} hình)")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
