-- =============================================================================
-- datasets.sql: Truy vấn SQL tạo Virtual Datasets chuẩn hóa cho Apache Superset
-- =============================================================================
-- Đề tài     : Hệ thống Quản lý Tài chính Cá nhân Thông minh tích hợp thu thập
--              dữ liệu tự động, AI phân loại và dự báo, trực quan hóa Superset
-- Nhóm       : nhom13-65httt (Lớp 65HTTT - Học phần HTKDTM)
-- Người tạo  : Nguyễn Thị Khanh (MSV: 2351160531)
-- Cơ sở dữ liệu: PostgreSQL 16 (Personal Finance DW - Star Schema, schema public)
--
-- Quy ước chuẩn hóa:
--   1. Truy vấn trực tiếp trên các bảng Star Schema (`fact_transactions`,
--      `dim_date`, `dim_category`, `dim_account`, `dim_merchant`,
--      `ai_spending_forecast`), không phụ thuộc vào view trung gian.
--   2. Loại trừ giao dịch chuyển tiền nội bộ (`is_internal_transfer = FALSE`)
--      khi tính dòng tiền thực tế để tránh thổi phồng tổng thu/chi.
--   3. Giữ nguyên cột `user_id` trên mọi Virtual Dataset để hỗ trợ Row-Level
--      Security (RLS) cho mô hình Superset Embedded Multi-Tenant.
--   4. Mỗi câu SELECT có thể dán trực tiếp vào Superset SQL Lab -> Save as
--      Virtual Dataset (chọn database: Personal Finance DW (PostgreSQL)).
-- =============================================================================


-- =============================================================================
-- [VIRTUAL DATASET 01] ds_transactions_enriched
-- Mô tả        : Bảng giao dịch sạch chuẩn hóa đầy đủ chiều thời gian, danh mục,
--                tài khoản, đối tác và kết quả gắn cờ bất thường từ AI.
-- Cột thời gian: full_date | Cột RLS: user_id
-- Ánh xạ View  : vw_clean_transactions
-- Dashboard    : 01. Tổng quan Dòng tiền, 02. Hành vi Chi tiêu, 03. Dự báo & AI
-- =============================================================================
SELECT
    f.transaction_id,
    f.user_id,
    d.date_id,
    d.full_date,
    DATE_TRUNC('month', d.full_date)::DATE AS report_month,
    d.year,
    d.quarter,
    d.month,
    d.day,
    d.hour,
    LPAD(d.hour::TEXT, 2, '0') || 'h' AS hour_label,
    CASE
        WHEN d.hour BETWEEN 0 AND 5 THEN 'Đêm muộn (00h-05h)'
        WHEN d.hour BETWEEN 6 AND 11 THEN 'Buổi sáng (06h-11h)'
        WHEN d.hour BETWEEN 12 AND 17 THEN 'Buổi chiều (12h-17h)'
        ELSE 'Buổi tối (18h-23h)'
    END AS time_slot,
    d.day_of_week,
    d.day_name,
    d.is_weekend,
    CASE WHEN d.is_weekend THEN 'Cuối tuần' ELSE 'Ngày thường' END AS day_type,
    c.category_id,
    c.category_name,
    c.parent_category,
    c.category_type,
    c.monthly_budget,
    a.account_id,
    a.account_name,
    a.bank_name,
    a.account_type,
    a.currency,
    m.merchant_id,
    COALESCE(m.merchant_name, 'Khác / Cá nhân') AS merchant_name,
    COALESCE(NULLIF(TRIM(f.counterparty_name), ''), m.merchant_name, 'Khác / Cá nhân') AS counterparty_name,
    COALESCE(NULLIF(TRIM(f.counterparty_account_mask), ''), 'N/A') AS counterparty_account_mask,
    COALESCE(NULLIF(TRIM(f.counterparty_bank), ''), '') AS counterparty_bank,
    f.direction,
    f.amount,
    ABS(f.amount) AS abs_amount,
    CASE WHEN f.direction = 'INCOME' THEN f.amount ELSE 0::NUMERIC(15, 2) END AS income_amount,
    CASE WHEN f.direction = 'EXPENSE' THEN ABS(f.amount) ELSE 0::NUMERIC(15, 2) END AS expense_amount,
    CASE
        WHEN f.direction = 'INCOME' THEN f.amount
        WHEN f.direction = 'EXPENSE' THEN -ABS(f.amount)
        ELSE 0::NUMERIC(15, 2)
    END AS signed_cashflow,
    f.raw_description,
    COALESCE(NULLIF(TRIM(f.clean_description), ''), f.raw_description) AS clean_description,
    f.is_anomaly,
    f.anomaly_score,
    CASE
        WHEN NOT f.is_anomaly THEN 'Bình thường'
        WHEN f.anomaly_score >= 0.85 THEN 'Cao (>= 0.85)'
        WHEN f.anomaly_score >= 0.65 THEN 'Trung bình (0.65 - 0.84)'
        ELSE 'Thấp (< 0.65)'
    END AS anomaly_severity,
    f.reference_code,
    f.source_type,
    f.created_at
FROM fact_transactions f
INNER JOIN dim_date d ON f.date_id = d.date_id
INNER JOIN dim_category c ON f.category_id = c.category_id
INNER JOIN dim_account a ON f.account_id = a.account_id
LEFT JOIN dim_merchant m ON f.merchant_id = m.merchant_id
WHERE f.is_internal_transfer = FALSE;


-- =============================================================================
-- [VIRTUAL DATASET 02] ds_cashflow_monthly
-- Mô tả        : Tổng hợp dòng tiền thực tế theo tháng, tính Tỷ lệ tiết kiệm ròng
--                (Net Savings Rate) và dòng tiền lũy kế theo từng người dùng.
-- Cột thời gian: report_month | Cột RLS: user_id
-- Câu hỏi NV   : Câu hỏi 1 (Tỷ lệ tiết kiệm ròng hàng tháng là bao nhiêu?)
-- Ánh xạ View  : vw_monthly_savings_rate
-- Dashboard    : 01. Tổng quan Dòng tiền (Cashflow Overview)
-- =============================================================================
WITH monthly_base AS (
    SELECT
        f.user_id,
        d.year,
        d.month,
        TO_DATE(CONCAT(d.year, '-', LPAD(d.month::TEXT, 2, '0'), '-01'), 'YYYY-MM-DD') AS report_month,
        SUM(CASE WHEN f.direction = 'INCOME' THEN f.amount ELSE 0 END) AS total_income,
        SUM(CASE WHEN f.direction = 'EXPENSE' THEN ABS(f.amount) ELSE 0 END) AS total_expense,
        COUNT(*) FILTER (WHERE f.direction IN ('INCOME', 'EXPENSE')) AS transaction_count,
        COUNT(*) FILTER (WHERE f.direction IN ('INCOME', 'EXPENSE') AND f.is_anomaly) AS anomaly_count
    FROM fact_transactions f
    INNER JOIN dim_date d ON f.date_id = d.date_id
    WHERE f.is_internal_transfer = FALSE
    GROUP BY f.user_id, d.year, d.month
)
SELECT
    user_id,
    year,
    month,
    report_month,
    total_income,
    total_expense,
    (total_income - total_expense) AS net_cashflow,
    SUM(total_income - total_expense) OVER (
        PARTITION BY user_id
        ORDER BY report_month
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS cumulative_net_cashflow,
    ROUND(
        (total_income - total_expense) * 100.0 / NULLIF(total_income, 0),
        2
    ) AS net_savings_rate_pct,
    ROUND(
        total_expense * 100.0 / NULLIF(total_income, 0),
        2
    ) AS expense_to_income_pct,
    transaction_count,
    anomaly_count,
    ROUND(
        anomaly_count * 100.0 / NULLIF(transaction_count, 0),
        2
    ) AS anomaly_rate_pct
FROM monthly_base;


-- =============================================================================
-- [VIRTUAL DATASET 03] ds_cashflow_daily
-- Mô tả        : Chuỗi thời gian dòng tiền theo ngày (Thu, Chi, Ròng, Lũy kế).
-- Cột thời gian: full_date | Cột RLS: user_id
-- Câu hỏi NV   : Câu hỏi 1 & 4 (Biến động dòng tiền ngày và xu hướng tích lũy)
-- Ánh xạ View  : vw_bi_cashflow_daily
-- Dashboard    : 01. Tổng quan Dòng tiền (Cashflow Overview)
-- =============================================================================
WITH daily_base AS (
    SELECT
        f.user_id,
        d.full_date,
        d.year,
        d.month,
        d.day_of_week,
        d.day_name,
        d.is_weekend,
        SUM(CASE WHEN f.direction = 'INCOME' THEN f.amount ELSE 0 END) AS total_income,
        SUM(CASE WHEN f.direction = 'EXPENSE' THEN ABS(f.amount) ELSE 0 END) AS total_expense,
        COUNT(*) FILTER (WHERE f.direction IN ('INCOME', 'EXPENSE')) AS transaction_count
    FROM fact_transactions f
    INNER JOIN dim_date d ON f.date_id = d.date_id
    WHERE f.is_internal_transfer = FALSE
    GROUP BY f.user_id, d.full_date, d.year, d.month, d.day_of_week, d.day_name, d.is_weekend
)
SELECT
    user_id,
    full_date,
    year,
    month,
    day_of_week,
    day_name,
    is_weekend,
    total_income,
    total_expense,
    (total_income - total_expense) AS net_cashflow,
    SUM(total_income - total_expense) OVER (
        PARTITION BY user_id
        ORDER BY full_date
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS cumulative_net_cashflow,
    transaction_count
FROM daily_base;


-- =============================================================================
-- [VIRTUAL DATASET 04] ds_category_budget_share
-- Mô tả        : Tỷ trọng chi tiêu theo danh mục & Giám sát vượt trần ngân sách
--                tháng theo phân cấp parent_category -> category_name.
-- Cột thời gian: report_month | Cột RLS: user_id
-- Câu hỏi NV   : Câu hỏi 2 (Danh mục nào đang vượt trần ngân sách & vượt bao nhiêu %?)
-- Ánh xạ View  : vw_category_budget_monitoring, vw_bi_category_spending
-- Dashboard    : 01. Tổng quan Dòng tiền, 02. Hành vi Chi tiêu
-- =============================================================================
WITH category_monthly AS (
    SELECT
        f.user_id,
        d.year,
        d.month,
        TO_DATE(CONCAT(d.year, '-', LPAD(d.month::TEXT, 2, '0'), '-01'), 'YYYY-MM-DD') AS report_month,
        c.category_id,
        c.parent_category,
        c.category_name,
        c.monthly_budget,
        COUNT(f.transaction_id) AS transaction_count,
        SUM(ABS(f.amount)) AS actual_spent
    FROM fact_transactions f
    INNER JOIN dim_date d ON f.date_id = d.date_id
    INNER JOIN dim_category c ON f.category_id = c.category_id
    WHERE f.is_internal_transfer = FALSE
      AND f.direction = 'EXPENSE'
    GROUP BY
        f.user_id, d.year, d.month,
        c.category_id, c.parent_category, c.category_name, c.monthly_budget
)
SELECT
    user_id,
    year,
    month,
    report_month,
    category_id,
    parent_category,
    category_name,
    monthly_budget,
    transaction_count,
    actual_spent,
    SUM(actual_spent) OVER (PARTITION BY user_id, year, month) AS total_monthly_expense,
    ROUND(
        actual_spent * 100.0
        / NULLIF(SUM(actual_spent) OVER (PARTITION BY user_id, year, month), 0),
        2
    ) AS spending_share_pct,
    (actual_spent - monthly_budget) AS over_budget_amount,
    ROUND(
        actual_spent * 100.0 / NULLIF(monthly_budget, 0),
        2
    ) AS budget_utilization_pct,
    ROUND(
        (actual_spent - monthly_budget) * 100.0 / NULLIF(monthly_budget, 0),
        2
    ) AS over_budget_pct,
    (actual_spent > monthly_budget AND monthly_budget > 0) AS is_over_budget,
    CASE
        WHEN monthly_budget <= 0 THEN 'Không đặt hạn mức'
        WHEN actual_spent > monthly_budget THEN 'Vượt ngân sách'
        WHEN actual_spent >= monthly_budget * 0.80 THEN 'Cảnh báo (>= 80%)'
        ELSE 'Trong hạn mức'
    END AS budget_status
FROM category_monthly;


-- =============================================================================
-- [VIRTUAL DATASET 05] ds_spending_heatmap_behavior
-- Mô tả        : Phân tích hành vi chi tiêu theo Thứ trong tuần x Khung giờ (0-23h)
--                nhằm phát hiện "giờ vàng chi tiêu theo cảm xúc".
-- Cột thời gian: (Không bắt buộc - tổng hợp đa chiều) | Cột RLS: user_id
-- Câu hỏi NV   : Câu hỏi 3 (Chi tiêu tập trung vào khung giờ & ngày nào trong tuần?)
-- Ánh xạ View  : vw_spending_heatmap
-- Dashboard    : 02. Phân tích Hành vi Chi tiêu (Spending Behavior)
-- =============================================================================
SELECT
    f.user_id,
    d.day_of_week,
    CASE d.day_of_week
        WHEN 2 THEN 1
        WHEN 3 THEN 2
        WHEN 4 THEN 3
        WHEN 5 THEN 4
        WHEN 6 THEN 5
        WHEN 7 THEN 6
        ELSE 7
    END AS iso_day_of_week,
    d.day_name,
    CASE d.day_of_week
        WHEN 2 THEN '1. Thứ Hai'
        WHEN 3 THEN '2. Thứ Ba'
        WHEN 4 THEN '3. Thứ Tư'
        WHEN 5 THEN '4. Thứ Năm'
        WHEN 6 THEN '5. Thứ Sáu'
        WHEN 7 THEN '6. Thứ Bảy'
        ELSE '7. Chủ Nhật'
    END AS day_label,
    d.hour,
    LPAD(d.hour::TEXT, 2, '0') || 'h' AS hour_label,
    CASE
        WHEN d.hour BETWEEN 0 AND 5 THEN 'Đêm muộn (00h-05h)'
        WHEN d.hour BETWEEN 6 AND 11 THEN 'Buổi sáng (06h-11h)'
        WHEN d.hour BETWEEN 12 AND 17 THEN 'Buổi chiều (12h-17h)'
        ELSE 'Buổi tối (18h-23h)'
    END AS time_slot,
    d.is_weekend,
    CASE WHEN d.is_weekend THEN 'Cuối tuần' ELSE 'Ngày thường' END AS day_type,
    COUNT(f.transaction_id) AS transaction_count,
    SUM(ABS(f.amount)) AS total_spending,
    ROUND(AVG(ABS(f.amount)), 0) AS avg_spending_per_trans,
    MAX(ABS(f.amount)) AS max_single_spending
FROM fact_transactions f
INNER JOIN dim_date d ON f.date_id = d.date_id
WHERE f.is_internal_transfer = FALSE
  AND f.direction = 'EXPENSE'
GROUP BY f.user_id, d.day_of_week, d.day_name, d.hour, d.is_weekend;


-- =============================================================================
-- [VIRTUAL DATASET 06] ds_actual_vs_ai_forecast
-- Mô tả        : So sánh trực tiếp Chi tiêu thực tế vs Dự báo AI (Prophet/ARIMA)
--                trên cùng trục ngày để đo chênh lệch, sai số % và MAPE.
-- Cột thời gian: record_date | Cột RLS: user_id
-- Câu hỏi NV   : Câu hỏi 4 (So sánh thực tế vs dự báo AI & đánh giá độ chính xác)
-- Ánh xạ View  : vw_ai_forecast_combined, vw_bi_forecast_variance
-- Dashboard    : 03. Dự báo & Cảnh báo AI (AI Forecast & Anomalies)
-- =============================================================================
WITH actual_daily AS (
    SELECT
        f.user_id,
        d.full_date AS record_date,
        SUM(ABS(f.amount)) AS actual_spending
    FROM fact_transactions f
    INNER JOIN dim_date d ON f.date_id = d.date_id
    WHERE f.is_internal_transfer = FALSE
      AND f.direction = 'EXPENSE'
    GROUP BY f.user_id, d.full_date
),
forecast_daily AS (
    -- Lấy lần chạy mô hình mới nhất nếu có nhiều bản dự báo cho cùng ngày/user
    SELECT DISTINCT ON (user_id, forecast_date)
        user_id,
        forecast_date AS record_date,
        predicted_amount AS predicted_spending,
        lower_bound,
        upper_bound,
        model_version,
        run_date
    FROM ai_spending_forecast
    WHERE category_id IS NULL
    ORDER BY user_id, forecast_date, run_date DESC
)
SELECT
    COALESCE(a.user_id, fc.user_id) AS user_id,
    COALESCE(a.record_date, fc.record_date) AS record_date,
    a.actual_spending,
    fc.predicted_spending,
    fc.lower_bound,
    fc.upper_bound,
    fc.model_version,
    fc.run_date,
    CASE
        WHEN a.actual_spending IS NOT NULL AND fc.predicted_spending IS NOT NULL THEN 'OVERLAP'
        WHEN a.actual_spending IS NOT NULL THEN 'ACTUAL_ONLY'
        ELSE 'FORECAST_ONLY'
    END AS series_status,
    CASE
        WHEN a.actual_spending IS NOT NULL AND fc.predicted_spending IS NOT NULL
        THEN a.actual_spending - fc.predicted_spending
    END AS actual_minus_forecast,
    CASE
        WHEN a.actual_spending IS NOT NULL AND fc.predicted_spending IS NOT NULL
        THEN ABS(a.actual_spending - fc.predicted_spending)
    END AS abs_forecast_error,
    CASE
        WHEN a.actual_spending IS NOT NULL
         AND fc.predicted_spending IS NOT NULL
         AND fc.predicted_spending <> 0
        THEN ROUND((a.actual_spending - fc.predicted_spending) * 100.0 / fc.predicted_spending, 2)
    END AS forecast_error_pct,
    CASE
        WHEN a.actual_spending IS NOT NULL
         AND fc.predicted_spending IS NOT NULL
         AND a.actual_spending <> 0
        THEN ROUND(ABS(a.actual_spending - fc.predicted_spending) * 100.0 / a.actual_spending, 2)
    END AS abs_pct_error_mape,
    CASE
        WHEN a.actual_spending IS NOT NULL
         AND fc.lower_bound IS NOT NULL
         AND fc.upper_bound IS NOT NULL
        THEN (a.actual_spending BETWEEN fc.lower_bound AND fc.upper_bound)
    END AS is_within_ci_95
FROM actual_daily a
FULL OUTER JOIN forecast_daily fc
    ON a.user_id = fc.user_id
   AND a.record_date = fc.record_date;


-- =============================================================================
-- [VIRTUAL DATASET 07] ds_burn_rate_eom_projection
-- Mô tả        : Tốc độ đốt tiền (Burn-rate), tỷ lệ sử dụng ngân sách tháng hiện
--                tại và dự phóng số dư cuối tháng cho từng người dùng.
-- Cột thời gian: report_month | Cột RLS: user_id
-- Câu hỏi NV   : Câu hỏi 4 (Với tốc độ chi tiêu hiện tại, số dư cuối tháng là bao nhiêu?)
-- Ánh xạ View  : vw_burn_rate_gauge
-- Dashboard    : 01. Tổng quan Dòng tiền, 03. Dự báo & Cảnh báo AI
-- =============================================================================
WITH ranked_months AS (
    SELECT
        f.user_id,
        d.year,
        d.month,
        MAX(d.day) AS days_elapsed,
        ROW_NUMBER() OVER (PARTITION BY f.user_id ORDER BY d.year DESC, d.month DESC) AS rn
    FROM fact_transactions f
    INNER JOIN dim_date d ON f.date_id = d.date_id
    WHERE f.is_internal_transfer = FALSE
    GROUP BY f.user_id, d.year, d.month
),
latest_month AS (
    SELECT user_id, year, month, days_elapsed
    FROM ranked_months
    WHERE rn = 1
),
mtd_totals AS (
    SELECT
        lm.user_id,
        lm.year,
        lm.month,
        lm.days_elapsed,
        COALESCE(SUM(CASE WHEN f.direction = 'INCOME' THEN f.amount ELSE 0 END), 0) AS mtd_income,
        COALESCE(SUM(CASE WHEN f.direction = 'EXPENSE' THEN ABS(f.amount) ELSE 0 END), 0) AS mtd_expense,
        COUNT(*) FILTER (WHERE f.direction IN ('INCOME', 'EXPENSE')) AS mtd_transaction_count,
        COUNT(*) FILTER (WHERE f.direction IN ('INCOME', 'EXPENSE') AND f.is_anomaly) AS mtd_anomaly_count
    FROM latest_month lm
    INNER JOIN fact_transactions f ON f.user_id = lm.user_id AND f.is_internal_transfer = FALSE
    INNER JOIN dim_date d ON f.date_id = d.date_id AND d.year = lm.year AND d.month = lm.month
    GROUP BY lm.user_id, lm.year, lm.month, lm.days_elapsed
),
total_budget AS (
    SELECT COALESCE(SUM(monthly_budget), 0) AS total_monthly_budget
    FROM dim_category
    WHERE category_type = 'EXPENSE' AND is_active = TRUE
),
forecast_agg AS (
    SELECT
        fc.user_id,
        COALESCE(SUM(fc.predicted_amount), 0) AS total_30d_forecast,
        COALESCE(SUM(
            CASE
                WHEN EXTRACT(YEAR FROM fc.forecast_date) = lm.year
                 AND EXTRACT(MONTH FROM fc.forecast_date) = lm.month
                 AND EXTRACT(DAY FROM fc.forecast_date) > lm.days_elapsed
                THEN fc.predicted_amount
                ELSE 0
            END
        ), 0) AS remaining_month_forecast
    FROM ai_spending_forecast fc
    INNER JOIN latest_month lm ON lm.user_id = fc.user_id
    WHERE fc.category_id IS NULL
    GROUP BY fc.user_id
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
    ROUND(m.mtd_expense / NULLIF(m.days_elapsed, 0), 0) AS daily_burn_rate,
    ROUND(m.mtd_expense * 100.0 / NULLIF(b.total_monthly_budget, 0), 2) AS budget_utilization_pct,
    ROUND((m.mtd_income - m.mtd_expense) * 100.0 / NULLIF(m.mtd_income, 0), 2) AS mtd_savings_rate_pct,
    ROUND(COALESCE(fa.remaining_month_forecast, 0), 0) AS remaining_month_forecast,
    ROUND(m.mtd_expense + COALESCE(fa.remaining_month_forecast, 0), 0) AS projected_eom_expense,
    ROUND(m.mtd_income - (m.mtd_expense + COALESCE(fa.remaining_month_forecast, 0)), 0) AS projected_eom_balance,
    ROUND(COALESCE(fa.total_30d_forecast, 0), 0) AS total_30d_forecast,
    m.mtd_transaction_count,
    m.mtd_anomaly_count,
    ROUND(m.mtd_anomaly_count * 100.0 / NULLIF(m.mtd_transaction_count, 0), 2) AS mtd_anomaly_rate_pct
FROM mtd_totals m
CROSS JOIN total_budget b
LEFT JOIN forecast_agg fa ON fa.user_id = m.user_id;


-- =============================================================================
-- [VIRTUAL DATASET 08] ds_anomaly_monitoring
-- Mô tả        : Nhật ký và tỷ lệ giao dịch bất thường do AI phát hiện (Isolation
--                Forest + Z-Score) theo ngày, tài khoản, danh mục và kênh nguồn.
-- Cột thời gian: full_date | Cột RLS: user_id
-- Câu hỏi NV   : Câu hỏi 5 (Tuần qua có giao dịch nào bất thường cần xem lại không?)
-- Ánh xạ View  : vw_anomaly_feed, vw_bi_anomaly_rate
-- Dashboard    : 03. Dự báo & Cảnh báo AI (AI Forecast & Anomalies)
-- =============================================================================
SELECT
    f.user_id,
    d.full_date,
    DATE_TRUNC('month', d.full_date)::DATE AS report_month,
    d.year,
    d.month,
    d.day_name,
    d.hour,
    a.account_name,
    a.bank_name,
    a.account_type,
    c.parent_category,
    c.category_name,
    COALESCE(m.merchant_name, 'Khác / Cá nhân') AS merchant_name,
    f.source_type,
    COUNT(*) FILTER (WHERE f.direction IN ('INCOME', 'EXPENSE')) AS eligible_transaction_count,
    COUNT(*) FILTER (WHERE f.direction IN ('INCOME', 'EXPENSE') AND f.is_anomaly) AS anomaly_count,
    SUM(CASE WHEN f.is_anomaly THEN ABS(f.amount) ELSE 0 END) AS anomaly_total_amount,
    ROUND(MAX(CASE WHEN f.is_anomaly THEN f.anomaly_score END), 4) AS max_anomaly_score,
    ROUND(
        COUNT(*) FILTER (WHERE f.direction IN ('INCOME', 'EXPENSE') AND f.is_anomaly) * 100.0
        / NULLIF(COUNT(*) FILTER (WHERE f.direction IN ('INCOME', 'EXPENSE')), 0),
        2
    ) AS anomaly_rate_pct
FROM fact_transactions f
INNER JOIN dim_date d ON f.date_id = d.date_id
INNER JOIN dim_category c ON f.category_id = c.category_id
INNER JOIN dim_account a ON f.account_id = a.account_id
LEFT JOIN dim_merchant m ON f.merchant_id = m.merchant_id
WHERE f.is_internal_transfer = FALSE
GROUP BY
    f.user_id, d.full_date, d.year, d.month, d.day_name, d.hour,
    a.account_name, a.bank_name, a.account_type,
    c.parent_category, c.category_name,
    COALESCE(m.merchant_name, 'Khác / Cá nhân'), f.source_type;
