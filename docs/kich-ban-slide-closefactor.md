# Kịch bản slide – Close factor và thiệt hại do thanh lý oan

> Dựa trên `mesa_capo/capo_closefactor.py` và hình `mesa_capo/capo_closefactor.png`.
> Thiết lập: 22 vị thế dựng từ sự cố CAPO 10/03/2026, oracle lệch −2,84%, 3 bot, 8 block, 5 seed (kết quả giống nhau
> ở cả 5 seed). Không phải tư vấn đầu tư.
> Đề xuất chèn 2 slide này SAU slide "Độ nhạy theo độ lệch oracle" và TRƯỚC slide "Thảo luận".

---

## Slide A – Kết quả: đổi luật close factor thì thiệt hại thay đổi thế nào?

**Nhãn nhỏ:** 07 / KẾT QUẢ
**Tiêu đề:** Close factor → thiệt hại do thanh lý oan

**Hình:** `capo_closefactor.png` (chiếm ~60% chiều rộng, bên phải)
- Hình trái: cột cam = thiệt hại thật (định giá theo tỷ giá thật); cột xanh hẹp bên trong = phần bonus (con số trong dữ liệu).
- Hình phải: số vụ thanh lý.

**Bảng (bên trái):**
| Close factor | Số vụ | Nợ bị trả | Thiệt hại thật | So với 50% |
|---|---|---|---|---|
| 10% | 29 | 8,86 tr USD | **350 nghìn USD** | 42% |
| 25% | 23 | 11,57 tr USD | 457 nghìn USD | 55% |
| **50% (luật hiện tại)** | 22 | 21,01 tr USD | **831 nghìn USD** | 100% |
| 100% | 22 | 42,02 tr USD | 1,66 tr USD | 200% |

**Ba ý chính trên slide:**
1. Hạ close factor 50% → 10% giảm **58%** thiệt hại (831K → 350K USD).
2. Số ví bị oan **luôn là 22** – close factor không ngăn được thanh lý oan, chỉ giảm mức bị lấy.
3. Thiệt hại thật ≈ **3,95% nợ bị trả** ở mọi mức (1% bonus + 2,95% do oracle định giá rẻ) → **gấp ~4 lần** con số bonus 210K.

**Lời thuyết trình (~1 phút):**
> "Ở phần này nhóm giữ nguyên sự cố – oracle lệch 2,84%, cùng 22 ví – và chỉ thay đổi một luật của Aave: close
> factor, tức mỗi lần thanh lý được trả tối đa bao nhiêu phần trăm nợ. Hiện Aave để 50%.
> Hình bên trái cho thấy thiệt hại giảm rõ khi close factor nhỏ lại: ở 10%, người vay mất 350 nghìn đô, chỉ bằng 42% so
> với luật hiện tại. Lý do là 22 ví này chỉ hơi dưới ngưỡng an toàn – HF từ 0,973 đến 0,9995 – nên chỉ cần trả một ít
> nợ là đã an toàn lại, nhưng luật 50% cho bot lấy một lượng lớn hơn rất nhiều mức cần.
> Hình bên phải cho thấy một điều thú vị: close factor 10% có nhiều vụ hơn – 29 so với 22 – vì 5 ví phải thanh lý nhiều
> lần (4 ví hai lần, 1 ví bốn lần), nhưng mỗi lần rất nhỏ nên tổng vẫn ít hơn.
> Có hai điểm cần lưu ý. Thứ nhất, cột cam cao gấp khoảng 4 lần cột xanh: con số 210 nghìn đô hay được nêu chỉ là phần
> bonus; thiệt hại thật khoảng 831 nghìn, vì tài sản của người vay còn bị oracle định giá rẻ hơn thật 2,84%. Thứ hai, ở
> mọi mức close factor vẫn có đủ 22 ví bị oan – close factor chỉ giảm mức thiệt hại, không ngăn được thanh lý oan."

---

## Slide B – Thảo luận: đánh đổi của close factor

**Nhãn nhỏ:** 08 / THẢO LUẬN
**Tiêu đề:** Close factor nhỏ hơn – lợi cho ai, rủi ro cho ai?

**Hai cột so sánh:**
| | Close factor nhỏ (vd 10%) | Close factor lớn (vd 50–100%) |
|---|---|---|
| Khi oracle báo **sai** (như CAPO) | ✓ Người vay mất ít hơn nhiều | ✗ Người vay mất nhiều |
| Khi giá **sập thật** | ✗ Thanh lý chậm, vị thế xấu có thể âm vốn → **giao thức gánh nợ xấu** | ✓ Xử lý nợ xấu nhanh |
| Lợi nhuận gộp của bot | Ít hơn | Nhiều hơn |

**Ý chính trên slide:**
- Không có mức close factor tốt cho mọi trường hợp → Aave chọn 50% như điểm cân bằng.
- Close factor là công cụ **giảm thiệt hại**; muốn **không ai bị oan** cần chặn từ gốc – ví dụ "cầu dao oracle": dừng thanh
  lý khi giá oracle lệch tỷ giá thật > 0,1% (bộ phát hiện của nhóm: 0 báo nhầm trên 134 lần kiểm).
- Hạn chế: mô hình mới đo **phía lợi** (sự cố oracle sai); **phía hại** (sập giá thật → nợ xấu) chưa mô phỏng. Chỉ có 22 ví
  → số liệu là cận dưới. Giả định giá trị thật của wstETH = tỷ giá 1,22885 (chưa kiểm giá thị trường ngày 10/03).

**Lời thuyết trình (~45 giây):**
> "Vậy có nên giảm close factor không? Câu trả lời là có đánh đổi. Close factor nhỏ bảo vệ người vay khi oracle báo sai,
> như sự cố CAPO. Nhưng khi thị trường sập thật, thanh lý từng chút một sẽ chậm, vị thế xấu có thể kịp âm vốn và giao thức
> phải gánh nợ xấu. Đó là lý do Aave chọn 50% như một điểm cân bằng.
> Vì vậy nhóm xem close factor là công cụ giảm thiệt hại chứ không phải giải pháp. Muốn không ai bị thanh lý oan thì phải
> chặn từ gốc, ví dụ một cầu dao tạm dừng thanh lý khi giá oracle lệch tỷ giá thật quá 0,1% – bộ phát hiện của nhóm đã
> chạy 134 lần ở thời điểm bình thường mà không báo nhầm lần nào.
> Hạn chế: mô hình hiện mới đo phía lợi; phía hại khi giá sập thật cần một kịch bản khác, nhóm để làm hướng tiếp theo."

---

## Câu hỏi có thể gặp và cách trả lời
1. **"Vì sao 10% nhiều vụ hơn mà mất ít hơn?"** – 5 ví chưa an toàn sau lần đầu nên bị thanh lý thêm (17 ví 1 lần, 4 ví
   2 lần, 1 ví 4 lần → 29 vụ), nhưng mỗi lần chỉ trả 10% nợ, tổng nợ bị trả chỉ 8,86 tr USD so với 21,01 tr USD ở luật 50%.
2. **"Thiệt hại thật tính thế nào?"** – Giá trị thật của wstETH bị lấy (theo tỷ giá 1,22885) trừ nợ được trả. Mỗi 100 USD
   nợ trả, người vay mất 3,95 USD: 1 USD bonus + 2,95 USD vì oracle định giá rẻ hơn thật 2,84%.
3. **"Bot có lãi 831K không?"** – Đó là lợi nhuận GỘP của bot. Bot còn trả phí ưu tiên cho builder/validator, phí gas,
   trượt giá khi bán; mô hình chưa tính các khoản này nên chưa biết lợi nhuận ròng.
4. **"Kết quả có phụ thuộc may rủi không?"** – Đã chạy 5 seed (thứ tự bot khác nhau), cả 5 cho cùng kết quả.
5. **"Sao không đề xuất luôn close factor 10%?"** – Vì chưa đo phía hại (nợ xấu khi giá sập thật); đề xuất mà chỉ dựa trên
   một phía là thiếu căn cứ.
