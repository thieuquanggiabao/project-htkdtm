# 20. Phương pháp xây dựng luồng Telegram Bot và OCR

## 1. Mục tiêu thiết kế

Luồng nhận ảnh cần tách riêng các trách nhiệm để có thể kiểm thử parser mà không cần gọi Telegram hoặc chạy OCR trên ảnh thật:

1. Bot tiếp nhận ảnh và kiểm tra nguồn gửi.
2. OCR biến ảnh thành văn bản.
3. Parser chuyển văn bản thành transaction DTO thống nhất.
4. Repository lưu ảnh/văn bản OCR và kết quả nhận diện vào staging.
5. Processor loại trừ ảnh trùng và giao dịch thất bại, sau đó gọi ETL.
6. Bot trả kết quả rõ ràng cho người gửi.

## 2. Luồng dữ liệu

```text
Telegram photo/document
  -> chat allowlist, kiểm tra kích thước, tải file tạm
  -> Pillow grayscale/autocontrast
  -> Tesseract vie+eng
  -> ReceiptTextParser -> RawTransactionDTO
  -> stg_raw_receipts (duy nhất theo telegram_file_id)
  -> bỏ qua ảnh trùng / từ chối giao dịch thất bại / chạy ETL
  -> fact_transactions, log khử trùng và log pipeline
  -> phản hồi Telegram
  -> xóa file tạm
```

Bot dùng long polling, được đăng ký trong Compose dưới profile `telegram`. Trong handler, phần OCR và ETL chạy bằng `asyncio.to_thread` để không chặn event loop Telegram. Tải ảnh có retry khi timeout; file tạm được xóa trong `finally`, kể cả khi xử lý lỗi.

## 3. Trách nhiệm từng module

| Module | Trách nhiệm |
| --- | --- |
| [`bot.py`](../src/backend/ingestion/telegram_bot/bot.py) | Khởi tạo Telegram application, xác thực chat ID, nhận photo/document ảnh, giới hạn 10 MB, tải ảnh, gọi processor và định dạng phản hồi. |
| [`ocr_engine.py`](../src/backend/ingestion/telegram_bot/ocr_engine.py) | Đọc ảnh bằng Pillow, chuyển grayscale, tăng tương phản bằng autocontrast và gọi Tesseract với `vie+eng`. Đồng thời điều phối parser. |
| [`receipt_text_parser.py`](../src/backend/ingestion/telegram_bot/receipt_text_parser.py) | Điều phối chuẩn hóa và trích xuất để tạo `RawTransactionDTO`, giữ API parser mà OCR engine đang sử dụng. |
| [`receipt_text_normalizer.py`](../src/backend/ingestion/telegram_bot/receipt_text_normalizer.py) | Chuẩn hóa số tiền, ngày/giờ, trạng thái, tên cửa hàng và dấu tiếng Việt. |
| [`receipt_field_extractor.py`](../src/backend/ingestion/telegram_bot/receipt_field_extractor.py) | Nhận diện các trường có nhãn như mã tham chiếu, tài khoản, ngân hàng, loại giao dịch và lời nhắn. |
| [`receipt_description_extractor.py`](../src/backend/ingestion/telegram_bot/receipt_description_extractor.py) | Làm sạch mô tả và tìm mô tả thay thế khi OCR không có nội dung gắn nhãn. |
| [`receipt_repository.py`](../src/backend/ingestion/telegram_bot/receipt_repository.py) | Ghi văn bản OCR và trường đã nhận diện vào `stg_raw_receipts`; `ON CONFLICT (telegram_file_id) DO NOTHING` ngăn cùng một file Telegram được lưu lại. |
| [`receipt_processor.py`](../src/backend/ingestion/telegram_bot/receipt_processor.py) | Gắn `user_id`, lưu staging, chặn giao dịch có trạng thái thất bại và chuyển giao dịch còn lại cho ETL. |
| [`pipeline_runner.py`](../src/backend/etl_pipeline/pipeline_runner.py) | Chuẩn hóa, phân loại, khử trùng, nạp fact table và ghi log thực thi. |

`ReceiptOCREngine` và `TelegramReceiptProcessor` được inject vào nhau qua constructor, giúp thay engine hoặc runner giả trong kiểm thử mà không cần Telegram thực.

## 4. Chuẩn hóa dữ liệu OCR

### 4.1. Văn bản và trường giao dịch

Parser chuẩn hóa Unicode, nhận dạng nhãn có dấu/không dấu và hỗ trợ giá trị ở cùng dòng nhãn hoặc ở dòng tiếp theo. Nội dung lời nhắn có thể bị OCR tách thành nhiều dòng; parser ghép các dòng liên tiếp và dừng khi gặp nhãn trường kế tiếp. Khoảng trắng thừa được gom lại nhưng nội dung nghiệp vụ không bị tự ý diễn giải.

Số tiền được quy đổi về số; transaction OCR hiện được tạo thành `RawTransactionDTO` với:

- `source_type="TELEGRAM"`, `bank_name="CASH"`.
- Giao dịch chi được biểu diễn bằng `amount` âm và `direction="EXPENSE"`.
- Các trường OCR bổ sung được lưu trong DTO và `raw_metadata`.

### 4.2. Ngày và giờ

Parser nhận dạng ngày số (ví dụ `08/11/2026`, `2026-11-08`) và ngày kiểu ngân hàng tiếng Việt (ví dụ `1 thg 11, 2026 lúc 23:27`). Giờ chỉ được lấy khi gắn với ngày hoặc có nhãn thời gian; đồng hồ trên thanh trạng thái hay đồng hồ đếm ngược QR không được mặc định xem là giờ giao dịch.

Thời gian có múi giờ Việt Nam UTC+07:00. Nếu ảnh không thể hiện ngày hoặc giờ, parser đánh dấu riêng thành phần bị suy đoán trong `raw_metadata`; phản hồi bot hiển thị “Chưa nhận diện được từ ảnh” thay vì giả định giá trị đó là thông tin đọc được. Với ngày rõ nhưng thiếu giờ, timestamp nội bộ dùng đầu ngày để có thể lưu vào ETL; giờ vẫn được báo là chưa nhận diện.

### 4.3. Trạng thái

Các từ khóa thất bại như “thất bại”, “bị từ chối”, `failed` khiến processor không nạp giao dịch vào ETL. Trạng thái không nhận diện được không được báo thành công; bot hiển thị trạng thái chưa xác định và cảnh báo phù hợp. Đây là nhận diện theo chữ OCR, không phải xác minh trực tiếp với ngân hàng.

## 5. Staging, khử trùng và nạp dữ liệu

Processor lưu kết quả OCR vào `stg_raw_receipts` trước khi trả phản hồi. Nếu `telegram_file_id` đã tồn tại, processor trả trạng thái duplicate và không chạy ETL lại. Nếu parser không tạo được giao dịch, staging vẫn có thể ghi nhận ảnh/văn bản cùng trạng thái lỗi để phục vụ kiểm tra.

Giao dịch vượt qua bước trạng thái được gửi vào `ETLPipelineRunner` với `user_id` cấu hình. ETL chuẩn hóa thời gian theo múi giờ Việt Nam, làm sạch mô tả, suy luận danh mục/đơn vị, kiểm tra trùng dựa trên mã tham chiếu hoặc dữ liệu tương tự trong cửa sổ thời gian, rồi ghi `fact_transactions` và log. Khử trùng theo giao dịch là bước riêng với khử trùng file ID tại staging.

## 6. Phương pháp phát triển và kiểm thử

Khi mở rộng nhận diện ngân hàng hoặc sửa chuẩn hóa:

1. Lưu một đoạn OCR mẫu đại diện, bỏ thông tin tài khoản nhạy cảm trước khi đưa vào test.
2. Thêm/điều chỉnh nhãn và quy tắc trong `ReceiptTextParser`; tránh dựa vào vị trí cố định của text trên ảnh.
3. Viết test parser cho trường hợp đúng, giá trị bị xuống dòng, thiếu ngày/giờ và nhãn kế tiếp để chắc chắn nội dung không ăn sang trường khác.
4. Kiểm thử phản hồi processor/bot để xác nhận trạng thái suy đoán không bị trình bày như dữ liệu đọc được.
5. Chạy regression tests từ thư mục `src/backend`:

   ```powershell
   $env:PYTHONPATH = "."
   pytest tests/test_phase2_etl.py tests/test_telegram_receipt_response.py tests/test_telegram_bot_download.py -q
   ```

Các bài test parser không cần token Telegram thật. Kiểm thử end-to-end cần PostgreSQL đã khởi tạo; kiểm thử trực tiếp OCR cần ảnh mẫu và Tesseract cùng gói ngôn ngữ `vie+eng`.

## 7. Kiểm tra parser qua API

Khi backend đang chạy, endpoint sau nhận văn bản OCR trực tiếp, hữu ích để phân biệt lỗi OCR hình ảnh với lỗi chuẩn hóa:

```http
POST /api/v1/ingestion/ingest-receipt-text
Content-Type: application/json
```

```json
{
  "ocr_text": "Ngày thực hiện\n1 thg 11, 2026 lúc 23:27\nLời nhắn\nThanh toán QR\nSố tiền: 1,080,000 VND",
  "chat_id": 12345
}
```

Endpoint chạy parser rồi ETL; chỉ dùng dữ liệu thử nghiệm phù hợp và không đưa token, số tài khoản đầy đủ hoặc dữ liệu tài chính nhạy cảm vào log/chia sẻ.

