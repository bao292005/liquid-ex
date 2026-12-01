# Kịch bản slide – Kết quả vượt yêu cầu và Kết luận

> Dựa trên mục 4.1–4.2 của `docs/bao-cao-mesa-capo.md` và `mesa_capo/capo_closefactor_linhhoat.py`.
> Thiết lập chung: 22 vị thế dựng từ sự cố CAPO 10/03/2026, 3 bot, 8 block, 5 seed. Không phải tư vấn đầu tư.
> Đề xuất đặt 2 slide này ngay trước slide "Thank you".

---

## Slide 1 – Kết quả vượt yêu cầu: close factor linh hoạt

**Nhãn nhỏ:** KẾT QUẢ VƯỢT YÊU CẦU
**Tiêu đề:** Thanh lý "vừa đủ" thay vì cố định 50%

**Hình:** `mesa_capo/capo_closefactor_linhhoat.png` (bên phải, ~55% chiều rộng)

**Ý tưởng (bên trái, 1 dòng):** thay close factor cố định bằng quy tắc linh hoạt – bot chỉ được trả lượng nợ **vừa đủ** đưa
HF về mức mục tiêu (gần cơ chế "target HF" của Aave V4).

**Bảng:**
| Phương án | Oracle lệch 2,84% (sự cố) | Oracle lệch 4% |
|---|---|---|
| Cố định 50% (luật hiện tại) | 831K USD · 22 vụ | 1,17 tr USD · 23 vụ |
| Cố định 5% | 288K USD · 37 vụ | 1,04 tr USD · 80 vụ |
| **Linh hoạt: HF mục tiêu 1,001** | **306K USD · 22 vụ** | **1,03 tr USD · 22 vụ** |

**Ba ý chính:**
1. Giảm **63%** thiệt hại ở sự cố thật, **mỗi ví chỉ bị thanh lý 1 lần** (không lặp như close factor nhỏ cố định).
2. Khi oracle lệch 4%: **tốt nhất trong mọi phương án đã thử**.
3. Mục tiêu phải sát 1: đặt 1,05 còn tệ hơn luật hiện tại (125%).

**Ghi chú nhỏ cuối slide:** Quy tắc "k × (1 − HF)" bị loại vì không hội tụ (hết 8 block vẫn còn ví HF < 1). Mới đo phía lợi
khi oracle sai; 22 ví → cận dưới.

**Lời thuyết trình (~1 phút 15 giây):**
> "Ở phần trước, nhóm thấy close factor nhỏ giúp người vay mất ít hơn, nhưng có hai vấn đề: ví bị thanh lý nhiều lần, và khi
> oracle lệch sâu hơn – 4% – thì lợi ích gần như biến mất, chỉ còn giảm 8,6%.
> Vì vậy nhóm thử một hướng khác: không cố định một tỷ lệ cho mọi người, mà cho bot chỉ được trả lượng nợ vừa đủ để đưa
> Health Factor của từng vị thế về đúng 1,001. Ý tưởng này gần với cơ chế 'target health factor' trong Aave V4.
> Kết quả: ở đúng sự cố, thiệt hại giảm từ 831 nghìn xuống 306 nghìn đô, tức giảm 63%, gần bằng close factor 5% cố định –
> nhưng mỗi ví chỉ bị thanh lý đúng một lần, thay vì 37 vụ. Và khi oracle lệch 4%, đây là phương án tốt nhất trong tất cả
> các phương án nhóm đã thử.
> Có hai lưu ý. Thứ nhất, mục tiêu phải đặt sát 1: nếu đặt 1,05 thì còn tệ hơn luật hiện tại. Thứ hai, nhóm cũng thử một
> quy tắc khác – close factor tỷ lệ với mức HF tụt – và ban đầu nó cho con số đẹp nhất. Nhưng kiểm tra kỹ thì quy tắc đó
> không bao giờ thanh lý xong: hết thời gian mô phỏng vẫn còn ví dưới ngưỡng, nên con số đẹp chỉ là do bị cắt ngang. Nhóm
> đã loại nó khỏi so sánh."

---

## Slide 2 – Kết luận

**Nhãn nhỏ:** KẾT LUẬN
**Tiêu đề:** Kết luận và hướng phát triển

**Cột trái – Kết luận (5 ý):**
1. Oracle CAPO lệch 2,84% gây **22 vụ thanh lý oan**, 21 triệu USD nợ bị trả.
2. Mô hình Mesa tái hiện đúng **quy mô** sự cố và việc thiệt hại dồn vào 2 block đầu; chưa khớp số vụ theo block.
3. Thiệt hại thật của người vay **~830 nghìn USD – gấp ~4 lần** con số thưởng thanh lý 210 nghìn.
4. Thiệt hại tăng mạnh khi oracle lệch > 2%; giữ **HF ≥ 1,03** là đủ an toàn trong sự cố này.
5. Close factor nhỏ giảm thiệt hại nhưng không ngăn được vụ oan; **thanh lý "vừa đủ"** cho kết quả tốt và ổn định nhất.

**Cột phải – Hạn chế và hướng tiếp (3 ý):**
- Mới có 22 ví đã bị thanh lý → nạp toàn bộ người vay wstETH để kiểm chứng độc lập.
- Bot đơn giản (ngẫu nhiên, không phí ưu tiên) → mô hình nhiều bot cạnh tranh.
- Mới đo phía lợi khi oracle sai → thêm kịch bản giá sập thật để đo rủi ro nợ xấu.

**Lời thuyết trình (~1 phút):**
> "Tóm lại, nhóm rút ra năm điều.
> Một, sai lệch 2,84% của oracle CAPO đã gây 22 vụ thanh lý oan với 21 triệu đô nợ bị trả.
> Hai, mô hình đa tác nhân Mesa tái hiện đúng quy mô sự cố và đúng việc thiệt hại dồn vào hai block đầu, dù chưa khớp hoàn
> toàn số vụ theo từng block.
> Ba, thiệt hại thật của người vay khoảng 830 nghìn đô – gấp khoảng bốn lần con số 210 nghìn hay được nhắc tới, vì tài sản
> của họ còn bị định giá rẻ hơn thật.
> Bốn, thiệt hại tăng mạnh khi oracle lệch quá 2%, và người vay giữ HF từ 1,03 trở lên sẽ an toàn trong sự cố này.
> Năm, giảm close factor giúp người vay mất ít hơn nhưng không ngăn được vụ oan; cách thanh lý vừa đủ cho kết quả tốt và ổn
> định nhất.
> Về hạn chế: mô hình mới có 22 ví đã bị thanh lý, bot còn đơn giản, và mới đo phía lợi khi oracle sai. Hướng tiếp theo là
> nạp toàn bộ người vay, mô hình nhiều bot cạnh tranh, và thêm kịch bản giá sập thật để đo rủi ro nợ xấu. Nhóm xin cảm ơn."

---

## Câu hỏi có thể gặp
1. **"Vì sao không đề xuất Aave dùng luôn quy tắc 'vừa đủ'?"** – Vì mới đo phía lợi. Thanh lý vừa đủ để vị thế ngay sát ngưỡng
   (HF 1,001); nếu giá giảm tiếp, vị thế lại bị thanh lý, và khi giá sập thật giao thức có thể gánh nợ xấu. Cần thêm kịch bản
   giá sập để kết luận.
2. **"Sao HF mục tiêu 1,05 lại tệ hơn 50%?"** – Ở E-Mode, mỗi lần thanh lý chỉ cải thiện HF rất ít ((1 + bonus) × LT ≈ 0,96),
   nên muốn đưa HF lên tới 1,05 phải trả rất nhiều nợ – nhiều hơn cả mức 50%.
3. **"Quy tắc 'không hội tụ' là sao?"** – Close factor = k × (1 − HF) nhỏ dần khi HF tiến tới 1, giống mỗi lần chỉ đi nửa quãng
   đường còn lại: đi mãi không tới đích. Hết 8 block vẫn còn 1–22 ví dưới ngưỡng.
4. **"Phần này ai làm?"** – Ý tưởng do nhóm đề xuất; mã và lượt chạy có trợ lý AI hỗ trợ, nhóm đối chiếu kết quả (ghi rõ trong
   mục 3.7 của báo cáo).
