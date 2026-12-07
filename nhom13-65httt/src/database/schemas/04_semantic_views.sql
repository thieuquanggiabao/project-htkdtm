-- ==========================================================
-- 04_semantic_views.sql: Tầng ngữ nghĩa phục vụ trực tiếp Apache Superset (Multi-Tenant RLS)
-- Đề tài: Hệ thống Quản lý Tài chính Cá nhân Thông minh
-- Nhóm: nhom13-65httt
-- Toàn bộ 8 Semantic Views đều cung cấp cột user_id để Superset Embedded RLS lọc cô lập tuyệt đối.
-- ==========================================================

DROP VIEW IF EXISTS vw_burn_rate_gauge CASCADE;
DROP VIEW IF EXISTS vw_ai_forecast_combined CASCADE;
DROP VIEW IF EXISTS vw_cashflow_sankey CASCADE;
DROP VIEW IF EXISTS vw_anomaly_feed CASCADE;
DROP VIEW IF EXISTS vw_spending_heatmap CASCADE;
DROP VIEW IF EXISTS vw_category_budget_monitoring CASCADE;
DROP VIEW IF EXISTS vw_monthly_savings_rate CASCADE;
DROP VIEW IF EXISTS vw_clean_transactions CASCADE;

-- VIEW 1: Dữ liệu giao dịch sạch hoàn chỉnh (Loại trừ chuyển tiền nội bộ)
CREATE VIEW vw_clean_transactions AS
SELECT
    f.transaction_id,
    f.user_id,
    f.amount,
    ABS(f.amount) AS abs_amount,
    f.direction,
    f.raw_description,
    COALESCE(f.clean_description, f.raw_description) AS clean_description,
    COALESCE(NULLIF(TRIM(f.counterparty_name), ''), m.merchant_name, 'Khác / Cá nhân') AS counterparty_name,
    COALESCE(NULLIF(TRIM(f.counterparty_account_mask), ''), 'N/A') AS counterparty_account_mask,
    COALESCE(NULLIF(TRIM(f.counterparty_bank), ''), '') AS counterparty_bank,
    f.is_anomaly,
    f.anomaly_score,
    f.reference_code,
    f.source_type,
    f.created_at,
    -- Thuộc tính thời gian
    d.date_id,
    d.full_date,
    d.year,
    d.quarter,
    d.month,
    d.day,
    d.hour,
    d.day_of_week,
    d.day_name,
    d.is_weekend,
    -- Thuộc tính danh mục
    c.category_id,
    c.category_name,
    c.parent_category,
    c.category_type,
    c.monthly_budget,
    -- Thuộc tính tài khoản
    a.account_id,
    a.account_name,
    a.bank_name,
    a.account_type,
    -- Thuộc tính merchant
    m.merchant_id,
    COALESCE(m.merchant_name, 'Khác / Cá nhân') AS merchant_name
FROM fact_transactions f
JOIN dim_date d ON f.date_id = d.date_id
JOIN dim_category c ON f.category_id = c.category_id
JOIN dim_account a ON f.account_id = a.account_id
LEFT JOIN dim_merchant m ON f.merchant_id = m.merchant_id
WHERE f.is_internal_transfer = FALSE;

-- VIEW 2: Chỉ số Tỷ lệ Tiết kiệm ròng theo tháng & từng user_id (Net Savings Rate - Câu hỏi 1)
CREATE VIEW vw_monthly_savings_rate AS
SELECT
    user_id,
    year,
    month,
    TO_DATE(CONCAT(year, '-', LPAD(month::TEXT, 2, '0'), '-01'), 'YYYY-MM-DD') AS report_month,
    SUM(CASE WHEN direction = 'INCOME' THEN amount ELSE 0 END) AS total_income,
    SUM(CASE WHEN direction = 'EXPENSE' THEN abs_amount ELSE 0 END) AS total_expense,
    (SUM(CASE WHEN direction = 'INCOME' THEN amount ELSE 0 END) -
     SUM(CASE WHEN direction = 'EXPENSE' THEN abs_amount ELSE 0 END)) AS net_savings,
    ROUND(
        (SUM(CASE WHEN direction = 'INCOME' THEN amount ELSE 0 END) - SUM(CASE WHEN direction = 'EXPENSE' THEN abs_amount ELSE 0 END)) * 100.0 /
        NULLIF(SUM(CASE WHEN direction = 'INCOME' THEN amount ELSE 0 END), 0), 2
    ) AS net_savings_rate_pct
FROM vw_clean_transactions
GROUP BY user_id, year, month;

-- VIEW 3: Giám sát Ngân sách vượt trần theo danh mục & từng user_id (Budget Monitoring - Câu hỏi 2)
CREATE VIEW vw_category_budget_monitoring AS
SELECT
    user_id,
    year,
    month,
    TO_DATE(CONCAT(year, '-', LPAD(month::TEXT, 2, '0'), '-01'), 'YYYY-MM-DD') AS report_month,
    parent_category,
    category_name,
    monthly_budget,
    SUM(abs_amount) AS actual_spent,
    (SUM(abs_amount) - monthly_budget) AS over_budget_amount,
    ROUND((SUM(abs_amount) - monthly_budget) * 100.0 / NULLIF(monthly_budget, 0), 2) AS over_budget_pct,
    CASE
        WHEN SUM(abs_amount) > monthly_budget THEN TRUE
        ELSE FALSE
    END AS is_over_budget
FROM vw_clean_transactions
WHERE direction = 'EXPENSE'
GROUP BY user_id, year, month, parent_category, category_name, monthly_budget;

-- VIEW 4: Bản đồ nhiệt chi tiêu theo Khung giờ, Thứ & từng user_id (Heatmap - Câu hỏi 3)
CREATE VIEW vw_spending_heatmap AS
SELECT
    user_id,
    day_name,
    day_of_week,
    CASE day_of_week
        WHEN 2 THEN 1
        WHEN 3 THEN 2
        WHEN 4 THEN 3
        WHEN 5 THEN 4
        WHEN 6 THEN 5
        WHEN 7 THEN 6
        ELSE 7
    END AS iso_day_of_week,
    CASE day_of_week
        WHEN 2 THEN '1. Thứ Hai'
        WHEN 3 THEN '2. Thứ Ba'
        WHEN 4 THEN '3. Thứ Tư'
        WHEN 5 THEN '4. Thứ Năm'
        WHEN 6 THEN '5. Thứ Sáu'
        WHEN 7 THEN '6. Thứ Bảy'
        ELSE '7. Chủ Nhật'
    END AS day_label,
    hour,
    LPAD(hour::TEXT, 2, '0') || 'h' AS hour_label,
    is_weekend,
    COUNT(transaction_id) AS transaction_count,
    SUM(abs_amount) AS total_spending,
    ROUND(AVG(abs_amount), 0) AS avg_spending_per_trans
FROM vw_clean_transactions
WHERE direction = 'EXPENSE'
GROUP BY user_id, day_name, day_of_week, hour, is_weekend;

-- VIEW 5: Danh sách giao dịch bất thường AI cảnh báo theo từng user_id (Anomalies - Câu hỏi 5)
CREATE VIEW vw_anomaly_feed AS
SELECT
    user_id,
    transaction_id,
    full_date,
    day_name,
    hour,
    account_name,
    category_name,
    merchant_name,
    amount,
    abs_amount,
    clean_description,
    anomaly_score,
    source_type,
    reference_code
FROM vw_clean_transactions
WHERE is_anomaly = TRUE;

-- VIEW 6: Luồng tiền Sankey Diagram theo từng user_id (Thu nhập -> Quỹ chi tiêu & Tiết kiệm)
CREATE VIEW vw_cashflow_sankey AS
SELECT
    user_id,
    category_name AS source,
    'Tổng Thu Nhập' AS target,
    SUM(amount) AS value
FROM vw_clean_transactions
WHERE direction = 'INCOME'
GROUP BY user_id, category_name

UNION ALL

SELECT
    user_id,
    'Tổng Thu Nhập' AS source,
    parent_category AS target,
    SUM(abs_amount) AS value
FROM vw_clean_transactions
WHERE direction = 'EXPENSE'
GROUP BY user_id, parent_category

UNION ALL

SELECT
    user_id,
    parent_category AS source,
    category_name AS target,
    SUM(abs_amount) AS value
FROM vw_clean_transactions
WHERE direction = 'EXPENSE'
GROUP BY user_id, parent_category, category_name;

-- VIEW 7: Chuỗi thời gian kết hợp Chi tiêu thực tế + Dự báo AI 30 ngày theo từng user_id (Dashboard 3)
CREATE VIEW vw_ai_forecast_combined AS
SELECT
    user_id,
    full_date AS record_date,
    SUM(abs_amount) AS actual_spending,
    NULL::NUMERIC(15,2) AS predicted_spending,
    NULL::NUMERIC(15,2) AS lower_bound,
    NULL::NUMERIC(15,2) AS upper_bound,
    'Thực tế' AS series_type
FROM vw_clean_transactions
WHERE direction = 'EXPENSE'
GROUP BY user_id, full_date

UNION ALL

SELECT
    user_id,
    forecast_date AS record_date,
    NULL::NUMERIC(15,2) AS actual_spending,
    predicted_amount AS predicted_spending,
    lower_bound,
    upper_bound,
    'Dự báo AI (30 ngày)' AS series_type
FROM ai_spending_forecast;

-- VIEW 8: Chỉ số Tốc độ đốt ngân sách & Dự phóng số dư tháng gần nhất riêng cho từng user_id (Gauge Chart)
CREATE VIEW vw_burn_rate_gauge AS
WITH ranked_months AS (
    SELECT
        user_id,
        year,
        month,
        MAX(day) AS days_elapsed,
        ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY year DESC, month DESC) AS rn
    FROM vw_clean_transactions
    GROUP BY user_id, year, month
),
latest_month AS (
    SELECT user_id, year, month, days_elapsed
    FROM ranked_months
    WHERE rn = 1
),
mtd AS (
    SELECT
        lm.user_id,
        lm.year,
        lm.month,
        lm.days_elapsed,
        COALESCE(SUM(CASE WHEN v.direction = 'INCOME' THEN v.amount ELSE 0 END), 0) AS mtd_income,
        COALESCE(SUM(CASE WHEN v.direction = 'EXPENSE' THEN v.abs_amount ELSE 0 END), 0) AS mtd_expense
    FROM latest_month lm
    JOIN vw_clean_transactions v
      ON v.user_id = lm.user_id AND v.year = lm.year AND v.month = lm.month
    GROUP BY lm.user_id, lm.year, lm.month, lm.days_elapsed
),
budget AS (
    SELECT COALESCE(SUM(monthly_budget), 0) AS total_monthly_budget
    FROM dim_category
    WHERE category_type = 'EXPENSE'
),
fc AS (
    SELECT
        f.user_id,
        COALESCE(SUM(f.predicted_amount), 0) AS total_30d_forecast,
        COALESCE(SUM(
            CASE
                WHEN EXTRACT(YEAR FROM f.forecast_date) = lm.year
                 AND EXTRACT(MONTH FROM f.forecast_date) = lm.month
                 AND EXTRACT(DAY FROM f.forecast_date) > lm.days_elapsed
                THEN f.predicted_amount ELSE 0
            END
        ), 0) AS remaining_month_forecast
    FROM ai_spending_forecast f
    JOIN latest_month lm ON lm.user_id = f.user_id
    GROUP BY f.user_id
),
anom AS (
    SELECT user_id, COUNT(*) AS total_anomalies
    FROM vw_anomaly_feed
    GROUP BY user_id
)
SELECT
    m.user_id,
    TO_DATE(CONCAT(m.year, '-', LPAD(m.month::TEXT, 2, '0'), '-01'), 'YYYY-MM-DD') AS report_month,
    m.year,
    m.month,
    m.days_elapsed,
    m.mtd_income,
    m.mtd_expense,
    b.total_monthly_budget,
    ROUND(m.mtd_expense * 100.0 / NULLIF(b.total_monthly_budget, 0), 2) AS budget_utilization_pct,
    ROUND((m.mtd_income - m.mtd_expense) * 100.0 / NULLIF(m.mtd_income, 0), 2) AS mtd_savings_rate_pct,
    ROUND(m.mtd_expense + COALESCE(f.remaining_month_forecast, 0), 0) AS projected_eom_expense,
    ROUND(m.mtd_income - (m.mtd_expense + COALESCE(f.remaining_month_forecast, 0)), 0) AS projected_eom_balance,
    ROUND(COALESCE(f.total_30d_forecast, 0), 0) AS total_30d_forecast,
    COALESCE(a.total_anomalies, 0) AS total_anomalies
FROM mtd m
CROSS JOIN budget b
LEFT JOIN fc f ON f.user_id = m.user_id
LEFT JOIN anom a ON a.user_id = m.user_id;
