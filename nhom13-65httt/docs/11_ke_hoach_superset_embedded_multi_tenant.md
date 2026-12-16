# KẾ HOẠCH CẢI TIẾN APACHE SUPERSET ĐA NGƯỜI DÙNG (EMBEDDED BI + GUEST TOKEN + ROW-LEVEL SECURITY)

**Dự án:** Hệ thống Quản lý Tài chính Cá nhân Thông minh tích hợp Thu thập Dữ liệu Tự động, AI phân loại & dự báo, trực quan hóa Apache Superset & Trợ lý Gemini AI  
**Đơn vị thực hiện:** Nhóm 13 — Lớp 65HTTT (Học phần Hệ Thống Kinh Doanh Thông Minh - HTKDTM)  
**Phạm vi nâng cấp:** Tầng Semantic Views PostgreSQL (`04_semantic_views.sql`), Tầng Apache Superset 6.1.0 (`superset_config.py`, `provision_superset.py`), Tầng Backend FastAPI (`analytics_routes.py`), và Tầng Frontend React Portal (`DashboardPage.jsx`).

---

## 1. Bối Cảnh & Vấn Đề Cần Giải Quyết

Sau các giai đoạn nâng cấp trước, toàn bộ tầng dữ liệu giao dịch (`fact_transactions`), Upload sao kê, OCR Telegram, AI (Anomaly / Forecast / Burn-rate), 4 thẻ KPI tổng quan và Trợ lý Gemini AI **đều đã cô lập dữ liệu nghiêm ngặt theo `user_id`**.

Tuy nhiên, riêng phần **trực quan hóa 3 Dashboard Apache Superset** đang còn **2 giới hạn lớn** khi vận hành đa người dùng:

1. **Bắt buộc đăng nhập lặp lại bằng tài khoản `admin`:**  
   [DashboardPage.jsx](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/frontend/portal/src/pages/DashboardPage.jsx) hiện nhúng trực tiếp URL `http://localhost:8088/superset/dashboard/{slug}/?standalone=true` bằng thẻ `<iframe>` thường. Khi người dùng đăng nhập vào React Portal bằng tài khoản cá nhân (VD: `s1@gmail.com`), khung iframe vẫn hiện màn hình đăng nhập `Sign in` của Superset và đòi nhập `admin/admin`.
2. **Dữ liệu biểu đồ Superset bị gộp chung giữa mọi người dùng:**  
   Trong [04_semantic_views.sql](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/database/schemas/04_semantic_views.sql), mới chỉ có `vw_clean_transactions` chứa cột `user_id`; còn **7 Semantic Views tổng hợp còn lại** (`vw_monthly_savings_rate`, `vw_category_budget_monitoring`, `vw_spending_heatmap`, `vw_anomaly_feed`, `vw_cashflow_sankey`, `vw_ai_forecast_combined`, `vw_burn_rate_gauge`) đều đang `GROUP BY` trên toàn bảng (đặc biệt `vw_burn_rate_gauge` dùng `LIMIT 1` toàn cục). Hệ quả là mọi người dùng đều nhìn thấy dữ liệu gộp chung.

---

## 2. Mục Tiêu Nâng Cấp

| Hạng mục | Hiện trạng | Mục tiêu sau cải tiến |
| :--- | :--- | :--- |
| **Trải nghiệm đăng nhập (SSO)** | Người dùng phải đăng nhập 2 lần (React + Superset `admin/admin`) | **Đăng nhập 1 lần duy nhất** trên React Portal; mở `/dashboard` hiện thẳng biểu đồ, **xóa hoàn toàn màn hình Sign in Superset** |
| **Cô lập dữ liệu (Multi-Tenant)** | 7/8 Semantic Views gộp chung dữ liệu tất cả người dùng | **100% (8/8) Semantic Views** mang cột `user_id` và được Superset ép buộc lọc bằng **Row-Level Security (RLS)** theo đúng tài khoản đang đăng nhập |
| **Bảo mật Zero-Trust** | Client có thể mở trực tiếp URL dashboard không kèm ngữ cảnh user | Mệnh đề `user_id = <uid>` do **FastAPI Backend trích xuất từ JWT** và ký trong **Guest Token** (hết hạn sau 5 phút); client không thể sửa hay giả mạo `user_id` |
| **Khả năng mở rộng** | Phải tạo thủ công tài khoản Superset nếu thêm user mới | **Không cần tạo thêm tài khoản Superset** cho dù có hàng nghìn người đăng ký mới trên React Portal |
| **Trải nghiệm tài khoản mới** | Tài khoản mới (0 giao dịch) vẫn thấy dữ liệu của tài khoản Demo | Tài khoản mới chỉ thấy dữ liệu của riêng mình (trạng thái trống sạch kèm nút dẫn nhanh sang `/data-sources` để nạp sao kê) |

---

## 3. Kiến Trúc Giải Pháp: Superset Embedded SDK + Guest Token + RLS

Đây là mô hình **Embedded BI chuẩn doanh nghiệp (SaaS Multi-Tenant)** được Apache Superset chính thức khuyến nghị thay vì đồng bộ tạo từng tài khoản người dùng bên trong Superset.

```mermaid
sequenceDiagram
    autonumber
    actor User as Người dùng (VD: s1@gmail.com, user_id=4)
    participant React as React Portal (:3000)
    participant API as FastAPI Backend (:8000)
    participant Superset as Apache Superset (:8088)
    participant PG as PostgreSQL DW (:5432)

    User->>React: Đăng nhập bằng email/mật khẩu (nhận JWT Portal)
    User->>React: Mở trang /dashboard (chọn 1 trong 3 Dashboard BI)
    React->>API: POST /api/v1/analytics/superset-guest-token<br/>Authorization: Bearer <JWT_Portal><br/>{ "dashboard_slug": "cashflow-overview" }
    API->>API: Xác thực JWT -> trích xuất user_id = 4 (từ DB, bỏ qua mọi input giả)
    API->>Superset: POST /api/v1/security/login (tài khoản service nội bộ)
    API->>Superset: GET /api/v1/dashboard/cashflow-overview/embedded -> lấy embedded_uuid
    API->>Superset: POST /api/v1/security/guest_token/<br/>resources: [dashboard: embedded_uuid]<br/>rls: [{ "clause": "user_id = 4" }]
    Superset-->>API: Trả về Guest Token (JWT ký bởi Superset, TTL = 300s)
    API-->>React: { token, dashboard_uuid, superset_domain }
    React->>Superset: @superset-ui/embedded-sdk mount iframe với Guest Token
    Superset->>PG: Tự động chèn WHERE user_id = 4 vào mọi câu SQL của 18 biểu đồ
    PG-->>Superset: Chỉ trả về dữ liệu riêng của user_id = 4
    Superset-->>User: Hiển thị trực tiếp 3 Dashboard cá nhân hóa (không hỏi Sign in)
```

---

## 4. Kế Hoạch Triển Khai Chi Tiết (4 Giai Đoạn Kỹ Thuật)

### Bước 1 — Nâng cấp 8 PostgreSQL Semantic Views hỗ trợ `user_id`
**Tệp cần sửa:**
- [src/database/schemas/04_semantic_views.sql](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/database/schemas/04_semantic_views.sql)
- Đồng bộ lại [src/database/init_database.sql](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/database/init_database.sql)

**Chi tiết chuyển đổi từng View:**

| # | Tên View | Thay đổi bắt buộc để cô lập `user_id` |
| :-: | :--- | :--- |
| 1 | `vw_clean_transactions` | Đã có `f.user_id` — giữ nguyên. |
| 2 | `vw_monthly_savings_rate` | Thêm `user_id` vào `SELECT` và đổi `GROUP BY user_id, year, month`. |
| 3 | `vw_category_budget_monitoring` | Thêm `user_id` vào `SELECT` và đổi `GROUP BY user_id, year, month, parent_category, category_name, monthly_budget`. |
| 4 | `vw_spending_heatmap` | Thêm `user_id` vào `SELECT` và đổi `GROUP BY user_id, day_name, day_of_week, hour, is_weekend`. |
| 5 | `vw_anomaly_feed` | Thêm `user_id` vào danh sách cột `SELECT`. |
| 6 | `vw_cashflow_sankey` | Thêm `user_id` vào cả 3 nhánh `UNION ALL` và nhóm theo `user_id`. |
| 7 | `vw_ai_forecast_combined` | Nhánh 1 (`vw_clean_transactions`): thêm `user_id` & `GROUP BY user_id, full_date`.<br>Nhánh 2 (`ai_spending_forecast`): lấy trực tiếp cột `user_id` (đã có sẵn). |
| 8 | `vw_burn_rate_gauge` | **Thay đổi quan trọng:** Bỏ `LIMIT 1` toàn cục; dùng `ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY year DESC, month DESC) = 1` để lấy tháng gần nhất **riêng cho từng `user_id`**. Dùng `LEFT JOIN` theo `user_id` khi nối với `ai_spending_forecast` và `vw_anomaly_feed` để user chưa chạy AI dự báo / chưa có bất thường vẫn hiển thị đúng KPI thu-chi. |

> **Lưu ý kiểm chứng SQL:** Sau khi cập nhật `04_semantic_views.sql`, chạy kiểm tra trên `htkdtm_postgres` xác nhận cả 8 view đều có cột `user_id` và truy vấn `WHERE user_id = 1` vs `WHERE user_id = 4` trả về số liệu độc lập hoàn toàn.

---

### Bước 2 — Bật Embedded Mode, Role phân quyền tối thiểu & Provision UUID trên Apache Superset 6.1.0
**Tệp cần sửa:**
- [src/frontend/superset/superset_config.py](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/frontend/superset/superset_config.py)
- [src/frontend/superset/provision_superset.py](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/frontend/superset/provision_superset.py)
- [nhom13-65httt/.env.example](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/.env.example)

**Chi tiết cấu hình `superset_config.py`:**
1. Bật Feature Flag Embedded:
   ```python
   FEATURE_FLAGS = {
       "ENABLE_TEMPLATE_PROCESSING": True,
       "EMBEDDED_SUPERSET": True,
   }
   ```
2. Cấu hình Guest Token & Role tối giản (Least Privilege):
   ```python
   GUEST_ROLE_NAME = "EmbeddedViewer"
   GUEST_TOKEN_JWT_SECRET = os.getenv("SUPERSET_GUEST_TOKEN_SECRET", SECRET_KEY)
   GUEST_TOKEN_JWT_ALGO = "HS256"
   GUEST_TOKEN_HEADER_NAME = "X-GuestToken"
   GUEST_TOKEN_JWT_EXP_SECONDS = 300  # 5 phút, SDK tự động làm mới
   ```
3. Cấu hình CORS & Iframe Headers cho phép React Portal (`:3000`) nhúng mượt mà:
   ```python
   ENABLE_CORS = True
   CORS_OPTIONS = {
       "supports_credentials": True,
       "allow_headers": ["*"],
       "resources": ["*"],
       "origins": ["http://localhost:3000", "http://127.0.0.1:3000"],
   }
   HTTP_HEADERS = {}
   OVERRIDE_HTTP_HEADERS = {"X-Frame-Options": "ALLOWALL"}
   ```

**Chi tiết nâng cấp `provision_superset.py` (tự động hóa 100%, idempotent):**
1. **Đồng bộ lại Metadata 8 Datasets (`tbl.fetch_metadata()`):** Đảm bảo Superset nhận diện cột `user_id` mới thêm vào 7 Semantic Views (để engine RLS áp dụng `WHERE user_id = ...` không bị lỗi thiếu cột).
2. **Tạo Role `EmbeddedViewer` với quyền tối thiểu (Chỉ đọc):**
   - Cấp quyền đọc `Dashboard`, `Chart`, `Dataset`, quyền gọi API dữ liệu biểu đồ (`can_data` trên `ChartRestApi`, `can_read` trên `DashboardRestApi`, `can_language_pack` trên `Superset`) và quyền `datasource_access` đúng trên 8 Semantic Views (hoặc database `Personal Finance DW (PostgreSQL)`).
   - **Không cấp** quyền SQL Lab, không cấp quyền chỉnh sửa/xóa Dashboard hay xem User khác.
3. **Kích hoạt `EmbeddedDashboard` cho cả 3 Dashboard:**
   - Gắn `EmbeddedDashboard` (`allowed_domains=["http://localhost:3000", "http://127.0.0.1:3000"]`) cho 3 slug: `cashflow-overview`, `spending-behavior`, `ai-forecast-anomalies`.
   - In ra bảng ánh xạ `slug -> embedded_uuid` trong log để dễ kiểm tra.

---

### Bước 3 — Xây dựng Superset Guest Token Broker trên FastAPI Backend
**Tệp cần tạo / sửa:**
- [src/backend/api/config.py](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/backend/api/config.py): thêm cấu hình `SUPERSET_INTERNAL_URL` (mặc định `http://superset:8088`), `SUPERSET_PUBLIC_URL` (mặc định `http://localhost:8088`), `SUPERSET_ADMIN_USERNAME`, `SUPERSET_ADMIN_PASSWORD`.
- Tạo mới `src/backend/api/superset_client.py`: dịch vụ giao tiếp nội bộ với Superset REST API:
  - Quản lý đăng nhập service account (`/api/v1/security/login`) + lấy CSRF token (`/api/v1/security/csrf_token/`) kèm cơ chế retry khi hết phiên.
  - Tra cứu `embedded_uuid` của 3 dashboard theo `slug` (được phép trong danh sách allowlist `{"cashflow-overview", "spending-behavior", "ai-forecast-anomalies"}`).
  - Gọi `POST /api/v1/security/guest_token/` với điều kiện RLS khóa cứng:
    ```python
    "rls": [{"clause": f"user_id = {int(user_id)}"}]
    ```
- Cập nhật [src/backend/api/routers/analytics_routes.py](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/backend/api/routers/analytics_routes.py):
  - Thêm endpoint:
    ```http
    POST /api/v1/analytics/superset-guest-token
    Authorization: Bearer <JWT>
    Content-Type: application/json
    { "dashboard_slug": "cashflow-overview" }
    ```
  - **Bắt buộc** dùng `current_user: dict = Depends(get_current_user)` (HTTP `401` nếu thiếu hoặc sai JWT).
  - Tuyệt đối không nhận `user_id` từ request body/query; luôn lấy từ `current_user["user_id"]`.
  - Trả về:
    ```json
    {
      "token": "<superset_guest_jwt>",
      "dashboard_uuid": "<uuid>",
      "superset_domain": "http://localhost:8088",
      "expires_in_seconds": 300
    }
    ```

---

### Bước 4 — Tích hợp `@superset-ui/embedded-sdk` vào React Portal
**Tệp cần sửa:**
- [src/frontend/portal/package.json](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/frontend/portal/package.json): bổ sung `"@superset-ui/embedded-sdk": "^0.1.0-alpha.10"` (hoặc phiên bản ổn định mới nhất tương thích Vite/React 18).
- [src/frontend/portal/src/pages/DashboardPage.jsx](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/frontend/portal/src/pages/DashboardPage.jsx):
  - Tạo component con `SupersetEmbeddedView.jsx` sử dụng `embedDashboard(...)`:
    - Tự động gọi `POST /api/v1/analytics/superset-guest-token` mỗi khi chuyển tab giữa 3 Dashboard hoặc khi Guest Token sắp hết hạn (SDK hỗ trợ callback `fetchGuestToken` tự làm mới mượt mà).
    - Dọn dẹp (`cleanup`) DOM container sạch sẽ khi đổi tab (`cashflow-overview` $\leftrightarrow$ `spending-behavior` $\leftrightarrow$ `ai-forecast-anomalies`) hoặc khi đăng xuất/đổi tài khoản.
    - Cấu hình UI gọn đẹp: `hideTitle: true`, `hideTab: false`, `filters: { visible: true, expanded: false }`, đặt chiều cao iframe responsive `w-full h-[780px] border-0`.
  - Xử lý **Empty State thông minh cho tài khoản mới (0 giao dịch):**
    - Hiển thị banner hướng dẫn tinh tế (màu `Haapsalu #FCEEC8` theo chuẩn Brand Estonia): *"Tài khoản của bạn chưa có giao dịch nào — hãy tải lên sao kê ngân hàng hoặc gửi ảnh biên lai Telegram để biểu đồ tự động cập nhật!"* kèm nút chuyển thẳng sang `/data-sources`.
  - Đổi nút *"Mở trực tiếp trên Superset"* thành link phụ dành cho quản trị viên (có chú thích rõ quyền admin).

---

## 5. Ma Trận Kiểm Thử & Tiêu Chí Nghiệm Thu

| STT | Kịch bản kiểm thử | Kết quả kỳ vọng |
| :-: | :--- | :--- |
| **TC-01** | Kiểm thử SQL 8 Semantic Views trên PostgreSQL | Cả 8 view đều tồn tại cột `user_id`; dữ liệu `user_id = 1` và `user_id = 4` hoàn toàn tách biệt, không trùng lặp hay mất dòng. |
| **TC-02** | Bảo mật endpoint `/api/v1/analytics/superset-guest-token` | Không có JWT $\rightarrow$ `401 Unauthorized`. Truyền `dashboard_slug` không hợp lệ $\rightarrow$ `400 Bad Request`. Truyền giả `user_id=1` trong body khi dùng JWT của `user_id=4` $\rightarrow$ Guest Token vẫn chứa đúng `rls: [{"clause": "user_id = 4"}]`. |
| **TC-03** | Trải nghiệm không cần đăng nhập Superset | Đăng nhập React Portal bằng `demo@finance.local` trên **tab ẩn danh mới hoàn toàn** $\rightarrow$ vào `/dashboard` hiển thị thẳng 18 biểu đồ của cả 3 Dashboard, **không hiện màn hình `Sign in` của Superset**. |
| **TC-04** | Cô lập dữ liệu đa người dùng trên Superset | Đăng nhập bằng tài khoản `s1@gmail.com` (`user_id = 4`, chưa nạp dữ liệu hoặc chỉ có 1 giao dịch OCR) $\rightarrow$ 3 Dashboard Superset chỉ hiển thị đúng dữ liệu của `user_id = 4`, **tuyệt đối không thấy 776 giao dịch của tài khoản Demo**. |
| **TC-05** | Kiểm thử tự động (`pytest`) | Viết thêm bộ test `tests/test_superset_guest_token_isolation.py` xác minh JWT + Allowlist + ép buộc RLS; toàn bộ bộ test `pytest` đạt **100% PASSED**. |
| **TC-06** | Hiệu năng tải biểu đồ | Thời gian cấp Guest Token `< 300ms`; 18/18 biểu đồ Superset tải dưới `2 giây` qua Embedded SDK. |

---

## 6. Rủi Ro Kỹ Thuật & Phương Án Phòng Ngừa

1. **Cookie / SameSite khi nhúng `localhost:8088` vào `localhost:3000`:**
   - Vì cùng `localhost` (same-site), trình duyệt hiện đại cho phép Embedded SDK truyền header `X-GuestToken` qua CORS bình thường miễn `ENABLE_CORS = True` và `origins` khai báo rõ `http://localhost:3000`.
   - Nếu gặp cảnh báo cookie từ trình duyệt khác, cấu hình bổ sung `SESSION_COOKIE_SAMESITE = "Lax"` và dùng Nginx reverse proxy tùy chọn nếu cần cùng origin.
2. **Chart trong Superset bị lỗi quyền `403` với `EmbeddedViewer`:**
   - Superset 6.1.0 kiểm tra quyền khá chặt cho Guest Role (`can_read` trên `Dashboard`, `Chart`, `Dataset`, `can_data` trên `ChartRestApi`, `datasource_access`). Sẽ kiểm thử trực tiếp gọi `/api/v1/chart/{id}/data/` bằng Guest Token cho cả **18/18 biểu đồ** để đảm bảo không sót quyền nào.
3. **Biểu đồ `vw_burn_rate_gauge` khi tài khoản mới có 0 giao dịch:**
   - Sử dụng `LEFT JOIN` và `COALESCE` để truy vấn không bao giờ gây lỗi SQL `division by zero` hay `NULL`.

---

## 7. Trình Tự Thực Hiện Sau Khi Duyệt Kế Hoạch

1. Cập nhật & áp dụng [04_semantic_views.sql](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/database/schemas/04_semantic_views.sql) (đồng bộ [init_database.sql](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/database/init_database.sql)) vào `htkdtm_postgres`.
2. Cập nhật [superset_config.py](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/frontend/superset/superset_config.py) & [provision_superset.py](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/frontend/superset/provision_superset.py), chạy lại provisioning trên `htkdtm_superset`.
3. Xây dựng `superset_client.py`, thêm API `/api/v1/analytics/superset-guest-token` và viết unit test `test_superset_guest_token_isolation.py`.
4. Cài `@superset-ui/embedded-sdk`, nâng cấp [DashboardPage.jsx](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/frontend/portal/src/pages/DashboardPage.jsx), rebuild container `htkdtm_portal`.
5. Chạy kiểm thử E2E đối chứng giữa `demo@finance.local` (`user_id = 1`) và `s1@gmail.com` (`user_id = 4`) để xác nhận 100% tách biệt dữ liệu và không còn màn hình đăng nhập Superset.
