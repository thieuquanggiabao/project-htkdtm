# 19. Hướng dẫn cài đặt và vận hành Telegram Bot OCR

Tài liệu này hướng dẫn dựng riêng Telegram Bot nhận ảnh biên lai, nhận diện nội dung bằng Tesseract OCR và ghi giao dịch vào PostgreSQL qua ETL. Dịch vụ bot chạy tách biệt với FastAPI; cách này tránh tiến trình polling Telegram chiếm luồng xử lý API.

## 1. Thành phần và yêu cầu

- Docker Desktop có Docker Compose v2; Git.
- Một bot Telegram được tạo bằng `@BotFather`.
- Chat Telegram riêng hoặc nhóm được chọn để gửi ảnh.
- File `.env` có cấu hình cơ sở dữ liệu và các secret bắt buộc của Compose.

Container bot dùng chung [Dockerfile backend](../src/backend/Dockerfile), trong đó cài Python dependencies, Tesseract và gói ngôn ngữ tiếng Việt `tesseract-ocr-vie`. Không cần cài Tesseract riêng trên máy host khi chạy bằng Docker.

## 2. Chuẩn bị cấu hình

Mở terminal tại thư mục `nhom13-65httt`:

```powershell
Copy-Item .env.example .env
```

Mở `.env` và cập nhật:

| Biến | Giá trị |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | Token do `@BotFather` cấp. Giữ bí mật, không commit vào Git. |
| `TELEGRAM_CHAT_ID` | Chat ID dạng số của chat được phép gửi ảnh. |
| `TELEGRAM_USER_ID` | `user_id` hợp lệ trong bảng `users`; mặc định mẫu là `1`. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Thông tin database của dự án. |
| `SECRET_KEY`, `SUPERSET_SECRET_KEY`, `SUPERSET_GUEST_TOKEN_SECRET` | Thay giá trị mẫu bằng secret riêng. Compose bắt buộc hai biến `SUPERSET_*` này ngay cả khi chỉ khởi chạy bot. |

Tạo bot trong Telegram bằng `/newbot` tại `@BotFather`. Lấy chat ID từ thông tin chat của tài khoản/nhóm, sau đó điền chính xác vào `TELEGRAM_CHAT_ID`. Với nhóm, chat ID thường là số âm. Bot chỉ kiểm tra chat ID, không kiểm tra riêng người gửi trong chat đó; nên dùng chat riêng hoặc nhóm đáng tin cậy.

Không chia sẻ file `.env` hoặc token bot. Đổi token qua `@BotFather` nếu token bị lộ.

## 3. Khởi chạy bot

Từ thư mục `nhom13-65httt`, chạy:

```powershell
docker compose --profile telegram up -d --build postgres_db telegram_bot
```

Lệnh này build image backend (có Tesseract OCR), khởi động PostgreSQL và đợi database qua health check trước khi chạy bot. Khi PostgreSQL được tạo lần đầu với volume mới, `src/database/init_database.sql` tự khởi tạo schema và dữ liệu cần thiết.

Kiểm tra container và log:

```powershell
docker compose ps
docker compose logs -f telegram_bot
```

Trong Telegram, mở bot và gửi `/start`, sau đó gửi ảnh biên lai dưới dạng ảnh hoặc tài liệu hình ảnh. Ảnh lớn hơn 10 MB bị từ chối. Bot sẽ trả về trạng thái xử lý, số tiền, ngày/giờ và các thông tin nhận diện được.

Dừng riêng bot:

```powershell
docker compose stop telegram_bot
```

Tắt toàn bộ dịch vụ đã chạy:

```powershell
docker compose down
```

Lệnh `down` không xóa volume database; không dùng `down -v` nếu muốn giữ dữ liệu.

## 4. Database đã có sẵn

Nếu database được khởi tạo từ trước khi có các cột staging chi tiết biên lai, hãy áp dụng migration [20261130_add_receipt_details.sql](../src/database/migrations/20261130_add_receipt_details.sql) vào database trước khi chạy bot. Không cần chạy migration này với database mới đã khởi tạo từ `init_database.sql`.

Kiểm tra `TELEGRAM_USER_ID` trỏ tới user tồn tại trong database. Bot dùng giá trị này để gắn giao dịch vào đúng tài khoản khi ETL nạp dữ liệu.

## 5. Xử lý sự cố thường gặp

| Hiện tượng | Kiểm tra |
| --- | --- |
| Bot không khởi động, báo thiếu biến môi trường | Điền các biến bắt buộc trong `.env`, đặc biệt database credentials và Superset secrets. |
| Bot báo cần cấu hình token hoặc chat ID | Kiểm tra token thật từ BotFather và chat ID dạng số; không để giá trị mẫu `your_...`. |
| Bot không phản hồi ảnh | Xác nhận gửi từ đúng chat ID; xem `docker compose logs telegram_bot`. |
| OCR không nhận diện được | Gửi ảnh rõ, đủ sáng, không bị cắt; kiểm tra log container và gói ngôn ngữ Tesseract. |
| Database connection lỗi | Kiểm tra PostgreSQL healthy bằng `docker compose ps` và cấu hình database trong `.env`. |
| Ảnh bị báo đã tiếp nhận | Bot dùng Telegram `file_id` để ngăn lưu staging ảnh trùng; gửi lại cùng ảnh không tạo staging mới. |

Để thử riêng parser bằng văn bản OCR mẫu mà không gửi ảnh qua Telegram, khởi chạy backend và dùng `POST /api/v1/ingestion/ingest-receipt-text` tại Swagger `http://localhost:8000/docs`. Luồng này được mô tả trong [phương pháp xây dựng](20_phuong_phap_xay_dung_luong_telegram_bot_ocr.md).

