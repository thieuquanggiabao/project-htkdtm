-- >>> SOURCE: schemas/01_staging.sql
-- ==========================================================
-- 01_staging.sql: Tạo các bảng tạm lưu dữ liệu thô (Staging Area)
-- Đề tài: Hệ thống Quản lý Tài chính Cá nhân Thông minh
-- Nhóm: nhom13-65httt
-- ==========================================================

-- Bảng 1: Lưu trữ email biến động số dư thô từ Gmail API / IMAP
CREATE TABLE IF NOT EXISTS stg_raw_emails (
    id BIGSERIAL PRIMARY KEY,
    message_id VARCHAR(255) UNIQUE NOT NULL,
    sender VARCHAR(255) NOT NULL,
    subject TEXT,
    body_html TEXT,
    body_text TEXT,
    received_at TIMESTAMP WITH TIME ZONE NOT NULL,
    parsed_status VARCHAR(50) DEFAULT 'PENDING', -- PENDING, PARSED, FAILED
    error_message TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Bảng 2: Lưu trữ từng dòng dữ liệu thô từ file sao kê CSV/PDF
CREATE TABLE IF NOT EXISTS stg_raw_statements (
    id BIGSERIAL PRIMARY KEY,
    file_name VARCHAR(255) NOT NULL,
    file_type VARCHAR(20) NOT NULL, -- CSV, PDF
    bank_name VARCHAR(100),
    row_number INT NOT NULL,
    raw_payload JSONB NOT NULL, -- Dữ liệu cả dòng dưới dạng JSON
    parsed_status VARCHAR(50) DEFAULT 'PENDING',
    error_message TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Bảng 3: Lưu trữ ảnh biên lai và kết quả OCR từ Telegram Bot
CREATE TABLE IF NOT EXISTS stg_raw_receipts (
    id BIGSERIAL PRIMARY KEY,
    telegram_file_id VARCHAR(255) NOT NULL,
    telegram_chat_id BIGINT NOT NULL,
    image_url TEXT,
    ocr_raw_text TEXT,
    extracted_amount NUMERIC(15, 2),
    extracted_date TIMESTAMP WITH TIME ZONE,
    extracted_merchant VARCHAR(255),
    parsed_status VARCHAR(50) DEFAULT 'PENDING',
    extracted_reference_code VARCHAR(100),
    extracted_sender_account_number VARCHAR(100),
    extracted_receiver_account_number VARCHAR(100),
    extracted_unassigned_account_number VARCHAR(100),
    extracted_sender_bank_name VARCHAR(100),
    extracted_receiver_bank_name VARCHAR(100),
    extracted_unassigned_bank_name VARCHAR(100),
    extracted_transaction_type VARCHAR(100),
    extracted_transaction_message TEXT,
    extracted_transaction_status VARCHAR(50),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Tạo chỉ mục tìm kiếm nhanh cho staging
CREATE INDEX IF NOT EXISTS idx_stg_emails_status ON stg_raw_emails(parsed_status);
CREATE INDEX IF NOT EXISTS idx_stg_statements_status ON stg_raw_statements(parsed_status);
CREATE INDEX IF NOT EXISTS idx_stg_receipts_status ON stg_raw_receipts(parsed_status);
CREATE UNIQUE INDEX IF NOT EXISTS idx_stg_receipts_telegram_file ON stg_raw_receipts(telegram_file_id);

-- >>> SOURCE: schemas/02_warehouse_star_schema.sql
-- ==========================================================
-- 02_warehouse_star_schema.sql: Lược đồ hình sao (Star Schema)
-- Đề tài: Hệ thống Quản lý Tài chính Cá nhân Thông minh
-- Nhóm: nhom13-65httt
-- ==========================================================

-- 1. BẢNG CHIỀU THỜI GIAN (DIM_DATE)
CREATE TABLE IF NOT EXISTS dim_date (
    date_id INT PRIMARY KEY,                 -- Định dạng số nguyên YYYYMMDDHH, ví dụ: 2026112314
    full_date DATE NOT NULL,                 -- Ngày chuẩn (YYYY-MM-DD)
    year INT NOT NULL,                       -- Năm (2024, 2025, 2026...)
    quarter INT NOT NULL CHECK (quarter BETWEEN 1 AND 4),
    month INT NOT NULL CHECK (month BETWEEN 1 AND 12),
    day INT NOT NULL CHECK (day BETWEEN 1 AND 31),
    hour INT NOT NULL CHECK (hour BETWEEN 0 AND 23),
    day_of_week INT NOT NULL CHECK (day_of_week BETWEEN 1 AND 7), -- 1: Chủ Nhật, 2: Thứ Hai...
    day_name VARCHAR(20) NOT NULL,          -- Thứ Hai, Thứ Ba...
    is_weekend BOOLEAN NOT NULL DEFAULT FALSE
);

-- 2. BẢNG CHIỀU DANH MỤC THU/CHI (DIM_CATEGORY)
CREATE TABLE IF NOT EXISTS dim_category (
    category_id SERIAL PRIMARY KEY,
    category_name VARCHAR(100) NOT NULL,     -- Ăn uống, Tiền nhà, Xăng xe, Mua sắm...
    parent_category VARCHAR(50) NOT NULL,    -- Thiết yếu (Needs), Linh hoạt (Wants), Tiết kiệm/Đầu tư (Savings), Thu nhập (Income)
    category_type VARCHAR(20) NOT NULL CHECK (category_type IN ('INCOME', 'EXPENSE')),
    monthly_budget NUMERIC(15, 2) DEFAULT 0, -- Hạn mức ngân sách đề ra trong tháng
    icon VARCHAR(50) DEFAULT 'tag',
    is_active BOOLEAN DEFAULT TRUE
);

-- 3. BẢNG CHIỀU TÀI KHOẢN & VÍ (DIM_ACCOUNT)
CREATE TABLE IF NOT EXISTS dim_account (
    account_id SERIAL PRIMARY KEY,
    account_name VARCHAR(100) NOT NULL,      -- Vietcombank Priority, MoMo Chính, Tiền mặt...
    bank_name VARCHAR(100) NOT NULL,         -- VCB, MBBank, Techcombank, MoMo, ZaloPay...
    account_number_mask VARCHAR(50),         -- Số tài khoản ẩn danh, ví dụ: '****9876'
    account_type VARCHAR(30) NOT NULL CHECK (account_type IN ('BANK', 'EWALLET', 'CASH', 'CREDIT')),
    currency VARCHAR(10) DEFAULT 'VND',
    is_active BOOLEAN DEFAULT TRUE
);

-- 4. BẢNG CHIỀU ĐƠN VỊ THỤ HƯỞNG (DIM_MERCHANT)
CREATE TABLE IF NOT EXISTS dim_merchant (
    merchant_id SERIAL PRIMARY KEY,
    merchant_name VARCHAR(150) NOT NULL,     -- Tên nhận diện: Shopee, Grab, Highlands Coffee...
    standard_name VARCHAR(150) NOT NULL,     -- Tên chuẩn hóa: CÔNG TY TNHH SHOPEE...
    default_category_id INT REFERENCES dim_category(category_id),
    website VARCHAR(255)
);

-- 5. BẢNG DỮ LIỆU FACT TRUNG TÂM (FACT_TRANSACTIONS)
CREATE TABLE IF NOT EXISTS fact_transactions (
    transaction_id BIGSERIAL PRIMARY KEY,
    date_id INT NOT NULL REFERENCES dim_date(date_id),
    category_id INT NOT NULL REFERENCES dim_category(category_id),
    account_id INT NOT NULL REFERENCES dim_account(account_id),
    merchant_id INT REFERENCES dim_merchant(merchant_id),
    amount NUMERIC(15, 2) NOT NULL,          -- Dương (>0) là Thu, Âm (<0) là Chi
    direction VARCHAR(10) NOT NULL CHECK (direction IN ('INCOME', 'EXPENSE', 'TRANSFER')),
    raw_description TEXT NOT NULL,           -- Nội dung giao dịch gốc từ ngân hàng
    clean_description TEXT,                  -- Chuỗi tiếng Việt chuẩn sau khi lọc mã rác
    is_internal_transfer BOOLEAN DEFAULT FALSE, -- Cờ giao dịch chuyển tiền qua lại giữa các ví/tài khoản
    is_anomaly BOOLEAN DEFAULT FALSE,        -- Cờ cảnh báo bất thường do AI phát hiện
    anomaly_score NUMERIC(5, 4) DEFAULT 0.0, -- Điểm bất thường (0.0 đến 1.0)
    reference_code VARCHAR(100),             -- Mã giao dịch / Số FT của ngân hàng
    sender_account_number VARCHAR(100),
    receiver_account_number VARCHAR(100),
    unassigned_account_number VARCHAR(100),
    sender_bank_name VARCHAR(100),
    receiver_bank_name VARCHAR(100),
    unassigned_bank_name VARCHAR(100),
    transaction_type VARCHAR(100),
    transaction_message TEXT,
    transaction_status VARCHAR(50),
    source_type VARCHAR(20) NOT NULL CHECK (source_type IN ('EMAIL', 'CSV', 'PDF', 'TELEGRAM', 'MANUAL')),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- CHỈ MỤC TỐI ƯU TRUY VẤN CHO APACHE SUPERSET
CREATE INDEX IF NOT EXISTS idx_fact_date ON fact_transactions(date_id);
CREATE INDEX IF NOT EXISTS idx_fact_category ON fact_transactions(category_id);
CREATE INDEX IF NOT EXISTS idx_fact_account ON fact_transactions(account_id);
CREATE INDEX IF NOT EXISTS idx_fact_merchant ON fact_transactions(merchant_id);
CREATE INDEX IF NOT EXISTS idx_fact_direction ON fact_transactions(direction);
CREATE INDEX IF NOT EXISTS idx_fact_anomaly ON fact_transactions(is_anomaly) WHERE is_anomaly = TRUE;
CREATE INDEX IF NOT EXISTS idx_fact_ref_code ON fact_transactions(reference_code);
CREATE INDEX IF NOT EXISTS idx_fact_dedup ON fact_transactions(account_id, amount, date_id);

-- >>> SOURCE: schemas/03_dedup_and_logs.sql
-- ==========================================================
-- 03_dedup_and_logs.sql: Bảng quản lý khử trùng và nhật ký AI
-- Đề tài: Hệ thống Quản lý Tài chính Cá nhân Thông minh
-- Nhóm: nhom13-65httt
-- ==========================================================

-- 1. BẢNG NHẬT KÝ KHỬ TRÙNG LẶP (LOG_DEDUP)
CREATE TABLE IF NOT EXISTS log_dedup (
    log_id BIGSERIAL PRIMARY KEY,
    master_transaction_id BIGINT NOT NULL,   -- ID bản ghi chính được giữ lại
    duplicate_record_id BIGINT NOT NULL,     -- ID bản ghi bị phát hiện trùng và loại bỏ
    applied_rule VARCHAR(50) NOT NULL,       -- EXACT_REF_CODE, FUZZY_TIME_AMOUNT_NAME
    similarity_score NUMERIC(5, 4) DEFAULT 1.0, -- Điểm tương đồng Jaro-Winkler hoặc Levenshtein
    reason TEXT NOT NULL,                    -- Diễn giải chi tiết lý do gộp dữ liệu
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 2. BẢNG LƯU TRỮ DỰ BÁO DÒNG TIỀN TỪ MÔ HÌNH AI (AI_SPENDING_FORECAST)
CREATE TABLE IF NOT EXISTS ai_spending_forecast (
    forecast_id BIGSERIAL PRIMARY KEY,
    forecast_date DATE NOT NULL,             -- Ngày được dự báo
    category_id INT REFERENCES dim_category(category_id), -- Dự báo theo từng danh mục hoặc NULL (tổng thể)
    predicted_amount NUMERIC(15, 2) NOT NULL,-- Chi tiêu dự báo (dương)
    lower_bound NUMERIC(15, 2) NOT NULL,     -- Khoảng tin cậy cận dưới 95%
    upper_bound NUMERIC(15, 2) NOT NULL,     -- Khoảng tin cậy cận trên 95%
    model_version VARCHAR(50) DEFAULT 'Prophet_v1.0',
    run_date TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 3. BẢNG THEO DÕI TIẾN TRÌNH VẬN HÀNH PIPELINE (PIPELINE_EXECUTION_LOGS)
CREATE TABLE IF NOT EXISTS pipeline_execution_logs (
    log_id BIGSERIAL PRIMARY KEY,
    pipeline_name VARCHAR(100) NOT NULL,     -- Ingestion_Email, Ingestion_Statement, AI_Forecast...
    status VARCHAR(30) NOT NULL,             -- SUCCESS, FAILED, RUNNING
    records_processed INT DEFAULT 0,
    records_failed INT DEFAULT 0,
    duration_seconds NUMERIC(8, 2),
    error_message TEXT,
    started_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX IF NOT EXISTS idx_log_dedup_master ON log_dedup(master_transaction_id);
CREATE INDEX IF NOT EXISTS idx_forecast_date ON ai_spending_forecast(forecast_date);
CREATE INDEX IF NOT EXISTS idx_pipeline_name_status ON pipeline_execution_logs(pipeline_name, status);

-- >>> SOURCE: schemas/05_multi_user_and_chat.sql
-- ==========================================================
-- 05_multi_user_and_chat.sql: Mở rộng Đa người dùng, Đối tác nhận tiền & Chat AI
-- Đề tài: Hệ thống Quản lý Tài chính Cá nhân Thông minh
-- Nhóm: nhom13-65httt
-- ==========================================================

-- 1. BẢNG NGƯỜI DÙNG (USERS)
CREATE TABLE IF NOT EXISTS users (
    user_id SERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(150) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Tạo tài khoản Demo mặc định (user_id = 1, mật khẩu: Demo@123 - hash tự đồng bộ khi backend khởi động)
INSERT INTO users (user_id, email, password_hash, full_name, is_active)
VALUES (1, 'demo@finance.local', 'PENDING_INIT', 'Tài khoản Demo (Nhóm 13)', TRUE)
ON CONFLICT (email) DO NOTHING;

SELECT setval('users_user_id_seq', GREATEST((SELECT COALESCE(MAX(user_id), 1) FROM users), 1));

-- 2. BẢNG CẤU HÌNH NGUỒN DỮ LIỆU NGÂN HÀNG THEO TỪNG NGƯỜI DÙNG
CREATE TABLE IF NOT EXISTS user_data_sources (
    source_id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    source_type VARCHAR(50) NOT NULL CHECK (source_type IN ('CSV_UPLOAD', 'EMAIL_IMAP', 'TELEGRAM_OCR')),
    display_name VARCHAR(150) NOT NULL,
    config_encrypted TEXT,
    is_enabled BOOLEAN DEFAULT TRUE,
    last_sync_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, source_type)
);

-- 3. BẢNG LỊCH SỬ HỘI THOẠI CHAT AI GEMINI
CREATE TABLE IF NOT EXISTS chat_messages (
    message_id BIGSERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    session_id VARCHAR(100) NOT NULL DEFAULT 'default',
    role VARCHAR(20) NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    structured_data JSONB,
    tools_used JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 4. BỔ SUNG CỘT CÔ LẬP NGƯỜI DÙNG (user_id) & ĐỐI TÁC NHẬN TIỀN (counterparty_*)
ALTER TABLE fact_transactions
    ADD COLUMN IF NOT EXISTS user_id INT NOT NULL DEFAULT 1 REFERENCES users(user_id),
    ADD COLUMN IF NOT EXISTS counterparty_name VARCHAR(200),
    ADD COLUMN IF NOT EXISTS counterparty_account_mask VARCHAR(50),
    ADD COLUMN IF NOT EXISTS counterparty_bank VARCHAR(100);

ALTER TABLE dim_account
    ADD COLUMN IF NOT EXISTS user_id INT NOT NULL DEFAULT 1 REFERENCES users(user_id);

ALTER TABLE ai_spending_forecast
    ADD COLUMN IF NOT EXISTS user_id INT NOT NULL DEFAULT 1 REFERENCES users(user_id);

ALTER TABLE log_dedup
    ADD COLUMN IF NOT EXISTS user_id INT NOT NULL DEFAULT 1 REFERENCES users(user_id);

-- 5. CHỈ MỤC TỐI ƯU TRUY VẤN ĐA NGƯỜI DÙNG & TOP ĐỐI TÁC NHẬN TIỀN
CREATE INDEX IF NOT EXISTS idx_fact_user_date ON fact_transactions(user_id, date_id);
CREATE INDEX IF NOT EXISTS idx_fact_user_counterparty ON fact_transactions(user_id, counterparty_name);
CREATE INDEX IF NOT EXISTS idx_account_user ON dim_account(user_id);
CREATE INDEX IF NOT EXISTS idx_fact_user_account_amount_created
    ON fact_transactions(user_id, account_id, (ABS(amount)), created_at);
CREATE INDEX IF NOT EXISTS idx_forecast_user_date ON ai_spending_forecast(user_id, forecast_date);
CREATE INDEX IF NOT EXISTS idx_chat_user_created ON chat_messages(user_id, created_at DESC);

-- >>> SOURCE: schemas/04_semantic_views.sql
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

-- >>> SOURCE: seeds/01_seed_master_data.sql
-- ==========================================================
-- 01_seed_master_data.sql: Khởi tạo dữ liệu nền tảng (Master Data)
-- Đề tài: Hệ thống Quản lý Tài chính Cá nhân Thông minh
-- Nhóm: nhom13-65httt
-- ==========================================================

-- 1. NẠP DỮ LIỆU TÀI KHOẢN & VÍ ĐIỆN TỬ (DIM_ACCOUNT)
INSERT INTO dim_account (account_id, account_name, bank_name, account_number_mask, account_type, currency, is_active)
VALUES 
    (1, 'Vietcombank Digibank (Chính)', 'VCB', '****1234', 'BANK', 'VND', TRUE),
    (2, 'MB Bank Quân Đội (Lương)', 'MBBank', '****5678', 'BANK', 'VND', TRUE),
    (3, 'Ví Điện Tử MoMo', 'MoMo', '****9999', 'EWALLET', 'VND', TRUE),
    (4, 'Tiền mặt cá nhân', 'CASH', 'N/A', 'CASH', 'VND', TRUE)
ON CONFLICT (account_id) DO NOTHING;

-- Đồng bộ lại sequence của account_id
SELECT setval('dim_account_account_id_seq', (SELECT MAX(account_id) FROM dim_account));

-- 2. NẠP CÂY DANH MỤC THU / CHI VÀ HẠN MỨC NGÂN SÁCH (DIM_CATEGORY)
INSERT INTO dim_category (category_id, category_name, parent_category, category_type, monthly_budget, icon, is_active)
VALUES 
    -- Nhóm Thiết yếu (Needs)
    (1, 'Ăn uống & Cà phê', 'Thiết yếu', 'EXPENSE', 4000000, 'utensils', TRUE),
    (2, 'Tiền thuê nhà & Phòng trọ', 'Thiết yếu', 'EXPENSE', 3500000, 'home', TRUE),
    (3, 'Điện nước & Internet', 'Thiết yếu', 'EXPENSE', 800000, 'bolt', TRUE),
    (4, 'Xăng xe & Đi lại', 'Thiết yếu', 'EXPENSE', 600000, 'gas-pump', TRUE),
    (5, 'Chăm sóc sức khỏe & Y tế', 'Thiết yếu', 'EXPENSE', 500000, 'medkit', TRUE),

    -- Nhóm Linh hoạt (Wants)
    (6, 'Mua sắm & Đồ dùng', 'Linh hoạt', 'EXPENSE', 1500000, 'shopping-bag', TRUE),
    (7, 'Giải trí & Phim ảnh', 'Linh hoạt', 'EXPENSE', 800000, 'film', TRUE),
    (8, 'Gặp gỡ bạn bè & Tiệc tùng', 'Linh hoạt', 'EXPENSE', 1200000, 'beer', TRUE),
    (9, 'Du lịch & Nghỉ dưỡng', 'Linh hoạt', 'EXPENSE', 1000000, 'plane', TRUE),

    -- Nhóm Tiết kiệm & Đầu tư (Savings)
    (10, 'Quỹ tiết kiệm dự phòng', 'Tiết kiệm / Đầu tư', 'EXPENSE', 2000000, 'piggy-bank', TRUE),
    (11, 'Chứng khoán & Tích lũy', 'Tiết kiệm / Đầu tư', 'EXPENSE', 1500000, 'chart-line', TRUE),

    -- Nhóm Thu nhập (Income)
    (12, 'Lương cố định hàng tháng', 'Thu nhập', 'INCOME', 0, 'money-bill-wave', TRUE),
    (13, 'Thưởng & Thu nhập ngoài (Freelance)', 'Thu nhập', 'INCOME', 0, 'gift', TRUE),
    (14, 'Lãi tiền gửi & Cổ tức', 'Thu nhập', 'INCOME', 0, 'hand-holding-usd', TRUE),

    -- Chuyển tiền nội bộ (Loại trừ khi tính thu/chi thực tế)
    (15, 'Chuyển tiền nội bộ giữa các ví', 'Khác', 'EXPENSE', 0, 'exchange-alt', TRUE)
ON CONFLICT (category_id) DO NOTHING;

SELECT setval('dim_category_category_id_seq', (SELECT MAX(category_id) FROM dim_category));

-- 3. NẠP DANH SÁCH ĐƠN VỊ THỤ HƯỞNG PHỔ BIẾN (DIM_MERCHANT)
INSERT INTO dim_merchant (merchant_id, merchant_name, standard_name, default_category_id, website)
VALUES 
    (1, 'Shopee', 'CÔNG TY TNHH SHOPEE', 6, 'https://shopee.vn'),
    (2, 'Lazada', 'CÔNG TY TNHH RECESS', 6, 'https://lazada.vn'),
    (3, 'Grab', 'CÔNG TY TNHH GRAB (VIỆT NAM)', 4, 'https://grab.com'),
    (4, 'Highlands Coffee', 'CÔNG TY CỔ PHẦN DỊCH VỤ CÀ PHÊ CAO NGUYÊN', 1, 'https://highlandscoffee.com.vn'),
    (5, 'Phúc Long Coffee & Tea', 'CÔNG TY CỔ PHẦN PHÚC LONG HERITAGE', 1, 'https://phuclong.com.vn'),
    (6, 'WinMart / WinMart+', 'CÔNG TY CỔ PHẦN DỊCH VỤ THƯƠNG MẠI TỔNG HỢP WINCOMMERCE', 1, 'https://winmart.vn'),
    (7, 'CGV Cinemas', 'CÔNG TY TNHH CJ CGV VIỆT NAM', 7, 'https://cgv.vn'),
    (8, 'Chủ nhà trọ (Bác Hùng)', 'Thanh toán tiền nhà định kỳ', 2, NULL),
    (9, 'Điện lực EVN', 'TỔNG CÔNG TY ĐIỆN LỰC TP HÀ NỘI', 3, 'https://evn.com.vn'),
    (10, 'Công ty Công nghệ Alpha (Nhà tuyển dụng)', 'CÔNG TY CỔ PHẦN CÔNG NGHỆ ALPHA (Trả lương)', 12, NULL)
ON CONFLICT (merchant_id) DO NOTHING;

SELECT setval('dim_merchant_merchant_id_seq', (SELECT MAX(merchant_id) FROM dim_merchant));

-- 4. TỰ ĐỘNG SINH TOÀN BỘ 8.760 GIỜ TRONG NĂM 2026 CHO BẢNG DIM_DATE
INSERT INTO dim_date (date_id, full_date, year, quarter, month, day, hour, day_of_week, day_name, is_weekend)
SELECT 
    (TO_CHAR(d, 'YYYYMMDD') || LPAD(EXTRACT(HOUR FROM d)::TEXT, 2, '0'))::INT AS date_id,
    d::DATE AS full_date,
    EXTRACT(YEAR FROM d)::INT AS year,
    EXTRACT(QUARTER FROM d)::INT AS quarter,
    EXTRACT(MONTH FROM d)::INT AS month,
    EXTRACT(DAY FROM d)::INT AS day,
    EXTRACT(HOUR FROM d)::INT AS hour,
    -- PostgreSQL: Sunday is 0 or 7, map 1: Sunday -> 7: Saturday
    EXTRACT(DOW FROM d)::INT + 1 AS day_of_week,
    CASE EXTRACT(DOW FROM d)::INT
        WHEN 0 THEN 'Chủ Nhật'
        WHEN 1 THEN 'Thứ Hai'
        WHEN 2 THEN 'Thứ Ba'
        WHEN 3 THEN 'Thứ Tư'
        WHEN 4 THEN 'Thứ Năm'
        WHEN 5 THEN 'Thứ Sáu'
        WHEN 6 THEN 'Thứ Bảy'
    END AS day_name,
    CASE WHEN EXTRACT(DOW FROM d)::INT IN (0, 6) THEN TRUE ELSE FALSE END AS is_weekend
FROM generate_series('2026-01-01 00:00:00'::TIMESTAMP, '2026-12-31 23:00:00'::TIMESTAMP, '1 hour'::INTERVAL) AS d
ON CONFLICT (date_id) DO NOTHING;

-- >>> SOURCE: mock_data/mock_transactions.sql
-- File nạp dữ liệu giao dịch mẫu (mock data)
-- Tự động sinh bởi generate_mock_data.py

INSERT INTO fact_transactions (
    transaction_id, date_id, category_id, account_id, merchant_id, amount, direction,
    raw_description, clean_description, is_internal_transfer, is_anomaly, anomaly_score,
    reference_code, source_type, created_at
) VALUES
(1, 2026010112, 1, 2, 4, -39000.0, 'EXPENSE', 'MBVCB.MBBank39958838.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1137, 'MBBank39958838', 'TELEGRAM', '2026-01-01 12:44:00+07'),
(2, 2026010120, 1, 4, 5, -47000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long CASH14265799', 'Trà sữa Phúc Long', False, False, 0.0426, 'CASH14265799', 'EMAIL', '2026-01-01 20:48:00+07'),
(3, 2026010219, 2, 1, 8, -3500000.0, 'EXPENSE', 'MBVCB.VCB13561597.Nguyen Van A chuyen tien nha thang 01', 'Thanh toán tiền thuê nhà tháng 01/2026', False, False, 0.0, 'VCB13561597', 'CSV', '2026-01-02 19:20:00+07'),
(4, 2026010221, 5, 4, NULL, -168000.0, 'EXPENSE', 'Mua vitamin C thuoc cam CASH39587039', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1162, 'CASH39587039', 'EMAIL', '2026-01-02 21:20:00+07'),
(5, 2026010215, 5, 3, NULL, -91000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc MoMo47295260', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0243, 'MoMo47295260', 'CSV', '2026-01-02 15:34:00+07'),
(6, 2026010320, 4, 3, 3, -76000.0, 'EXPENSE', 'GrabBike di lam sang MoMo15831819', 'GrabBike di chuyển', False, False, 0.0275, 'MoMo15831819', 'TELEGRAM', '2026-01-03 20:34:00+07'),
(7, 2026010421, 1, 3, NULL, -53000.0, 'EXPENSE', 'MOMO.Thanh toan an toi MoMo87490893', 'Ăn tối', False, False, 0.0164, 'MoMo87490893', 'EMAIL', '2026-01-04 21:24:00+07'),
(8, 2026010509, 12, 2, 10, 22000000.0, 'INCOME', 'CTY CP CONG NGHE ALPHA TRA LUONG THANG 01.MB48840994', 'Nhận lương tháng 01/2026 từ Công ty Alpha', False, False, 0.0, 'MB48840994', 'EMAIL', '2026-01-05 09:15:00+07'),
(9, 2026010610, 10, 2, NULL, -2500000.0, 'EXPENSE', 'MB.MB20709497.Trich gui tiet kiem online ky han 6 thang', 'Trích gửi tiết kiệm online định kỳ', False, False, 0.0, 'MB20709497', 'EMAIL', '2026-01-06 10:00:00+07'),
(10, 2026010515, 1, 3, 5, -87000.0, 'EXPENSE', 'Tra sua Phuc Long MoMo70855700', 'Trà sữa Phúc Long', False, False, 0.0618, 'MoMo70855700', 'EMAIL', '2026-01-05 15:23:00+07'),
(11, 2026010512, 8, 1, NULL, -583000.0, 'EXPENSE', 'MBVCB.VCB91756179.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1121, 'VCB91756179', 'TELEGRAM', '2026-01-05 12:20:00+07'),
(12, 2026010515, 6, 3, 1, -842000.0, 'EXPENSE', 'MOMO SHOPEE MoMo95899313', 'Mua sắm online Shopee', False, False, 0.1058, 'MoMo95899313', 'EMAIL', '2026-01-05 15:59:00+07'),
(13, 2026010607, 1, 3, NULL, -44000.0, 'EXPENSE', 'MB.MoMo63843426.Tien an trua com van phong', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1378, 'MoMo63843426', 'EMAIL', '2026-01-06 07:46:00+07'),
(14, 2026010613, 5, 2, NULL, -181000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MBBank97971488', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0742, 'MBBank97971488', 'TELEGRAM', '2026-01-06 13:26:00+07'),
(15, 2026010714, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB28740864.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB28740864', 'EMAIL', '2026-01-07 14:00:00+07'),
(16, 2026010719, 6, 3, 2, -649000.0, 'EXPENSE', 'Lazada don hang gia dung MoMo88461803', 'Mua sắm online Lazada', False, False, 0.0407, 'MoMo88461803', 'CSV', '2026-01-07 19:18:00+07'),
(17, 2026010807, 1, 1, 5, -86000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long VCB30514014', 'Trà sữa Phúc Long', False, False, 0.0691, 'VCB30514014', 'TELEGRAM', '2026-01-08 07:14:00+07'),
(18, 2026010815, 4, 4, NULL, -83000.0, 'EXPENSE', 'Do xang Petrolimex CASH81016525', 'Đổ xăng xe máy', False, False, 0.1109, 'CASH81016525', 'TELEGRAM', '2026-01-08 15:53:00+07'),
(19, 2026010921, 1, 3, NULL, -59000.0, 'EXPENSE', 'Com rang buoi toi MoMo24972279', 'Ăn tối', False, False, 0.0735, 'MoMo24972279', 'EMAIL', '2026-01-09 21:56:00+07'),
(20, 2026010912, 5, 2, NULL, -78000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MBBank78139880', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0811, 'MBBank78139880', 'TELEGRAM', '2026-01-09 12:22:00+07'),
(21, 2026010913, 1, 2, 6, -80000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.0784, 'MBBank82394227', 'CSV', '2026-01-09 13:17:00+07'),
(22, 2026011011, 1, 1, NULL, -77000.0, 'EXPENSE', 'An toi pho bo VCB42329237', 'Ăn tối', False, False, 0.1125, 'VCB42329237', 'EMAIL', '2026-01-10 11:14:00+07'),
(23, 2026011009, 6, 2, 2, -698000.0, 'EXPENSE', 'LAZADA VIETNAM MBBank98550256', 'Mua sắm online Lazada', False, False, 0.0839, 'MBBank98550256', 'CSV', '2026-01-10 09:48:00+07'),
(24, 2026011011, 4, 2, NULL, -102000.0, 'EXPENSE', 'Tien do xang xe may MBBank51837852', 'Đổ xăng xe máy', False, False, 0.1359, 'MBBank51837852', 'CSV', '2026-01-10 11:38:00+07'),
(25, 2026011108, 1, 3, NULL, -54000.0, 'EXPENSE', 'Bun cha trua MoMo12823170', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0924, 'MoMo12823170', 'EMAIL', '2026-01-11 08:10:00+07'),
(26, 2026011211, 3, 3, 9, -650000.0, 'EXPENSE', 'MOMO-HOADON-EVN.MOMO19528530.Tien dien thang 01', 'Hóa đơn tiền điện EVN tháng 01', False, False, 0.0, 'MOMO19528530', 'EMAIL', '2026-01-12 11:10:00+07'),
(27, 2026011213, 1, 1, 4, -46000.0, 'EXPENSE', 'HIGHLANDS COFFEE DIGIBANK', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.078, 'VCB79008866', 'TELEGRAM', '2026-01-12 13:44:00+07'),
(28, 2026011320, 7, 4, 7, -234000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan CASH42614537', 'Vé xem phim CGV', False, False, 0.0232, 'CASH42614537', 'EMAIL', '2026-01-13 20:52:00+07'),
(29, 2026011415, 4, 4, NULL, -63000.0, 'EXPENSE', 'Do xang Petrolimex CASH17270733', 'Đổ xăng xe máy', False, False, 0.1119, 'CASH17270733', 'CSV', '2026-01-14 15:16:00+07'),
(30, 2026011411, 1, 2, NULL, -50000.0, 'EXPENSE', 'MB.MBBank81979055.Tien an trua com van phong', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0357, 'MBBank81979055', 'CSV', '2026-01-14 11:39:00+07'),
(31, 2026011517, 1, 1, 5, -88000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long VCB16789850', 'Trà sữa Phúc Long', False, False, 0.1397, 'VCB16789850', 'EMAIL', '2026-01-15 17:25:00+07'),
(32, 2026011617, 6, 2, 1, -181000.0, 'EXPENSE', 'SHOPEEPAY.MBBank63826716.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.0103, 'MBBank63826716', 'CSV', '2026-01-16 17:34:00+07'),
(33, 2026011712, 6, 4, 1, -814000.0, 'EXPENSE', 'MOMO SHOPEE CASH84593961', 'Mua sắm online Shopee', False, False, 0.0317, 'CASH84593961', 'CSV', '2026-01-17 12:28:00+07'),
(34, 2026011820, 1, 1, 4, -34000.0, 'EXPENSE', 'MBVCB.VCB52091325.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0768, 'VCB52091325', 'TELEGRAM', '2026-01-18 20:43:00+07'),
(35, 2026011908, 6, 2, 2, -824000.0, 'EXPENSE', 'LAZADA VIETNAM MBBank19196777', 'Mua sắm online Lazada', False, False, 0.1307, 'MBBank19196777', 'TELEGRAM', '2026-01-19 08:35:00+07'),
(36, 2026012011, 7, 1, 7, -131000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan VCB93131979', 'Vé xem phim CGV', False, False, 0.0917, 'VCB93131979', 'TELEGRAM', '2026-01-20 11:43:00+07'),
(37, 2026012114, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB52462441.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB52462441', 'EMAIL', '2026-01-21 14:00:00+07'),
(38, 2026012121, 1, 3, NULL, -44000.0, 'EXPENSE', 'An trua dong nghiep MoMo42035886', 'Cơm trưa văn phòng / Bún chả', False, False, 0.104, 'MoMo42035886', 'EMAIL', '2026-01-21 21:29:00+07'),
(39, 2026012113, 6, 1, 1, -601000.0, 'EXPENSE', 'MOMO SHOPEE VCB11250299', 'Mua sắm online Shopee', False, False, 0.1495, 'VCB11250299', 'TELEGRAM', '2026-01-21 13:14:00+07'),
(40, 2026012111, 6, 3, 2, -566000.0, 'EXPENSE', 'LAZADA VIETNAM MoMo27778019', 'Mua sắm online Lazada', False, False, 0.0617, 'MoMo27778019', 'EMAIL', '2026-01-21 11:20:00+07'),
(41, 2026012212, 6, 1, 2, -782000.0, 'EXPENSE', 'Lazada don hang gia dung VCB99639081', 'Mua sắm online Lazada', False, False, 0.0245, 'VCB99639081', 'TELEGRAM', '2026-01-22 12:18:00+07'),
(42, 2026012208, 1, 1, NULL, -50000.0, 'EXPENSE', 'Com rang buoi toi VCB84252420', 'Ăn tối', False, False, 0.0947, 'VCB84252420', 'CSV', '2026-01-22 08:55:00+07'),
(43, 2026012321, 8, 3, NULL, -506000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0229, 'MoMo77834855', 'EMAIL', '2026-01-23 21:37:00+07'),
(44, 2026012307, 1, 1, NULL, -91000.0, 'EXPENSE', 'An toi pho bo VCB54769200', 'Ăn tối', False, False, 0.1472, 'VCB54769200', 'TELEGRAM', '2026-01-23 07:20:00+07'),
(45, 2026012415, 6, 1, 2, -279000.0, 'EXPENSE', 'LAZADA VIETNAM VCB25015458', 'Mua sắm online Lazada', False, False, 0.015, 'VCB25015458', 'TELEGRAM', '2026-01-24 15:33:00+07'),
(46, 2026012419, 7, 2, 7, -143000.0, 'EXPENSE', 'CGV CINEMAS.MBBank67684996.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0611, 'MBBank67684996', 'CSV', '2026-01-24 19:12:00+07'),
(47, 2026012521, 1, 2, NULL, -38000.0, 'EXPENSE', 'An trua dong nghiep MBBank99514287', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1338, 'MBBank99514287', 'TELEGRAM', '2026-01-25 21:36:00+07'),
(48, 2026012509, 7, 2, 7, -156000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan MBBank31810617', 'Vé xem phim CGV', False, False, 0.0351, 'MBBank31810617', 'EMAIL', '2026-01-25 09:31:00+07'),
(49, 2026012521, 4, 2, NULL, -71000.0, 'EXPENSE', 'Do xang Petrolimex MBBank45810056', 'Đổ xăng xe máy', False, False, 0.1321, 'MBBank45810056', 'CSV', '2026-01-25 21:40:00+07'),
(50, 2026012613, 6, 3, 1, -354000.0, 'EXPENSE', 'SHOPEEPAY.MoMo40547349.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.037, 'MoMo40547349', 'TELEGRAM', '2026-01-26 13:31:00+07'),
(51, 2026012712, 1, 3, 5, -78000.0, 'EXPENSE', 'Tra sua Phuc Long MoMo96098221', 'Trà sữa Phúc Long', False, False, 0.1474, 'MoMo96098221', 'TELEGRAM', '2026-01-27 12:44:00+07'),
(52, 2026012808, 1, 3, 4, -68000.0, 'EXPENSE', 'HIGHLANDS COFFEE DIGIBANK', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0252, 'MoMo33966966', 'EMAIL', '2026-01-28 08:37:00+07'),
(53, 2026012813, 4, 4, 3, -62000.0, 'EXPENSE', 'GRAB* VIETNAM CASH91363974', 'GrabBike di chuyển', False, False, 0.1359, 'CASH91363974', 'CSV', '2026-01-28 13:22:00+07'),
(54, 2026012915, 5, 1, NULL, -191000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc VCB79782527', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0704, 'VCB79782527', 'CSV', '2026-01-29 15:52:00+07'),
(55, 2026013013, 7, 1, 7, -243000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan VCB50308572', 'Vé xem phim CGV', False, False, 0.0672, 'VCB50308572', 'TELEGRAM', '2026-01-30 13:35:00+07'),
(56, 2026013012, 5, 2, NULL, -160000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MBBank35748341', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1147, 'MBBank35748341', 'TELEGRAM', '2026-01-30 12:21:00+07'),
(57, 2026013020, 7, 3, 7, -254000.0, 'EXPENSE', 'CGV CINEMAS.MoMo64502486.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0502, 'MoMo64502486', 'CSV', '2026-01-30 20:37:00+07'),
(58, 2026013121, 7, 3, 7, -226000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan MoMo72409658', 'Vé xem phim CGV', False, False, 0.0399, 'MoMo72409658', 'TELEGRAM', '2026-01-31 21:40:00+07'),
(59, 2026013109, 5, 1, NULL, -185000.0, 'EXPENSE', 'Mua vitamin C thuoc cam VCB48089166', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1246, 'VCB48089166', 'EMAIL', '2026-01-31 09:58:00+07'),
(60, 2026020111, 1, 2, NULL, -42000.0, 'EXPENSE', 'An toi pho bo MBBank29777514', 'Ăn tối', False, False, 0.1478, 'MBBank29777514', 'EMAIL', '2026-02-01 11:49:00+07'),
(61, 2026020219, 2, 1, 8, -3500000.0, 'EXPENSE', 'MBVCB.VCB19774839.Nguyen Van A chuyen tien nha thang 02', 'Thanh toán tiền thuê nhà tháng 02/2026', False, False, 0.0, 'VCB19774839', 'CSV', '2026-02-02 19:20:00+07'),
(62, 2026020220, 8, 2, NULL, -509000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0307, 'MBBank61536717', 'EMAIL', '2026-02-02 20:54:00+07'),
(63, 2026020208, 1, 4, 4, -42000.0, 'EXPENSE', 'Phuc Long tra sua CASH39372360', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.088, 'CASH39372360', 'EMAIL', '2026-02-02 08:17:00+07'),
(64, 2026020321, 6, 3, 1, -762000.0, 'EXPENSE', 'MOMO SHOPEE MoMo69401199', 'Mua sắm online Shopee', False, False, 0.0697, 'MoMo69401199', 'TELEGRAM', '2026-02-03 21:45:00+07'),
(65, 2026020309, 6, 4, 1, -392000.0, 'EXPENSE', 'SHOPEEPAY.CASH70407340.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.0488, 'CASH70407340', 'TELEGRAM', '2026-02-03 09:59:00+07'),
(66, 2026020411, 8, 3, NULL, -291000.0, 'EXPENSE', 'Uong bia giao luu MoMo69038700', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0428, 'MoMo69038700', 'CSV', '2026-02-04 11:31:00+07'),
(67, 2026020419, 4, 1, 3, -38000.0, 'EXPENSE', 'GRAB* VIETNAM VCB28572252', 'GrabBike di chuyển', False, False, 0.1072, 'VCB28572252', 'CSV', '2026-02-04 19:55:00+07'),
(68, 2026020509, 12, 2, 10, 22000000.0, 'INCOME', 'CTY CP CONG NGHE ALPHA TRA LUONG THANG 02.MB38716269', 'Nhận lương tháng 02/2026 từ Công ty Alpha', False, False, 0.0, 'MB38716269', 'EMAIL', '2026-02-05 09:15:00+07'),
(69, 2026020610, 10, 2, NULL, -2500000.0, 'EXPENSE', 'MB.MB18620650.Trich gui tiet kiem online ky han 6 thang', 'Trích gửi tiết kiệm online định kỳ', False, False, 0.0, 'MB18620650', 'EMAIL', '2026-02-06 10:00:00+07'),
(70, 2026020519, 4, 4, 3, -32000.0, 'EXPENSE', 'GRAB* VIETNAM CASH65804273', 'GrabBike di chuyển', False, False, 0.0645, 'CASH65804273', 'CSV', '2026-02-05 19:59:00+07'),
(71, 2026020507, 7, 4, 7, -112000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan CASH74019136', 'Vé xem phim CGV', False, False, 0.1155, 'CASH74019136', 'CSV', '2026-02-05 07:36:00+07'),
(72, 2026020619, 5, 2, NULL, -108000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MBBank75529051', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.078, 'MBBank75529051', 'CSV', '2026-02-06 19:34:00+07'),
(73, 2026020621, 4, 4, 3, -83000.0, 'EXPENSE', 'GrabBike di lam sang CASH32151928', 'GrabBike di chuyển', False, False, 0.1473, 'CASH32151928', 'EMAIL', '2026-02-06 21:44:00+07'),
(74, 2026020714, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB13619375.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB13619375', 'EMAIL', '2026-02-07 14:00:00+07'),
(75, 2026020720, 7, 1, 7, -222000.0, 'EXPENSE', 'CGV CINEMAS.VCB21267237.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0354, 'VCB21267237', 'CSV', '2026-02-07 20:26:00+07'),
(76, 2026020713, 4, 2, NULL, -93000.0, 'EXPENSE', 'Tien do xang xe may MBBank71028710', 'Đổ xăng xe máy', False, False, 0.049, 'MBBank71028710', 'CSV', '2026-02-07 13:36:00+07'),
(77, 2026020708, 1, 4, NULL, -89000.0, 'EXPENSE', 'MOMO.Thanh toan an toi CASH12601580', 'Ăn tối', False, False, 0.15, 'CASH12601580', 'EMAIL', '2026-02-07 08:32:00+07'),
(78, 2026020821, 1, 1, 5, -107000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long VCB14164775', 'Trà sữa Phúc Long', False, False, 0.1275, 'VCB14164775', 'EMAIL', '2026-02-08 21:49:00+07'),
(79, 2026020917, 1, 1, 6, -194000.0, 'EXPENSE', 'Momo thanh toan WinMart+ VCB85694715', 'Đi chợ / Siêu thị WinMart', False, False, 0.0459, 'VCB85694715', 'TELEGRAM', '2026-02-09 17:33:00+07'),
(80, 2026021008, 7, 2, 7, -138000.0, 'EXPENSE', 'CGV CINEMAS.MBBank51746937.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0906, 'MBBank51746937', 'CSV', '2026-02-10 08:34:00+07'),
(81, 2026021111, 5, 1, NULL, -231000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc VCB89470029', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1076, 'VCB89470029', 'EMAIL', '2026-02-11 11:29:00+07'),
(82, 2026021120, 8, 1, NULL, -660000.0, 'EXPENSE', 'MBVCB.VCB85958181.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0846, 'VCB85958181', 'CSV', '2026-02-11 20:52:00+07'),
(83, 2026021211, 3, 3, 9, -650000.0, 'EXPENSE', 'MOMO-HOADON-EVN.MOMO59737181.Tien dien thang 02', 'Hóa đơn tiền điện EVN tháng 02', False, False, 0.0, 'MOMO59737181', 'EMAIL', '2026-02-12 11:10:00+07'),
(84, 2026021207, 4, 4, 3, -35000.0, 'EXPENSE', 'GrabBike di lam sang CASH75793759', 'GrabBike di chuyển', False, False, 0.099, 'CASH75793759', 'CSV', '2026-02-12 07:39:00+07'),
(85, 2026021209, 5, 4, NULL, -242000.0, 'EXPENSE', 'Mua vitamin C thuoc cam CASH33640702', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1231, 'CASH33640702', 'TELEGRAM', '2026-02-12 09:44:00+07'),
(86, 2026021315, 6, 3, 1, -377000.0, 'EXPENSE', 'SHOPEEPAY.MoMo53258988.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.1334, 'MoMo53258988', 'CSV', '2026-02-13 15:25:00+07'),
(87, 2026021320, 6, 4, 1, -150000.0, 'EXPENSE', 'Shopee thanh toan do gia dung CASH55150390', 'Mua sắm online Shopee', False, False, 0.0355, 'CASH55150390', 'CSV', '2026-02-13 20:23:00+07'),
(88, 2026021413, 1, 3, NULL, -86000.0, 'EXPENSE', 'Com rang buoi toi MoMo90014570', 'Ăn tối', False, False, 0.0114, 'MoMo90014570', 'TELEGRAM', '2026-02-14 13:22:00+07'),
(89, 2026021411, 1, 4, 5, -81000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long CASH75575808', 'Trà sữa Phúc Long', False, False, 0.0767, 'CASH75575808', 'TELEGRAM', '2026-02-14 11:55:00+07'),
(90, 2026021508, 1, 3, 4, -57000.0, 'EXPENSE', 'VCB.Cafe sang voi ban MoMo39742165', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.103, 'MoMo39742165', 'CSV', '2026-02-15 08:33:00+07'),
(91, 2026021519, 6, 3, 1, -697000.0, 'EXPENSE', 'Shopee thanh toan do gia dung MoMo67110154', 'Mua sắm online Shopee', False, False, 0.1084, 'MoMo67110154', 'CSV', '2026-02-15 19:27:00+07'),
(92, 2026021608, 1, 2, NULL, -39000.0, 'EXPENSE', 'Bun cha trua MBBank52352128', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1431, 'MBBank52352128', 'TELEGRAM', '2026-02-16 08:54:00+07'),
(93, 2026021611, 1, 2, 6, -225000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.1467, 'MBBank74988034', 'TELEGRAM', '2026-02-16 11:43:00+07'),
(94, 2026021711, 1, 3, 5, -69000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long MoMo40532273', 'Trà sữa Phúc Long', False, False, 0.012, 'MoMo40532273', 'CSV', '2026-02-17 11:44:00+07'),
(95, 2026021712, 1, 1, 6, -233000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.0993, 'VCB17318358', 'EMAIL', '2026-02-17 12:58:00+07'),
(96, 2026021815, 13, 1, NULL, 3500000.0, 'INCOME', 'VCB.VCB75884623.Thanh toan du an freelance website', 'Thu nhập làm thêm dự án Freelance', False, False, 0.0, 'VCB75884623', 'EMAIL', '2026-02-18 15:30:00+07'),
(97, 2026021812, 7, 4, 7, -225000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan CASH74251933', 'Vé xem phim CGV', False, False, 0.1452, 'CASH74251933', 'EMAIL', '2026-02-18 12:26:00+07'),
(98, 2026021808, 6, 1, 1, -636000.0, 'EXPENSE', 'SHOPEEPAY.VCB63782042.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.0981, 'VCB63782042', 'TELEGRAM', '2026-02-18 08:13:00+07'),
(99, 2026021809, 1, 3, 6, -210000.0, 'EXPENSE', 'WINMART.MoMo21432787.Sieu thi mua do an', 'Đi chợ / Siêu thị WinMart', False, False, 0.117, 'MoMo21432787', 'TELEGRAM', '2026-02-18 09:48:00+07'),
(100, 2026021911, 7, 4, 7, -226000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan CASH70467027', 'Vé xem phim CGV', False, False, 0.1486, 'CASH70467027', 'TELEGRAM', '2026-02-19 11:29:00+07'),
(101, 2026021920, 7, 1, 7, -136000.0, 'EXPENSE', 'CGV CINEMAS.VCB91823275.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0395, 'VCB91823275', 'TELEGRAM', '2026-02-19 20:52:00+07'),
(102, 2026022009, 1, 1, NULL, -35000.0, 'EXPENSE', 'An trua dong nghiep VCB31009452', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1065, 'VCB31009452', 'CSV', '2026-02-20 09:40:00+07'),
(103, 2026022114, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB49092160.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB49092160', 'EMAIL', '2026-02-21 14:00:00+07'),
(104, 2026022112, 1, 4, NULL, -85000.0, 'EXPENSE', 'An toi pho bo CASH19553585', 'Ăn tối', False, False, 0.1203, 'CASH19553585', 'CSV', '2026-02-21 12:50:00+07'),
(105, 2026022215, 1, 1, NULL, -42000.0, 'EXPENSE', 'Bun cha trua VCB83089925', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1372, 'VCB83089925', 'EMAIL', '2026-02-22 15:19:00+07'),
(106, 2026022207, 1, 2, 5, -84000.0, 'EXPENSE', 'Tra sua Phuc Long MBBank51286958', 'Trà sữa Phúc Long', False, False, 0.0274, 'MBBank51286958', 'CSV', '2026-02-22 07:54:00+07'),
(107, 2026022312, 4, 4, NULL, -61000.0, 'EXPENSE', 'Do xang Petrolimex CASH68755000', 'Đổ xăng xe máy', False, False, 0.1128, 'CASH68755000', 'CSV', '2026-02-23 12:48:00+07'),
(108, 2026022307, 1, 1, NULL, -84000.0, 'EXPENSE', 'MOMO.Thanh toan an toi VCB40725714', 'Ăn tối', False, False, 0.1431, 'VCB40725714', 'TELEGRAM', '2026-02-23 07:58:00+07'),
(109, 2026022420, 1, 1, NULL, -71000.0, 'EXPENSE', 'MOMO.Thanh toan an toi VCB33513701', 'Ăn tối', False, False, 0.0719, 'VCB33513701', 'TELEGRAM', '2026-02-24 20:27:00+07'),
(110, 2026022420, 1, 4, 6, -338000.0, 'EXPENSE', 'WINMART.CASH95199362.Sieu thi mua do an', 'Đi chợ / Siêu thị WinMart', False, False, 0.0587, 'CASH95199362', 'CSV', '2026-02-24 20:31:00+07'),
(111, 2026022509, 1, 3, 5, -90000.0, 'EXPENSE', 'Tra sua Phuc Long MoMo65250068', 'Trà sữa Phúc Long', False, False, 0.1028, 'MoMo65250068', 'CSV', '2026-02-25 09:35:00+07'),
(112, 2026022507, 6, 4, 2, -530000.0, 'EXPENSE', 'Lazada don hang gia dung CASH21819185', 'Mua sắm online Lazada', False, False, 0.0262, 'CASH21819185', 'CSV', '2026-02-25 07:59:00+07'),
(113, 2026022607, 6, 4, 2, -257000.0, 'EXPENSE', 'LAZADA VIETNAM CASH65465150', 'Mua sắm online Lazada', False, False, 0.0606, 'CASH65465150', 'TELEGRAM', '2026-02-26 07:58:00+07'),
(114, 2026022621, 6, 4, 1, -333000.0, 'EXPENSE', 'Shopee thanh toan do gia dung CASH16927215', 'Mua sắm online Shopee', False, False, 0.0283, 'CASH16927215', 'TELEGRAM', '2026-02-26 21:28:00+07'),
(115, 2026022717, 5, 1, NULL, -215000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc VCB13874790', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0322, 'VCB13874790', 'TELEGRAM', '2026-02-27 17:45:00+07'),
(116, 2026022719, 1, 4, 4, -45000.0, 'EXPENSE', 'MBVCB.CASH22510327.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1426, 'CASH22510327', 'CSV', '2026-02-27 19:51:00+07'),
(117, 2026022812, 6, 3, 1, -626000.0, 'EXPENSE', 'Shopee thanh toan do gia dung MoMo65766169', 'Mua sắm online Shopee', False, False, 0.074, 'MoMo65766169', 'EMAIL', '2026-02-28 12:19:00+07'),
(118, 2026022811, 4, 2, NULL, -86000.0, 'EXPENSE', 'Tien do xang xe may MBBank19369750', 'Đổ xăng xe máy', False, False, 0.1408, 'MBBank19369750', 'CSV', '2026-02-28 11:42:00+07'),
(119, 2026022807, 1, 3, NULL, -95000.0, 'EXPENSE', 'MOMO.Thanh toan an toi MoMo50071487', 'Ăn tối', False, False, 0.1498, 'MoMo50071487', 'TELEGRAM', '2026-02-28 07:41:00+07'),
(120, 2026030119, 6, 4, 1, -469000.0, 'EXPENSE', 'MOMO SHOPEE CASH56321751', 'Mua sắm online Shopee', False, False, 0.0628, 'CASH56321751', 'TELEGRAM', '2026-03-01 19:30:00+07'),
(121, 2026030111, 1, 4, NULL, -63000.0, 'EXPENSE', 'An trua dong nghiep CASH41348220', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0545, 'CASH41348220', 'EMAIL', '2026-03-01 11:40:00+07'),
(122, 2026030115, 5, 4, NULL, -221000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc CASH99078806', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1451, 'CASH99078806', 'CSV', '2026-03-01 15:18:00+07'),
(123, 2026030219, 2, 1, 8, -3500000.0, 'EXPENSE', 'MBVCB.VCB77416376.Nguyen Van A chuyen tien nha thang 03', 'Thanh toán tiền thuê nhà tháng 03/2026', False, False, 0.0, 'VCB77416376', 'CSV', '2026-03-02 19:20:00+07'),
(124, 2026030208, 4, 4, 3, -62000.0, 'EXPENSE', 'GrabBike di lam sang CASH23383077', 'GrabBike di chuyển', False, False, 0.1111, 'CASH23383077', 'EMAIL', '2026-03-02 08:36:00+07'),
(125, 2026030209, 8, 1, NULL, -660000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0973, 'VCB73013961', 'CSV', '2026-03-02 09:35:00+07'),
(126, 2026030208, 8, 3, NULL, -449000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1106, 'MoMo81621574', 'TELEGRAM', '2026-03-02 08:58:00+07'),
(127, 2026030307, 6, 1, 2, -862000.0, 'EXPENSE', 'Lazada don hang gia dung VCB41510328', 'Mua sắm online Lazada', False, False, 0.1145, 'VCB41510328', 'EMAIL', '2026-03-03 07:37:00+07'),
(128, 2026030321, 1, 1, 5, -56000.0, 'EXPENSE', 'Tra sua Phuc Long VCB69549527', 'Trà sữa Phúc Long', False, False, 0.0164, 'VCB69549527', 'EMAIL', '2026-03-03 21:13:00+07'),
(129, 2026030415, 4, 2, 3, -63000.0, 'EXPENSE', 'GrabBike di lam sang MBBank42775624', 'GrabBike di chuyển', False, False, 0.1055, 'MBBank42775624', 'TELEGRAM', '2026-03-04 15:21:00+07'),
(130, 2026030509, 12, 2, 10, 22000000.0, 'INCOME', 'CTY CP CONG NGHE ALPHA TRA LUONG THANG 03.MB32814819', 'Nhận lương tháng 03/2026 từ Công ty Alpha', False, False, 0.0, 'MB32814819', 'EMAIL', '2026-03-05 09:15:00+07'),
(131, 2026030610, 10, 2, NULL, -2500000.0, 'EXPENSE', 'MB.MB33497411.Trich gui tiet kiem online ky han 6 thang', 'Trích gửi tiết kiệm online định kỳ', False, False, 0.0, 'MB33497411', 'EMAIL', '2026-03-06 10:00:00+07'),
(132, 2026030520, 4, 2, NULL, -69000.0, 'EXPENSE', 'Do xang Petrolimex MBBank76795767', 'Đổ xăng xe máy', False, False, 0.0993, 'MBBank76795767', 'CSV', '2026-03-05 20:39:00+07'),
(133, 2026030617, 1, 3, 4, -40000.0, 'EXPENSE', 'MBVCB.MoMo83363160.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1423, 'MoMo83363160', 'CSV', '2026-03-06 17:47:00+07'),
(134, 2026030714, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB50151803.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB50151803', 'EMAIL', '2026-03-07 14:00:00+07'),
(135, 2026030712, 4, 4, NULL, -76000.0, 'EXPENSE', 'Tien do xang xe may CASH50550084', 'Đổ xăng xe máy', False, False, 0.0249, 'CASH50550084', 'CSV', '2026-03-07 12:34:00+07'),
(136, 2026030713, 7, 3, 7, -116000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan MoMo49625201', 'Vé xem phim CGV', False, False, 0.0111, 'MoMo49625201', 'CSV', '2026-03-07 13:53:00+07'),
(137, 2026030820, 1, 4, 4, -45000.0, 'EXPENSE', 'HIGHLANDS COFFEE DIGIBANK', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0991, 'CASH48412328', 'EMAIL', '2026-03-08 20:49:00+07'),
(138, 2026030821, 1, 2, NULL, -46000.0, 'EXPENSE', 'MOMO.Thanh toan an toi MBBank94322033', 'Ăn tối', False, False, 0.0155, 'MBBank94322033', 'TELEGRAM', '2026-03-08 21:38:00+07'),
(139, 2026030909, 4, 1, 3, -49000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE VCB49609054', 'GrabBike di chuyển', False, False, 0.0346, 'VCB49609054', 'CSV', '2026-03-09 09:18:00+07'),
(140, 2026031019, 4, 3, 3, -45000.0, 'EXPENSE', 'GrabBike di lam sang MoMo32084778', 'GrabBike di chuyển', False, False, 0.1145, 'MoMo32084778', 'CSV', '2026-03-10 19:31:00+07'),
(141, 2026031017, 1, 1, 5, -94000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long VCB28892086', 'Trà sữa Phúc Long', False, False, 0.1114, 'VCB28892086', 'TELEGRAM', '2026-03-10 17:35:00+07'),
(142, 2026031113, 6, 1, 2, -215000.0, 'EXPENSE', 'Lazada don hang gia dung VCB62958901', 'Mua sắm online Lazada', False, False, 0.0273, 'VCB62958901', 'TELEGRAM', '2026-03-11 13:33:00+07'),
(143, 2026031121, 8, 3, NULL, -450000.0, 'EXPENSE', 'Uong bia giao luu MoMo88458327', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0252, 'MoMo88458327', 'CSV', '2026-03-11 21:24:00+07'),
(144, 2026031107, 6, 3, 1, -352000.0, 'EXPENSE', 'MOMO SHOPEE MoMo91883846', 'Mua sắm online Shopee', False, False, 0.099, 'MoMo91883846', 'EMAIL', '2026-03-11 07:39:00+07'),
(145, 2026031211, 3, 3, 9, -720000.0, 'EXPENSE', 'MOMO-HOADON-EVN.MOMO50559278.Tien dien thang 03', 'Hóa đơn tiền điện EVN tháng 03', False, False, 0.0, 'MOMO50559278', 'EMAIL', '2026-03-12 11:10:00+07'),
(146, 2026031207, 1, 3, 4, -38000.0, 'EXPENSE', 'MBVCB.MoMo76118957.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1342, 'MoMo76118957', 'EMAIL', '2026-03-12 07:18:00+07'),
(147, 2026031321, 4, 4, 3, -77000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE CASH88831486', 'GrabBike di chuyển', False, False, 0.134, 'CASH88831486', 'EMAIL', '2026-03-13 21:51:00+07'),
(148, 2026031317, 1, 4, 5, -47000.0, 'EXPENSE', 'Tra sua Phuc Long CASH47546086', 'Trà sữa Phúc Long', False, False, 0.0721, 'CASH47546086', 'EMAIL', '2026-03-13 17:25:00+07'),
(149, 2026031421, 1, 3, 5, -104000.0, 'EXPENSE', 'Tra sua Phuc Long MoMo83076970', 'Trà sữa Phúc Long', False, False, 0.0657, 'MoMo83076970', 'EMAIL', '2026-03-14 21:22:00+07'),
(150, 2026031417, 1, 1, 5, -59000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long VCB98955314', 'Trà sữa Phúc Long', False, False, 0.1202, 'VCB98955314', 'EMAIL', '2026-03-14 17:25:00+07'),
(151, 2026031420, 1, 2, 6, -189000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.1238, 'MBBank19208698', 'EMAIL', '2026-03-14 20:24:00+07'),
(152, 2026031520, 1, 1, 6, -156000.0, 'EXPENSE', 'WINMART.VCB47215199.Sieu thi mua do an', 'Đi chợ / Siêu thị WinMart', False, False, 0.0451, 'VCB47215199', 'TELEGRAM', '2026-03-15 20:21:00+07'),
(153, 2026031521, 1, 1, 5, -46000.0, 'EXPENSE', 'Tra sua Phuc Long VCB27690330', 'Trà sữa Phúc Long', False, False, 0.0924, 'VCB27690330', 'EMAIL', '2026-03-15 21:11:00+07'),
(154, 2026031609, 1, 4, 4, -37000.0, 'EXPENSE', 'MBVCB.CASH80610004.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0728, 'CASH80610004', 'CSV', '2026-03-16 09:33:00+07'),
(155, 2026031717, 1, 2, 5, -48000.0, 'EXPENSE', 'Tra sua Phuc Long MBBank92558242', 'Trà sữa Phúc Long', False, False, 0.1001, 'MBBank92558242', 'CSV', '2026-03-17 17:11:00+07'),
(156, 2026031717, 1, 4, 4, -75000.0, 'EXPENSE', 'MBVCB.CASH67213476.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1097, 'CASH67213476', 'CSV', '2026-03-17 17:38:00+07'),
(157, 2026031815, 13, 1, NULL, 3500000.0, 'INCOME', 'VCB.VCB19863756.Thanh toan du an freelance website', 'Thu nhập làm thêm dự án Freelance', False, False, 0.0, 'VCB19863756', 'EMAIL', '2026-03-18 15:30:00+07'),
(158, 2026031808, 1, 2, 6, -250000.0, 'EXPENSE', 'Momo thanh toan WinMart+ MBBank46912022', 'Đi chợ / Siêu thị WinMart', False, False, 0.0843, 'MBBank46912022', 'TELEGRAM', '2026-03-18 08:39:00+07'),
(159, 2026031820, 6, 4, 2, -936000.0, 'EXPENSE', 'LAZADA VIETNAM CASH23311507', 'Mua sắm online Lazada', False, False, 0.1011, 'CASH23311507', 'TELEGRAM', '2026-03-18 20:59:00+07'),
(160, 2026031915, 1, 4, NULL, -49000.0, 'EXPENSE', 'An trua dong nghiep CASH40667888', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0658, 'CASH40667888', 'CSV', '2026-03-19 15:56:00+07'),
(161, 2026031913, 1, 4, 5, -89000.0, 'EXPENSE', 'Tra sua Phuc Long CASH51946203', 'Trà sữa Phúc Long', False, False, 0.1435, 'CASH51946203', 'CSV', '2026-03-19 13:53:00+07'),
(162, 2026032008, 1, 1, 5, -73000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long VCB22513132', 'Trà sữa Phúc Long', False, False, 0.1134, 'VCB22513132', 'TELEGRAM', '2026-03-20 08:18:00+07'),
(163, 2026032007, 6, 3, 2, -328000.0, 'EXPENSE', 'Lazada don hang gia dung MoMo99927658', 'Mua sắm online Lazada', False, False, 0.1323, 'MoMo99927658', 'CSV', '2026-03-20 07:58:00+07'),
(164, 2026032007, 4, 3, NULL, -91000.0, 'EXPENSE', 'Tien do xang xe may MoMo90585678', 'Đổ xăng xe máy', False, False, 0.0909, 'MoMo90585678', 'EMAIL', '2026-03-20 07:23:00+07'),
(165, 2026032114, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB30767532.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB30767532', 'EMAIL', '2026-03-21 14:00:00+07'),
(166, 2026032108, 1, 3, NULL, -47000.0, 'EXPENSE', 'MB.MoMo84660688.Tien an trua com van phong', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0904, 'MoMo84660688', 'CSV', '2026-03-21 08:37:00+07'),
(167, 2026032120, 6, 1, 2, -890000.0, 'EXPENSE', 'Lazada don hang gia dung VCB91737913', 'Mua sắm online Lazada', False, False, 0.0353, 'VCB91737913', 'EMAIL', '2026-03-21 20:54:00+07'),
(168, 2026032213, 4, 1, 3, -37000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE VCB34347841', 'GrabBike di chuyển', False, False, 0.0661, 'VCB34347841', 'TELEGRAM', '2026-03-22 13:19:00+07'),
(169, 2026032221, 5, 1, NULL, -246000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc VCB22315507', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0688, 'VCB22315507', 'CSV', '2026-03-22 21:31:00+07'),
(170, 2026032313, 1, 1, NULL, -50000.0, 'EXPENSE', 'An toi pho bo VCB17061037', 'Ăn tối', False, False, 0.017, 'VCB17061037', 'TELEGRAM', '2026-03-23 13:15:00+07'),
(171, 2026032415, 8, 4, NULL, -482000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0402, 'CASH91480362', 'CSV', '2026-03-24 15:42:00+07'),
(172, 2026032508, 4, 3, NULL, -114000.0, 'EXPENSE', 'Tien do xang xe may MoMo89609131', 'Đổ xăng xe máy', False, False, 0.0409, 'MoMo89609131', 'EMAIL', '2026-03-25 08:48:00+07'),
(173, 2026032612, 1, 2, NULL, -60000.0, 'EXPENSE', 'An trua dong nghiep MBBank28419343', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0559, 'MBBank28419343', 'CSV', '2026-03-26 12:10:00+07'),
(174, 2026032709, 4, 2, NULL, -120000.0, 'EXPENSE', 'Do xang Petrolimex MBBank61030579', 'Đổ xăng xe máy', False, False, 0.0882, 'MBBank61030579', 'TELEGRAM', '2026-03-27 09:52:00+07'),
(175, 2026032708, 4, 4, 3, -57000.0, 'EXPENSE', 'GRAB* VIETNAM CASH15677713', 'GrabBike di chuyển', False, False, 0.139, 'CASH15677713', 'CSV', '2026-03-27 08:30:00+07'),
(176, 2026032815, 7, 4, 7, -140000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan CASH48858073', 'Vé xem phim CGV', False, False, 0.1453, 'CASH48858073', 'EMAIL', '2026-03-28 15:20:00+07'),
(177, 2026032817, 7, 3, 7, -224000.0, 'EXPENSE', 'CGV CINEMAS.MoMo21828592.Ve xem phim', 'Vé xem phim CGV', False, False, 0.071, 'MoMo21828592', 'EMAIL', '2026-03-28 17:35:00+07'),
(178, 2026032912, 4, 3, NULL, -94000.0, 'EXPENSE', 'Do xang Petrolimex MoMo39738898', 'Đổ xăng xe máy', False, False, 0.0815, 'MoMo39738898', 'EMAIL', '2026-03-29 12:17:00+07'),
(179, 2026032919, 6, 2, 2, -568000.0, 'EXPENSE', 'LAZADA VIETNAM MBBank56892354', 'Mua sắm online Lazada', False, False, 0.0244, 'MBBank56892354', 'EMAIL', '2026-03-29 19:26:00+07'),
(180, 2026033009, 7, 1, 7, -240000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan VCB33776150', 'Vé xem phim CGV', False, False, 0.1164, 'VCB33776150', 'TELEGRAM', '2026-03-30 09:38:00+07'),
(181, 2026033121, 7, 3, 7, -193000.0, 'EXPENSE', 'CGV CINEMAS.MoMo94183695.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0196, 'MoMo94183695', 'CSV', '2026-03-31 21:38:00+07'),
(182, 2026033112, 8, 3, NULL, -279000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0204, 'MoMo89379016', 'TELEGRAM', '2026-03-31 12:39:00+07'),
(183, 2026040113, 1, 3, 4, -72000.0, 'EXPENSE', 'MBVCB.MoMo20298660.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0932, 'MoMo20298660', 'TELEGRAM', '2026-04-01 13:34:00+07'),
(184, 2026040120, 6, 1, 1, -719000.0, 'EXPENSE', 'MOMO SHOPEE VCB70362235', 'Mua sắm online Shopee', False, False, 0.055, 'VCB70362235', 'EMAIL', '2026-04-01 20:40:00+07'),
(185, 2026040219, 2, 1, 8, -3500000.0, 'EXPENSE', 'MBVCB.VCB77292380.Nguyen Van A chuyen tien nha thang 04', 'Thanh toán tiền thuê nhà tháng 04/2026', False, False, 0.0, 'VCB77292380', 'CSV', '2026-04-02 19:20:00+07'),
(186, 2026040217, 1, 1, 4, -36000.0, 'EXPENSE', 'VCB.Cafe sang voi ban VCB56095437', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0447, 'VCB56095437', 'EMAIL', '2026-04-02 17:38:00+07'),
(187, 2026040319, 6, 2, 2, -591000.0, 'EXPENSE', 'Lazada don hang gia dung MBBank58841557', 'Mua sắm online Lazada', False, False, 0.0672, 'MBBank58841557', 'CSV', '2026-04-03 19:31:00+07'),
(188, 2026040320, 8, 1, NULL, -589000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0562, 'VCB94676162', 'EMAIL', '2026-04-03 20:45:00+07'),
(189, 2026040315, 8, 3, NULL, -629000.0, 'EXPENSE', 'Uong bia giao luu MoMo43822301', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1323, 'MoMo43822301', 'TELEGRAM', '2026-04-03 15:31:00+07'),
(190, 2026040409, 8, 3, NULL, -594000.0, 'EXPENSE', 'Uong bia giao luu MoMo51638598', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0649, 'MoMo51638598', 'TELEGRAM', '2026-04-04 09:48:00+07'),
(191, 2026040509, 12, 2, 10, 22000000.0, 'INCOME', 'CTY CP CONG NGHE ALPHA TRA LUONG THANG 04.MB21370793', 'Nhận lương tháng 04/2026 từ Công ty Alpha', False, False, 0.0, 'MB21370793', 'EMAIL', '2026-04-05 09:15:00+07'),
(192, 2026040610, 10, 2, NULL, -2500000.0, 'EXPENSE', 'MB.MB51551377.Trich gui tiet kiem online ky han 6 thang', 'Trích gửi tiết kiệm online định kỳ', False, False, 0.0, 'MB51551377', 'EMAIL', '2026-04-06 10:00:00+07'),
(193, 2026040513, 8, 2, NULL, -618000.0, 'EXPENSE', 'Uong bia giao luu MBBank99941500', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1377, 'MBBank99941500', 'TELEGRAM', '2026-04-05 13:15:00+07'),
(194, 2026040521, 8, 4, NULL, -440000.0, 'EXPENSE', 'MBVCB.CASH78248169.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0532, 'CASH78248169', 'CSV', '2026-04-05 21:23:00+07'),
(195, 2026040611, 6, 2, 1, -282000.0, 'EXPENSE', 'SHOPEEPAY.MBBank28463709.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.1282, 'MBBank28463709', 'CSV', '2026-04-06 11:16:00+07'),
(196, 2026040619, 6, 1, 2, -553000.0, 'EXPENSE', 'LAZADA VIETNAM VCB98842638', 'Mua sắm online Lazada', False, False, 0.0627, 'VCB98842638', 'TELEGRAM', '2026-04-06 19:20:00+07'),
(197, 2026040714, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB34272734.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB34272734', 'EMAIL', '2026-04-07 14:00:00+07'),
(198, 2026040709, 7, 4, 7, -218000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan CASH15864298', 'Vé xem phim CGV', False, False, 0.1107, 'CASH15864298', 'TELEGRAM', '2026-04-07 09:38:00+07'),
(199, 2026040712, 7, 4, 7, -250000.0, 'EXPENSE', 'CGV CINEMAS.CASH41407343.Ve xem phim', 'Vé xem phim CGV', False, False, 0.1452, 'CASH41407343', 'CSV', '2026-04-07 12:40:00+07'),
(200, 2026040713, 1, 4, NULL, -60000.0, 'EXPENSE', 'An trua dong nghiep CASH71965637', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0804, 'CASH71965637', 'CSV', '2026-04-07 13:36:00+07'),
(201, 2026040820, 1, 2, NULL, -37000.0, 'EXPENSE', 'Bun cha trua MBBank43554863', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1324, 'MBBank43554863', 'CSV', '2026-04-08 20:45:00+07'),
(202, 2026040819, 1, 1, 5, -50000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long VCB48260510', 'Trà sữa Phúc Long', False, False, 0.0729, 'VCB48260510', 'CSV', '2026-04-08 19:42:00+07'),
(203, 2026040815, 1, 1, 6, -317000.0, 'EXPENSE', 'Momo thanh toan WinMart+ VCB39801436', 'Đi chợ / Siêu thị WinMart', False, False, 0.0681, 'VCB39801436', 'EMAIL', '2026-04-08 15:35:00+07'),
(204, 2026040915, 1, 1, NULL, -42000.0, 'EXPENSE', 'MB.VCB60319927.Tien an trua com van phong', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1403, 'VCB60319927', 'CSV', '2026-04-09 15:55:00+07'),
(205, 2026040913, 8, 2, NULL, -270000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1075, 'MBBank28468304', 'CSV', '2026-04-09 13:18:00+07'),
(206, 2026041017, 6, 1, 1, -140000.0, 'EXPENSE', 'Shopee thanh toan do gia dung VCB20633503', 'Mua sắm online Shopee', False, False, 0.1269, 'VCB20633503', 'EMAIL', '2026-04-10 17:45:00+07'),
(207, 2026041020, 5, 4, NULL, -126000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc CASH24923247', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0271, 'CASH24923247', 'CSV', '2026-04-10 20:25:00+07'),
(208, 2026041117, 7, 1, 7, -241000.0, 'EXPENSE', 'CGV CINEMAS.VCB24879094.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0822, 'VCB24879094', 'TELEGRAM', '2026-04-11 17:25:00+07'),
(209, 2026041109, 5, 3, NULL, -50000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MoMo67611469', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0899, 'MoMo67611469', 'EMAIL', '2026-04-11 09:21:00+07'),
(210, 2026041211, 3, 3, 9, -650000.0, 'EXPENSE', 'MOMO-HOADON-EVN.MOMO99170406.Tien dien thang 04', 'Hóa đơn tiền điện EVN tháng 04', False, False, 0.0, 'MOMO99170406', 'EMAIL', '2026-04-12 11:10:00+07'),
(211, 2026041208, 4, 1, 3, -59000.0, 'EXPENSE', 'GRAB* VIETNAM VCB62405812', 'GrabBike di chuyển', False, False, 0.0642, 'VCB62405812', 'TELEGRAM', '2026-04-12 08:33:00+07'),
(212, 2026041207, 1, 3, NULL, -63000.0, 'EXPENSE', 'An toi pho bo MoMo19067690', 'Ăn tối', False, False, 0.102, 'MoMo19067690', 'TELEGRAM', '2026-04-12 07:16:00+07'),
(213, 2026041313, 5, 2, NULL, -142000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MBBank15950635', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0345, 'MBBank15950635', 'TELEGRAM', '2026-04-13 13:59:00+07'),
(214, 2026041317, 8, 4, NULL, -346000.0, 'EXPENSE', 'MBVCB.CASH94790150.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1102, 'CASH94790150', 'EMAIL', '2026-04-13 17:39:00+07'),
(215, 2026041407, 1, 2, NULL, -45000.0, 'EXPENSE', 'An trua dong nghiep MBBank15624520', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0658, 'MBBank15624520', 'TELEGRAM', '2026-04-14 07:44:00+07'),
(216, 2026041521, 1, 2, 4, -53000.0, 'EXPENSE', 'MBVCB.MBBank48401154.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0565, 'MBBank48401154', 'TELEGRAM', '2026-04-15 21:17:00+07'),
(217, 2026041515, 4, 4, 3, -53000.0, 'EXPENSE', 'GrabBike di lam sang CASH69020451', 'GrabBike di chuyển', False, False, 0.0795, 'CASH69020451', 'EMAIL', '2026-04-15 15:41:00+07'),
(218, 2026041612, 6, 1, 2, -283000.0, 'EXPENSE', 'Lazada don hang gia dung VCB66975380', 'Mua sắm online Lazada', False, False, 0.1493, 'VCB66975380', 'TELEGRAM', '2026-04-16 12:21:00+07'),
(219, 2026041612, 6, 3, 2, -284000.0, 'EXPENSE', 'Lazada don hang gia dung MoMo23770458', 'Mua sắm online Lazada', False, False, 0.0514, 'MoMo23770458', 'TELEGRAM', '2026-04-16 12:38:00+07'),
(220, 2026041709, 4, 4, NULL, -109000.0, 'EXPENSE', 'Do xang Petrolimex CASH57183837', 'Đổ xăng xe máy', False, False, 0.1318, 'CASH57183837', 'TELEGRAM', '2026-04-17 09:32:00+07'),
(221, 2026041715, 7, 3, 7, -125000.0, 'EXPENSE', 'CGV CINEMAS.MoMo95828117.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0993, 'MoMo95828117', 'TELEGRAM', '2026-04-17 15:33:00+07'),
(222, 2026041821, 5, 2, NULL, -87000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MBBank14179623', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0277, 'MBBank14179623', 'EMAIL', '2026-04-18 21:25:00+07'),
(223, 2026041813, 8, 3, NULL, -748000.0, 'EXPENSE', 'Uong bia giao luu MoMo61385847', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0947, 'MoMo61385847', 'EMAIL', '2026-04-18 13:53:00+07'),
(224, 2026041913, 4, 4, 3, -66000.0, 'EXPENSE', 'GRAB* VIETNAM CASH20319387', 'GrabBike di chuyển', False, False, 0.0614, 'CASH20319387', 'TELEGRAM', '2026-04-19 13:30:00+07'),
(225, 2026041912, 8, 2, NULL, -264000.0, 'EXPENSE', 'Uong bia giao luu MBBank25226815', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0799, 'MBBank25226815', 'EMAIL', '2026-04-19 12:34:00+07'),
(226, 2026042012, 1, 3, 5, -59000.0, 'EXPENSE', 'Tra sua Phuc Long MoMo69897763', 'Trà sữa Phúc Long', False, False, 0.1383, 'MoMo69897763', 'TELEGRAM', '2026-04-20 12:41:00+07'),
(227, 2026042008, 1, 2, NULL, -50000.0, 'EXPENSE', 'MB.MBBank19939096.Tien an trua com van phong', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0723, 'MBBank19939096', 'TELEGRAM', '2026-04-20 08:15:00+07'),
(228, 2026042013, 8, 3, NULL, -538000.0, 'EXPENSE', 'Uong bia giao luu MoMo18715975', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1348, 'MoMo18715975', 'CSV', '2026-04-20 13:20:00+07'),
(229, 2026042114, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB95590648.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB95590648', 'EMAIL', '2026-04-21 14:00:00+07'),
(230, 2026042119, 4, 2, 3, -41000.0, 'EXPENSE', 'GRAB* VIETNAM MBBank26288992', 'GrabBike di chuyển', False, False, 0.1207, 'MBBank26288992', 'EMAIL', '2026-04-21 19:11:00+07'),
(231, 2026042213, 7, 4, 7, -144000.0, 'EXPENSE', 'CGV CINEMAS.CASH84040798.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0533, 'CASH84040798', 'EMAIL', '2026-04-22 13:55:00+07'),
(232, 2026042217, 5, 4, NULL, -201000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc CASH64953237', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1461, 'CASH64953237', 'EMAIL', '2026-04-22 17:51:00+07'),
(233, 2026042321, 6, 3, 1, -698000.0, 'EXPENSE', 'MOMO SHOPEE MoMo27224779', 'Mua sắm online Shopee', False, False, 0.0355, 'MoMo27224779', 'TELEGRAM', '2026-04-23 21:18:00+07'),
(234, 2026042408, 1, 2, 4, -41000.0, 'EXPENSE', 'VCB.Cafe sang voi ban MBBank50818905', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1409, 'MBBank50818905', 'CSV', '2026-04-24 08:24:00+07'),
(235, 2026042419, 4, 3, 3, -44000.0, 'EXPENSE', 'GRAB* VIETNAM MoMo20584397', 'GrabBike di chuyển', False, False, 0.1439, 'MoMo20584397', 'TELEGRAM', '2026-04-24 19:27:00+07'),
(236, 2026042520, 1, 1, NULL, -82000.0, 'EXPENSE', 'An toi pho bo VCB77454225', 'Ăn tối', False, False, 0.1418, 'VCB77454225', 'TELEGRAM', '2026-04-25 20:19:00+07'),
(237, 2026042620, 7, 3, 7, -121000.0, 'EXPENSE', 'CGV CINEMAS.MoMo85647532.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0164, 'MoMo85647532', 'EMAIL', '2026-04-26 20:51:00+07'),
(238, 2026042721, 1, 2, NULL, -67000.0, 'EXPENSE', 'MOMO.Thanh toan an toi MBBank86790955', 'Ăn tối', False, False, 0.0142, 'MBBank86790955', 'TELEGRAM', '2026-04-27 21:50:00+07'),
(239, 2026042712, 6, 3, 2, -457000.0, 'EXPENSE', 'Lazada don hang gia dung MoMo74819756', 'Mua sắm online Lazada', False, False, 0.0735, 'MoMo74819756', 'CSV', '2026-04-27 12:54:00+07'),
(240, 2026042815, 6, 4, 1, -334000.0, 'EXPENSE', 'Shopee thanh toan do gia dung CASH72336371', 'Mua sắm online Shopee', False, False, 0.0301, 'CASH72336371', 'TELEGRAM', '2026-04-28 15:55:00+07'),
(241, 2026042915, 4, 2, 3, -62000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE MBBank59733063', 'GrabBike di chuyển', False, False, 0.0547, 'MBBank59733063', 'EMAIL', '2026-04-29 15:39:00+07'),
(242, 2026042912, 1, 4, 5, -54000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long CASH43275109', 'Trà sữa Phúc Long', False, False, 0.0506, 'CASH43275109', 'EMAIL', '2026-04-29 12:34:00+07'),
(243, 2026043011, 4, 2, NULL, -91000.0, 'EXPENSE', 'Do xang Petrolimex MBBank53947691', 'Đổ xăng xe máy', False, False, 0.0798, 'MBBank53947691', 'EMAIL', '2026-04-30 11:42:00+07'),
(244, 2026043017, 6, 3, 1, -144000.0, 'EXPENSE', 'SHOPEEPAY.MoMo76755908.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.0808, 'MoMo76755908', 'CSV', '2026-04-30 17:25:00+07'),
(245, 2026043020, 1, 3, NULL, -37000.0, 'EXPENSE', 'An trua dong nghiep MoMo16530784', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0937, 'MoMo16530784', 'CSV', '2026-04-30 20:51:00+07'),
(246, 2026050119, 1, 1, NULL, -68000.0, 'EXPENSE', 'An toi pho bo VCB24428014', 'Ăn tối', False, False, 0.1119, 'VCB24428014', 'CSV', '2026-05-01 19:58:00+07'),
(247, 2026050113, 4, 1, NULL, -57000.0, 'EXPENSE', 'Do xang Petrolimex VCB63765155', 'Đổ xăng xe máy', False, False, 0.0875, 'VCB63765155', 'CSV', '2026-05-01 13:14:00+07'),
(248, 2026050219, 2, 1, 8, -3500000.0, 'EXPENSE', 'MBVCB.VCB61854861.Nguyen Van A chuyen tien nha thang 05', 'Thanh toán tiền thuê nhà tháng 05/2026', False, False, 0.0, 'VCB61854861', 'CSV', '2026-05-02 19:20:00+07'),
(249, 2026050212, 6, 1, 2, -301000.0, 'EXPENSE', 'Lazada don hang gia dung VCB27268907', 'Mua sắm online Lazada', False, False, 0.1213, 'VCB27268907', 'CSV', '2026-05-02 12:31:00+07'),
(250, 2026050213, 6, 2, 2, -832000.0, 'EXPENSE', 'Lazada don hang gia dung MBBank36717096', 'Mua sắm online Lazada', False, False, 0.0156, 'MBBank36717096', 'TELEGRAM', '2026-05-02 13:12:00+07'),
(251, 2026050317, 4, 4, 3, -68000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE CASH29990477', 'GrabBike di chuyển', False, False, 0.0559, 'CASH29990477', 'EMAIL', '2026-05-03 17:49:00+07'),
(252, 2026050420, 4, 3, NULL, -94000.0, 'EXPENSE', 'Tien do xang xe may MoMo89688374', 'Đổ xăng xe máy', False, False, 0.0888, 'MoMo89688374', 'TELEGRAM', '2026-05-04 20:40:00+07'),
(253, 2026050413, 1, 3, 4, -57000.0, 'EXPENSE', 'HIGHLANDS COFFEE DIGIBANK', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1321, 'MoMo24710878', 'TELEGRAM', '2026-05-04 13:50:00+07'),
(254, 2026050509, 12, 2, 10, 22000000.0, 'INCOME', 'CTY CP CONG NGHE ALPHA TRA LUONG THANG 05.MB13576520', 'Nhận lương tháng 05/2026 từ Công ty Alpha', False, False, 0.0, 'MB13576520', 'EMAIL', '2026-05-05 09:15:00+07'),
(255, 2026050610, 10, 2, NULL, -2500000.0, 'EXPENSE', 'MB.MB90115852.Trich gui tiet kiem online ky han 6 thang', 'Trích gửi tiết kiệm online định kỳ', False, False, 0.0, 'MB90115852', 'EMAIL', '2026-05-06 10:00:00+07'),
(256, 2026050520, 8, 2, NULL, -556000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0834, 'MBBank16892773', 'EMAIL', '2026-05-05 20:56:00+07'),
(257, 2026050515, 7, 2, 7, -118000.0, 'EXPENSE', 'CGV CINEMAS.MBBank42507072.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0127, 'MBBank42507072', 'EMAIL', '2026-05-05 15:30:00+07'),
(258, 2026050611, 4, 4, NULL, -112000.0, 'EXPENSE', 'Do xang Petrolimex CASH77353073', 'Đổ xăng xe máy', False, False, 0.0293, 'CASH77353073', 'TELEGRAM', '2026-05-06 11:23:00+07'),
(259, 2026050613, 6, 4, 2, -595000.0, 'EXPENSE', 'Lazada don hang gia dung CASH80528349', 'Mua sắm online Lazada', False, False, 0.0744, 'CASH80528349', 'EMAIL', '2026-05-06 13:44:00+07'),
(260, 2026050714, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB55946354.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB55946354', 'EMAIL', '2026-05-07 14:00:00+07'),
(261, 2026050721, 8, 3, NULL, -504000.0, 'EXPENSE', 'MBVCB.MoMo91883092.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0491, 'MoMo91883092', 'EMAIL', '2026-05-07 21:29:00+07'),
(262, 2026050712, 1, 3, NULL, -58000.0, 'EXPENSE', 'Bun cha trua MoMo37820354', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0544, 'MoMo37820354', 'CSV', '2026-05-07 12:32:00+07'),
(263, 2026050812, 5, 3, NULL, -200000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MoMo26357665', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1246, 'MoMo26357665', 'CSV', '2026-05-08 12:59:00+07'),
(264, 2026050812, 1, 1, 6, -121000.0, 'EXPENSE', 'Momo thanh toan WinMart+ VCB48605090', 'Đi chợ / Siêu thị WinMart', False, False, 0.1018, 'VCB48605090', 'CSV', '2026-05-08 12:57:00+07'),
(265, 2026050919, 1, 3, NULL, -58000.0, 'EXPENSE', 'An trua dong nghiep MoMo85432781', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0253, 'MoMo85432781', 'EMAIL', '2026-05-09 19:57:00+07'),
(266, 2026050911, 7, 2, 7, -249000.0, 'EXPENSE', 'CGV CINEMAS.MBBank16813620.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0426, 'MBBank16813620', 'TELEGRAM', '2026-05-09 11:16:00+07'),
(267, 2026051017, 5, 1, NULL, -51000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc VCB28450513', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1014, 'VCB28450513', 'CSV', '2026-05-10 17:40:00+07'),
(268, 2026051021, 6, 2, 1, -457000.0, 'EXPENSE', 'Shopee thanh toan do gia dung MBBank48553376', 'Mua sắm online Shopee', False, False, 0.0183, 'MBBank48553376', 'TELEGRAM', '2026-05-10 21:59:00+07'),
(269, 2026051111, 7, 1, 7, -220000.0, 'EXPENSE', 'CGV CINEMAS.VCB33496796.Ve xem phim', 'Vé xem phim CGV', False, False, 0.1496, 'VCB33496796', 'EMAIL', '2026-05-11 11:35:00+07'),
(270, 2026051211, 3, 3, 9, -780000.0, 'EXPENSE', 'MOMO-HOADON-EVN.MOMO76489301.Tien dien thang 05', 'Hóa đơn tiền điện EVN tháng 05', False, False, 0.0, 'MOMO76489301', 'EMAIL', '2026-05-12 11:10:00+07'),
(271, 2026051207, 1, 1, NULL, -77000.0, 'EXPENSE', 'MOMO.Thanh toan an toi VCB50049524', 'Ăn tối', False, False, 0.14, 'VCB50049524', 'EMAIL', '2026-05-12 07:31:00+07'),
(272, 2026051217, 1, 4, NULL, -73000.0, 'EXPENSE', 'Com rang buoi toi CASH28012011', 'Ăn tối', False, False, 0.037, 'CASH28012011', 'CSV', '2026-05-12 17:17:00+07'),
(273, 2026051209, 4, 4, 3, -45000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE CASH97011385', 'GrabBike di chuyển', False, False, 0.012, 'CASH97011385', 'EMAIL', '2026-05-12 09:31:00+07'),
(274, 2026051321, 7, 2, 7, -216000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan MBBank33554528', 'Vé xem phim CGV', False, False, 0.0559, 'MBBank33554528', 'TELEGRAM', '2026-05-13 21:35:00+07'),
(275, 2026051308, 8, 2, NULL, -500000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.011, 'MBBank28872606', 'EMAIL', '2026-05-13 08:34:00+07'),
(276, 2026051413, 1, 3, NULL, -87000.0, 'EXPENSE', 'MOMO.Thanh toan an toi MoMo88176558', 'Ăn tối', False, False, 0.0466, 'MoMo88176558', 'EMAIL', '2026-05-14 13:33:00+07'),
(277, 2026051521, 1, 1, 4, -50000.0, 'EXPENSE', 'VCB.Cafe sang voi ban VCB72464258', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1061, 'VCB72464258', 'CSV', '2026-05-15 21:55:00+07'),
(278, 2026051508, 1, 3, NULL, -80000.0, 'EXPENSE', 'An toi pho bo MoMo59330907', 'Ăn tối', False, False, 0.144, 'MoMo59330907', 'EMAIL', '2026-05-15 08:40:00+07'),
(279, 2026051620, 5, 3, NULL, -234000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MoMo65813853', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1223, 'MoMo65813853', 'TELEGRAM', '2026-05-16 20:23:00+07'),
(280, 2026051720, 8, 1, NULL, -484000.0, 'EXPENSE', 'Uong bia giao luu VCB80532309', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0606, 'VCB80532309', 'TELEGRAM', '2026-05-17 20:46:00+07'),
(281, 2026051707, 1, 2, 5, -80000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long MBBank86866717', 'Trà sữa Phúc Long', False, False, 0.0559, 'MBBank86866717', 'EMAIL', '2026-05-17 07:43:00+07'),
(282, 2026051815, 13, 1, NULL, 3500000.0, 'INCOME', 'VCB.VCB69302835.Thanh toan du an freelance website', 'Thu nhập làm thêm dự án Freelance', False, False, 0.0, 'VCB69302835', 'EMAIL', '2026-05-18 15:30:00+07'),
(283, 2026051820, 5, 4, NULL, -184000.0, 'EXPENSE', 'Mua vitamin C thuoc cam CASH22205980', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0735, 'CASH22205980', 'EMAIL', '2026-05-18 20:42:00+07'),
(284, 2026051817, 4, 1, NULL, -111000.0, 'EXPENSE', 'Tien do xang xe may VCB85000490', 'Đổ xăng xe máy', False, False, 0.013, 'VCB85000490', 'TELEGRAM', '2026-05-18 17:26:00+07'),
(285, 2026051911, 5, 1, NULL, -161000.0, 'EXPENSE', 'Mua vitamin C thuoc cam VCB16078694', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0189, 'VCB16078694', 'TELEGRAM', '2026-05-19 11:13:00+07'),
(286, 2026051917, 1, 1, 5, -72000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long VCB48532662', 'Trà sữa Phúc Long', False, False, 0.1172, 'VCB48532662', 'EMAIL', '2026-05-19 17:56:00+07'),
(287, 2026051915, 8, 3, NULL, -485000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0212, 'MoMo61335545', 'CSV', '2026-05-19 15:52:00+07'),
(288, 2026052021, 1, 3, 6, -174000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.084, 'MoMo25922674', 'CSV', '2026-05-20 21:56:00+07'),
(289, 2026052007, 1, 1, NULL, -50000.0, 'EXPENSE', 'Bun cha trua VCB50045602', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0862, 'VCB50045602', 'TELEGRAM', '2026-05-20 07:44:00+07'),
(290, 2026052011, 4, 2, NULL, -95000.0, 'EXPENSE', 'Do xang Petrolimex MBBank71824078', 'Đổ xăng xe máy', False, False, 0.0364, 'MBBank71824078', 'CSV', '2026-05-20 11:56:00+07'),
(291, 2026052114, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB25145751.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB25145751', 'EMAIL', '2026-05-21 14:00:00+07'),
(292, 2026052115, 8, 1, NULL, -358000.0, 'EXPENSE', 'MBVCB.VCB42301683.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0932, 'VCB42301683', 'EMAIL', '2026-05-21 15:38:00+07'),
(293, 2026052207, 5, 2, NULL, -155000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MBBank15937353', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0856, 'MBBank15937353', 'EMAIL', '2026-05-22 07:58:00+07'),
(294, 2026052209, 1, 3, 4, -68000.0, 'EXPENSE', 'HIGHLANDS COFFEE DIGIBANK', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0937, 'MoMo41428626', 'TELEGRAM', '2026-05-22 09:53:00+07'),
(295, 2026052312, 1, 2, NULL, -52000.0, 'EXPENSE', 'MB.MBBank98612211.Tien an trua com van phong', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0521, 'MBBank98612211', 'CSV', '2026-05-23 12:13:00+07'),
(296, 2026052320, 6, 2, 2, -912000.0, 'EXPENSE', 'Lazada don hang gia dung MBBank94019376', 'Mua sắm online Lazada', False, False, 0.0794, 'MBBank94019376', 'TELEGRAM', '2026-05-23 20:32:00+07'),
(297, 2026052321, 8, 4, NULL, -417000.0, 'EXPENSE', 'Uong bia giao luu CASH80392240', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0672, 'CASH80392240', 'CSV', '2026-05-23 21:29:00+07'),
(298, 2026052417, 6, 2, 2, -515000.0, 'EXPENSE', 'LAZADA VIETNAM MBBank40245233', 'Mua sắm online Lazada', False, False, 0.1381, 'MBBank40245233', 'CSV', '2026-05-24 17:45:00+07'),
(299, 2026052415, 4, 2, NULL, -82000.0, 'EXPENSE', 'Tien do xang xe may MBBank62132722', 'Đổ xăng xe máy', False, False, 0.0562, 'MBBank62132722', 'EMAIL', '2026-05-24 15:15:00+07'),
(300, 2026052508, 4, 2, 3, -46000.0, 'EXPENSE', 'GrabBike di lam sang MBBank16917129', 'GrabBike di chuyển', False, False, 0.0947, 'MBBank16917129', 'TELEGRAM', '2026-05-25 08:12:00+07'),
(301, 2026052511, 1, 2, 5, -59000.0, 'EXPENSE', 'Tra sua Phuc Long MBBank74343201', 'Trà sữa Phúc Long', False, False, 0.144, 'MBBank74343201', 'CSV', '2026-05-25 11:10:00+07'),
(302, 2026052511, 1, 1, NULL, -65000.0, 'EXPENSE', 'MB.VCB74279671.Tien an trua com van phong', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0946, 'VCB74279671', 'TELEGRAM', '2026-05-25 11:23:00+07'),
(303, 2026052619, 1, 3, NULL, -47000.0, 'EXPENSE', 'An trua dong nghiep MoMo47991562', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1008, 'MoMo47991562', 'TELEGRAM', '2026-05-26 19:29:00+07'),
(304, 2026052613, 1, 4, NULL, -46000.0, 'EXPENSE', 'MOMO.Thanh toan an toi CASH72546007', 'Ăn tối', False, False, 0.1166, 'CASH72546007', 'CSV', '2026-05-26 13:30:00+07'),
(305, 2026052713, 4, 4, 3, -65000.0, 'EXPENSE', 'GRAB* VIETNAM CASH16135823', 'GrabBike di chuyển', False, False, 0.0304, 'CASH16135823', 'TELEGRAM', '2026-05-27 13:26:00+07'),
(306, 2026052720, 6, 4, 2, -360000.0, 'EXPENSE', 'LAZADA VIETNAM CASH49620038', 'Mua sắm online Lazada', False, False, 0.0422, 'CASH49620038', 'CSV', '2026-05-27 20:46:00+07'),
(307, 2026052717, 1, 3, NULL, -60000.0, 'EXPENSE', 'An trua dong nghiep MoMo44537812', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0998, 'MoMo44537812', 'TELEGRAM', '2026-05-27 17:41:00+07'),
(308, 2026052813, 5, 2, NULL, -239000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MBBank28784915', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1384, 'MBBank28784915', 'EMAIL', '2026-05-28 13:44:00+07'),
(309, 2026052807, 8, 1, NULL, -746000.0, 'EXPENSE', 'Uong bia giao luu VCB19976458', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.117, 'VCB19976458', 'EMAIL', '2026-05-28 07:36:00+07'),
(310, 2026052911, 8, 1, NULL, -255000.0, 'EXPENSE', 'MBVCB.VCB30270856.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0738, 'VCB30270856', 'TELEGRAM', '2026-05-29 11:13:00+07'),
(311, 2026053020, 8, 4, NULL, -506000.0, 'EXPENSE', 'MBVCB.CASH98487646.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0845, 'CASH98487646', 'EMAIL', '2026-05-30 20:36:00+07'),
(312, 2026053007, 1, 3, 4, -49000.0, 'EXPENSE', 'MBVCB.MoMo81905550.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1238, 'MoMo81905550', 'TELEGRAM', '2026-05-30 07:53:00+07'),
(313, 2026053108, 1, 1, 6, -158000.0, 'EXPENSE', 'WINMART.VCB80381817.Sieu thi mua do an', 'Đi chợ / Siêu thị WinMart', False, False, 0.0968, 'VCB80381817', 'EMAIL', '2026-05-31 08:26:00+07'),
(314, 2026053112, 4, 4, 3, -52000.0, 'EXPENSE', 'GrabBike di lam sang CASH20605783', 'GrabBike di chuyển', False, False, 0.0891, 'CASH20605783', 'CSV', '2026-05-31 12:54:00+07'),
(315, 2026060108, 8, 1, NULL, -462000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0874, 'VCB22549425', 'CSV', '2026-06-01 08:13:00+07'),
(316, 2026060219, 2, 1, 8, -3500000.0, 'EXPENSE', 'MBVCB.VCB95462880.Nguyen Van A chuyen tien nha thang 06', 'Thanh toán tiền thuê nhà tháng 06/2026', False, False, 0.0, 'VCB95462880', 'CSV', '2026-06-02 19:20:00+07'),
(317, 2026060208, 1, 4, 6, -254000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.1353, 'CASH68238367', 'EMAIL', '2026-06-02 08:12:00+07'),
(318, 2026060320, 5, 4, NULL, -62000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc CASH46385762', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1396, 'CASH46385762', 'TELEGRAM', '2026-06-03 20:44:00+07'),
(319, 2026060409, 1, 3, 4, -44000.0, 'EXPENSE', 'VCB.Cafe sang voi ban MoMo12101593', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1249, 'MoMo12101593', 'TELEGRAM', '2026-06-04 09:14:00+07'),
(320, 2026060409, 1, 2, NULL, -95000.0, 'EXPENSE', 'Com rang buoi toi MBBank86060638', 'Ăn tối', False, False, 0.1355, 'MBBank86060638', 'TELEGRAM', '2026-06-04 09:31:00+07'),
(321, 2026060509, 12, 2, 10, 22000000.0, 'INCOME', 'CTY CP CONG NGHE ALPHA TRA LUONG THANG 06.MB61518966', 'Nhận lương tháng 06/2026 từ Công ty Alpha', False, False, 0.0, 'MB61518966', 'EMAIL', '2026-06-05 09:15:00+07'),
(322, 2026060610, 10, 2, NULL, -2500000.0, 'EXPENSE', 'MB.MB28783850.Trich gui tiet kiem online ky han 6 thang', 'Trích gửi tiết kiệm online định kỳ', False, False, 0.0, 'MB28783850', 'EMAIL', '2026-06-06 10:00:00+07'),
(323, 2026060508, 5, 3, NULL, -76000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MoMo17207013', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1274, 'MoMo17207013', 'EMAIL', '2026-06-05 08:31:00+07'),
(324, 2026060520, 7, 4, 7, -118000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan CASH53805532', 'Vé xem phim CGV', False, False, 0.0787, 'CASH53805532', 'CSV', '2026-06-05 20:32:00+07'),
(325, 2026060615, 4, 2, NULL, -100000.0, 'EXPENSE', 'Do xang Petrolimex MBBank88634827', 'Đổ xăng xe máy', False, False, 0.0514, 'MBBank88634827', 'TELEGRAM', '2026-06-06 15:25:00+07'),
(326, 2026060608, 5, 1, NULL, -90000.0, 'EXPENSE', 'Mua vitamin C thuoc cam VCB45966597', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1197, 'VCB45966597', 'TELEGRAM', '2026-06-06 08:19:00+07'),
(327, 2026060714, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB62294176.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB62294176', 'EMAIL', '2026-06-07 14:00:00+07'),
(328, 2026060708, 1, 1, 5, -74000.0, 'EXPENSE', 'Tra sua Phuc Long VCB51374957', 'Trà sữa Phúc Long', False, False, 0.0243, 'VCB51374957', 'CSV', '2026-06-07 08:15:00+07'),
(329, 2026060715, 1, 4, 6, -349000.0, 'EXPENSE', 'Momo thanh toan WinMart+ CASH84757265', 'Đi chợ / Siêu thị WinMart', False, False, 0.0137, 'CASH84757265', 'EMAIL', '2026-06-07 15:32:00+07'),
(330, 2026060820, 7, 3, 7, -113000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan MoMo61705758', 'Vé xem phim CGV', False, False, 0.0643, 'MoMo61705758', 'CSV', '2026-06-08 20:15:00+07'),
(331, 2026060819, 5, 2, NULL, -187000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc MBBank86767229', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0633, 'MBBank86767229', 'TELEGRAM', '2026-06-08 19:18:00+07'),
(332, 2026060917, 1, 2, NULL, -51000.0, 'EXPENSE', 'Com rang buoi toi MBBank18491573', 'Ăn tối', False, False, 0.069, 'MBBank18491573', 'CSV', '2026-06-09 17:40:00+07'),
(333, 2026061012, 4, 2, 3, -60000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE MBBank93890601', 'GrabBike di chuyển', False, False, 0.0374, 'MBBank93890601', 'TELEGRAM', '2026-06-10 12:16:00+07'),
(334, 2026061012, 1, 1, 6, -254000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.1226, 'VCB63108878', 'CSV', '2026-06-10 12:31:00+07'),
(335, 2026061121, 4, 2, NULL, -92000.0, 'EXPENSE', 'Do xang Petrolimex MBBank50323741', 'Đổ xăng xe máy', False, False, 0.054, 'MBBank50323741', 'CSV', '2026-06-11 21:35:00+07'),
(336, 2026061112, 4, 4, 3, -79000.0, 'EXPENSE', 'GRAB* VIETNAM CASH87293208', 'GrabBike di chuyển', False, False, 0.0626, 'CASH87293208', 'CSV', '2026-06-11 12:35:00+07'),
(337, 2026061211, 3, 3, 9, -650000.0, 'EXPENSE', 'MOMO-HOADON-EVN.MOMO58991556.Tien dien thang 06', 'Hóa đơn tiền điện EVN tháng 06', False, False, 0.0, 'MOMO58991556', 'EMAIL', '2026-06-12 11:10:00+07'),
(338, 2026061220, 1, 2, NULL, -36000.0, 'EXPENSE', 'Bun cha trua MBBank83833059', 'Cơm trưa văn phòng / Bún chả', False, False, 0.142, 'MBBank83833059', 'CSV', '2026-06-12 20:23:00+07'),
(339, 2026061212, 6, 1, 1, -826000.0, 'EXPENSE', 'Shopee thanh toan do gia dung VCB64914054', 'Mua sắm online Shopee', False, False, 0.0987, 'VCB64914054', 'EMAIL', '2026-06-12 12:25:00+07'),
(340, 2026061221, 1, 2, NULL, -92000.0, 'EXPENSE', 'Com rang buoi toi MBBank66791272', 'Ăn tối', False, False, 0.0729, 'MBBank66791272', 'EMAIL', '2026-06-12 21:48:00+07'),
(341, 2026061319, 4, 4, NULL, -55000.0, 'EXPENSE', 'Tien do xang xe may CASH82966824', 'Đổ xăng xe máy', False, False, 0.1354, 'CASH82966824', 'TELEGRAM', '2026-06-13 19:44:00+07'),
(342, 2026061321, 7, 1, 7, -175000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan VCB24679315', 'Vé xem phim CGV', False, False, 0.1006, 'VCB24679315', 'EMAIL', '2026-06-13 21:12:00+07'),
(343, 2026061421, 8, 4, NULL, -667000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0115, 'CASH54506155', 'EMAIL', '2026-06-14 21:26:00+07'),
(344, 2026061419, 1, 2, NULL, -47000.0, 'EXPENSE', 'An trua dong nghiep MBBank69831384', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1181, 'MBBank69831384', 'CSV', '2026-06-14 19:47:00+07'),
(345, 2026061513, 1, 1, 6, -135000.0, 'EXPENSE', 'Momo thanh toan WinMart+ VCB74796438', 'Đi chợ / Siêu thị WinMart', False, False, 0.1389, 'VCB74796438', 'CSV', '2026-06-15 13:15:00+07'),
(346, 2026061509, 1, 3, 5, -67000.0, 'EXPENSE', 'Tra sua Phuc Long MoMo51861213', 'Trà sữa Phúc Long', False, False, 0.083, 'MoMo51861213', 'EMAIL', '2026-06-15 09:32:00+07'),
(347, 2026061617, 6, 3, 1, -435000.0, 'EXPENSE', 'SHOPEEPAY.MoMo19015987.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.0261, 'MoMo19015987', 'TELEGRAM', '2026-06-16 17:31:00+07'),
(348, 2026061608, 8, 2, NULL, -521000.0, 'EXPENSE', 'MBVCB.MBBank42737441.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0324, 'MBBank42737441', 'TELEGRAM', '2026-06-16 08:45:00+07'),
(349, 2026061711, 6, 4, 1, -313000.0, 'EXPENSE', 'SHOPEEPAY.CASH94524999.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.102, 'CASH94524999', 'TELEGRAM', '2026-06-17 11:35:00+07'),
(350, 2026061720, 1, 2, 4, -69000.0, 'EXPENSE', 'Phuc Long tra sua MBBank70340936', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0106, 'MBBank70340936', 'CSV', '2026-06-17 20:23:00+07'),
(351, 2026061808, 5, 1, NULL, -99000.0, 'EXPENSE', 'Mua vitamin C thuoc cam VCB82060023', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0376, 'VCB82060023', 'CSV', '2026-06-18 08:17:00+07'),
(352, 2026061919, 6, 3, 1, -528000.0, 'EXPENSE', 'MOMO SHOPEE MoMo90124068', 'Mua sắm online Shopee', False, False, 0.0922, 'MoMo90124068', 'CSV', '2026-06-19 19:32:00+07'),
(353, 2026062020, 6, 2, 1, -764000.0, 'EXPENSE', 'MOMO SHOPEE MBBank49922369', 'Mua sắm online Shopee', False, False, 0.1041, 'MBBank49922369', 'EMAIL', '2026-06-20 20:30:00+07'),
(354, 2026062011, 1, 3, 5, -57000.0, 'EXPENSE', 'Tra sua Phuc Long MoMo25696616', 'Trà sữa Phúc Long', False, False, 0.0298, 'MoMo25696616', 'TELEGRAM', '2026-06-20 11:34:00+07'),
(355, 2026062114, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB66135102.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB66135102', 'EMAIL', '2026-06-21 14:00:00+07'),
(356, 2026062115, 7, 4, 7, -238000.0, 'EXPENSE', 'CGV CINEMAS.CASH34931439.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0334, 'CASH34931439', 'TELEGRAM', '2026-06-21 15:28:00+07'),
(357, 2026062109, 1, 3, 6, -108000.0, 'EXPENSE', 'Momo thanh toan WinMart+ MoMo70532325', 'Đi chợ / Siêu thị WinMart', False, False, 0.0778, 'MoMo70532325', 'EMAIL', '2026-06-21 09:22:00+07'),
(358, 2026062219, 6, 4, 2, -918000.0, 'EXPENSE', 'Lazada don hang gia dung CASH64913082', 'Mua sắm online Lazada', False, False, 0.1094, 'CASH64913082', 'CSV', '2026-06-22 19:38:00+07'),
(359, 2026062209, 6, 1, 1, -152000.0, 'EXPENSE', 'SHOPEEPAY.VCB85886408.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.0146, 'VCB85886408', 'CSV', '2026-06-22 09:24:00+07'),
(360, 2026062212, 6, 2, 2, -793000.0, 'EXPENSE', 'Lazada don hang gia dung MBBank71380637', 'Mua sắm online Lazada', False, False, 0.0815, 'MBBank71380637', 'TELEGRAM', '2026-06-22 12:46:00+07'),
(361, 2026062313, 6, 1, 2, -773000.0, 'EXPENSE', 'LAZADA VIETNAM VCB69239219', 'Mua sắm online Lazada', False, False, 0.0243, 'VCB69239219', 'CSV', '2026-06-23 13:51:00+07'),
(362, 2026062407, 1, 4, NULL, -63000.0, 'EXPENSE', 'An toi pho bo CASH45274462', 'Ăn tối', False, False, 0.1311, 'CASH45274462', 'CSV', '2026-06-24 07:17:00+07'),
(363, 2026062411, 1, 3, NULL, -56000.0, 'EXPENSE', 'An trua dong nghiep MoMo91907952', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0963, 'MoMo91907952', 'EMAIL', '2026-06-24 11:23:00+07'),
(364, 2026062520, 1, 3, 4, -48000.0, 'EXPENSE', 'VCB.Cafe sang voi ban MoMo81441519', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1471, 'MoMo81441519', 'CSV', '2026-06-25 20:28:00+07'),
(365, 2026062520, 1, 3, NULL, -85000.0, 'EXPENSE', 'An toi pho bo MoMo79043610', 'Ăn tối', False, False, 0.1448, 'MoMo79043610', 'EMAIL', '2026-06-25 20:36:00+07'),
(366, 2026062512, 1, 2, 4, -46000.0, 'EXPENSE', 'VCB.Cafe sang voi ban MBBank27809465', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0551, 'MBBank27809465', 'TELEGRAM', '2026-06-25 12:25:00+07'),
(367, 2026062615, 8, 4, NULL, -553000.0, 'EXPENSE', 'Uong bia giao luu CASH29081953', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0979, 'CASH29081953', 'CSV', '2026-06-26 15:34:00+07'),
(368, 2026062608, 6, 1, 1, -661000.0, 'EXPENSE', 'MOMO SHOPEE VCB64069715', 'Mua sắm online Shopee', False, False, 0.1073, 'VCB64069715', 'CSV', '2026-06-26 08:33:00+07'),
(369, 2026062713, 6, 1, 1, -601000.0, 'EXPENSE', 'MOMO SHOPEE VCB22501261', 'Mua sắm online Shopee', False, False, 0.1076, 'VCB22501261', 'TELEGRAM', '2026-06-27 13:14:00+07'),
(370, 2026062715, 6, 2, 2, -422000.0, 'EXPENSE', 'Lazada don hang gia dung MBBank67665720', 'Mua sắm online Lazada', False, False, 0.0552, 'MBBank67665720', 'CSV', '2026-06-27 15:28:00+07'),
(371, 2026062809, 7, 4, 7, -123000.0, 'EXPENSE', 'CGV CINEMAS.CASH56135950.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0977, 'CASH56135950', 'EMAIL', '2026-06-28 09:39:00+07'),
(372, 2026062808, 1, 2, 4, -60000.0, 'EXPENSE', 'MBVCB.MBBank69228397.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0383, 'MBBank69228397', 'CSV', '2026-06-28 08:54:00+07'),
(373, 2026062912, 8, 2, NULL, -299000.0, 'EXPENSE', 'Uong bia giao luu MBBank46778269', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0451, 'MBBank46778269', 'CSV', '2026-06-29 12:33:00+07'),
(374, 2026062921, 8, 2, NULL, -458000.0, 'EXPENSE', 'Uong bia giao luu MBBank16950770', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1116, 'MBBank16950770', 'CSV', '2026-06-29 21:58:00+07'),
(375, 2026062915, 1, 1, NULL, -35000.0, 'EXPENSE', 'MB.VCB22775337.Tien an trua com van phong', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0209, 'VCB22775337', 'CSV', '2026-06-29 15:47:00+07'),
(376, 2026063017, 8, 1, NULL, -615000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1483, 'VCB11082139', 'EMAIL', '2026-06-30 17:37:00+07'),
(377, 2026070108, 6, 2, 1, -214000.0, 'EXPENSE', 'MOMO SHOPEE MBBank61414775', 'Mua sắm online Shopee', False, False, 0.0244, 'MBBank61414775', 'EMAIL', '2026-07-01 08:33:00+07'),
(378, 2026070109, 1, 4, NULL, -82000.0, 'EXPENSE', 'MOMO.Thanh toan an toi CASH27870584', 'Ăn tối', False, False, 0.0196, 'CASH27870584', 'EMAIL', '2026-07-01 09:46:00+07'),
(379, 2026070219, 2, 1, 8, -3500000.0, 'EXPENSE', 'MBVCB.VCB11137460.Nguyen Van A chuyen tien nha thang 07', 'Thanh toán tiền thuê nhà tháng 07/2026', False, False, 0.0, 'VCB11137460', 'CSV', '2026-07-02 19:20:00+07'),
(380, 2026070217, 1, 3, 6, -159000.0, 'EXPENSE', 'Momo thanh toan WinMart+ MoMo38595818', 'Đi chợ / Siêu thị WinMart', False, False, 0.1061, 'MoMo38595818', 'TELEGRAM', '2026-07-02 17:23:00+07'),
(381, 2026070208, 1, 2, 5, -84000.0, 'EXPENSE', 'Tra sua Phuc Long MBBank26529882', 'Trà sữa Phúc Long', False, False, 0.1449, 'MBBank26529882', 'CSV', '2026-07-02 08:30:00+07'),
(382, 2026070312, 1, 1, NULL, -53000.0, 'EXPENSE', 'Bun cha trua VCB43308414', 'Cơm trưa văn phòng / Bún chả', False, False, 0.111, 'VCB43308414', 'TELEGRAM', '2026-07-03 12:28:00+07'),
(383, 2026070307, 5, 3, NULL, -186000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc MoMo37574457', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0648, 'MoMo37574457', 'TELEGRAM', '2026-07-03 07:51:00+07'),
(384, 2026070417, 1, 4, NULL, -43000.0, 'EXPENSE', 'An trua dong nghiep CASH25132198', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0932, 'CASH25132198', 'TELEGRAM', '2026-07-04 17:43:00+07'),
(385, 2026070509, 12, 2, 10, 22000000.0, 'INCOME', 'CTY CP CONG NGHE ALPHA TRA LUONG THANG 07.MB11619606', 'Nhận lương tháng 07/2026 từ Công ty Alpha', False, False, 0.0, 'MB11619606', 'EMAIL', '2026-07-05 09:15:00+07'),
(386, 2026070610, 10, 2, NULL, -2500000.0, 'EXPENSE', 'MB.MB58465780.Trich gui tiet kiem online ky han 6 thang', 'Trích gửi tiết kiệm online định kỳ', False, False, 0.0, 'MB58465780', 'EMAIL', '2026-07-06 10:00:00+07'),
(387, 2026070515, 1, 4, 6, -171000.0, 'EXPENSE', 'Momo thanh toan WinMart+ CASH59044830', 'Đi chợ / Siêu thị WinMart', False, False, 0.0123, 'CASH59044830', 'EMAIL', '2026-07-05 15:14:00+07'),
(388, 2026070512, 1, 2, 4, -34000.0, 'EXPENSE', 'Phuc Long tra sua MBBank15345470', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0501, 'MBBank15345470', 'TELEGRAM', '2026-07-05 12:55:00+07'),
(389, 2026070515, 6, 4, 2, -286000.0, 'EXPENSE', 'LAZADA VIETNAM CASH63992760', 'Mua sắm online Lazada', False, False, 0.0217, 'CASH63992760', 'CSV', '2026-07-05 15:15:00+07'),
(390, 2026070609, 1, 3, NULL, -54000.0, 'EXPENSE', 'Bun cha trua MoMo62443094', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1053, 'MoMo62443094', 'TELEGRAM', '2026-07-06 09:14:00+07'),
(391, 2026070615, 1, 2, NULL, -56000.0, 'EXPENSE', 'An toi pho bo MBBank17772004', 'Ăn tối', False, False, 0.0262, 'MBBank17772004', 'CSV', '2026-07-06 15:49:00+07'),
(392, 2026070714, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB91716102.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB91716102', 'EMAIL', '2026-07-07 14:00:00+07'),
(393, 2026070721, 8, 2, NULL, -257000.0, 'EXPENSE', 'Uong bia giao luu MBBank26031369', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1082, 'MBBank26031369', 'EMAIL', '2026-07-07 21:20:00+07'),
(394, 2026070819, 4, 3, 3, -52000.0, 'EXPENSE', 'GRAB* VIETNAM MoMo32409388', 'GrabBike di chuyển', False, False, 0.1194, 'MoMo32409388', 'TELEGRAM', '2026-07-08 19:27:00+07'),
(395, 2026070808, 5, 1, NULL, -163000.0, 'EXPENSE', 'Mua vitamin C thuoc cam VCB54964418', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0189, 'VCB54964418', 'TELEGRAM', '2026-07-08 08:55:00+07'),
(396, 2026070908, 8, 4, NULL, -518000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0799, 'CASH71095611', 'EMAIL', '2026-07-09 08:46:00+07'),
(397, 2026070913, 1, 2, 6, -134000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.1112, 'MBBank44241100', 'TELEGRAM', '2026-07-09 13:24:00+07'),
(398, 2026070919, 5, 1, NULL, -53000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc VCB15910667', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.076, 'VCB15910667', 'EMAIL', '2026-07-09 19:34:00+07'),
(399, 2026071007, 1, 4, 6, -249000.0, 'EXPENSE', 'WINMART.CASH40133935.Sieu thi mua do an', 'Đi chợ / Siêu thị WinMart', False, False, 0.1382, 'CASH40133935', 'CSV', '2026-07-10 07:30:00+07'),
(400, 2026071008, 1, 3, NULL, -73000.0, 'EXPENSE', 'MOMO.Thanh toan an toi MoMo26025721', 'Ăn tối', False, False, 0.0351, 'MoMo26025721', 'EMAIL', '2026-07-10 08:43:00+07'),
(401, 2026071015, 1, 1, 4, -49000.0, 'EXPENSE', 'HIGHLANDS COFFEE DIGIBANK', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0221, 'VCB72423883', 'CSV', '2026-07-10 15:39:00+07'),
(402, 2026071112, 1, 3, NULL, -43000.0, 'EXPENSE', 'An trua dong nghiep MoMo93579731', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0928, 'MoMo93579731', 'CSV', '2026-07-11 12:41:00+07'),
(403, 2026071211, 3, 3, 9, -780000.0, 'EXPENSE', 'MOMO-HOADON-EVN.MOMO36229153.Tien dien thang 07', 'Hóa đơn tiền điện EVN tháng 07', False, False, 0.0, 'MOMO36229153', 'EMAIL', '2026-07-12 11:10:00+07'),
(404, 2026071207, 4, 2, NULL, -95000.0, 'EXPENSE', 'Do xang Petrolimex MBBank82684966', 'Đổ xăng xe máy', False, False, 0.0102, 'MBBank82684966', 'CSV', '2026-07-12 07:52:00+07'),
(405, 2026071312, 5, 1, NULL, -189000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc VCB37540722', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0789, 'VCB37540722', 'CSV', '2026-07-13 12:13:00+07'),
(406, 2026071312, 1, 1, 6, -201000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.1081, 'VCB15892193', 'CSV', '2026-07-13 12:33:00+07'),
(407, 2026071408, 5, 1, NULL, -85000.0, 'EXPENSE', 'Mua vitamin C thuoc cam VCB77837366', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0929, 'VCB77837366', 'EMAIL', '2026-07-14 08:13:00+07'),
(408, 2026071421, 4, 2, NULL, -88000.0, 'EXPENSE', 'Tien do xang xe may MBBank41778964', 'Đổ xăng xe máy', False, False, 0.1396, 'MBBank41778964', 'CSV', '2026-07-14 21:35:00+07'),
(409, 2026071513, 5, 3, NULL, -121000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc MoMo70768130', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1421, 'MoMo70768130', 'EMAIL', '2026-07-15 13:18:00+07'),
(410, 2026071508, 7, 2, 7, -153000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan MBBank24181143', 'Vé xem phim CGV', False, False, 0.054, 'MBBank24181143', 'CSV', '2026-07-15 08:17:00+07'),
(411, 2026071617, 1, 3, NULL, -44000.0, 'EXPENSE', 'MB.MoMo72189327.Tien an trua com van phong', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0321, 'MoMo72189327', 'EMAIL', '2026-07-16 17:53:00+07'),
(412, 2026071620, 1, 1, NULL, -95000.0, 'EXPENSE', 'Com rang buoi toi VCB38859601', 'Ăn tối', False, False, 0.0228, 'VCB38859601', 'EMAIL', '2026-07-16 20:25:00+07'),
(413, 2026071719, 4, 1, NULL, -84000.0, 'EXPENSE', 'Do xang Petrolimex VCB50109721', 'Đổ xăng xe máy', False, False, 0.1433, 'VCB50109721', 'EMAIL', '2026-07-17 19:38:00+07'),
(414, 2026071719, 6, 2, 2, -684000.0, 'EXPENSE', 'LAZADA VIETNAM MBBank22713811', 'Mua sắm online Lazada', False, False, 0.027, 'MBBank22713811', 'EMAIL', '2026-07-17 19:13:00+07'),
(415, 2026071709, 1, 2, NULL, -47000.0, 'EXPENSE', 'Bun cha trua MBBank63765180', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1413, 'MBBank63765180', 'TELEGRAM', '2026-07-17 09:15:00+07'),
(416, 2026071815, 13, 1, NULL, 4200000.0, 'INCOME', 'VCB.VCB88158177.Thanh toan du an freelance website', 'Thu nhập làm thêm dự án Freelance', False, False, 0.0, 'VCB88158177', 'EMAIL', '2026-07-18 15:30:00+07'),
(417, 2026071807, 1, 1, 5, -104000.0, 'EXPENSE', 'Tra sua Phuc Long VCB36541600', 'Trà sữa Phúc Long', False, False, 0.0229, 'VCB36541600', 'EMAIL', '2026-07-18 07:31:00+07'),
(418, 2026071907, 6, 2, 1, -574000.0, 'EXPENSE', 'MOMO SHOPEE MBBank87025433', 'Mua sắm online Shopee', False, False, 0.0795, 'MBBank87025433', 'CSV', '2026-07-19 07:34:00+07'),
(419, 2026072013, 1, 2, 6, -224000.0, 'EXPENSE', 'Momo thanh toan WinMart+ MBBank35118997', 'Đi chợ / Siêu thị WinMart', False, False, 0.1337, 'MBBank35118997', 'CSV', '2026-07-20 13:12:00+07'),
(420, 2026072020, 7, 2, 7, -187000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan MBBank96876236', 'Vé xem phim CGV', False, False, 0.1336, 'MBBank96876236', 'CSV', '2026-07-20 20:40:00+07'),
(421, 2026072114, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB18184472.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB18184472', 'EMAIL', '2026-07-21 14:00:00+07'),
(422, 2026072109, 4, 4, NULL, -119000.0, 'EXPENSE', 'Do xang Petrolimex CASH36770773', 'Đổ xăng xe máy', False, False, 0.1492, 'CASH36770773', 'TELEGRAM', '2026-07-21 09:44:00+07'),
(423, 2026072213, 4, 4, NULL, -114000.0, 'EXPENSE', 'Tien do xang xe may CASH83083942', 'Đổ xăng xe máy', False, False, 0.0803, 'CASH83083942', 'TELEGRAM', '2026-07-22 13:34:00+07'),
(424, 2026072209, 1, 1, NULL, -79000.0, 'EXPENSE', 'An toi pho bo VCB52799022', 'Ăn tối', False, False, 0.1354, 'VCB52799022', 'EMAIL', '2026-07-22 09:59:00+07'),
(425, 2026072319, 6, 3, 1, -364000.0, 'EXPENSE', 'SHOPEEPAY.MoMo88381665.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.0447, 'MoMo88381665', 'EMAIL', '2026-07-23 19:25:00+07'),
(426, 2026072407, 5, 2, NULL, -152000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MBBank87268086', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0347, 'MBBank87268086', 'EMAIL', '2026-07-24 07:47:00+07'),
(427, 2026072513, 5, 1, NULL, -199000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc VCB57201978', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1428, 'VCB57201978', 'TELEGRAM', '2026-07-25 13:41:00+07'),
(428, 2026072512, 6, 2, 2, -240000.0, 'EXPENSE', 'LAZADA VIETNAM MBBank75825262', 'Mua sắm online Lazada', False, False, 0.0426, 'MBBank75825262', 'EMAIL', '2026-07-25 12:24:00+07'),
(429, 2026072607, 6, 3, 1, -331000.0, 'EXPENSE', 'SHOPEEPAY.MoMo92427773.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.1104, 'MoMo92427773', 'CSV', '2026-07-26 07:30:00+07'),
(430, 2026072720, 1, 2, 6, -271000.0, 'EXPENSE', 'WINMART.MBBank24887509.Sieu thi mua do an', 'Đi chợ / Siêu thị WinMart', False, False, 0.1086, 'MBBank24887509', 'CSV', '2026-07-27 20:52:00+07'),
(431, 2026072813, 1, 3, 5, -54000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long MoMo53299069', 'Trà sữa Phúc Long', False, False, 0.1428, 'MoMo53299069', 'TELEGRAM', '2026-07-28 13:50:00+07'),
(432, 2026072821, 6, 3, 1, -709000.0, 'EXPENSE', 'MOMO SHOPEE MoMo33381086', 'Mua sắm online Shopee', False, False, 0.1202, 'MoMo33381086', 'TELEGRAM', '2026-07-28 21:24:00+07'),
(433, 2026072915, 1, 3, 6, -147000.0, 'EXPENSE', 'WINMART.MoMo49529438.Sieu thi mua do an', 'Đi chợ / Siêu thị WinMart', False, False, 0.0103, 'MoMo49529438', 'TELEGRAM', '2026-07-29 15:54:00+07'),
(434, 2026072915, 7, 1, 7, -193000.0, 'EXPENSE', 'CGV CINEMAS.VCB34438599.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0892, 'VCB34438599', 'TELEGRAM', '2026-07-29 15:41:00+07'),
(435, 2026073008, 5, 2, NULL, -134000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc MBBank56548066', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1339, 'MBBank56548066', 'TELEGRAM', '2026-07-30 08:15:00+07'),
(436, 2026073121, 8, 3, NULL, -256000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0449, 'MoMo69945655', 'EMAIL', '2026-07-31 21:14:00+07'),
(437, 2026073112, 4, 1, 3, -31000.0, 'EXPENSE', 'GrabBike di lam sang VCB10171954', 'GrabBike di chuyển', False, False, 0.1126, 'VCB10171954', 'CSV', '2026-07-31 12:20:00+07'),
(438, 2026073117, 4, 4, NULL, -99000.0, 'EXPENSE', 'Do xang Petrolimex CASH57141449', 'Đổ xăng xe máy', False, False, 0.1204, 'CASH57141449', 'CSV', '2026-07-31 17:46:00+07'),
(439, 2026080111, 8, 2, NULL, -289000.0, 'EXPENSE', 'MBVCB.MBBank70570772.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0128, 'MBBank70570772', 'CSV', '2026-08-01 11:26:00+07'),
(440, 2026080108, 1, 3, 5, -103000.0, 'EXPENSE', 'Tra sua Phuc Long MoMo32831133', 'Trà sữa Phúc Long', False, False, 0.1125, 'MoMo32831133', 'EMAIL', '2026-08-01 08:45:00+07'),
(441, 2026080219, 2, 1, 8, -3500000.0, 'EXPENSE', 'MBVCB.VCB22496299.Nguyen Van A chuyen tien nha thang 08', 'Thanh toán tiền thuê nhà tháng 08/2026', False, False, 0.0, 'VCB22496299', 'CSV', '2026-08-02 19:20:00+07'),
(442, 2026080217, 7, 1, 7, -153000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan VCB67891237', 'Vé xem phim CGV', False, False, 0.0175, 'VCB67891237', 'EMAIL', '2026-08-02 17:31:00+07'),
(443, 2026080211, 1, 4, NULL, -59000.0, 'EXPENSE', 'Bun cha trua CASH84371711', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0471, 'CASH84371711', 'TELEGRAM', '2026-08-02 11:28:00+07'),
(444, 2026080307, 1, 4, 5, -81000.0, 'EXPENSE', 'Tra sua Phuc Long CASH86741644', 'Trà sữa Phúc Long', False, False, 0.0176, 'CASH86741644', 'EMAIL', '2026-08-03 07:10:00+07'),
(445, 2026080421, 1, 4, NULL, -46000.0, 'EXPENSE', 'An toi pho bo CASH36799898', 'Ăn tối', False, False, 0.0339, 'CASH36799898', 'EMAIL', '2026-08-04 21:28:00+07'),
(446, 2026080417, 1, 1, 5, -96000.0, 'EXPENSE', 'Tra sua Phuc Long VCB51386492', 'Trà sữa Phúc Long', False, False, 0.0785, 'VCB51386492', 'CSV', '2026-08-04 17:52:00+07'),
(447, 2026080509, 12, 2, 10, 22000000.0, 'INCOME', 'CTY CP CONG NGHE ALPHA TRA LUONG THANG 08.MB45568288', 'Nhận lương tháng 08/2026 từ Công ty Alpha', False, False, 0.0, 'MB45568288', 'EMAIL', '2026-08-05 09:15:00+07'),
(448, 2026080610, 10, 2, NULL, -2500000.0, 'EXPENSE', 'MB.MB22232184.Trich gui tiet kiem online ky han 6 thang', 'Trích gửi tiết kiệm online định kỳ', False, False, 0.0, 'MB22232184', 'EMAIL', '2026-08-06 10:00:00+07'),
(449, 2026080509, 4, 3, NULL, -98000.0, 'EXPENSE', 'Do xang Petrolimex MoMo61196706', 'Đổ xăng xe máy', False, False, 0.0162, 'MoMo61196706', 'CSV', '2026-08-05 09:38:00+07'),
(450, 2026080512, 6, 2, 1, -712000.0, 'EXPENSE', 'SHOPEEPAY.MBBank46045780.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.1153, 'MBBank46045780', 'EMAIL', '2026-08-05 12:52:00+07'),
(451, 2026080613, 8, 4, NULL, -369000.0, 'EXPENSE', 'Uong bia giao luu CASH89151743', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1277, 'CASH89151743', 'EMAIL', '2026-08-06 13:43:00+07'),
(452, 2026080714, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB66187845.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB66187845', 'EMAIL', '2026-08-07 14:00:00+07'),
(453, 2026080717, 8, 2, NULL, -407000.0, 'EXPENSE', 'MBVCB.MBBank73922841.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1364, 'MBBank73922841', 'CSV', '2026-08-07 17:55:00+07'),
(454, 2026080719, 1, 2, 4, -59000.0, 'EXPENSE', 'VCB.Cafe sang voi ban MBBank26143959', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1461, 'MBBank26143959', 'EMAIL', '2026-08-07 19:22:00+07'),
(455, 2026080707, 1, 4, 6, -308000.0, 'EXPENSE', 'WINMART.CASH20518444.Sieu thi mua do an', 'Đi chợ / Siêu thị WinMart', False, False, 0.0307, 'CASH20518444', 'TELEGRAM', '2026-08-07 07:48:00+07'),
(456, 2026080808, 5, 1, NULL, -196000.0, 'EXPENSE', 'Mua vitamin C thuoc cam VCB62089786', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0557, 'VCB62089786', 'TELEGRAM', '2026-08-08 08:27:00+07'),
(457, 2026080920, 1, 4, 4, -57000.0, 'EXPENSE', 'VCB.Cafe sang voi ban CASH25102023', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0893, 'CASH25102023', 'EMAIL', '2026-08-09 20:47:00+07'),
(458, 2026080908, 1, 1, 5, -102000.0, 'EXPENSE', 'Tra sua Phuc Long VCB48398732', 'Trà sữa Phúc Long', False, False, 0.047, 'VCB48398732', 'CSV', '2026-08-09 08:51:00+07'),
(459, 2026081017, 7, 1, 7, -182000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan VCB33112256', 'Vé xem phim CGV', False, False, 0.0966, 'VCB33112256', 'EMAIL', '2026-08-10 17:53:00+07'),
(460, 2026081015, 5, 1, NULL, -137000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc VCB63122402', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1144, 'VCB63122402', 'EMAIL', '2026-08-10 15:27:00+07'),
(461, 2026081113, 1, 3, 4, -48000.0, 'EXPENSE', 'Phuc Long tra sua MoMo51734908', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1059, 'MoMo51734908', 'TELEGRAM', '2026-08-11 13:24:00+07'),
(462, 2026081112, 1, 4, 6, -221000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.0947, 'CASH53066216', 'CSV', '2026-08-11 12:15:00+07'),
(463, 2026081117, 1, 2, NULL, -59000.0, 'EXPENSE', 'An trua dong nghiep MBBank64649480', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1314, 'MBBank64649480', 'TELEGRAM', '2026-08-11 17:13:00+07'),
(464, 2026081211, 3, 3, 9, -780000.0, 'EXPENSE', 'MOMO-HOADON-EVN.MOMO79158328.Tien dien thang 08', 'Hóa đơn tiền điện EVN tháng 08', False, False, 0.0, 'MOMO79158328', 'EMAIL', '2026-08-12 11:10:00+07'),
(465, 2026081219, 5, 4, NULL, -187000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc CASH28206610', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.037, 'CASH28206610', 'EMAIL', '2026-08-12 19:22:00+07'),
(466, 2026081307, 1, 4, NULL, -47000.0, 'EXPENSE', 'Bun cha trua CASH16785951', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0484, 'CASH16785951', 'EMAIL', '2026-08-13 07:39:00+07'),
(467, 2026081315, 6, 1, 2, -454000.0, 'EXPENSE', 'Lazada don hang gia dung VCB14102122', 'Mua sắm online Lazada', False, False, 0.0932, 'VCB14102122', 'CSV', '2026-08-13 15:21:00+07'),
(468, 2026081320, 6, 3, 1, -291000.0, 'EXPENSE', 'Shopee thanh toan do gia dung MoMo56204319', 'Mua sắm online Shopee', False, False, 0.1263, 'MoMo56204319', 'TELEGRAM', '2026-08-13 20:15:00+07'),
(469, 2026081407, 4, 2, NULL, -78000.0, 'EXPENSE', 'Do xang Petrolimex MBBank86807176', 'Đổ xăng xe máy', False, False, 0.0415, 'MBBank86807176', 'TELEGRAM', '2026-08-14 07:23:00+07'),
(470, 2026081519, 4, 1, NULL, -112000.0, 'EXPENSE', 'Do xang Petrolimex VCB11194267', 'Đổ xăng xe máy', False, False, 0.0342, 'VCB11194267', 'TELEGRAM', '2026-08-15 19:10:00+07'),
(471, 2026081612, 7, 3, 7, -209000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan MoMo66882385', 'Vé xem phim CGV', False, False, 0.0453, 'MoMo66882385', 'CSV', '2026-08-16 12:39:00+07'),
(472, 2026081720, 6, 4, 2, -307000.0, 'EXPENSE', 'LAZADA VIETNAM CASH88448538', 'Mua sắm online Lazada', False, False, 0.1499, 'CASH88448538', 'TELEGRAM', '2026-08-17 20:33:00+07'),
(473, 2026081721, 6, 3, 2, -918000.0, 'EXPENSE', 'LAZADA VIETNAM MoMo50060760', 'Mua sắm online Lazada', False, False, 0.0189, 'MoMo50060760', 'CSV', '2026-08-17 21:27:00+07'),
(474, 2026081815, 13, 1, NULL, 5000000.0, 'INCOME', 'VCB.VCB95979171.Thanh toan du an freelance website', 'Thu nhập làm thêm dự án Freelance', False, False, 0.0, 'VCB95979171', 'EMAIL', '2026-08-18 15:30:00+07'),
(475, 2026081821, 1, 3, NULL, -50000.0, 'EXPENSE', 'MOMO.Thanh toan an toi MoMo35281262', 'Ăn tối', False, False, 0.136, 'MoMo35281262', 'EMAIL', '2026-08-18 21:48:00+07'),
(476, 2026081821, 4, 3, NULL, -53000.0, 'EXPENSE', 'Tien do xang xe may MoMo28781020', 'Đổ xăng xe máy', False, False, 0.0463, 'MoMo28781020', 'CSV', '2026-08-18 21:36:00+07'),
(477, 2026081815, 4, 1, NULL, -75000.0, 'EXPENSE', 'Tien do xang xe may VCB88252116', 'Đổ xăng xe máy', False, False, 0.1099, 'VCB88252116', 'TELEGRAM', '2026-08-18 15:53:00+07'),
(478, 2026081921, 6, 3, 1, -435000.0, 'EXPENSE', 'SHOPEEPAY.MoMo78090647.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.1327, 'MoMo78090647', 'TELEGRAM', '2026-08-19 21:21:00+07'),
(479, 2026081908, 1, 4, NULL, -89000.0, 'EXPENSE', 'Com rang buoi toi CASH27172371', 'Ăn tối', False, False, 0.1232, 'CASH27172371', 'TELEGRAM', '2026-08-19 08:58:00+07'),
(480, 2026082013, 8, 1, NULL, -436000.0, 'EXPENSE', 'MBVCB.VCB39830361.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.132, 'VCB39830361', 'TELEGRAM', '2026-08-20 13:36:00+07'),
(481, 2026082013, 4, 3, 3, -47000.0, 'EXPENSE', 'GrabBike di lam sang MoMo88593968', 'GrabBike di chuyển', False, False, 0.0759, 'MoMo88593968', 'EMAIL', '2026-08-20 13:50:00+07'),
(482, 2026082020, 7, 1, 7, -161000.0, 'EXPENSE', 'CGV CINEMAS.VCB73380252.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0634, 'VCB73380252', 'TELEGRAM', '2026-08-20 20:29:00+07'),
(483, 2026082114, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB65446317.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB65446317', 'EMAIL', '2026-08-21 14:00:00+07'),
(484, 2026082109, 1, 2, 6, -295000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.0301, 'MBBank55992373', 'CSV', '2026-08-21 09:55:00+07'),
(485, 2026082217, 1, 3, 5, -110000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long MoMo94695784', 'Trà sữa Phúc Long', False, False, 0.0988, 'MoMo94695784', 'CSV', '2026-08-22 17:10:00+07'),
(486, 2026082309, 1, 2, NULL, -61000.0, 'EXPENSE', 'MB.MBBank75709924.Tien an trua com van phong', 'Cơm trưa văn phòng / Bún chả', False, False, 0.096, 'MBBank75709924', 'EMAIL', '2026-08-23 09:50:00+07'),
(487, 2026082315, 4, 4, NULL, -100000.0, 'EXPENSE', 'Do xang Petrolimex CASH74075580', 'Đổ xăng xe máy', False, False, 0.0847, 'CASH74075580', 'EMAIL', '2026-08-23 15:56:00+07'),
(488, 2026082413, 1, 2, 4, -74000.0, 'EXPENSE', 'MBVCB.MBBank12404661.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1127, 'MBBank12404661', 'TELEGRAM', '2026-08-24 13:24:00+07'),
(489, 2026082413, 5, 3, NULL, -77000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MoMo27304799', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0924, 'MoMo27304799', 'TELEGRAM', '2026-08-24 13:20:00+07'),
(490, 2026082512, 1, 3, 4, -64000.0, 'EXPENSE', 'HIGHLANDS COFFEE DIGIBANK', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1343, 'MoMo71193393', 'CSV', '2026-08-25 12:18:00+07'),
(491, 2026082613, 6, 2, 1, -543000.0, 'EXPENSE', 'SHOPEEPAY.MBBank32130289.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.0414, 'MBBank32130289', 'EMAIL', '2026-08-26 13:18:00+07'),
(492, 2026082607, 1, 2, NULL, -47000.0, 'EXPENSE', 'Bun cha trua MBBank26530521', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1209, 'MBBank26530521', 'TELEGRAM', '2026-08-26 07:34:00+07'),
(493, 2026082719, 1, 1, NULL, -43000.0, 'EXPENSE', 'MOMO.Thanh toan an toi VCB89715138', 'Ăn tối', False, False, 0.1015, 'VCB89715138', 'EMAIL', '2026-08-27 19:11:00+07'),
(494, 2026082708, 1, 4, 4, -55000.0, 'EXPENSE', 'MBVCB.CASH69634854.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0454, 'CASH69634854', 'TELEGRAM', '2026-08-27 08:54:00+07'),
(495, 2026082711, 1, 1, 6, -301000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.1027, 'VCB50415166', 'EMAIL', '2026-08-27 11:27:00+07'),
(496, 2026082809, 5, 4, NULL, -184000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc CASH24081350', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.026, 'CASH24081350', 'CSV', '2026-08-28 09:16:00+07'),
(497, 2026082811, 6, 2, 1, -669000.0, 'EXPENSE', 'SHOPEEPAY.MBBank45298445.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.1085, 'MBBank45298445', 'CSV', '2026-08-28 11:28:00+07'),
(498, 2026082917, 6, 2, 2, -547000.0, 'EXPENSE', 'LAZADA VIETNAM MBBank74513622', 'Mua sắm online Lazada', False, False, 0.0118, 'MBBank74513622', 'EMAIL', '2026-08-29 17:15:00+07'),
(499, 2026083021, 7, 4, 7, -134000.0, 'EXPENSE', 'CGV CINEMAS.CASH30017834.Ve xem phim', 'Vé xem phim CGV', False, False, 0.1113, 'CASH30017834', 'TELEGRAM', '2026-08-30 21:26:00+07'),
(500, 2026083011, 8, 4, NULL, -388000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.024, 'CASH49731424', 'EMAIL', '2026-08-30 11:21:00+07'),
(501, 2026083012, 1, 3, 4, -58000.0, 'EXPENSE', 'MBVCB.MoMo51970837.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1292, 'MoMo51970837', 'EMAIL', '2026-08-30 12:12:00+07'),
(502, 2026083121, 1, 2, 6, -267000.0, 'EXPENSE', 'Momo thanh toan WinMart+ MBBank54112109', 'Đi chợ / Siêu thị WinMart', False, False, 0.0476, 'MBBank54112109', 'TELEGRAM', '2026-08-31 21:56:00+07'),
(503, 2026090109, 4, 1, 3, -54000.0, 'EXPENSE', 'GrabBike di lam sang VCB63791447', 'GrabBike di chuyển', False, False, 0.127, 'VCB63791447', 'CSV', '2026-09-01 09:54:00+07'),
(504, 2026090219, 2, 1, 8, -3500000.0, 'EXPENSE', 'MBVCB.VCB74188958.Nguyen Van A chuyen tien nha thang 09', 'Thanh toán tiền thuê nhà tháng 09/2026', False, False, 0.0, 'VCB74188958', 'CSV', '2026-09-02 19:20:00+07'),
(505, 2026090209, 8, 1, NULL, -615000.0, 'EXPENSE', 'Uong bia giao luu VCB27785402', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1474, 'VCB27785402', 'EMAIL', '2026-09-02 09:20:00+07'),
(506, 2026090215, 1, 4, 5, -89000.0, 'EXPENSE', 'Tra sua Phuc Long CASH86362294', 'Trà sữa Phúc Long', False, False, 0.0956, 'CASH86362294', 'EMAIL', '2026-09-02 15:59:00+07'),
(507, 2026090321, 1, 2, 4, -62000.0, 'EXPENSE', 'MBVCB.MBBank74837853.Highlands Coffee', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0717, 'MBBank74837853', 'CSV', '2026-09-03 21:14:00+07'),
(508, 2026090321, 1, 3, NULL, -86000.0, 'EXPENSE', 'MOMO.Thanh toan an toi MoMo11658959', 'Ăn tối', False, False, 0.1175, 'MoMo11658959', 'TELEGRAM', '2026-09-03 21:46:00+07'),
(509, 2026090421, 1, 3, NULL, -52000.0, 'EXPENSE', 'Bun cha trua MoMo79672379', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0966, 'MoMo79672379', 'TELEGRAM', '2026-09-04 21:37:00+07'),
(510, 2026090411, 8, 4, NULL, -598000.0, 'EXPENSE', 'Uong bia giao luu CASH56405710', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0639, 'CASH56405710', 'TELEGRAM', '2026-09-04 11:45:00+07'),
(511, 2026090509, 12, 2, 10, 22000000.0, 'INCOME', 'CTY CP CONG NGHE ALPHA TRA LUONG THANG 09.MB92263926', 'Nhận lương tháng 09/2026 từ Công ty Alpha', False, False, 0.0, 'MB92263926', 'EMAIL', '2026-09-05 09:15:00+07'),
(512, 2026090610, 10, 2, NULL, -2500000.0, 'EXPENSE', 'MB.MB17323740.Trich gui tiet kiem online ky han 6 thang', 'Trích gửi tiết kiệm online định kỳ', False, False, 0.0, 'MB17323740', 'EMAIL', '2026-09-06 10:00:00+07'),
(513, 2026090519, 1, 4, 6, -167000.0, 'EXPENSE', 'WINMART.CASH76549837.Sieu thi mua do an', 'Đi chợ / Siêu thị WinMart', False, False, 0.0549, 'CASH76549837', 'CSV', '2026-09-05 19:31:00+07'),
(514, 2026090619, 1, 2, 4, -72000.0, 'EXPENSE', 'Phuc Long tra sua MBBank83886264', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1244, 'MBBank83886264', 'CSV', '2026-09-06 19:15:00+07'),
(515, 2026090617, 6, 4, 1, -643000.0, 'EXPENSE', 'Shopee thanh toan do gia dung CASH21813825', 'Mua sắm online Shopee', False, False, 0.0266, 'CASH21813825', 'CSV', '2026-09-06 17:41:00+07'),
(516, 2026090621, 5, 1, NULL, -156000.0, 'EXPENSE', 'Mua vitamin C thuoc cam VCB23776553', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.088, 'VCB23776553', 'EMAIL', '2026-09-06 21:10:00+07'),
(517, 2026090714, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB22199793.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB22199793', 'EMAIL', '2026-09-07 14:00:00+07'),
(518, 2026090721, 7, 3, 7, -257000.0, 'EXPENSE', 'CGV CINEMAS.MoMo78227936.Ve xem phim', 'Vé xem phim CGV', False, False, 0.104, 'MoMo78227936', 'TELEGRAM', '2026-09-07 21:31:00+07'),
(519, 2026090707, 4, 2, 3, -50000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE MBBank70996586', 'GrabBike di chuyển', False, False, 0.094, 'MBBank70996586', 'TELEGRAM', '2026-09-07 07:55:00+07'),
(520, 2026090817, 5, 1, NULL, -249000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc VCB23077775', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0578, 'VCB23077775', 'EMAIL', '2026-09-08 17:50:00+07'),
(521, 2026090819, 1, 3, NULL, -43000.0, 'EXPENSE', 'An toi pho bo MoMo24270328', 'Ăn tối', False, False, 0.0297, 'MoMo24270328', 'CSV', '2026-09-08 19:55:00+07'),
(522, 2026090908, 4, 3, NULL, -76000.0, 'EXPENSE', 'Do xang Petrolimex MoMo91987136', 'Đổ xăng xe máy', False, False, 0.1402, 'MoMo91987136', 'EMAIL', '2026-09-09 08:35:00+07'),
(523, 2026090917, 1, 2, NULL, -39000.0, 'EXPENSE', 'An trua dong nghiep MBBank55356673', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1397, 'MBBank55356673', 'EMAIL', '2026-09-09 17:53:00+07'),
(524, 2026091017, 6, 2, 1, -125000.0, 'EXPENSE', 'MOMO SHOPEE MBBank76951647', 'Mua sắm online Shopee', False, False, 0.0168, 'MBBank76951647', 'TELEGRAM', '2026-09-10 17:37:00+07'),
(525, 2026091017, 7, 2, 7, -156000.0, 'EXPENSE', 'CGV CINEMAS.MBBank87652255.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0642, 'MBBank87652255', 'EMAIL', '2026-09-10 17:48:00+07'),
(526, 2026091119, 4, 4, 3, -68000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE CASH66192230', 'GrabBike di chuyển', False, False, 0.0483, 'CASH66192230', 'EMAIL', '2026-09-11 19:31:00+07'),
(527, 2026091117, 1, 2, NULL, -67000.0, 'EXPENSE', 'MOMO.Thanh toan an toi MBBank28546206', 'Ăn tối', False, False, 0.1341, 'MBBank28546206', 'TELEGRAM', '2026-09-11 17:42:00+07'),
(528, 2026091211, 3, 3, 9, -890000.0, 'EXPENSE', 'MOMO-HOADON-EVN.MOMO50119441.Tien dien thang 09', 'Hóa đơn tiền điện EVN tháng 09', False, False, 0.0, 'MOMO50119441', 'EMAIL', '2026-09-12 11:10:00+07'),
(529, 2026091221, 6, 2, 2, -420000.0, 'EXPENSE', 'Lazada don hang gia dung MBBank36962876', 'Mua sắm online Lazada', False, False, 0.0583, 'MBBank36962876', 'TELEGRAM', '2026-09-12 21:53:00+07'),
(530, 2026091221, 1, 2, 6, -249000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.1165, 'MBBank77631432', 'EMAIL', '2026-09-12 21:45:00+07'),
(531, 2026091321, 7, 4, 7, -185000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan CASH81659221', 'Vé xem phim CGV', False, False, 0.0832, 'CASH81659221', 'EMAIL', '2026-09-13 21:11:00+07'),
(532, 2026091309, 4, 1, NULL, -57000.0, 'EXPENSE', 'Do xang Petrolimex VCB99959993', 'Đổ xăng xe máy', False, False, 0.115, 'VCB99959993', 'CSV', '2026-09-13 09:20:00+07'),
(533, 2026091412, 8, 2, NULL, -612000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1155, 'MBBank18325904', 'EMAIL', '2026-09-14 12:12:00+07'),
(534, 2026091417, 4, 1, 3, -85000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE VCB92692727', 'GrabBike di chuyển', False, False, 0.0887, 'VCB92692727', 'TELEGRAM', '2026-09-14 17:24:00+07'),
(535, 2026091421, 5, 4, NULL, -184000.0, 'EXPENSE', 'Mua vitamin C thuoc cam CASH41889524', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.103, 'CASH41889524', 'TELEGRAM', '2026-09-14 21:34:00+07'),
(536, 2026091513, 8, 1, NULL, -640000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0969, 'VCB11740164', 'EMAIL', '2026-09-15 13:59:00+07'),
(537, 2026091511, 6, 3, 1, -693000.0, 'EXPENSE', 'MOMO SHOPEE MoMo88971743', 'Mua sắm online Shopee', False, False, 0.0375, 'MoMo88971743', 'TELEGRAM', '2026-09-15 11:56:00+07'),
(538, 2026091617, 1, 2, NULL, -52000.0, 'EXPENSE', 'An toi pho bo MBBank19995059', 'Ăn tối', False, False, 0.0819, 'MBBank19995059', 'TELEGRAM', '2026-09-16 17:34:00+07'),
(539, 2026091615, 1, 3, 4, -47000.0, 'EXPENSE', 'VCB.Cafe sang voi ban MoMo84705402', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0918, 'MoMo84705402', 'EMAIL', '2026-09-16 15:26:00+07'),
(540, 2026091613, 1, 4, 4, -33000.0, 'EXPENSE', 'VCB.Cafe sang voi ban CASH30777669', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0936, 'CASH30777669', 'CSV', '2026-09-16 13:59:00+07'),
(541, 2026091721, 7, 3, 7, -254000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan MoMo75840632', 'Vé xem phim CGV', False, False, 0.1198, 'MoMo75840632', 'EMAIL', '2026-09-17 21:30:00+07'),
(542, 2026091711, 6, 2, 2, -271000.0, 'EXPENSE', 'LAZADA VIETNAM MBBank79874593', 'Mua sắm online Lazada', False, False, 0.086, 'MBBank79874593', 'CSV', '2026-09-17 11:35:00+07'),
(543, 2026091713, 1, 2, 5, -88000.0, 'EXPENSE', 'Tra sua Phuc Long MBBank38635863', 'Trà sữa Phúc Long', False, False, 0.0605, 'MBBank38635863', 'CSV', '2026-09-17 13:23:00+07'),
(544, 2026091819, 7, 4, 7, -112000.0, 'EXPENSE', 'CGV CINEMAS.CASH85341065.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0584, 'CASH85341065', 'TELEGRAM', '2026-09-18 19:25:00+07'),
(545, 2026091820, 8, 2, NULL, -608000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1382, 'MBBank15352233', 'CSV', '2026-09-18 20:17:00+07'),
(546, 2026091812, 4, 3, NULL, -118000.0, 'EXPENSE', 'Tien do xang xe may MoMo13315946', 'Đổ xăng xe máy', False, False, 0.1224, 'MoMo13315946', 'TELEGRAM', '2026-09-18 12:38:00+07'),
(547, 2026091921, 1, 2, NULL, -74000.0, 'EXPENSE', 'An toi pho bo MBBank52991650', 'Ăn tối', False, False, 0.0334, 'MBBank52991650', 'EMAIL', '2026-09-19 21:59:00+07'),
(548, 2026091919, 6, 1, 2, -269000.0, 'EXPENSE', 'LAZADA VIETNAM VCB94145533', 'Mua sắm online Lazada', False, False, 0.0981, 'VCB94145533', 'TELEGRAM', '2026-09-19 19:23:00+07'),
(549, 2026092008, 4, 2, NULL, -107000.0, 'EXPENSE', 'Do xang Petrolimex MBBank82176148', 'Đổ xăng xe máy', False, False, 0.106, 'MBBank82176148', 'TELEGRAM', '2026-09-20 08:11:00+07'),
(550, 2026092013, 6, 1, 1, -197000.0, 'EXPENSE', 'SHOPEEPAY.VCB21746856.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.1212, 'VCB21746856', 'EMAIL', '2026-09-20 13:45:00+07'),
(551, 2026092020, 1, 2, 5, -72000.0, 'EXPENSE', 'Tra sua Phuc Long MBBank44715141', 'Trà sữa Phúc Long', False, False, 0.0982, 'MBBank44715141', 'CSV', '2026-09-20 20:37:00+07'),
(552, 2026092114, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB52467059.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB52467059', 'EMAIL', '2026-09-21 14:00:00+07'),
(553, 2026092108, 8, 1, NULL, -628000.0, 'EXPENSE', 'Uong bia giao luu VCB96090303', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1158, 'VCB96090303', 'EMAIL', '2026-09-21 08:47:00+07'),
(554, 2026092213, 1, 1, 5, -97000.0, 'EXPENSE', 'Tra sua Phuc Long VCB48901209', 'Trà sữa Phúc Long', False, False, 0.0221, 'VCB48901209', 'TELEGRAM', '2026-09-22 13:58:00+07'),
(555, 2026092315, 4, 1, NULL, -70000.0, 'EXPENSE', 'Do xang Petrolimex VCB73617549', 'Đổ xăng xe máy', False, False, 0.1145, 'VCB73617549', 'EMAIL', '2026-09-23 15:44:00+07'),
(556, 2026092321, 1, 2, NULL, -84000.0, 'EXPENSE', 'MOMO.Thanh toan an toi MBBank50004466', 'Ăn tối', False, False, 0.0622, 'MBBank50004466', 'TELEGRAM', '2026-09-23 21:10:00+07'),
(557, 2026092319, 6, 2, 2, -244000.0, 'EXPENSE', 'LAZADA VIETNAM MBBank26540343', 'Mua sắm online Lazada', False, False, 0.0935, 'MBBank26540343', 'TELEGRAM', '2026-09-23 19:44:00+07'),
(558, 2026092412, 1, 2, 5, -59000.0, 'EXPENSE', 'Tra sua Phuc Long MBBank56150987', 'Trà sữa Phúc Long', False, False, 0.1292, 'MBBank56150987', 'TELEGRAM', '2026-09-24 12:19:00+07'),
(559, 2026092409, 1, 2, 6, -213000.0, 'EXPENSE', 'WINMART.MBBank92796892.Sieu thi mua do an', 'Đi chợ / Siêu thị WinMart', False, False, 0.0354, 'MBBank92796892', 'EMAIL', '2026-09-24 09:46:00+07'),
(560, 2026092517, 6, 1, 2, -904000.0, 'EXPENSE', 'LAZADA VIETNAM VCB49010740', 'Mua sắm online Lazada', False, False, 0.0237, 'VCB49010740', 'CSV', '2026-09-25 17:56:00+07'),
(561, 2026092517, 7, 3, 7, -144000.0, 'EXPENSE', 'CGV CINEMAS.MoMo57934299.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0499, 'MoMo57934299', 'EMAIL', '2026-09-25 17:14:00+07'),
(562, 2026092513, 1, 4, NULL, -46000.0, 'EXPENSE', 'Bun cha trua CASH70484679', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0528, 'CASH70484679', 'TELEGRAM', '2026-09-25 13:47:00+07'),
(563, 2026092613, 7, 3, 7, -154000.0, 'EXPENSE', 'CGV CINEMAS.MoMo67486445.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0445, 'MoMo67486445', 'CSV', '2026-09-26 13:24:00+07'),
(564, 2026092715, 8, 3, NULL, -320000.0, 'EXPENSE', 'Uong bia giao luu MoMo58249394', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0564, 'MoMo58249394', 'TELEGRAM', '2026-09-27 15:40:00+07'),
(565, 2026092717, 6, 3, 1, -631000.0, 'EXPENSE', 'MOMO SHOPEE MoMo50999730', 'Mua sắm online Shopee', False, False, 0.0346, 'MoMo50999730', 'EMAIL', '2026-09-27 17:48:00+07'),
(566, 2026092809, 1, 2, NULL, -88000.0, 'EXPENSE', 'MOMO.Thanh toan an toi MBBank45330756', 'Ăn tối', False, False, 0.1118, 'MBBank45330756', 'EMAIL', '2026-09-28 09:11:00+07'),
(567, 2026092907, 8, 4, NULL, -362000.0, 'EXPENSE', 'MBVCB.CASH89193333.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0465, 'CASH89193333', 'TELEGRAM', '2026-09-29 07:44:00+07'),
(568, 2026092921, 6, 2, 1, -532000.0, 'EXPENSE', 'SHOPEEPAY.MBBank59099345.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.1127, 'MBBank59099345', 'TELEGRAM', '2026-09-29 21:28:00+07'),
(569, 2026092917, 1, 1, 6, -271000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.1028, 'VCB63255602', 'EMAIL', '2026-09-29 17:49:00+07'),
(570, 2026093009, 6, 4, 2, -388000.0, 'EXPENSE', 'LAZADA VIETNAM CASH31370471', 'Mua sắm online Lazada', False, False, 0.1125, 'CASH31370471', 'TELEGRAM', '2026-09-30 09:32:00+07'),
(571, 2026093011, 1, 4, 4, -34000.0, 'EXPENSE', 'HIGHLANDS COFFEE DIGIBANK', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0428, 'CASH41104946', 'CSV', '2026-09-30 11:52:00+07'),
(572, 2026100115, 4, 4, 3, -31000.0, 'EXPENSE', 'GRAB* VIETNAM CASH71021210', 'GrabBike di chuyển', False, False, 0.0554, 'CASH71021210', 'TELEGRAM', '2026-10-01 15:55:00+07'),
(573, 2026100219, 2, 1, 8, -3500000.0, 'EXPENSE', 'MBVCB.VCB79977486.Nguyen Van A chuyen tien nha thang 10', 'Thanh toán tiền thuê nhà tháng 10/2026', False, False, 0.0, 'VCB79977486', 'CSV', '2026-10-02 19:20:00+07'),
(574, 2026100212, 1, 2, NULL, -83000.0, 'EXPENSE', 'Com rang buoi toi MBBank60554391', 'Ăn tối', False, False, 0.0923, 'MBBank60554391', 'CSV', '2026-10-02 12:14:00+07'),
(575, 2026100212, 6, 4, 2, -741000.0, 'EXPENSE', 'Lazada don hang gia dung CASH39917031', 'Mua sắm online Lazada', False, False, 0.1244, 'CASH39917031', 'CSV', '2026-10-02 12:32:00+07'),
(576, 2026100320, 6, 1, 1, -266000.0, 'EXPENSE', 'Shopee thanh toan do gia dung VCB77355419', 'Mua sắm online Shopee', False, False, 0.0422, 'VCB77355419', 'EMAIL', '2026-10-03 20:42:00+07'),
(577, 2026100312, 8, 2, NULL, -348000.0, 'EXPENSE', 'MBVCB.MBBank30164926.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0943, 'MBBank30164926', 'CSV', '2026-10-03 12:17:00+07'),
(578, 2026100413, 4, 1, NULL, -113000.0, 'EXPENSE', 'Tien do xang xe may VCB74628070', 'Đổ xăng xe máy', False, False, 0.0927, 'VCB74628070', 'EMAIL', '2026-10-04 13:51:00+07'),
(579, 2026100407, 4, 2, NULL, -67000.0, 'EXPENSE', 'Do xang Petrolimex MBBank15790734', 'Đổ xăng xe máy', False, False, 0.0981, 'MBBank15790734', 'EMAIL', '2026-10-04 07:12:00+07'),
(580, 2026100509, 12, 2, 10, 22000000.0, 'INCOME', 'CTY CP CONG NGHE ALPHA TRA LUONG THANG 10.MB86808685', 'Nhận lương tháng 10/2026 từ Công ty Alpha', False, False, 0.0, 'MB86808685', 'EMAIL', '2026-10-05 09:15:00+07'),
(581, 2026100610, 10, 2, NULL, -2500000.0, 'EXPENSE', 'MB.MB29711900.Trich gui tiet kiem online ky han 6 thang', 'Trích gửi tiết kiệm online định kỳ', False, False, 0.0, 'MB29711900', 'EMAIL', '2026-10-06 10:00:00+07'),
(582, 2026100509, 1, 4, NULL, -77000.0, 'EXPENSE', 'MOMO.Thanh toan an toi CASH90444404', 'Ăn tối', False, False, 0.133, 'CASH90444404', 'EMAIL', '2026-10-05 09:56:00+07'),
(583, 2026100608, 1, 2, NULL, -80000.0, 'EXPENSE', 'Com rang buoi toi MBBank70291054', 'Ăn tối', False, False, 0.0339, 'MBBank70291054', 'CSV', '2026-10-06 08:36:00+07'),
(584, 2026100609, 7, 2, 7, -244000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan MBBank93646063', 'Vé xem phim CGV', False, False, 0.1114, 'MBBank93646063', 'EMAIL', '2026-10-06 09:31:00+07'),
(585, 2026100714, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB70863732.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB70863732', 'EMAIL', '2026-10-07 14:00:00+07'),
(586, 2026100711, 1, 4, 5, -54000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long CASH61735818', 'Trà sữa Phúc Long', False, False, 0.0383, 'CASH61735818', 'EMAIL', '2026-10-07 11:42:00+07'),
(587, 2026100715, 8, 2, NULL, -300000.0, 'EXPENSE', 'MBVCB.MBBank91270313.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1362, 'MBBank91270313', 'CSV', '2026-10-07 15:48:00+07'),
(588, 2026100819, 6, 1, 2, -706000.0, 'EXPENSE', 'LAZADA VIETNAM VCB22507745', 'Mua sắm online Lazada', False, False, 0.0855, 'VCB22507745', 'TELEGRAM', '2026-10-08 19:10:00+07'),
(589, 2026100921, 8, 4, NULL, -471000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1077, 'CASH80067590', 'EMAIL', '2026-10-09 21:37:00+07'),
(590, 2026100917, 1, 4, NULL, -54000.0, 'EXPENSE', 'Bun cha trua CASH57045704', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0907, 'CASH57045704', 'TELEGRAM', '2026-10-09 17:37:00+07'),
(591, 2026100912, 1, 4, 6, -124000.0, 'EXPENSE', 'Momo thanh toan WinMart+ CASH41207351', 'Đi chợ / Siêu thị WinMart', False, False, 0.1327, 'CASH41207351', 'TELEGRAM', '2026-10-09 12:36:00+07'),
(592, 2026101007, 1, 1, 4, -30000.0, 'EXPENSE', 'Phuc Long tra sua VCB79761254', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0388, 'VCB79761254', 'TELEGRAM', '2026-10-10 07:30:00+07'),
(593, 2026101109, 1, 4, 5, -83000.0, 'EXPENSE', 'Tra sua Phuc Long CASH97453041', 'Trà sữa Phúc Long', False, False, 0.1297, 'CASH97453041', 'CSV', '2026-10-11 09:37:00+07'),
(594, 2026101113, 7, 3, 7, -163000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan MoMo63345392', 'Vé xem phim CGV', False, False, 0.1197, 'MoMo63345392', 'TELEGRAM', '2026-10-11 13:40:00+07'),
(595, 2026101211, 3, 3, 9, -890000.0, 'EXPENSE', 'MOMO-HOADON-EVN.MOMO33987338.Tien dien thang 10', 'Hóa đơn tiền điện EVN tháng 10', False, False, 0.0, 'MOMO33987338', 'EMAIL', '2026-10-12 11:10:00+07'),
(596, 2026101212, 6, 3, 1, -481000.0, 'EXPENSE', 'MOMO SHOPEE MoMo87531025', 'Mua sắm online Shopee', False, False, 0.113, 'MoMo87531025', 'CSV', '2026-10-12 12:52:00+07'),
(597, 2026101211, 1, 4, 5, -52000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long CASH31715773', 'Trà sữa Phúc Long', False, False, 0.0661, 'CASH31715773', 'TELEGRAM', '2026-10-12 11:31:00+07'),
(598, 2026101321, 7, 1, 7, -212000.0, 'EXPENSE', 'CGV CINEMAS.VCB31573890.Ve xem phim', 'Vé xem phim CGV', False, False, 0.1253, 'VCB31573890', 'EMAIL', '2026-10-13 21:40:00+07'),
(599, 2026101315, 7, 1, 7, -179000.0, 'EXPENSE', 'CGV CINEMAS.VCB18600733.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0212, 'VCB18600733', 'CSV', '2026-10-13 15:12:00+07'),
(600, 2026101315, 5, 4, NULL, -222000.0, 'EXPENSE', 'Mua vitamin C thuoc cam CASH92405066', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1449, 'CASH92405066', 'TELEGRAM', '2026-10-13 15:13:00+07'),
(601, 2026101421, 1, 4, 6, -86000.0, 'EXPENSE', 'WINMART.CASH68917831.Sieu thi mua do an', 'Đi chợ / Siêu thị WinMart', False, False, 0.1403, 'CASH68917831', 'TELEGRAM', '2026-10-14 21:43:00+07'),
(602, 2026101411, 1, 1, NULL, -73000.0, 'EXPENSE', 'MOMO.Thanh toan an toi VCB90465529', 'Ăn tối', False, False, 0.0424, 'VCB90465529', 'TELEGRAM', '2026-10-14 11:20:00+07'),
(603, 2026101407, 8, 3, NULL, -593000.0, 'EXPENSE', 'MBVCB.MoMo42112480.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0222, 'MoMo42112480', 'EMAIL', '2026-10-14 07:27:00+07'),
(604, 2026101521, 4, 4, 3, -66000.0, 'EXPENSE', 'GRAB* VIETNAM CASH64418707', 'GrabBike di chuyển', False, False, 0.0122, 'CASH64418707', 'TELEGRAM', '2026-10-15 21:55:00+07'),
(605, 2026101508, 1, 3, 5, -105000.0, 'EXPENSE', 'Tra sua Phuc Long MoMo85042992', 'Trà sữa Phúc Long', False, False, 0.1449, 'MoMo85042992', 'CSV', '2026-10-15 08:27:00+07'),
(606, 2026101617, 1, 4, NULL, -35000.0, 'EXPENSE', 'An trua dong nghiep CASH87162674', 'Cơm trưa văn phòng / Bún chả', False, False, 0.067, 'CASH87162674', 'EMAIL', '2026-10-16 17:16:00+07'),
(607, 2026101712, 6, 3, 2, -738000.0, 'EXPENSE', 'Lazada don hang gia dung MoMo25704681', 'Mua sắm online Lazada', False, False, 0.1238, 'MoMo25704681', 'TELEGRAM', '2026-10-17 12:46:00+07'),
(608, 2026101717, 1, 4, NULL, -72000.0, 'EXPENSE', 'An toi pho bo CASH85587210', 'Ăn tối', False, False, 0.1446, 'CASH85587210', 'CSV', '2026-10-17 17:39:00+07'),
(609, 2026101815, 13, 1, NULL, 4200000.0, 'INCOME', 'VCB.VCB71836850.Thanh toan du an freelance website', 'Thu nhập làm thêm dự án Freelance', False, False, 0.0, 'VCB71836850', 'EMAIL', '2026-10-18 15:30:00+07'),
(610, 2026101808, 6, 3, 1, -521000.0, 'EXPENSE', 'MOMO SHOPEE MoMo19066979', 'Mua sắm online Shopee', False, False, 0.1048, 'MoMo19066979', 'EMAIL', '2026-10-18 08:24:00+07'),
(611, 2026101815, 4, 3, 3, -63000.0, 'EXPENSE', 'GRAB* VIETNAM MoMo79324022', 'GrabBike di chuyển', False, False, 0.1265, 'MoMo79324022', 'TELEGRAM', '2026-10-18 15:25:00+07'),
(612, 2026101808, 1, 4, NULL, -45000.0, 'EXPENSE', 'MOMO.Thanh toan an toi CASH55901507', 'Ăn tối', False, False, 0.0767, 'CASH55901507', 'EMAIL', '2026-10-18 08:32:00+07'),
(613, 2026101912, 7, 2, 7, -241000.0, 'EXPENSE', 'CGV CINEMAS.MBBank35523849.Ve xem phim', 'Vé xem phim CGV', False, False, 0.113, 'MBBank35523849', 'EMAIL', '2026-10-19 12:26:00+07'),
(614, 2026102011, 1, 3, NULL, -61000.0, 'EXPENSE', 'MB.MoMo30937370.Tien an trua com van phong', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1388, 'MoMo30937370', 'EMAIL', '2026-10-20 11:53:00+07'),
(615, 2026102114, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB99043272.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB99043272', 'EMAIL', '2026-10-21 14:00:00+07'),
(616, 2026102119, 1, 1, 4, -54000.0, 'EXPENSE', 'HIGHLANDS COFFEE DIGIBANK', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1357, 'VCB74732147', 'CSV', '2026-10-21 19:46:00+07'),
(617, 2026102117, 1, 2, NULL, -58000.0, 'EXPENSE', 'Com rang buoi toi MBBank78603195', 'Ăn tối', False, False, 0.115, 'MBBank78603195', 'EMAIL', '2026-10-21 17:18:00+07'),
(618, 2026102217, 4, 1, NULL, -96000.0, 'EXPENSE', 'Tien do xang xe may VCB77441081', 'Đổ xăng xe máy', False, False, 0.1186, 'VCB77441081', 'TELEGRAM', '2026-10-22 17:39:00+07'),
(619, 2026102319, 5, 4, NULL, -231000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc CASH52365995', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1044, 'CASH52365995', 'EMAIL', '2026-10-23 19:34:00+07'),
(620, 2026102308, 7, 3, 7, -178000.0, 'EXPENSE', 'CGV CINEMAS.MoMo58533442.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0468, 'MoMo58533442', 'TELEGRAM', '2026-10-23 08:27:00+07'),
(621, 2026102320, 6, 3, 1, -313000.0, 'EXPENSE', 'Shopee thanh toan do gia dung MoMo59113508', 'Mua sắm online Shopee', False, False, 0.0395, 'MoMo59113508', 'CSV', '2026-10-23 20:54:00+07'),
(622, 2026102415, 4, 3, 3, -40000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE MoMo70495821', 'GrabBike di chuyển', False, False, 0.1471, 'MoMo70495821', 'EMAIL', '2026-10-24 15:53:00+07'),
(623, 2026102408, 1, 3, NULL, -53000.0, 'EXPENSE', 'An trua dong nghiep MoMo41649234', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0374, 'MoMo41649234', 'CSV', '2026-10-24 08:57:00+07'),
(624, 2026102509, 1, 4, 4, -39000.0, 'EXPENSE', 'HIGHLANDS COFFEE DIGIBANK', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.052, 'CASH77054885', 'CSV', '2026-10-25 09:45:00+07'),
(625, 2026102615, 1, 1, 4, -34000.0, 'EXPENSE', 'VCB.Cafe sang voi ban VCB31923376', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0767, 'VCB31923376', 'CSV', '2026-10-26 15:50:00+07'),
(626, 2026102617, 1, 3, 5, -69000.0, 'EXPENSE', 'Tra sua Phuc Long MoMo44865621', 'Trà sữa Phúc Long', False, False, 0.088, 'MoMo44865621', 'TELEGRAM', '2026-10-26 17:26:00+07'),
(627, 2026102607, 4, 4, 3, -51000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE CASH26272220', 'GrabBike di chuyển', False, False, 0.0379, 'CASH26272220', 'TELEGRAM', '2026-10-26 07:46:00+07'),
(628, 2026102709, 6, 3, 2, -541000.0, 'EXPENSE', 'Lazada don hang gia dung MoMo57661928', 'Mua sắm online Lazada', False, False, 0.0726, 'MoMo57661928', 'TELEGRAM', '2026-10-27 09:15:00+07'),
(629, 2026102720, 4, 3, NULL, -69000.0, 'EXPENSE', 'Do xang Petrolimex MoMo72243750', 'Đổ xăng xe máy', False, False, 0.1231, 'MoMo72243750', 'TELEGRAM', '2026-10-27 20:31:00+07'),
(630, 2026102820, 7, 4, 7, -131000.0, 'EXPENSE', 'CGV CINEMAS.CASH19575640.Ve xem phim', 'Vé xem phim CGV', False, False, 0.042, 'CASH19575640', 'CSV', '2026-10-28 20:30:00+07'),
(631, 2026102812, 8, 3, NULL, -588000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1343, 'MoMo91253395', 'CSV', '2026-10-28 12:59:00+07'),
(632, 2026102920, 4, 4, 3, -39000.0, 'EXPENSE', 'GRAB* VIETNAM CASH65564671', 'GrabBike di chuyển', False, False, 0.0275, 'CASH65564671', 'EMAIL', '2026-10-29 20:25:00+07'),
(633, 2026102912, 8, 1, NULL, -338000.0, 'EXPENSE', 'Camp tien lau nuong cung nhom ban', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0234, 'VCB38262427', 'EMAIL', '2026-10-29 12:40:00+07'),
(634, 2026102907, 6, 1, 2, -749000.0, 'EXPENSE', 'LAZADA VIETNAM VCB63286118', 'Mua sắm online Lazada', False, False, 0.0467, 'VCB63286118', 'EMAIL', '2026-10-29 07:19:00+07'),
(635, 2026103012, 4, 2, NULL, -87000.0, 'EXPENSE', 'Tien do xang xe may MBBank43204998', 'Đổ xăng xe máy', False, False, 0.0277, 'MBBank43204998', 'TELEGRAM', '2026-10-30 12:43:00+07'),
(636, 2026103107, 1, 3, 4, -61000.0, 'EXPENSE', 'Phuc Long tra sua MoMo53647781', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.1409, 'MoMo53647781', 'TELEGRAM', '2026-10-31 07:45:00+07'),
(637, 2026103109, 6, 2, 1, -747000.0, 'EXPENSE', 'Shopee thanh toan do gia dung MBBank89299984', 'Mua sắm online Shopee', False, False, 0.1148, 'MBBank89299984', 'TELEGRAM', '2026-10-31 09:46:00+07'),
(638, 2026103119, 4, 3, NULL, -113000.0, 'EXPENSE', 'Do xang Petrolimex MoMo56596140', 'Đổ xăng xe máy', False, False, 0.0719, 'MoMo56596140', 'EMAIL', '2026-10-31 19:33:00+07'),
(639, 2026110112, 1, 1, 6, -151000.0, 'EXPENSE', 'Momo thanh toan WinMart+ VCB10012394', 'Đi chợ / Siêu thị WinMart', False, False, 0.0757, 'VCB10012394', 'CSV', '2026-11-01 12:10:00+07'),
(640, 2026110117, 5, 4, NULL, -52000.0, 'EXPENSE', 'Mua vitamin C thuoc cam CASH50213043', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0936, 'CASH50213043', 'CSV', '2026-11-01 17:10:00+07'),
(641, 2026110219, 2, 1, 8, -3500000.0, 'EXPENSE', 'MBVCB.VCB83579795.Nguyen Van A chuyen tien nha thang 11', 'Thanh toán tiền thuê nhà tháng 11/2026', False, False, 0.0, 'VCB83579795', 'CSV', '2026-11-02 19:20:00+07'),
(642, 2026110219, 4, 4, NULL, -83000.0, 'EXPENSE', 'Do xang Petrolimex CASH62982727', 'Đổ xăng xe máy', False, False, 0.1132, 'CASH62982727', 'TELEGRAM', '2026-11-02 19:34:00+07'),
(643, 2026110211, 4, 3, NULL, -105000.0, 'EXPENSE', 'Do xang Petrolimex MoMo20631350', 'Đổ xăng xe máy', False, False, 0.117, 'MoMo20631350', 'TELEGRAM', '2026-11-02 11:49:00+07'),
(644, 2026110312, 8, 3, NULL, -640000.0, 'EXPENSE', 'Uong bia giao luu MoMo97034430', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.0678, 'MoMo97034430', 'CSV', '2026-11-03 12:14:00+07'),
(645, 2026110309, 1, 3, 6, -319000.0, 'EXPENSE', 'Di cho WinMart thuc pham', 'Đi chợ / Siêu thị WinMart', False, False, 0.0481, 'MoMo24811778', 'CSV', '2026-11-03 09:49:00+07'),
(646, 2026110311, 6, 3, 1, -280000.0, 'EXPENSE', 'SHOPEEPAY.MoMo12603206.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.0131, 'MoMo12603206', 'TELEGRAM', '2026-11-03 11:16:00+07'),
(647, 2026110417, 1, 1, 6, -127000.0, 'EXPENSE', 'WINMART.VCB41247296.Sieu thi mua do an', 'Đi chợ / Siêu thị WinMart', False, False, 0.0791, 'VCB41247296', 'EMAIL', '2026-11-04 17:31:00+07'),
(648, 2026110509, 12, 2, 10, 22000000.0, 'INCOME', 'CTY CP CONG NGHE ALPHA TRA LUONG THANG 11.MB66404064', 'Nhận lương tháng 11/2026 từ Công ty Alpha', False, False, 0.0, 'MB66404064', 'EMAIL', '2026-11-05 09:15:00+07'),
(649, 2026110610, 10, 2, NULL, -2500000.0, 'EXPENSE', 'MB.MB51819114.Trich gui tiet kiem online ky han 6 thang', 'Trích gửi tiết kiệm online định kỳ', False, False, 0.0, 'MB51819114', 'EMAIL', '2026-11-06 10:00:00+07'),
(650, 2026110513, 6, 4, 1, -466000.0, 'EXPENSE', 'SHOPEEPAY.CASH14259684.Don hang Shopee', 'Mua sắm online Shopee', False, False, 0.0178, 'CASH14259684', 'EMAIL', '2026-11-05 13:59:00+07'),
(651, 2026110508, 4, 4, NULL, -75000.0, 'EXPENSE', 'Tien do xang xe may CASH34374441', 'Đổ xăng xe máy', False, False, 0.126, 'CASH34374441', 'CSV', '2026-11-05 08:17:00+07'),
(652, 2026110611, 5, 4, NULL, -115000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc CASH69453211', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.0745, 'CASH69453211', 'EMAIL', '2026-11-06 11:59:00+07'),
(653, 2026110619, 1, 2, 5, -71000.0, 'EXPENSE', 'Tra sua Phuc Long MBBank73461570', 'Trà sữa Phúc Long', False, False, 0.0322, 'MBBank73461570', 'CSV', '2026-11-06 19:56:00+07'),
(654, 2026110619, 1, 1, 4, -62000.0, 'EXPENSE', 'HIGHLANDS COFFEE DIGIBANK', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0605, 'VCB43999060', 'EMAIL', '2026-11-06 19:13:00+07'),
(655, 2026110714, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB99482259.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB99482259', 'EMAIL', '2026-11-07 14:00:00+07'),
(656, 2026110711, 1, 4, 5, -46000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long CASH53555463', 'Trà sữa Phúc Long', False, False, 0.0919, 'CASH53555463', 'CSV', '2026-11-07 11:35:00+07'),
(657, 2026110807, 1, 4, 4, -40000.0, 'EXPENSE', 'HIGHLANDS COFFEE DIGIBANK', 'Cà phê sáng Highlands / Phúc Long', False, False, 0.0448, 'CASH90022258', 'EMAIL', '2026-11-08 07:41:00+07'),
(658, 2026110821, 1, 3, 5, -49000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long MoMo93903841', 'Trà sữa Phúc Long', False, False, 0.1002, 'MoMo93903841', 'CSV', '2026-11-08 21:54:00+07'),
(659, 2026110909, 1, 4, 5, -66000.0, 'EXPENSE', 'Tra sua Phuc Long CASH41229060', 'Trà sữa Phúc Long', False, False, 0.1126, 'CASH41229060', 'CSV', '2026-11-09 09:11:00+07'),
(660, 2026110915, 5, 3, NULL, -116000.0, 'EXPENSE', 'Nha thuoc Long Chau mua thuoc MoMo28083446', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1089, 'MoMo28083446', 'CSV', '2026-11-09 15:45:00+07'),
(661, 2026111017, 5, 2, NULL, -99000.0, 'EXPENSE', 'Mua vitamin C thuoc cam MBBank86061419', 'Mua thuốc tây / Nhà thuốc Long Châu', False, False, 0.1125, 'MBBank86061419', 'CSV', '2026-11-10 17:27:00+07'),
(662, 2026111119, 7, 2, 7, -249000.0, 'EXPENSE', 'CGV CINEMAS.MBBank19244458.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0514, 'MBBank19244458', 'CSV', '2026-11-11 19:26:00+07'),
(663, 2026111113, 6, 4, 2, -869000.0, 'EXPENSE', 'Lazada don hang gia dung CASH10096613', 'Mua sắm online Lazada', False, False, 0.036, 'CASH10096613', 'TELEGRAM', '2026-11-11 13:11:00+07'),
(664, 2026111113, 7, 2, 7, -127000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan MBBank53042832', 'Vé xem phim CGV', False, False, 0.0834, 'MBBank53042832', 'EMAIL', '2026-11-11 13:41:00+07'),
(665, 2026111211, 3, 3, 9, -780000.0, 'EXPENSE', 'MOMO-HOADON-EVN.MOMO84016756.Tien dien thang 11', 'Hóa đơn tiền điện EVN tháng 11', False, False, 0.0, 'MOMO84016756', 'EMAIL', '2026-11-12 11:10:00+07'),
(666, 2026111215, 4, 3, 3, -34000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE MoMo24826245', 'GrabBike di chuyển', False, False, 0.0193, 'MoMo24826245', 'TELEGRAM', '2026-11-12 15:18:00+07'),
(667, 2026111207, 1, 2, 6, -334000.0, 'EXPENSE', 'WINMART.MBBank24368701.Sieu thi mua do an', 'Đi chợ / Siêu thị WinMart', False, False, 0.0145, 'MBBank24368701', 'EMAIL', '2026-11-12 07:51:00+07'),
(668, 2026111317, 8, 3, NULL, -442000.0, 'EXPENSE', 'MBVCB.MoMo16588161.Lien hoan an lau cuoi tuan', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1105, 'MoMo16588161', 'TELEGRAM', '2026-11-13 17:10:00+07'),
(669, 2026111321, 1, 4, NULL, -50000.0, 'EXPENSE', 'Bun cha trua CASH20731620', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0605, 'CASH20731620', 'EMAIL', '2026-11-13 21:57:00+07'),
(670, 2026111313, 4, 1, NULL, -85000.0, 'EXPENSE', 'Do xang Petrolimex VCB92803389', 'Đổ xăng xe máy', False, False, 0.0199, 'VCB92803389', 'TELEGRAM', '2026-11-13 13:29:00+07'),
(671, 2026111419, 1, 1, NULL, -59000.0, 'EXPENSE', 'MB.VCB23586205.Tien an trua com van phong', 'Cơm trưa văn phòng / Bún chả', False, False, 0.0639, 'VCB23586205', 'TELEGRAM', '2026-11-14 19:22:00+07'),
(672, 2026111520, 1, 2, NULL, -60000.0, 'EXPENSE', 'Bun cha trua MBBank84950330', 'Cơm trưa văn phòng / Bún chả', False, False, 0.1145, 'MBBank84950330', 'CSV', '2026-11-15 20:59:00+07'),
(673, 2026111520, 8, 3, NULL, -618000.0, 'EXPENSE', 'Uong bia giao luu MoMo71568435', 'Ăn lẩu / Gặp gỡ bạn bè cuối tuần', False, False, 0.1336, 'MoMo71568435', 'CSV', '2026-11-15 20:20:00+07'),
(674, 2026111615, 6, 3, 2, -366000.0, 'EXPENSE', 'Lazada don hang gia dung MoMo98252435', 'Mua sắm online Lazada', False, False, 0.1363, 'MoMo98252435', 'CSV', '2026-11-16 15:45:00+07'),
(675, 2026111613, 4, 4, 3, -56000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE CASH94992144', 'GrabBike di chuyển', False, False, 0.0952, 'CASH94992144', 'CSV', '2026-11-16 13:46:00+07'),
(676, 2026111719, 4, 3, NULL, -109000.0, 'EXPENSE', 'Tien do xang xe may MoMo58319528', 'Đổ xăng xe máy', False, False, 0.01, 'MoMo58319528', 'CSV', '2026-11-17 19:12:00+07'),
(677, 2026111720, 1, 1, NULL, -49000.0, 'EXPENSE', 'Com rang buoi toi VCB79472352', 'Ăn tối', False, False, 0.052, 'VCB79472352', 'EMAIL', '2026-11-17 20:24:00+07'),
(678, 2026111807, 4, 3, 3, -62000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE MoMo84311410', 'GrabBike di chuyển', False, False, 0.1396, 'MoMo84311410', 'TELEGRAM', '2026-11-18 07:19:00+07'),
(679, 2026111913, 6, 2, 1, -398000.0, 'EXPENSE', 'Shopee thanh toan do gia dung MBBank28576833', 'Mua sắm online Shopee', False, False, 0.045, 'MBBank28576833', 'TELEGRAM', '2026-11-19 13:26:00+07'),
(680, 2026112020, 1, 4, 5, -105000.0, 'EXPENSE', 'MOMO thanh toan Phuc Long CASH86378602', 'Trà sữa Phúc Long', False, False, 0.0208, 'CASH86378602', 'TELEGRAM', '2026-11-20 20:30:00+07'),
(681, 2026112009, 6, 4, 1, -220000.0, 'EXPENSE', 'MOMO SHOPEE CASH87340611', 'Mua sắm online Shopee', False, False, 0.0521, 'CASH87340611', 'TELEGRAM', '2026-11-20 09:56:00+07'),
(682, 2026112015, 7, 1, 7, -198000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan VCB17505818', 'Vé xem phim CGV', False, False, 0.0683, 'VCB17505818', 'CSV', '2026-11-20 15:17:00+07'),
(683, 2026112114, 15, 1, NULL, -500000.0, 'TRANSFER', 'VCB.VCB40429530.Nap tien vao Vi MoMo ca nhan', 'Nạp tiền từ Vietcombank vào ví MoMo', True, False, 0.0, 'VCB40429530', 'EMAIL', '2026-11-21 14:00:00+07'),
(684, 2026112107, 7, 4, 7, -190000.0, 'EXPENSE', 'CGV CINEMAS.CASH17264930.Ve xem phim', 'Vé xem phim CGV', False, False, 0.0856, 'CASH17264930', 'CSV', '2026-11-21 07:19:00+07'),
(685, 2026112119, 4, 2, 3, -31000.0, 'EXPENSE', 'GRABFOOD HOAC RIDE MBBank30561818', 'GrabBike di chuyển', False, False, 0.1496, 'MBBank30561818', 'TELEGRAM', '2026-11-21 19:38:00+07'),
(686, 2026112219, 7, 1, 7, -223000.0, 'EXPENSE', 'MOMO CGV Cinema cuoi tuan VCB39807828', 'Vé xem phim CGV', False, False, 0.0307, 'VCB39807828', 'CSV', '2026-11-22 19:31:00+07'),
(687, 2026112217, 1, 1, 5, -71000.0, 'EXPENSE', 'Tra sua Phuc Long VCB83571770', 'Trà sữa Phúc Long', False, False, 0.0658, 'VCB83571770', 'EMAIL', '2026-11-22 17:37:00+07'),
(688, 2026041514, 6, 1, NULL, -14500000.0, 'EXPENSE', 'MBVCB.99182312.Sua chua thay man hinh laptop MacBook Pro tai TTBH', 'Sửa chữa màn hình Laptop MacBook Pro', False, True, 0.945, 'ANOMALY3136', 'EMAIL', '2026-04-15 14:30:00+07'),
(689, 2026082223, 6, 3, 1, -6800000.0, 'EXPENSE', 'SHOPEE-PAY*88312019 Mua may hut bui robot lau nha thong minh', 'Mua máy hút bụi Robot lau nhà', False, True, 0.887, 'ANOMALY3209', 'TELEGRAM', '2026-08-22 23:15:00+07'),
(690, 2026101018, 8, 2, NULL, -5200000.0, 'EXPENSE', 'MB.91028301.Thanh toan bill tiec sinh nhat nha hang Sen Tay Ho', 'Tiệc sinh nhật nhà hàng Sen Tây Hồ', False, True, 0.912, 'ANOMALY8879', 'CSV', '2026-10-10 18:45:00+07'),
(691, 2026063002, 1, 1, NULL, -1250000.0, 'EXPENSE', 'VCB.BATTHUONG.Phi quan ly dich vu ngoai le luc 2h sang', 'Phí dịch vụ bất thường lúc 2h sáng', False, True, 0.985, 'ANOMALY4245', 'EMAIL', '2026-06-30 02:15:00+07');

-- Cập nhật lại giá trị sequence sau khi chèn với ID cụ thể
SELECT setval('fact_transactions_transaction_id_seq', (SELECT MAX(transaction_id) FROM fact_transactions));
