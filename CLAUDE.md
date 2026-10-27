# Hướng dẫn cho agent làm việc trong repo này

## Luôn chia nhỏ việc
- Làm theo từng bước nhỏ: mỗi lần ghi/sửa file tối đa ~150 dòng. Viết bản tối thiểu chạy được trước,
  chạy test, rồi mở rộng dần.
- KHÔNG soạn cả một module lớn trong một lượt suy nghĩ.
- Lý do (sự cố 2026-10-27, milestone M7 grounding): agent cố viết cả module trong một lượt suy nghĩ quá dài,
  bị kẹt "Request timed out" 3 lần (2 lần sonnet, 1 lần opus). Khi được yêu cầu làm từng bước nhỏ thì xong trong ~3 phút.

## Quy ước chung
- Chạy mọi thứ qua `uv run`. Cài môi trường: `uv sync --extra dev` (`uv sync` trơn sẽ gỡ pytest/ruff).
- Test offline: `uv run pytest -m "not network" -q`. Lint: `uv run ruff check src tests scripts`.
- Không đọc/in/sửa `.env` (chứa key). Không commit/push trừ khi được yêu cầu.
- Kế hoạch hiện tại: `docs/ke-hoach-credit-copilot-gd1.md`. Tiến trình: `PROGRESS.md`. Tồn đọng: `docs/ton-dong.md`.
