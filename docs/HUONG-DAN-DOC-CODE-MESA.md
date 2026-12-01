# Hướng dẫn nắm hoàn toàn `capo_mesa.py` và `capo_sweep.py`

Đi theo 6 chặng. Mỗi chặng: **đọc đúng các dòng ghi bên dưới → tự trả lời câu hỏi → chạy lệnh thử**.
Không cần học thuộc; mục tiêu là tự giải thích được bằng lời của mình. Câu nào chưa trả lời được thì hỏi Jarvis.
Mọi lệnh chạy từ thư mục `~/liqud-ex`.

---

## Bản đồ hai file

### `capo_mesa.py` (247 dòng) – định nghĩa mô hình + chạy 1 kịch bản
| Dòng | Tên | Làm gì |
|---|---|---|
| 1–16 | docstring | mô tả mục tiêu, tác nhân, cách chạy |
| 17–27 | import, `ROOT`, `DATA` | thư viện; đường dẫn tới `data/capo_mar2026.json` |
| 29–42 | hằng số | tỷ giá thật, độ lệch, giá ETH, LT, bonus, close factor, ngưỡng $2.000 |
| 45–69 | `dung_lai_vi_the(row)` | biến 1 vụ thật (dòng json) thành 1 vị thế (dict) |
| 72–74 | `nap_vi_the()` | đọc 22 vụ → danh sách 22 dict |
| 76–84 | `class Oracle` | cái cân: trả giá wstETH theo block |
| 87–108 | `class Borrower` | tác nhân người vay: thế chấp, nợ, `hf_oracle`, `hf_true` |
| 111–124 | `class Liquidator` | tác nhân bot: mỗi block tìm ví HF < 1 và thanh lý |
| 127–151 | `CapoModel.__init__` | dựng Oracle + Borrower + Liquidator + DataCollector |
| 153–175 | `CapoModel.thanh_ly` | **luật thanh lý** + cộng dồn số liệu |
| 177–181 | `CapoModel.step` | 1 block: dời oracle, cho bot chạy, ghi sổ |
| 185–190 | `chay(...)` | tạo mô hình, chạy N block, trả mô hình |
| 193–242 | `demo()` | chạy sự cố, in bảng so sánh, vẽ `capo_mesa.png` |

### `capo_sweep.py` (79 dòng) – dùng lại mô hình, đổi độ lệch oracle
| Dòng | Tên | Làm gì |
|---|---|---|
| 23 | `from capo_mesa import chay, nap_vi_the` | không có mô hình riêng |
| 25–26 | `EPS_LUOI`, `SEEDS` | 7 mức lệch × 5 seed |
| 29–38 | `chay_mot_eps(eps, positions)` | chạy 5 seed cho 1 mức lệch, gom kết quả |
| 41–74 | `demo()` | lặp mọi mức lệch, in bảng, vẽ `capo_sweep.png` |

---

## Kiến thức nền dùng trong code
| Khái niệm | Ở đâu | Ý nghĩa ngắn |
|---|---|---|
| `class X(mesa.Agent)` + `super().__init__(model)` | Borrower, Liquidator | tạo tác nhân; Mesa tự cấp `unique_id` và tự thêm vào `model.agents` |
| `class X(mesa.Model)` + `super().__init__(rng=seed)` | CapoModel | mô hình; `self.rng` là bộ sinh ngẫu nhiên có seed (chạy lại ra y hệt) |
| `@property` | `hf_oracle`, `hf_true` | gọi như biến (`b.hf_oracle`) nhưng mỗi lần đều TÍNH LẠI |
| `self.agents_by_type[Liquidator].shuffle_do("step")` | `step` | gọi `step()` của mọi Liquidator theo thứ tự ngẫu nhiên |
| `mesa.DataCollector(model_reporters=..., agenttype_reporters=...)` | `__init__` | sổ ghi; `collect()` ghi 1 dòng; `get_model_vars_dataframe()` lấy bảng |
| `lambda m: m.so_vu` | reporters | hàm nhỏ không tên: nhận model, trả số cần ghi |
| list comprehension `[f(x) for x in ds]` | `nap_vi_the`, `__init__` | tạo danh sách gọn |

---

## Chặng 1 – Hằng số (dòng 29–42)
Đọc: dòng 32–42.
Tự trả lời:
1. `EPS_SU_CO` bằng bao nhiêu và được tính từ hai số nào?
2. Cửa sổ oracle lệch (`BLOCK_BAT_DAU`→`BLOCK_KET_THUC`) dài bao nhiêu block? So với 8 block mô hình chạy thì sao?
   (Lưu ý: 24.626.631 cũng là block bắt đầu cửa sổ QUÉT – điểm bắt đầu lệch thật chưa xác định.)
3. Vì sao có hai bộ LT/bonus (eMode và thường)?
Chạy thử: `uv run python -c "import sys; sys.path.insert(0,'mesa_capo'); import capo_mesa as c; print(c.EPS_SU_CO, c.BLOCK_KET_THUC-c.BLOCK_BAT_DAU)"`

## Chặng 2 – Dựng ví từ dữ liệu (dòng 45–74)
Đọc: `dung_lai_vi_the` và `nap_vi_the`.
Tự trả lời:
1. Vì sao nợ = 2 × nợ đã trả (khi ≥ $2.000)? Khi nào nợ = nợ đã trả?
2. Viết lại bằng tay công thức tính `coll_wsteth` từ `hf_as_priced`.
3. "Khớp 22 vụ là do cách dựng" – dòng nào cho thấy điều đó?
Chạy thử: `uv run python -c "import sys; sys.path.insert(0,'mesa_capo'); import capo_mesa as c; p=c.nap_vi_the(); print(len(p)); print(p[0])"`

## Chặng 3 – Ba thành phần (dòng 76–124)
Đọc: `Oracle`, `Borrower`, `Liquidator`.
Tự trả lời:
1. Oracle có phải tác nhân Mesa không? Vì sao không cần?
2. Borrower có hàm `step()` không? Vậy nó "làm" gì trong mô hình?
3. Trong `Liquidator.step`, vì sao kiểm `b.hf_oracle < 1.0` hai lần (dòng 120 và 123)?
4. `capacity = 6` ảnh hưởng gì? Nếu có 100 ví HF < 1 thì một block thanh lý được tối đa bao nhiêu?

## Chặng 4 – Luật thanh lý (dòng 153–175) – QUAN TRỌNG NHẤT
Đọc từng dòng. Tự tính tay cho ví `0x4f962b…` (nợ 12.609 WETH, thế chấp 11.054 wstETH, LT 0,95, bonus 1%):
1. `cf` bằng 50% hay 100%? Vì sao?
2. `tra` = ? WETH. `thu` = ? wstETH (dùng giá oracle 1,19395).
3. Sau thanh lý, HF_oracle mới = ? (đáp số log: 1,0293)
4. Vì sao `oan` so `hf_t` (giá thật) chứ không phải `hf_o`?
5. `bonus_usd` tính theo giá nào? Thiệt hại THẬT của người vay khác `bonus_usd` thế nào?

## Chặng 5 – Một bước và cả lượt chạy (dòng 127–151, 177–190)
Đọc: `__init__`, `step`, `chay`.
Tự trả lời:
1. Thứ tự trong `step`: dời block → bot chạy → ghi sổ. Nếu ghi sổ TRƯỚC khi bot chạy thì bảng kết quả lệch thế nào?
2. `start_block` mặc định là bao nhiêu? Oracle đã lệch ở block đó chưa?
3. `chay(so_block=8)` gọi `step()` mấy lần?
Chạy thử (xem sổ ghi):
`uv run python -c "import sys; sys.path.insert(0,'mesa_capo'); import capo_mesa as c; m=c.chay(); print(m.datacollector.get_model_vars_dataframe())"`

## Chặng 6 – In kết quả, vẽ hình, và file sweep
Đọc: `demo()` của `capo_mesa.py` rồi toàn bộ `capo_sweep.py`.
Tự trả lời:
1. Biểu đồ TRÁI của `capo_mesa.png` vẽ từ dữ liệu thật hay từ mô hình? (xem dòng 221–228)
2. Sweep chạy mô hình tổng cộng bao nhiêu lần?
3. Dòng 52 kiểm "ổn định giữa các seed" bằng những đại lượng nào? Đại lượng nào KHÔNG được kiểm?
4. Vì sao `positions` được dựng 1 lần rồi dùng lại? (gợi ý: Borrower có sửa `coll`, `debt` của dict không?)

---

## Bài tập kiểm tra hiểu (đoán trước → sửa → chạy → so)
1. Đổi `capacity=6` thành `capacity=2` trong `chay()`. Đoán: bao nhiêu block để thanh lý hết 22 ví? Tổng thiệt hại có đổi không?
2. Đổi `n_liquidators=3` thành `1`. Đoán số vụ ở block đầu.
3. Cho `eps=0`. Đoán bảng kết quả.
4. Thêm vào `model_reporters` một cột `"mat_that_usd"` (thiệt hại theo giá thật). Đoán con số ở sự cố (gợi ý: ≈ 4 lần bonus).
5. In ra 5 ví có nợ lớn nhất. Bao nhiêu % tổng nợ trả nằm ở 1 ví lớn nhất?
6. Giải thích bằng lời (không nhìn code) cho một người bạn: "mỗi block mô hình làm gì".

Khi làm xong 6 chặng + 6 bài tập là đã nắm hoàn toàn hai file.
