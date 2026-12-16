# 13. Đặc tả BI và kịch bản demo end-to-end

## Mục tiêu trình bày

Ba dashboard Superset trả lời năm câu hỏi trong `docs/01_tong_quan_du_an.md`:
tỷ lệ tiết kiệm ròng, danh mục vượt ngân sách, thời điểm chi tiêu tập trung,
số dư cuối tháng dự kiến và giao dịch bất thường cần rà soát.

## Ý nghĩa biểu đồ và chỉ số

### 01. Tổng quan dòng tiền

- KPI tổng thu, tổng chi và tỷ lệ tiết kiệm cho biết quy mô dòng tiền và phần
  thu nhập còn lại. Tỷ lệ không xác định khi tổng thu bằng 0.
- Biểu đồ thu, chi, dòng tiền ròng theo ngày/tháng cho thấy xu hướng.
- Gauge burn-rate và số dư cuối tháng là ước tính từ chi thực tế và phần dự báo
  còn lại, không phải số dư ngân hàng đồng bộ trực tiếp.
- Bảng ngân sách cho biết hạn mức, thực chi và tỷ lệ vượt theo danh mục.

### 02. Hành vi chi tiêu

- Heatmap ngày trong tuần × giờ làm nổi bật thời điểm nhiều giao dịch hoặc tổng
  chi cao. Có thể dùng số giao dịch hoặc tổng tiền làm metric.
- Donut tỷ trọng danh mục cho biết nhóm nào chiếm phần lớn chi tiêu.
- Biểu đồ theo tài khoản và merchant giúp truy nguyên nguồn tiền và nơi phát
  sinh chi; bảng chi tiết hỗ trợ tìm kiếm và drill-down.

### 03. Dự báo và cảnh báo AI

- Chuỗi thời gian đặt chi tiêu thực tế cạnh dự báo AI và khoảng tin cậy.
- KPI forecast 30 ngày và số dư cuối tháng hỗ trợ lập kế hoạch.
- Bảng anomaly hiển thị ngày, tài khoản, danh mục, merchant, mô tả và điểm
  bất thường để người dùng so sánh với sao kê.
- Tỷ lệ anomaly là số giao dịch thu/chi được gắn cờ chia tổng giao dịch thu/chi;
  đây là tín hiệu rà soát, không kết luận gian lận.

## Kịch bản demo

1. **Nạp dữ liệu:** dùng nguồn CSV/sao kê, email hoặc OCR đã cấu hình với tập
   mẫu không chứa thông tin ngân hàng thật.
2. **Kiểm tra kho:** xác nhận dữ liệu staging được chuẩn hóa, khử trùng và nạp
   vào `fact_transactions` với khóa chiều ngày, danh mục, tài khoản.
3. **Chạy AI:** kích hoạt phân loại, phát hiện anomaly và tạo forecast; xác nhận
   cờ `is_anomaly` và các dòng `ai_spending_forecast`.
4. **Cập nhật BI:** lần thiết lập đầu chạy `src/superset/metrics.sql`, rồi làm
   mới metadata dataset trong Superset.
5. **Đọc dashboard tổng quan:** chọn thời gian, giải thích tổng thu, tổng chi,
   tỷ lệ tiết kiệm và biến động dòng tiền.
6. **Tìm thói quen:** dùng heatmap xác định giờ/ngày chi nhiều, lọc danh mục,
   tài khoản hoặc merchant để tìm nguyên nhân.
7. **Xem forecast và cảnh báo:** so sánh forecast với thực tế, mở anomaly feed,
   kiểm tra danh mục vượt ngân sách và lịch Alert/Report.
8. **Kết thúc:** nhấn mạnh dashboard phản ánh dữ liệu đã nạp; forecast là ước
   tính và anomaly cần người dùng xác minh.

## Câu dẫn thuyết trình

“Dữ liệu giao dịch được thu thập từ nguồn người dùng cho phép, làm sạch và khử
trùng trước khi nạp vào kho hình sao. AI hỗ trợ phân loại, phát hiện giao dịch
lệch chuẩn và dự báo chi tiêu. Superset tổng hợp dòng tiền, ngân sách và hành
vi theo thời gian để người dùng nhận biết xu hướng và khoản cần xem xét.”
