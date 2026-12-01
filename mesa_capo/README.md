# mesa_capo — Thanh lý OAN do oracle CAPO (10/03/2026) bằng Mesa 3.x

Bản **học tập**, riêng, theo phong cách repo MesaBasic: mỗi file một ví dụ tự chạy, có docstring
"Mục tiêu / Tác nhân / Cách chạy", chú thích tiếng Việt cho người mới.

> Lưu ý: số thực `float`, **KHÔNG khớp tới wei** như engine liqud-ex (`src/liqex/engine`);
> vị thế được **dựng ngược** từ dữ liệu 22 vụ thật; **không phải tư vấn đầu tư**.

## Câu chuyện
Ngày 10/03/2026, oracle wstETH của Aave V3 Core báo 1,19395 trong khi tỷ giá thật là 1,22885
(lệch −2,84%) suốt ~1.200 block. Các vị thế vay WETH thế chấp wstETH còn khoẻ (HF thật ≥ 1)
bỗng có HF theo oracle < 1, bị bot thanh lý: 22 vụ, nợ bị trả $21,0M, bonus người vay mất $210K.

## Danh mục
| File | Nội dung |
| :--- | :--- |
| `capo_mesa.py` | Mô hình chính: `Oracle` (không phải agent), `Borrower`, `Liquidator` (`mesa.Agent`), `CapoModel` (`mesa.Model`, `DataCollector`). `demo()` chạy cửa sổ sự cố, in bảng so với thật, lưu `capo_mesa.png`. |
| `capo_sweep.py` | Quét độ lệch oracle ε ∈ {0, −0,5%, −1%, −2%, −2,84%, −4%, −6%} → số ví bị oan / bonus mất / thiệt hại thật, lưu `capo_sweep.png`. |
| `capo_closefactor.py` | Giữ ε = −2,84%, quét close factor {10%, 25%, 50%, 100%} → số vụ, nợ trả, bonus mất và **thiệt hại thật** (định giá theo tỷ giá thật), lưu `capo_closefactor.png`. |
| `capo_closefactor_linhhoat.py` | Close factor LINH HOẠT: quy tắc A (trả vừa đủ đưa HF về mục tiêu T) và B (k × (1 − HF)), so với CF cố định 50%/10%/5% ở ε = −2,84% và −4%, lưu `capo_closefactor_linhhoat.png`. |
| `app_thanh_ly_vua_du.py` | MVP Streamlit: đọc vị thế THẬT trên chuỗi (Aave V3, cần `ALCHEMY_RPC_URL`), so luật close factor hiện tại với "thanh lý vừa đủ" (engine tính tới wei) + kiểm oracle CAPO. Chạy: `uv run streamlit run mesa_capo/app_thanh_ly_vua_du.py`. Hướng dẫn + ví mẫu: `README-app-thanh-ly-vua-du.md`. |
| `HUONG-DAN-DOC-CODE.md` | Hướng dẫn tự học 6 chặng + bài tập để nắm hoàn toàn `capo_mesa.py` và `capo_sweep.py`. |
| `requirements.txt` | Danh sách dependencies cho `mesa_capo`: `mesa`, `matplotlib`, `numpy`, `pandas`. |
| `../tests/test_mesa_capo.py` | Test: dựng đúng HF; ε = 0 → 0 vụ oan; ε = −2,84% → 22 vụ oan; seed cố định → tái lập; close factor linh hoạt đưa HF về mục tiêu. |

## Cài đặt & Cách chạy
- Dùng `uv` trong repo:
  ```bash
  uv sync --extra dev --extra mesa
  ```
- Hoặc cài đặt trực tiếp qua pip:
  ```bash
  pip install -r mesa_capo/requirements.txt
  ```

Chạy mô phỏng:
```bash
uv run python mesa_capo/capo_mesa.py
uv run python mesa_capo/capo_sweep.py
uv run python mesa_capo/capo_closefactor.py
uv run python mesa_capo/capo_closefactor_linhhoat.py
uv run pytest tests/test_mesa_capo.py -q
```

## Nguồn tham số (xem docstring `dung_lai_vi_the`)
- Cửa sổ, tỷ giá, ε: `PROGRESS.md` mục "Kết quả CAPO". ε dùng 1,19395/1,22885 − 1 = −2,84%.
- eMode 1 (ETH-correlated): LT 95%, bonus 1% — đọc từ cache RPC (`getEModeCategoryData(1)`).
- wstETH ngoài eMode: LT 81% — kiến thức Aave, **chưa đối chiếu** cache; bonus 6% khớp dữ liệu.
- Luật thanh lý: close factor 50%, 100% khi HF ≤ 0,95 hoặc nợ/thế chấp < $2.000 (theo `engine/v3_rules.py`).

## Giới hạn cần nhớ
1. Demo khớp dữ liệu thật (22 vụ, $21,0M, $210K) **phần lớn do cách dựng** (nợ = 2 × repaid, thế chấp suy
   từ hf_as_priced) — đây là kiểm tra nhất quán, không phải kiểm chứng độc lập.
2. Hai vụ ($1.099, $1.329) nhập nhằng giữa close factor 50%/100% — chọn 100%, lệch < 0,02% tổng.
3. Chỉ 22 ví **đã bị thanh lý**; chưa có các ví thế chấp wstETH nhưng không bị thanh lý, nên chưa kiểm được
   "mô hình có tách đúng 22 vụ oan" (việc của bước tiếp theo).
4. Thời điểm từng vụ theo block không được mô hình hoá (bot trong mô hình xử lý ngay khi thấy).
