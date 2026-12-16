# Hướng Dẫn Cấu Hình Kết Nối PostgreSQL Vào Apache Superset

> **Học phần:** Hệ thống Kinh doanh Thông minh (HTKDTM)  
> **Đề tài:** Hệ thống Quản lý Tài chính Cá nhân Thông minh tích hợp thu thập dữ liệu tự động, AI phân loại và dự báo, trực quan hóa bằng Apache Superset  
> **Nhóm thực hiện:** `nhom13-65httt` — **GVHD:** ThS. Đỗ Oanh Cường  
> **Người phụ trách hạng mục BI & Superset:** Nguyễn Thị Khanh (MSV: `2351160531`, Lớp: `65HTTT`)

---

## 1. Mục Tiêu Và Kiến Trúc Kết Nối

Tài liệu này hướng dẫn chi tiết cách cấu hình, khởi tạo và kiểm thử kết nối giữa **Kho dữ liệu Star Schema trên PostgreSQL 16** (`htkdtm_postgres`) và **Nền tảng trực quan hóa Apache Superset** (`htkdtm_superset`) thông qua mạng nội bộ Docker (`htkdtm_network`).

```mermaid
flowchart LR
    subgraph DOCKER["Docker Network: htkdtm_network (bridge)"]
        PG[("PostgreSQL 16 DW<br/>service: postgres_db<br/>port nội bộ: 5432<br/>DB: personal_finance_dw")]
        SS["Apache Superset<br/>service: superset<br/>port: 8088<br/>driver: psycopg2-binary"]
        API["FastAPI Backend<br/>service: backend<br/>port: 8000"]
        WEB["React Portal<br/>service: portal<br/>port: 3000"]
    end

    PG -->|"SQLAlchemy URI<br/>postgresql+psycopg2://...@postgres_db:5432/personal_finance_dw"| SS
    API -->|"Guest Token + RLS (user_id)"| SS
    SS -->|"Embedded Dashboards"| WEB
```

### Nguyên tắc thiết kế & bảo mật bắt buộc
1. **Giao tiếp qua DNS nội bộ Docker:** Container `htkdtm_superset` luôn kết nối tới PostgreSQL bằng tên service `postgres_db` và cổng nội bộ `5432` (biến `POSTGRES_INTERNAL_PORT`). **Không dùng `localhost`** bên trong container Superset vì `localhost` trỏ về chính container Superset.
2. **Không hardcode mật khẩu:** Toàn bộ thông tin đăng nhập (`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `SUPERSET_SECRET_KEY`, `SUPERSET_GUEST_TOKEN_SECRET`) được nạp từ tệp `.env` cục bộ (tạo từ `.env.example`, không commit lên Git).
3. **Chỉ đọc (Read-only) ở tầng BI:** Kết nối trên Superset bật `expose_in_sqllab=True` nhưng khóa `allow_dml=False` để tránh chỉnh sửa dữ liệu gốc trong kho.
4. **Sẵn sàng cho Multi-Tenant RLS:** Toàn bộ 12 Semantic Views đều có cột `user_id` giúp Superset Embedded áp dụng Row-Level Security cô lập dữ liệu từng người dùng.

---

## 2. Cấu Trúc Star Schema & Semantic Layer Trên PostgreSQL

Trước khi kết nối từ Apache Superset, kho dữ liệu do Nhóm trưởng khởi tạo (`src/database/init_database.sql`) bao gồm các thành phần sau trên schema `public`:

### 2.1. Các bảng Star Schema & bảng hỗ trợ
| Nhóm | Tên bảng | Vai trò trong phân tích BI |
| :--- | :--- | :--- |
| **Fact** | `fact_transactions` | Lưu toàn bộ giao dịch thu/chi/chuyển khoản, cờ `is_internal_transfer`, `is_anomaly`, `anomaly_score`, `user_id` |
| **Dimension** | `dim_date` | Chiều thời gian chi tiết đến khung giờ (`date_id` dạng `YYYYMMDDHH`, `full_date`, `year`, `quarter`, `month`, `hour`, `day_name`, `is_weekend`) |
| **Dimension** | `dim_category` | Phân cấp 2 tầng (`parent_category` $\rightarrow$ `category_name`), loại `INCOME`/`EXPENSE` và `monthly_budget` |
| **Dimension** | `dim_account` | Tài khoản ngân hàng, ví điện tử, tiền mặt (`account_name`, `bank_name`, `account_type`) |
| **Dimension** | `dim_merchant` | Đơn vị thụ hưởng/đối tác đã chuẩn hóa (`merchant_name`, `standard_name`) |
| **Hỗ trợ** | `users`, `ai_spending_forecast`, `log_dedup` | Quản lý người dùng (RLS), kết quả dự báo AI 30 ngày và nhật ký khử trùng lặp |

### 2.2. Danh sách 12 Semantic Views phục vụ Superset Datasets
- **8 Semantic Views cốt lõi** (định nghĩa tại `src/database/schemas/04_semantic_views.sql`):
  1. `vw_clean_transactions` (cột thời gian chính: `full_date`)
  2. `vw_monthly_savings_rate` (`report_month`)
  3. `vw_category_budget_monitoring` (`report_month`)
  4. `vw_spending_heatmap`
  5. `vw_anomaly_feed` (`full_date`)
  6. `vw_cashflow_sankey`
  7. `vw_ai_forecast_combined` (`record_date`)
  8. `vw_burn_rate_gauge` (`report_month`)
- **4 Semantic Views BI mở rộng** (định nghĩa tại `src/superset/metrics.sql`):
  9. `vw_bi_cashflow_daily` (`full_date`)
  10. `vw_bi_category_spending` (`report_month`)
  11. `vw_bi_forecast_variance` (`record_date`)
  12. `vw_bi_anomaly_rate` (`full_date`)

---

## 3. Chuẩn Bị Môi Trường & Cấu Hình Docker Compose

### Bước 1: Tạo tệp `.env` cục bộ từ `.env.example`
Tại thư mục `nhom13-65httt/`, sao chép tệp mẫu `.env.example` thành `.env` (chỉ lưu cục bộ trên máy cá nhân, không đẩy lên kho Git):

```bash
cd nhom13-65httt
cp .env.example .env
```

Kiểm tra và điền các biến bắt buộc trong `.env`:
```dotenv
# PostgreSQL Data Warehouse
POSTGRES_DB=personal_finance_dw
POSTGRES_USER=finance_user
POSTGRES_PASSWORD=<mat_khau_manh_tu_tao>
POSTGRES_HOST=postgres_db
POSTGRES_PORT=5432
POSTGRES_INTERNAL_PORT=5432

# Apache Superset
SUPERSET_SECRET_KEY=<chuoi_bi_mat_ngau_nhien_32_ky_tu>
SUPERSET_GUEST_TOKEN_SECRET=<chuoi_bi_mat_guest_token>
SUPERSET_PORT=8088
SUPERSET_ADMIN_USERNAME=admin
SUPERSET_ADMIN_PASSWORD=<mat_khau_admin_tu_tao>
SUPERSET_DW_DATABASE_NAME=Personal Finance DW (PostgreSQL)
```

> [!IMPORTANT]
> Tuyệt đối không dùng lại chuỗi `CHANGE_ME_*` trong môi trường chạy thật và không dán mật khẩu thật vào báo cáo, mã nguồn hay tệp JSON/YAML export.

### Bước 2: Kiểm tra cấu hình dịch vụ `superset` trong `docker-compose.yml`
Dịch vụ `superset` trong `nhom13-65httt/docker-compose.yml` đã được cấu hình sẵn:
- **Driver PostgreSQL:** `src/frontend/superset/Dockerfile` cài đặt `psycopg2-binary` vào virtualenv `/app/.venv` của Superset.
- **Mạng nội bộ & Phụ thuộc khởi động:** Gắn vào mạng `htkdtm_network` và `depends_on: postgres_db (condition: service_healthy)` đảm bảo PostgreSQL sẵn sàng trước khi Superset kết nối.
- **Biến môi trường kết nối:** Truyền trực tiếp `POSTGRES_HOST`, `POSTGRES_INTERNAL_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `SUPERSET_DW_DATABASE_NAME` và tùy chọn `SUPERSET_DW_SQLALCHEMY_URI`.
- **Mount thư mục BI:** Ánh xạ `./src/superset:/app/finance_bi` vào trong container để chạy trực tiếp `init_connection.py` và `metrics.sql`.

### Bước 3: Khởi động PostgreSQL, Redis và Apache Superset
```bash
cd nhom13-65httt
docker compose up -d --build postgres_db redis superset
```

Kiểm tra trạng thái các container đã `healthy` / `running`:
```bash
docker compose ps
docker logs -f htkdtm_superset
```

---

## 4. Cách 1 (Khuyến Nghị): Khởi Tạo & Kiểm Tra Kết Nối Tự Động Bằng Script

Khi container `htkdtm_superset` khởi chạy, `entrypoint.sh` tự động gọi:
1. `/app/finance_bi/init_connection.py` (tương ứng `nhom13-65httt/src/superset/init_connection.py`) để kiểm tra PostgreSQL, Star Schema, Semantic Views và tạo/cập nhật kết nối Database trong Superset.
2. `/app/superset_assets/provision_superset.py` để áp dụng `metrics.sql`, đồng bộ 12 Semantic Datasets, 18 Charts, 3 Dashboards và cấu hình Embedded RLS.

### Chạy script thủ công để kiểm tra hoặc khởi tạo lại kết nối
Bạn có thể chủ động chạy `init_connection.py` bất kỳ lúc nào với các tùy chọn sau:

1. **Khởi tạo / cập nhật kết nối & kiểm thử đầy đủ trong container Superset:**
   ```bash
   docker exec htkdtm_superset python /app/finance_bi/init_connection.py
   ```
2. **Áp dụng thêm `metrics.sql` và đồng bộ toàn bộ 12 Semantic Datasets:**
   ```bash
   docker exec htkdtm_superset python /app/finance_bi/init_connection.py --apply-metrics-sql --sync-datasets
   ```
3. **Chỉ kiểm tra kết nối PostgreSQL, số bản ghi Star Schema và cột `user_id` trên các View (không ghi vào Superset):**
   ```bash
   docker exec htkdtm_superset python /app/finance_bi/init_connection.py --check-only
   ```
4. **Đăng ký & kiểm thử kết nối từ bên ngoài thông qua Superset REST API:**
   ```bash
   python nhom13-65httt/src/superset/init_connection.py --via-api --superset-url http://localhost:8088
   ```

### Kết quả kỳ vọng khi script chạy thành công
```text
======================================================================
  KHỞI TẠO & KIỂM TRA KẾT NỐI POSTGRESQL <-> APACHE SUPERSET (NHÓM 13)
======================================================================
[✓] Kết nối PostgreSQL thành công: postgresql+psycopg2://finance_user:***@postgres_db:5432/personal_finance_dw
    - Database : personal_finance_dw (user=finance_user, schema=public)
    - Version  : PostgreSQL 16.x ...

[*] Kiểm tra các bảng Star Schema & bảng hỗ trợ:
    [✓] dim_date                 (Star Schema) -> ... bản ghi
    [✓] dim_category             (Star Schema) -> ... bản ghi
    [✓] dim_account              (Star Schema) -> ... bản ghi
    [✓] dim_merchant             (Star Schema) -> ... bản ghi
    [✓] fact_transactions        (Star Schema) -> ... bản ghi
    ...
[*] Kiểm tra Semantic Views & cột user_id (phục vụ RLS):
    [✓] vw_clean_transactions            -> RLS OK (có user_id)
    ...
[✓] Kiểm thử kết nối qua Superset Database engine thành công (SELECT 1 = 1).
[DONE] Hoàn tất khởi tạo và kiểm tra kết nối PostgreSQL -> Apache Superset.
```

---

## 5. Cách 2: Cấu Hình Kết Nối Thủ Công Trên Giao Diện Web Apache Superset

Trường hợp cần thêm mới hoặc chỉnh sửa kết nối trực tiếp trên giao diện Superset UI (ví dụ khi demo báo cáo với giảng viên):

### Bước 1: Đăng nhập Apache Superset
- Mở trình duyệt truy cập: `http://localhost:8088`
- Đăng nhập bằng tài khoản `SUPERSET_ADMIN_USERNAME` / `SUPERSET_ADMIN_PASSWORD` đã khai báo trong `.env`.

### Bước 2: Mở màn hình thêm Database Connection
1. Trên thanh điều hướng góc trên bên phải, chọn **Settings** $\rightarrow$ **Database Connections**.
2. Nhấn nút **+ Database**.
3. Chọn loại cơ sở dữ liệu là **PostgreSQL**.

### Bước 3: Nhập thông số kết nối (SQLAlchemy URI)
Bạn có thể chọn chế độ nhập biểu mẫu từng trường hoặc chọn **Connect this database with a SQLAlchemy URI string instead**:

- **Display Name:** `Personal Finance DW (PostgreSQL)`
- **SQLAlchemy URI (chạy trong Docker Compose):**
  ```text
  postgresql+psycopg2://<POSTGRES_USER>:<POSTGRES_PASSWORD>@postgres_db:5432/<POSTGRES_DB>
  ```
- *(Lưu ý nếu chạy Superset cài rời ngoài Docker trên cùng máy host)*: thay `postgres_db:5432` bằng `localhost:<POSTGRES_PORT>`.

### Bước 4: Cấu hình nâng cao cho SQL Lab & Bảo mật
Chuyển sang tab **Advanced** $\rightarrow$ **SQL Lab**:
- Bật **Expose database in SQL Lab** (`ON`).
- Bật **Allow CREATE TABLE AS (CTAS)** và **Allow CREATE VIEW AS (CVAS)** nếu cần phân tích khám phá.
- **Tắt** **Allow DML** (`OFF`) để bảo vệ dữ liệu giao dịch gốc không bị chỉnh sửa từ giao diện BI.

### Bước 5: Kiểm thử và lưu kết nối
1. Nhấn **Test Connection**.
2. Khi hiển thị thông báo xanh **`Connection looks good!`**, nhấn **Connect** (hoặc **Finish**) để lưu.

### Bước 6: Kiểm chứng dữ liệu trên SQL Lab
Vào **SQL** $\rightarrow$ **SQL Lab**, chọn Database `Personal Finance DW (PostgreSQL)`, schema `public`, và chạy câu truy vấn kiểm tra nhanh trên Star Schema & Semantic View:

```sql
-- Kiểm tra tổng số giao dịch và tổng thu/chi theo tháng từ tầng Semantic Layer
SELECT
    user_id,
    year,
    month,
    total_income,
    total_expense,
    net_savings,
    net_savings_rate_pct
FROM vw_monthly_savings_rate
ORDER BY user_id, year DESC, month DESC
LIMIT 12;
```

### Bước 7: Đồng bộ Datasets (nếu thêm thủ công)
1. Vào **Datasets** $\rightarrow$ **+ Dataset**.
2. Chọn Database: `Personal Finance DW (PostgreSQL)`, Schema: `public`.
3. Lần lượt chọn 12 Semantic Views trong danh sách ở Mục 2.2 và nhấn **Create Dataset and Create Chart** (hoặc chỉ tạo Dataset).
4. Trong màn hình chỉnh sửa từng Dataset, kiểm tra cột thời gian chính (`main_dttm_col` như `full_date`, `report_month`, `record_date`) và xác nhận cột `user_id` đã xuất hiện trong danh sách Columns.

---

## 6. Khắc Phục Sự Cố Thường Gặp (Troubleshooting)

| Triệu chứng / Thông báo lỗi | Nguyên nhân phổ biến | Cách xử lý |
| :--- | :--- | :--- |
| `connection to server at "localhost" (127.0.0.1), port 5432 failed: Connection refused` | Nhập sai host là `localhost` thay vì tên service Docker `postgres_db` | Đổi host trong SQLAlchemy URI thành `postgres_db` và cổng nội bộ `5432` |
| `ModuleNotFoundError: No module named 'psycopg2'` | Chưa build lại image Superset từ `src/frontend/superset/Dockerfile` | Chạy `docker compose build --no-cache superset && docker compose up -d superset` |
| `ValueError: invalid literal for int()` hoặc lỗi xác thực khi mật khẩu có `@`, `#`, `%`, `/` | Ghép chuỗi URI thủ công chưa URL-encode ký tự đặc biệt trong mật khẩu | Dùng script `init_connection.py` (dùng `URL.create` tự động mã hóa) hoặc mã hóa mật khẩu theo chuẩn URL encoding |
| `could not translate host name "postgres_db" to address` | Container Superset không nằm chung mạng `htkdtm_network` với PostgreSQL | Khởi chạy bằng `docker compose up -d` trong thư mục `nhom13-65httt/` và kiểm tra `docker network inspect htkdtm_network` |
| `relation "vw_bi_cashflow_daily" does not exist` | Chưa thực thi tệp `src/superset/metrics.sql` | Chạy `docker exec htkdtm_superset python /app/finance_bi/init_connection.py --apply-metrics-sql --sync-datasets` |
| Biểu đồ Embedded bị lỗi RLS thiếu cột `user_id` | Metadata Dataset trên Superset cũ hơn cấu trúc View mới trong PostgreSQL | Chạy lại `--sync-datasets` hoặc mở Dataset trên Superset UI chọn **Columns $\rightarrow$ Sync columns from source** |

---

## 7. Checklist Nghiệm Thu Task 1

- [x] Dịch vụ `superset` kết nối PostgreSQL qua mạng nội bộ Docker (`htkdtm_network`, host `postgres_db`, cổng nội bộ `5432`) bằng biến môi trường, không hardcode mật khẩu.
- [x] Driver `psycopg2-binary` được cài đặt trong `src/frontend/superset/Dockerfile`.
- [x] Script `src/superset/init_connection.py` kiểm tra được kết nối PostgreSQL, 5 bảng Star Schema, 12 Semantic Views (kèm cột `user_id` cho RLS) và đăng ký/kiểm thử kết nối trên Superset.
- [x] Kiểm thử **Test Connection** trả về thành công và truy vấn được dữ liệu trên **SQL Lab** của Apache Superset.
