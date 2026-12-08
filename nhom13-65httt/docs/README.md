# TÀI LIỆU HƯỚNG DẪN VÀ ĐẶC TẢ DỰ ÁN (DOCS INDEX)

Kho tài liệu này chứa toàn bộ các đặc tả kỹ thuật, kiến trúc hệ thống, thiết kế cơ sở dữ liệu và kế hoạch triển khai chi tiết cho đề tài:
**"Hệ thống Quản lý Tài chính Cá nhân Thông minh tích hợp Thu thập Dữ liệu Tự động, AI phân loại và dự báo, trực quan hóa bằng Apache Superset"** (Nhóm 13 - Lớp 65HTTT).

---

## Danh Mục Các File Tài Liệu

| Thứ tự | Tên tệp tin | Tóm tắt nội dung chính |
| :---: | :--- | :--- |
| **01** | [01_tong_quan_du_an.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/01_tong_quan_du_an.md) | - Bối cảnh thực tế và vấn đề "Mù mờ dòng tiền vi mô".<br>- 5 câu hỏi nghiệp vụ cốt lõi.<br>- Đánh giá phê phán các giải pháp hiện nay.<br>- Mục tiêu tổng quát và bộ tiêu chí KPIs chi tiết. |
| **02** | [02_kien_truc_he_thong.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/02_kien_truc_he_thong.md) | - Sơ đồ kiến trúc 5 tầng (Ingestion, ETL, DW, AI, BI).<br>- Tầng thu thập không xâm phạm (Email, CSV/PDF, Telegram Bot).<br>- Pipeline Staging $\rightarrow$ Clean $\rightarrow$ Deduplication $\rightarrow$ Star Schema.<br>- Tầng AI (NLP, Anomaly, Prophet) và Tầng BI Superset. |
| **03** | [03_cau_truc_thu_muc.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/03_cau_truc_thu_muc.md) | - Quy định cấu trúc thư mục toàn dự án.<br>- **Quy định thư mục `src/` chứa trọn vẹn cả `backend/`, `frontend/`, `database/`**.<br>- Chi tiết từng file, quy chuẩn đặt tên và Git Commit Conventions. |
| **04** | [04_thiet_ke_co_so_du_lieu.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/04_thiet_ke_co_so_du_lieu.md) | - Mô hình ERD Star Schema cho Data Warehouse PostgreSQL.<br>- Chi tiết bảng `fact_transactions` và các bảng `dim_*`.<br>- Bảng kiểm soát khử trùng `log_dedup` và bảng dự báo AI.<br>- Các SQL Views tầng ngữ nghĩa (Semantic Layer) cho Superset. |
| **05** | [05_ke_hoach_trien_khai.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/05_ke_hoach_trien_khai.md) | - Lộ trình 8 tuần chia theo 5 giai đoạn chi tiết.<br>- Phân công nhiệm vụ chi tiết cho 5 thành viên trong nhóm.<br>- Ma trận phân trách nhiệm RACI.<br>- Kế hoạch quản lý rủi ro và phương án ứng phó. |
| **06** | [06_huong_dan_chuan_bi_va_van_hanh.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/06_huong_dan_chuan_bi_va_van_hanh.md) | - Hướng dẫn thiết lập môi trường Docker Compose.<br>- Khởi tạo database và nạp dữ liệu mẫu mock data.<br>- Cấu hình Apache Superset và import 3 Dashboards.<br>- Kịch bản kiểm thử tích hợp (End-to-End). |
| **07** | [07_bao_cao_danh_gia_mo_hinh_ai.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/07_bao_cao_danh_gia_mo_hinh_ai.md) | - Báo cáo đánh giá độ chính xác mô hình NLP phân loại tiếng Việt (F1, Confusion Matrix).<br>- Kết quả phát hiện giao dịch bất thường (Isolation Forest + Z-Score).<br>- Kiểm thử ngược dự báo dòng tiền 30 ngày (MAPE) & phân tích Burn-rate. |
| **08** | [08_ke_hoach_nang_cap_react_auth_gemini.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/08_ke_hoach_nang_cap_react_auth_gemini.md) | - Kế hoạch nâng cấp React Portal (Docker `:3000`), Đăng ký/Đăng nhập JWT đa người dùng.<br>- Trung tâm tùy chọn nguồn lấy dữ liệu ngân hàng cá nhân (Upload, OCR, IMAP, Telegram).<br>- Kiến trúc Trợ lý Chat AI Gemini (Function Calling trên dữ liệu thật PostgreSQL). |
| **09** | [09_thiet_ke_giao_dien_landing_page_brand_estonia.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/09_thiet_ke_giao_dien_landing_page_brand_estonia.md) | - Phân tích hệ thống thiết kế Brand Estonia (`brand.estonia.ee` / DDS 2.0): Estonian Blue, Boulders, Aino Typography, Rändrahnud & Broken Line.<br>- Đặc tả chi tiết 8 phân khu Landing Page, luồng chuyển tiếp sang Đăng nhập/Đăng ký & đồng bộ Design Tokens cho React/Tailwind. |
| **10** | [10_thiet_ke_module_ai.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/10_thiet_ke_module_ai.md) | - Thiết kế chi tiết module AI phân tích giao dịch (phân loại, phát hiện bất thường, dự báo, burn-rate & cô lập đa người dùng). |
| **11** | [11_ke_hoach_superset_embedded_multi_tenant.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/11_ke_hoach_superset_embedded_multi_tenant.md) | - Kế hoạch nâng cấp Apache Superset 6.1.0 sang mô hình **Embedded BI + Guest Token + Row-Level Security (RLS)** theo `user_id`.<br>- Bổ sung `user_id` cho cả 8 Semantic Views, bỏ hoàn toàn màn hình đăng nhập `admin`, tích hợp `@superset-ui/embedded-sdk` vào React Portal. |
| **14** | [14_huong_dan_thuat_toan_nlp.md](14_huong_dan_thuat_toan_nlp.md) | - Hướng dẫn chi tiết thuật toán phân loại giao dịch tiếng Việt (Hybrid Rule-based + Word/Char TF-IDF + Calibrated LinearSVC), ràng buộc `INCOME`/`EXPENSE`/`TRANSFER`, 15 danh mục seed và tích hợp AI API/ETL. |
| **15** | [15_phuong_phap_danh_gia_nlp.md](15_phuong_phap_danh_gia_nlp.md) | - Phương pháp đánh giá mô hình NLP: kiểm soát data leakage (`StratifiedGroupKFold`, cô lập TF-IDF theo calibration fold), Holdout 58 mẫu, Benchmark độc lập 75 mẫu, so sánh model cũ 13 lớp vs mới 15 lớp và Confusion Matrix. |
| **16** | [16_huong_dan_va_danh_gia_anomaly_detection.md](16_huong_dan_va_danh_gia_anomaly_detection.md) | - Hướng dẫn thuật toán và đánh giá module phát hiện bất thường: Z-score theo danh mục ($O(N \log N)$, chống masking & future leakage), Isolation Forest (`batch` vs `historical`), Ensemble Score, cô lập `user_id` và so sánh trên benchmark 104 giao dịch giả lập. |
| **17** | [17_huong_dan_va_danh_gia_forecasting_burn_rate.md](17_huong_dan_va_danh_gia_forecasting_burn_rate.md) | - Hướng dẫn thuật toán và đánh giá module dự báo dòng tiền & Burn-rate: `CashflowForecaster` (`SARIMAX_ARIMA_v1.1`, tách chi cố định chống double-counting, fallback theo thứ), `BurnRateAnalyzer`, cô lập `user_id` và benchmark giả lập 304 ngày. |
| **18** | [18_tong_hop_danh_gia_va_ban_giao_module_ai.md](18_tong_hop_danh_gia_va_ban_giao_module_ai.md) | - Tổng hợp kết quả đánh giá 4 module AI (NLP, Anomaly, Forecasting, Burn-rate), kiểm chứng PostgreSQL & 8 BI Views, hướng dẫn vận hành/kiểm thử và tài liệu bàn giao bảo vệ đồ án. |
| **19** | [19_huong_dan_cai_dat_telegram_bot_ocr.md](19_huong_dan_cai_dat_telegram_bot_ocr.md) | - Cài đặt, cấu hình token/chat ID, chạy Telegram Bot OCR bằng Docker Compose và xử lý sự cố. |
| **20** | [20_phuong_phap_xay_dung_luong_telegram_bot_ocr.md](20_phuong_phap_xay_dung_luong_telegram_bot_ocr.md) | - Sơ đồ luồng Telegram → OCR → parser → staging → ETL; phương pháp chuẩn hóa, mở rộng và kiểm thử. |

---

## Hướng Dẫn Dành Cho Thành Viên Nhóm

### Tài liệu BI bổ sung

- [Hướng dẫn cấu hình kết nối PostgreSQL vào Apache Superset](superset_connection_guide.md)
- [Đặc tả chỉ số BI, Virtual Datasets và Từ điển dữ liệu (Data Dictionary)](bi_metrics_specification.md)
- [12. Kết nối PostgreSQL và cấu hình BI trên Apache Superset](12_huong_dan_superset_postgresql_bi.md)
- [13. Đặc tả BI và kịch bản demo end-to-end](13_dac_ta_bi_va_kich_ban_demo.md)

1. **Trước khi bắt tay vào code:** Đọc kỹ [03_cau_truc_thu_muc.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/03_cau_truc_thu_muc.md) và [04_thiet_ke_co_so_du_lieu.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/04_thiet_ke_co_so_du_lieu.md) để thống nhất tên các trường dữ liệu và vị trí đặt code trong `src/`.
2. **Theo dõi tiến độ:** Kiểm tra [05_ke_hoach_trien_khai.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/05_ke_hoach_trien_khai.md) vào đầu mỗi tuần để bám sát sản phẩm bàn giao cam kết.
3. **Cài đặt chạy thử nghiệm:** Làm theo các bước tại [06_huong_dan_chuan_bi_va_van_hanh.md](file:///d:/HTKDTM/project-htkdtm/nhom13-65httt/docs/06_huong_dan_chuan_bi_va_van_hanh.md) để dựng môi trường làm việc trên máy cá nhân.
