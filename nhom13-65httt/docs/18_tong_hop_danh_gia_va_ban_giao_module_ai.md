# 18. TỔNG HỢP ĐÁNH GIÁ, HƯỚNG DẪN VẬN HÀNH VÀ BÀN GIAO MODULE AI

> **Đề tài:** Hệ thống Quản lý Tài chính Cá nhân Thông minh tích hợp Thu thập Dữ liệu Tự động, AI phân loại và dự báo, trực quan hóa bằng Apache Superset (Nhóm 13 — Lớp 65HTTT).
>
> **Phạm vi bàn giao:** Toàn bộ tầng AI (`src/backend/ai_service/`), tầng AI API (`src/backend/api/routers/ai_routes.py`), cô lập đa người dùng (`user_id`), lập lịch AI (`src/backend/scheduler/cron_jobs.py`), kiểm thử tự động (`src/backend/tests/`) và hệ thống tài liệu kỹ thuật (`docs/10`, `14`, `15`, `16`, `17`, `18`) do **Trương Quốc Thái** phụ trách.
>
> **Ghi chú phân định đóng góp:** Khung kiến trúc và mã nguồn khởi tạo ban đầu do nhóm trưởng **Thiều Quang Gia Bảo** xây dựng; phần nâng cấp bảo mật đa người dùng, hoàn thiện thuật toán NLP 15 lớp, Anomaly Detection, Forecasting/Burn-rate, kiểm thử tự động, benchmark tái lập và tài liệu kỹ thuật là đóng góp của **Trương Quốc Thái**.

---

## 1. Đối Chiếu Phân Công Theo Đề Cương (`docs/05`)

| Hạng mục theo Đề cương | Thành phần triển khai thực tế | Tài liệu chi tiết | Trạng thái |
| :--- | :--- | :--- | :---: |
| **1. NLP phân loại giao dịch tiếng Việt** (KPI $\text{F1} \ge 85\%$) | `vietnamese_text.py`, `rule_based_matcher.py`, `nlp_classifier.py`, `train_classifier.py`, `eval_benchmark.py` (Hybrid Rule-based + Word/Char TF-IDF + Calibrated LinearSVC, 15 danh mục, ràng buộc `INCOME`/`EXPENSE`/`TRANSFER`) | [14_huong_dan_thuat_toan_nlp.md](14_huong_dan_thuat_toan_nlp.md), [15_phuong_phap_danh_gia_nlp.md](15_phuong_phap_danh_gia_nlp.md) | Hoàn thành |
| **2. Phát hiện bất thường** (Isolation Forest + Z-Score $> 2.5\sigma$) | `zscore_detector.py` ($O(N \log N)$, Leave-One-Out, bucket timestamp chống future leakage), `isolation_forest.py` (`batch` vs `historical`, Ensemble Score), `eval_benchmark.py` | [16_huong_dan_va_danh_gia_anomaly_detection.md](16_huong_dan_va_danh_gia_anomaly_detection.md) | Hoàn thành |
| **3. Dự báo dòng tiền 30 ngày & Burn-rate** (KPI $\text{MAPE} < 15\%$, Câu hỏi 4) | `prophet_forecaster.py` (`SARIMAX_ARIMA_v1.1`, tách chi cố định chống double-counting, fallback theo thứ, backtest nhân quả), `burn_rate_analyzer.py`, `eval_benchmark.py` | [17_huong_dan_va_danh_gia_forecasting_burn_rate.md](17_huong_dan_va_danh_gia_forecasting_burn_rate.md) | Hoàn thành |
| **4. Đóng gói FastAPI, Bảo mật & Tích hợp BI** | `ai_routes.py` (JWT bắt buộc, validation `422`, khóa `/train-classifier` `403`), `api/config.py` (chặn `SECRET_KEY` yếu ở production), `cron_jobs.py` (cô lập lỗi theo user/module), kiểm chứng trên PostgreSQL 17 & 8 BI Semantic Views | [10_thiet_ke_module_ai.md](10_thiet_ke_module_ai.md), [13_dac_ta_bi_va_kich_ban_demo.md](13_dac_ta_bi_va_kich_ban_demo.md) | Hoàn thành |

---

## 2. Tổng Hợp Kết Quả Đánh Giá Các Mô Hình AI

> **Cảnh báo học thuật bắt buộc:** Toàn bộ các bộ benchmark đánh giá bên dưới sử dụng **dữ liệu giả lập có kiểm soát** (cố định `seed`, không chứa sao kê cá nhân thật). Kết quả dùng để kiểm chứng thuật toán, chống data leakage và so sánh công bằng với baseline; **không đại diện cho hiệu năng production trên dữ liệu thực tế**.

| Module AI | Tập đánh giá (giả lập) | Chỉ số chính | Kết quả đạt được | So sánh Baseline / Phiên bản cũ | KPI Đề cương |
| :--- | :--- | :--- | :--- | :--- | :---: |
| **NLP Classifier** | Holdout 58 mẫu (`288` mẫu curated, 15 lớp, `StratifiedGroupKFold`) | Weighted F1 / Accuracy | **F1 = 89.80%**, Acc = **89.66%** | Cô lập TF-IDF theo fold, `0` rò rỉ nhóm | Đạt ($\ge 85\%$) |
| **NLP Classifier** | Benchmark độc lập 75 mẫu (15 danh mục × 5) | Weighted F1 / Accuracy | **F1 = 97.31%**, Acc = **97.33%** | Model cũ 13 lớp: F1 **82.13%** (thiếu ID 9, 11) | Đạt ($\ge 85\%$) |
| **Anomaly Detection** | Benchmark 104 giao dịch (10 bất thường, 94 bình thường) | F1 / Precision / Recall | **Ensemble F1 = 0.9474** (`P=1.00, R=0.90, FP=0, FN=1`) | Z-Score đơn lẻ: `F1 = 0.75`; IF `historical`: `F1 = 0.8571` | Đạt |
| **Forecasting (30 ngày)** | 304 ngày / 10 tháng, 3-fold walk-forward 30 ngày (`seed=42`) | Total 30d MAPE / Daily MAE / CI 95% | **30d MAPE = 2.25%**, Daily MAE = **57,550 VND**, CI 95% phủ **93.33%** | Bản cũ (double-counting): **34.96%**; `Moving_Average_30d`: 5.20% (Daily MAE 455k) | Đạt ($< 15\%$) |
| **Forecasting (Tháng)** | 10 tháng đầy đủ, 3 tháng backtest nhân quả (`seed=42`) | Monthly MAPE / sMAPE | **MAPE = 2.45%**, sMAPE = **2.43%** | `Moving_Average_3m`: 2.69%; `Naive_Last_Month`: 4.68% | Đạt ($< 15\%$) |
| **Burn-rate Analyzer** | 6 kịch bản nghiệp vụ biên (`SAFE`, `WARNING`, `DANGER`, `INFO`, năm nhuận) | Độ chính xác kịch bản | **6/6 PASS** | Kiểm chứng nhất quán giữa API `/burn-rate`, `/kpi-summary` và `vw_burn_rate_gauge` | Đạt |
| **Tích hợp PostgreSQL & BI** | PostgreSQL 17 tạm biệt lập nạp `init_database.sql` | Multi-user RLS & 8 BI Views | **3/3 PASS**, **8/8 BI Views** có `user_id` RLS | Cô lập tuyệt đối giữa user `9001`, `9002`, `9003` | Đạt |

---

## 3. Hướng Dẫn Vận Hành & Tái Lập Kiểm Thử

### 3.1. Chạy toàn bộ bộ test backend ngoại tuyến (Docker `--network none`)
```bash
docker build -t htkdtm-backend-test:final -f nhom13-65httt/src/backend/Dockerfile nhom13-65httt/src/backend
docker run --rm --network none -e PYTHONPATH=/app htkdtm-backend-test:final \
  python -m pytest tests/ -v -p no:cacheprovider
```
- Kết quả nghiệm thu cuối: **137 passed, 3 skipped, 1 warning** (3 test bỏ qua là bộ tích hợp PostgreSQL cần biến `RUN_PG_INTEGRATION=1`; 1 cảnh báo duy nhất từ thư viện FastAPI/Starlette bên ngoài).

### 3.2. Chạy kiểm thử tích hợp thực tế trên PostgreSQL biệt lập
Khởi chạy container tạm `postgres:17-alpine` nạp `nhom13-65httt/src/database/init_database.sql` trên một Docker network cô lập, sau đó chạy:
```bash
docker run --rm --network <isolated_net> -e PYTHONPATH=/app \
  -e RUN_PG_INTEGRATION=1 -e POSTGRES_HOST=<pg_container> \
  -e POSTGRES_USER=finance_user -e POSTGRES_PASSWORD=<test_pw> -e POSTGRES_DB=personal_finance_dw \
  htkdtm-backend-test:final python -m pytest tests/test_postgres_ai_bi_integration.py -v -p no:cacheprovider
```
- Không chạy lệnh này lên database thật; các user kiểm thử `9001..9003` tự động được dọn sạch sau khi hoàn tất.

### 3.3. Tái lập các benchmark ngoại tuyến (không ghi đè artifact)
```bash
# 1. Benchmark NLP 75 mẫu độc lập
docker run --rm --network none -e PYTHONPATH=/app htkdtm-backend-test:final \
  python -m ai_service.category_classifier.eval_benchmark

# 2. Benchmark Anomaly Detection 104 giao dịch
docker run --rm --network none -e PYTHONPATH=/app htkdtm-backend-test:final \
  python -m ai_service.anomaly_detection.eval_benchmark

# 3. Benchmark Forecasting & Burn-rate 304 ngày (seed=42)
docker run --rm --network none -e PYTHONPATH=/app htkdtm-backend-test:final \
  python -m ai_service.forecasting.eval_benchmark --seed 42
```

### 3.4. Lưu ý vận hành môi trường Production
- Bắt buộc cấu hình biến môi trường `ENVIRONMENT=production` và `SECRET_KEY` ngẫu nhiên tối thiểu **32 bytes** (ứng dụng sẽ chủ động từ chối khởi động nếu thiếu hoặc dùng khóa mặc định).
- Endpoint `POST /api/v1/ai/train-classifier` mặc định trả `403 Forbidden` để tránh người dùng thường ghi đè mô hình dùng chung.
- `WeeklyReportAgent` áp dụng nguyên tắc fail-closed: không gửi thông báo vào kênh Telegram dùng chung khi chưa cấu hình kênh cá nhân theo từng `user_id`.

---

## 4. Tóm Tắt Nhanh Để Trình Bày & Bảo Vệ Đồ Án

1. **Luồng dữ liệu AI tổng thể:** Giao dịch thô → **NLP** gán 1 trong 15 danh mục theo đúng chiều `INCOME`/`EXPENSE`/`TRANSFER` → **Anomaly Detection** (Z-Score $> 2.5\sigma$ theo lịch sử quá khứ từng danh mục kết hợp Isolation Forest) gắn cờ `is_anomaly` → **CashflowForecaster** (`SARIMAX_ARIMA_v1.1`, tách chi cố định + winsorization) dự báo 30 ngày kèm dải tin cậy 95% → **BurnRateAnalyzer** tính tốc độ đốt ngân sách và dự phóng số dư cuối tháng → **8 BI Semantic Views** hiển thị trên Apache Superset với Row-Level Security theo `user_id`.
2. **Điểm kỹ thuật nổi bật có thể nhấn mạnh khi hỏi đáp:**
   - **Cô lập đa người dùng (`user_id` isolation):** Kiểm thử đầy đủ từ JWT → API → DB → Scheduler → 8 BI Views.
   - **Kiểm soát data leakage nghiêm ngặt:** `StratifiedGroupKFold` + cô lập TF-IDF theo fold cho NLP; thống kê thuần quá khứ (`< t`) cho Z-Score & Isolation Forest `historical`; walk-forward `values[:i]` cho Forecasting.
   - **Phát hiện và khắc phục lỗi thực tế qua benchmark:** Sửa lỗi tính trùng chi phí cố định giúp giảm sai số dự báo 30 ngày từ `34.96%` xuống `2.25%` trên tập giả lập; bổ sung validation FastAPI `422` ngăn lỗi `500` khi tham số đầu vào sai.
3. **Các giới hạn nêu trung thực khi phản biện:**
   - Số liệu benchmark dựa trên dữ liệu giả lập (cần thu thập thêm dữ liệu người dùng thật để hiệu chỉnh khi vận hành thực tế).
   - Chi phí cố định hiện nhận diện dựa trên 3 `category_id` seed `(2, 3, 10)` với tối thiểu 3 tháng lịch sử.
   - Các giao dịch có `amount` rất lớn nhưng xuất hiện lần đầu ở người dùng mới (dưới 3 mẫu lịch sử trong danh mục) sẽ dựa vào luật giờ khuya hoặc Isolation Forest thay vì Z-Score.
