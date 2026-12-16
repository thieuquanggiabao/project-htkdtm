# 12. Kết nối PostgreSQL và cấu hình BI trên Apache Superset

## 1. Kết nối PostgreSQL

Compose định danh PostgreSQL bằng service `postgres_db`, database
`personal_finance_dw`, cổng nội bộ `POSTGRES_INTERNAL_PORT` (mặc định `5432`). Superset dùng DNS nội bộ Compose và
SQLAlchemy dialect `postgresql+psycopg2`; không dùng `localhost` giữa hai
container.

```text
postgresql+psycopg2://<POSTGRES_USER>:<POSTGRES_PASSWORD>@postgres_db:<POSTGRES_INTERNAL_PORT>/<POSTGRES_DB>
```

Ứng dụng lấy thông tin đăng nhập qua biến môi trường. Tạo `.env` cục bộ từ
`.env.example`, thay các giá trị `CHANGE_ME_*` bằng chuỗi ngẫu nhiên riêng.
Không đưa `.env` vào dashboard export hoặc tài liệu. Từ máy ngoài Docker, host
là `localhost` và cổng là `POSTGRES_PORT` đã publish.

## 2. Thiết lập

1. Điền `POSTGRES_*`, `SUPERSET_SECRET_KEY` và `SUPERSET_GUEST_TOKEN_SECRET` vào
   `.env` cục bộ. Giữ secret Superset ổn định giữa các lần khởi động.
2. Khởi động PostgreSQL và Superset theo hướng dẫn vận hành của nhóm; đợi
   healthcheck `pg_isready` báo database sẵn sàng.
3. Provisioning tự tạo kết nối `Personal Finance DW (PostgreSQL)` và đồng bộ 8
   semantic views. Nếu thêm thủ công, vào **Settings → Database Connections →
   + Database**, chọn PostgreSQL, nhập URI mẫu, điền thông tin tương ứng rồi
   chọn **Test Connection**.
4. Vào **Data → Datasets → + Dataset**, chọn database trên, schema `public` và
   đồng bộ metadata các semantic views.
5. Provisioning tự áp dụng `src/superset/metrics.sql` sau khi kết nối database,
   rồi đồng bộ bốn dataset bổ sung. Nếu cài thủ công, chạy file SQL sau
   `init_database.sql` và `04_semantic_views.sql` trước khi đồng bộ metadata.

## 3. Datasets và chỉ số

`vw_clean_transactions` là dữ liệu giao dịch sạch, đã bỏ chuyển khoản nội bộ và
join chiều thời gian, danh mục, tài khoản, merchant. `vw_monthly_savings_rate`
cung cấp thu, chi, tiết kiệm ròng và tỷ lệ tiết kiệm tháng.
`vw_category_budget_monitoring` đối chiếu ngân sách với thực chi.
`vw_spending_heatmap` tổng hợp theo thứ và giờ. `vw_ai_forecast_combined` ghép
thực tế với forecast và khoảng tin cậy. `vw_anomaly_feed` liệt kê giao dịch AI
đánh dấu. `vw_burn_rate_gauge` tổng hợp tốc độ dùng ngân sách và dự phóng cuối
tháng. Các `vw_bi_*` bổ sung dòng tiền ngày, tỷ trọng danh mục, sai số forecast
và tỷ lệ bất thường.

| Chỉ số | Định nghĩa | Dataset gợi ý |
|---|---|---|
| Tổng thu | Tổng `amount` khi `direction = INCOME` | `vw_clean_transactions` |
| Tổng chi | Tổng `abs_amount` khi `direction = EXPENSE` | `vw_clean_transactions` |
| Dòng tiền ròng | Tổng thu trừ tổng chi | `vw_bi_cashflow_daily.net_cashflow` |
| Tỷ lệ tiết kiệm | `(thu - chi) / thu * 100`; bỏ mẫu số 0 | `vw_monthly_savings_rate.net_savings_rate_pct` |
| Tỷ trọng danh mục | Chi danh mục / tổng chi cùng user, tháng * 100 | `vw_bi_category_spending.spending_share_pct` |
| Vượt ngân sách | Thực chi trừ hạn mức và phần trăm ngân sách | `vw_category_budget_monitoring` |
| Sai số forecast | `(thực tế - dự báo) / dự báo * 100` khi có cả hai | `vw_bi_forecast_variance.forecast_error_pct` |
| Tỷ lệ bất thường | Giao dịch bất thường / giao dịch thu chi * 100 | `vw_bi_anomaly_rate.anomaly_rate_pct` |

Đặt format tiền tệ VND cho giá trị tiền và phần trăm cho tỷ lệ. Không cộng các
phần trăm đã tính sẵn qua nhiều tháng; KPI tổng hợp cần tính lại từ tổng tử số
và mẫu số.

## 4. RLS và quyền truy cập

Giữ `user_id` trong tất cả view/dataset nhúng. Row Level Security phải lấy
`user_id` từ backend đã xác thực và Guest Token; không tin `user_id` do trình
duyệt hoặc filter gửi lên. Viewer chỉ nên có quyền đọc cần thiết.

## 5. Dashboard và cảnh báo

Ba dashboard gồm Tổng quan dòng tiền, Hành vi chi tiêu, Dự báo & Cảnh báo AI.
Trong **Manage → Alerts & Reports**, có thể tạo cảnh báo trên dataset ngân sách
với điều kiện `is_over_budget = true` hoặc `over_budget_pct >= ngưỡng` do nhóm
chọn. Chọn lịch và kênh gửi phù hợp. Lịch gửi cần Celery beat/worker và SMTP;
Compose hiện tại chưa khai báo các dịch vụ này.

Star Schema chưa lưu số dư tài khoản theo thời điểm hoặc bảng forecast dòng
tiền ròng. Dashboard thể hiện dòng tiền ròng và số dư cuối tháng dự phóng từ
burn-rate, không phải số dư ngân hàng thực tế. Forecast hiện là chi tiêu; chỉ
so sánh sai số vào ngày có cả giá trị thực tế và dự báo.
