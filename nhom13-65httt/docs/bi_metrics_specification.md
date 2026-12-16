# Đặc Tả Chỉ Số BI, Virtual Datasets Và Từ Điển Dữ Liệu (Data Dictionary)

> **Học phần:** Hệ thống Kinh doanh Thông minh (HTKDTM)  
> **Đề tài:** Hệ thống Quản lý Tài chính Cá nhân Thông minh tích hợp thu thập dữ liệu tự động, AI phân loại và dự báo, trực quan hóa bằng Apache Superset  
> **Nhóm thực hiện:** `nhom13-65httt` — **GVHD:** ThS. Đỗ Oanh Cường  
> **Người phụ trách:** Nguyễn Thị Khanh (MSV: `2351160531`, Lớp: `65HTTT`)  
> **Tệp kỹ thuật đi kèm:** [datasets.sql](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/superset/datasets.sql) · [metrics_definition.yaml](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/superset/metrics_definition.yaml) · [metrics.sql](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/superset/metrics.sql)

---

## 1. Kiến Trúc Tầng Ngữ Nghĩa (BI Semantic Layer)

Tầng ngữ nghĩa chuẩn hóa toàn bộ công thức tính toán tài chính cá nhân ở một nơi duy nhất (Single Source of Truth), nối liền kho dữ liệu Star Schema trên PostgreSQL với 3 Dashboard phân tích trên Apache Superset:

```mermaid
flowchart LR
    subgraph DW["PostgreSQL Star Schema (schema: public)"]
        F["fact_transactions"]
        D1["dim_date"]
        D2["dim_category"]
        D3["dim_account"]
        D4["dim_merchant"]
        AI["ai_spending_forecast"]
    end

    subgraph SEM["Tầng Virtual Datasets & Semantic Views (RLS: user_id)"]
        V1["ds_transactions_enriched<br/>(vw_clean_transactions)"]
        V2["ds_cashflow_monthly / daily<br/>(vw_monthly_savings_rate, vw_bi_cashflow_daily)"]
        V3["ds_category_budget_share<br/>(vw_category_budget_monitoring, vw_bi_category_spending)"]
        V4["ds_spending_heatmap_behavior<br/>(vw_spending_heatmap)"]
        V5["ds_actual_vs_ai_forecast & burn_rate<br/>(vw_bi_forecast_variance, vw_burn_rate_gauge)"]
        V6["ds_anomaly_monitoring<br/>(vw_anomaly_feed, vw_bi_anomaly_rate)"]
    end

    subgraph BI["Apache Superset (Calculated Columns + Core Metrics)"]
        DB1["Dashboard 01:<br/>Tổng quan Dòng tiền"]
        DB2["Dashboard 02:<br/>Hành vi Chi tiêu"]
        DB3["Dashboard 03:<br/>Dự báo & Cảnh báo AI"]
    end

    DW --> SEM
    V1 & V2 & V3 & V5 --> DB1
    V1 & V3 & V4 --> DB2
    V1 & V5 & V6 --> DB3
```

---

## 2. Danh Mục 8 Virtual Datasets Chuẩn Hóa (`datasets.sql`)

Toàn bộ 8 truy vấn SQL trong [datasets.sql](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/superset/datasets.sql) truy vấn trực tiếp trên các bảng Star Schema, tự động loại bỏ chuyển tiền nội bộ (`is_internal_transfer = FALSE`) và giữ cột `user_id` phục vụ Row-Level Security (RLS):

| STT | Tên Virtual Dataset | View tương ứng trên DW | Mức độ chi tiết (Grain) | Cột thời gian chính | Câu hỏi NV |
| :-: | :--- | :--- | :--- | :---: | :---: |
| 1 | `ds_transactions_enriched` | `vw_clean_transactions` | 1 giao dịch sạch đã join đủ 4 bảng Dim | `full_date` | BQ1, BQ2, BQ3, BQ5 |
| 2 | `ds_cashflow_monthly` | `vw_monthly_savings_rate` | 1 `user_id` × 1 tháng báo cáo | `report_month` | BQ1 |
| 3 | `ds_cashflow_daily` | `vw_bi_cashflow_daily` | 1 `user_id` × 1 ngày phát sinh giao dịch | `full_date` | BQ1, BQ4 |
| 4 | `ds_category_budget_share` | `vw_category_budget_monitoring` / `vw_bi_category_spending` | 1 `user_id` × 1 tháng × 1 danh mục chi tiêu | `report_month` | BQ2 |
| 5 | `ds_spending_heatmap_behavior` | `vw_spending_heatmap` | 1 `user_id` × 1 thứ × 1 khung giờ (`0–23h`) | *(Không bắt buộc)* | BQ3 |
| 6 | `ds_actual_vs_ai_forecast` | `vw_ai_forecast_combined` / `vw_bi_forecast_variance` | 1 `user_id` × 1 ngày (`FULL OUTER JOIN` Thực tế & Dự báo AI) | `record_date` | BQ4 |
| 7 | `ds_burn_rate_eom_projection` | `vw_burn_rate_gauge` | 1 `user_id` (tháng phát sinh gần nhất) | `report_month` | BQ4 |
| 8 | `ds_anomaly_monitoring` | `vw_anomaly_feed` / `vw_bi_anomaly_rate` | 1 `user_id` × 1 ngày × tài khoản × danh mục × đối tác × nguồn | `full_date` | BQ5 |

> [!NOTE]
> `ds_actual_vs_ai_forecast` sử dụng `FULL OUTER JOIN` theo `(user_id, record_date)` giữa tổng chi thực tế theo ngày và bản dự báo mới nhất từ `ai_spending_forecast` (`category_id IS NULL`), cho phép đối chiếu trực tiếp `actual_spending` và `predicted_spending` trên cùng một dòng dữ liệu để tính chính xác độ lệch, sai số tương đối và MAPE.

---

## 3. Từ Điển Calculated Columns (Cột Tính Toán Theo Dòng)

Các Calculated Columns được cấu hình ở mức dòng (non-aggregated) trong [metrics_definition.yaml](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/superset/metrics_definition.yaml) để hỗ trợ nhóm lát cắt (Group By), bộ lọc chéo và tô màu cảnh báo:

| Tên cột (`column_name`) | Tên hiển thị | Dataset áp dụng | Kiểu dữ liệu | Biểu thức SQL chuẩn PostgreSQL | Ý nghĩa nghiệp vụ |
| :--- | :--- | :--- | :---: | :--- | :--- |
| `abs_amount` | Giá trị tuyệt đối giao dịch | `ds_transactions_enriched` | `NUMERIC(15,2)` | `ABS(amount)` | Chuyển số tiền chi (lưu âm) thành số dương để tính tổng chi và trực quan hóa |
| `income_amount` | Tiền thu trên dòng giao dịch | `ds_transactions_enriched` | `NUMERIC(15,2)` | `CASE WHEN direction = 'INCOME' THEN amount ELSE 0 END` | Tách riêng giá trị thu nhập theo từng bản ghi |
| `expense_amount` | Tiền chi trên dòng giao dịch | `ds_transactions_enriched` | `NUMERIC(15,2)` | `CASE WHEN direction = 'EXPENSE' THEN ABS(amount) ELSE 0 END` | Tách riêng giá trị chi tiêu (dương) theo từng bản ghi |
| `signed_cashflow` | Dòng tiền có dấu | `ds_transactions_enriched` | `NUMERIC(15,2)` | `CASE WHEN direction = 'INCOME' THEN amount WHEN direction = 'EXPENSE' THEN -ABS(amount) ELSE 0 END` | Thu mang dấu dương, chi mang dấu âm; cộng dồn cho ra dòng tiền ròng |
| `report_month` | Tháng báo cáo | `ds_transactions_enriched` | `DATE` | `DATE_TRUNC('month', full_date)::DATE` | Quy về ngày đầu tháng (`YYYY-MM-01`) để liên kết bộ lọc thời gian giữa các biểu đồ |
| `time_slot` | Khung giờ chi tiêu | `ds_transactions_enriched` | `VARCHAR` | `CASE WHEN hour BETWEEN 0 AND 5 THEN 'Đêm muộn (00h-05h)' WHEN hour BETWEEN 6 AND 11 THEN 'Buổi sáng (06h-11h)' WHEN hour BETWEEN 12 AND 17 THEN 'Buổi chiều (12h-17h)' ELSE 'Buổi tối (18h-23h)' END` | Phân 24 giờ thành 4 khung sinh hoạt để phát hiện mua sắm cảm tính về đêm |
| `day_type` | Loại ngày | `ds_transactions_enriched` | `VARCHAR` | `CASE WHEN is_weekend THEN 'Cuối tuần' ELSE 'Ngày thường' END` | So sánh thói quen chi tiêu ngày làm việc so với Thứ 7 / Chủ Nhật |
| `budget_status` | Trạng thái ngân sách | `ds_category_budget_share` | `VARCHAR` | `CASE WHEN monthly_budget <= 0 THEN 'Không đặt hạn mức' WHEN actual_spent > monthly_budget THEN 'Vượt ngân sách' WHEN actual_spent >= monthly_budget * 0.80 THEN 'Cảnh báo (>= 80%)' ELSE 'Trong hạn mức' END` | Phân ngưỡng trạng thái ngân sách để gắn nhãn màu và cấu hình cảnh báo |
| `anomaly_severity` | Mức độ bất thường AI | `ds_transactions_enriched` | `VARCHAR` | `CASE WHEN NOT is_anomaly THEN 'Bình thường' WHEN anomaly_score >= 0.85 THEN 'Cao (>= 0.85)' WHEN anomaly_score >= 0.65 THEN 'Trung bình (0.65 - 0.84)' ELSE 'Thấp (< 0.65)' END` | Ưu tiên thứ tự rà soát các giao dịch bị Isolation Forest / Z-Score gắn cờ |
| `is_within_ci_95` | Nằm trong khoảng tin cậy 95% | `ds_actual_vs_ai_forecast` | `BOOLEAN` | `CASE WHEN actual_spending IS NOT NULL AND lower_bound IS NOT NULL AND upper_bound IS NOT NULL THEN (actual_spending BETWEEN lower_bound AND upper_bound) END` | Đánh giá chi tiêu thực tế có nằm trong dải dự báo `[lower_bound, upper_bound]` hay không |

---

## 4. Bảng Từ Điển Dữ Liệu Chỉ Số BI Cốt Lõi (BI Metrics Data Dictionary)

### 4.1. Bảng tổng hợp toàn bộ Metrics cốt lõi

| Mã Metric (`metric_name`) | Tên chỉ số | Câu hỏi NV | Dataset nguồn (View tương đương) | Công thức SQL tổng hợp trên Superset | Định dạng (`d3format`) | Đơn vị | Ngưỡng cảnh báo / Mục tiêu |
| :--- | :--- | :---: | :--- | :--- | :---: | :---: | :--- |
| `total_income` | **Tổng thu** | BQ1 | `ds_transactions_enriched` (`vw_clean_transactions`) | `SUM(CASE WHEN direction = 'INCOME' THEN amount ELSE 0 END)` | `,.0f` | VND | Theo dõi xu hướng tăng trưởng thu nhập |
| `total_expense` | **Tổng chi** | BQ1 | `ds_transactions_enriched` (`vw_clean_transactions`) | `SUM(CASE WHEN direction = 'EXPENSE' THEN ABS(amount) ELSE 0 END)` | `,.0f` | VND | Không vượt tổng ngân sách tháng |
| `net_cashflow` | **Dòng tiền ròng** | BQ1 | `ds_transactions_enriched` (`vw_bi_cashflow_daily`) | `SUM(CASE WHEN direction = 'INCOME' THEN amount WHEN direction = 'EXPENSE' THEN -ABS(amount) ELSE 0 END)` | `+,.0f` | VND | `< 0 VND` (Thâm hụt dòng tiền) |
| `net_savings_rate_pct` | **Tỷ lệ tiết kiệm ròng** | BQ1 | `ds_transactions_enriched` (`vw_monthly_savings_rate`) | `(SUM(CASE WHEN direction = 'INCOME' THEN amount ELSE 0 END) - SUM(CASE WHEN direction = 'EXPENSE' THEN ABS(amount) ELSE 0 END)) * 100.0 / NULLIF(SUM(CASE WHEN direction = 'INCOME' THEN amount ELSE 0 END), 0)` | `.2f` | % | `< 20%` (Dưới chuẩn quy tắc 50/30/20) |
| `category_spending_share_pct` | **Tỷ trọng chi tiêu theo danh mục** | BQ2 | `ds_category_budget_share` (`vw_bi_category_spending`) | `SUM(actual_spent) * 100.0 / NULLIF(SUM(SUM(actual_spent)) OVER (), 0)` | `.2f` | % | Nhóm Linh hoạt (Wants) `> 30%` tổng chi |
| `budget_utilization_pct` | **Tỷ lệ sử dụng ngân sách** | BQ2 | `ds_category_budget_share` (`vw_category_budget_monitoring`) | `SUM(actual_spent) * 100.0 / NULLIF(SUM(monthly_budget), 0)` | `.2f` | % | `>= 80%` cảnh báo; `> 100%` vượt trần |
| `over_budget_amount` | **Số tiền vượt ngân sách** | BQ2 | `ds_category_budget_share` (`vw_category_budget_monitoring`) | `SUM(actual_spent) - SUM(monthly_budget)` | `+,.0f` | VND | `> 0 VND` |
| `over_budget_pct` | **Tỷ lệ vượt trần ngân sách** | BQ2 | `ds_category_budget_share` (`vw_category_budget_monitoring`) | `(SUM(actual_spent) - SUM(monthly_budget)) * 100.0 / NULLIF(SUM(monthly_budget), 0)` | `+.2f` | % | `> 0%` (Kích hoạt Alert) |
| `actual_vs_forecast_variance` | **Chênh lệch Thực tế vs Dự báo AI** | BQ4 | `ds_actual_vs_ai_forecast` (`vw_bi_forecast_variance`) | `SUM(CASE WHEN actual_spending IS NOT NULL AND predicted_spending IS NOT NULL THEN actual_spending - predicted_spending END)` | `+,.0f` | VND | `> 0 VND` (Thực chi cao hơn dự báo) |
| `forecast_error_pct` | **Sai số tương đối Thực tế vs Dự báo** | BQ4 | `ds_actual_vs_ai_forecast` (`vw_bi_forecast_variance`) | `SUM(CASE WHEN actual_spending IS NOT NULL AND predicted_spending IS NOT NULL THEN actual_spending - predicted_spending END) * 100.0 / NULLIF(SUM(CASE WHEN actual_spending IS NOT NULL AND predicted_spending IS NOT NULL THEN predicted_spending END), 0)` | `+.2f` | % | Sai lệch tuyệt đối `> 15%` |
| `forecast_mape_pct` | **Sai số dự báo trung bình (MAPE)** | BQ4 | `ds_actual_vs_ai_forecast` (`vw_bi_forecast_variance`) | `AVG(CASE WHEN actual_spending IS NOT NULL AND predicted_spending IS NOT NULL AND actual_spending <> 0 THEN ABS(actual_spending - predicted_spending) * 100.0 / actual_spending END)` | `.2f` | % | KPI mục tiêu: `<= 15%` |
| `forecast_ci_coverage_pct` | **Tỷ lệ thực tế trong khoảng tin cậy 95%** | BQ4 | `ds_actual_vs_ai_forecast` (`vw_bi_forecast_variance`) | `COUNT(*) FILTER (WHERE actual_spending IS NOT NULL AND lower_bound IS NOT NULL AND upper_bound IS NOT NULL AND actual_spending BETWEEN lower_bound AND upper_bound) * 100.0 / NULLIF(COUNT(*) FILTER (WHERE actual_spending IS NOT NULL AND lower_bound IS NOT NULL AND upper_bound IS NOT NULL), 0)` | `.2f` | % | `< 80%` cần huấn luyện lại mô hình |
| `daily_burn_rate` | **Tốc độ đốt tiền/ngày** | BQ4 | `ds_burn_rate_eom_projection` (`vw_burn_rate_gauge`) | `SUM(mtd_expense) / NULLIF(SUM(days_elapsed), 0)` | `,.0f` | VND/ngày | Vượt `total_monthly_budget / 30` |
| `projected_eom_balance` | **Số dư cuối tháng dự phóng** | BQ4 | `ds_burn_rate_eom_projection` (`vw_burn_rate_gauge`) | `SUM(projected_eom_balance)` | `+,.0f` | VND | `< 0 VND` (Nguy cơ thâm hụt cuối tháng) |
| `anomaly_transaction_count` | **Số giao dịch bất thường** | BQ5 | `ds_anomaly_monitoring` (`vw_bi_anomaly_rate`) | `SUM(anomaly_count)` | `,d` | giao dịch | Có giao dịch điểm `>= 0.85` cần rà soát |
| `anomaly_rate_pct` | **Tỷ lệ giao dịch bất thường** | BQ5 | `ds_anomaly_monitoring` (`vw_bi_anomaly_rate`) | `SUM(anomaly_count) * 100.0 / NULLIF(SUM(eligible_transaction_count), 0)` | `.2f` | % | `> 5%` trong tuần |

---

### 4.2. Giải thích công thức toán học cho 7 nhóm chỉ số trọng tâm

1. **Tổng thu (`total_income`):**
   $$\text{Tổng thu} = \sum_{i \in T_{\text{clean}},\, \text{dir}_i = \text{INCOME}} \text{amount}_i$$
   Trong đó $T_{\text{clean}}$ là tập giao dịch có `is_internal_transfer = FALSE`.

2. **Tổng chi (`total_expense`):**
   $$\text{Tổng chi} = \sum_{i \in T_{\text{clean}},\, \text{dir}_i = \text{EXPENSE}} |\text{amount}_i|$$
   Lấy giá trị tuyệt đối vì bảng `fact_transactions` lưu các khoản chi dưới dạng số âm (`amount < 0`).

3. **Dòng tiền ròng (`net_cashflow`):**
   $$\text{Dòng tiền ròng} = \text{Tổng thu} - \text{Tổng chi}$$
   Dòng tiền ròng dương thể hiện thặng dư tích lũy trong kỳ; dòng tiền ròng âm cảnh báo đang chi vượt thu.

4. **Tỷ lệ tiết kiệm ròng (`net_savings_rate_pct`):**
   $$\text{Tỷ lệ tiết kiệm ròng (\%)} = \frac{\text{Tổng thu} - \text{Tổng chi}}{\text{Tổng thu}} \times 100\%$$
   Khi $\text{Tổng thu} = 0$, công thức dùng `NULLIF(..., 0)` để trả về `NULL` (không xác định) thay vì lỗi chia cho 0.

5. **Tỷ trọng chi tiêu theo danh mục (`category_spending_share_pct`):**
   $$\text{Tỷ trọng danh mục } c \text{ (\%)} = \frac{\sum_{i \in c} |\text{amount}_i|}{\sum_{k \in C_{\text{expense}}} \sum_{i \in k} |\text{amount}_i|} \times 100\%$$
   Tính riêng theo từng `user_id` và trong cùng kỳ lọc thời gian.

6. **So sánh Thực tế vs Dự báo AI (`actual_vs_forecast_variance`, `forecast_error_pct`, `forecast_mape_pct`):**
   Chỉ tính trên tập ngày $D_{\text{overlap}}$ có đồng thời chi tiêu thực tế $A_t$ và dự báo AI $\hat{Y}_t$:
   $$\text{Chênh lệch} = \sum_{t \in D_{\text{overlap}}} (A_t - \hat{Y}_t)$$
   $$\text{Sai số tương đối (\%)} = \frac{\sum_{t \in D_{\text{overlap}}} (A_t - \hat{Y}_t)}{\sum_{t \in D_{\text{overlap}}} \hat{Y}_t} \times 100\%$$
   $$\text{MAPE (\%)} = \frac{1}{|D_{\text{overlap}}^+|} \sum_{t \in D_{\text{overlap}}^+} \frac{|A_t - \hat{Y}_t|}{A_t} \times 100\%$$
   *(với $D_{\text{overlap}}^+ = \{t \in D_{\text{overlap}} \mid A_t > 0\}$; tiêu chí KPI đề cương yêu cầu $\text{MAPE} \le 15\%$).*

7. **Tỷ lệ giao dịch bất thường (`anomaly_rate_pct`):**
   $$\text{Tỷ lệ giao dịch bất thường (\%)} = \frac{\left|\{i \in T_{\text{eligible}} \mid \text{is\_anomaly}_i = \text{TRUE}\}\right|}{\left|T_{\text{eligible}}\right|} \times 100\%$$
   Trong đó $T_{\text{eligible}}$ là tập các giao dịch thu/chi sạch (`is_internal_transfer = FALSE` và `direction IN ('INCOME', 'EXPENSE')`). Đây là tín hiệu cảnh báo rà soát sao kê, không phải kết luận gian lận tuyệt đối.

---

## 5. Quy Tắc Toàn Vẹn Tính Toán BI (BI Calculation Guardrails)

1. **Quy tắc Ratio of Sums (Không cộng dồn tỷ lệ phần trăm):**
   - Các chỉ số phần trăm (`net_savings_rate_pct`, `over_budget_pct`, `forecast_error_pct`, `anomaly_rate_pct`) đều là chỉ số **phi cộng dồn (non-additive)**.
   - Khi tổng hợp nhiều tháng hoặc toàn năm trên Superset, **tuyệt đối không** dùng `SUM(net_savings_rate_pct)` hay `AVG(net_savings_rate_pct)`; luôn tính lại từ tổng tử số chia tổng mẫu số theo đúng biểu thức trong [metrics_definition.yaml](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/superset/metrics_definition.yaml).
2. **Loại trừ chuyển khoản nội bộ:**
   - Mọi truy vấn tính dòng tiền bắt buộc giữ điều kiện `is_internal_transfer = FALSE` (những giao dịch nạp tiền từ ngân hàng sang ví MoMo không phải chi tiêu thực).
3. **An toàn với dữ liệu rỗng / tài khoản mới:**
   - Mọi phép chia đều dùng `NULLIF(mẫu_số, 0)` để biểu đồ Superset hiển thị sạch (`N/A` hoặc trạng thái trống) khi người dùng mới chưa có thu nhập hoặc chưa chạy mô hình dự báo AI.
4. **Cô lập đa người dùng (Row-Level Security):**
   - Toàn bộ 8 Virtual Datasets và 12 Semantic Views đều bắt buộc giữ cột `user_id` nguyên gốc để Superset Guest Token tự động chèn `WHERE user_id = <current_user_id>` vào mọi câu truy vấn biểu đồ.
5. **Phạm vi dữ liệu số dư dự phóng:**
   - Kho Star Schema chưa đồng bộ số dư tài khoản ngân hàng trực tiếp theo thời gian thực. Chỉ số `projected_eom_balance` phản ánh **dòng tiền ròng cuối tháng ước tính** (`Thu lũy kế - Chi lũy kế - Dự báo AI phần còn lại của tháng`), không thay thế số dư sổ phụ ngân hàng.

---

## 6. Hướng Dẫn Áp Dụng Trên Apache Superset

### 6.1. Tạo Virtual Datasets từ `datasets.sql`
1. Mở Apache Superset tại `http://localhost:8088` $\rightarrow$ **SQL** $\rightarrow$ **SQL Lab**.
2. Chọn Database: `Personal Finance DW (PostgreSQL)`, Schema: `public`.
3. Sao chép từng khối truy vấn `SELECT` từ [datasets.sql](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/superset/datasets.sql), chạy **Run** kiểm tra kết quả.
4. Chọn **Save** $\rightarrow$ **Save dataset** và đặt tên đúng theo quy ước (`ds_transactions_enriched`, `ds_cashflow_monthly`, ..., `ds_anomaly_monitoring`).

### 6.2. Khai báo Calculated Columns và Metrics
1. Vào **Datasets** $\rightarrow$ mở biểu tượng **Edit (bút chì)** ở từng Dataset vừa tạo.
2. Tại tab **Calculated Columns**: khai báo các biểu thức ở Mục 3 (nếu chưa chọn sẵn trong câu `SELECT`).
3. Tại tab **Metrics**: nhấn **+ Add item**, điền `Metric Key`, `Label`, `SQL Expression` và `D3 Format` đúng theo bảng Mục 4.1 (hoặc tệp [metrics_definition.yaml](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/src/superset/metrics_definition.yaml)).
4. Nhấn **Save** để sẵn sàng sử dụng thống nhất trên cả 3 Dashboard BI.
