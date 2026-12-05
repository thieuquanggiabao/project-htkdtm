"""
Kiểm thử nghiệm thu luồng AI toàn trình (End-to-End AI Pipeline Workflow — Mốc D):
Kết nối liên hoàn cả 4 tầng AI của Nhóm 13 trong một kịch bản thống nhất (không cần DB thật):
1. NLP Classifier (/api/v1/ai/classify-batch) phân loại mô tả tiếng Việt thành category_id.
2. Anomaly Detection (ZScoreDetector + IsolationForest) phát hiện giao dịch đột biến 15M lúc 02:00.
3. CashflowForecaster (SARIMAX_ARIMA_v1.1) dự báo 30 ngày tiếp theo từ chuỗi chi tiêu thường ngày.
4. BurnRateAnalyzer tổng hợp thu chi + dự báo AI để tính số dư cuối tháng và mức cảnh báo.
5. /api/v1/ai/evaluation-report xác nhận báo cáo KPI tổng hợp không bị hỏng/ghi đè.
"""

from datetime import date, timedelta

import pandas as pd
from fastapi.testclient import TestClient

from ai_service.anomaly_detection.zscore_detector import ZScoreDetector
from ai_service.forecasting.burn_rate_analyzer import BurnRateAnalyzer
from ai_service.forecasting.prophet_forecaster import CashflowForecaster
from api.main import app
from api.security import get_current_user


def _mock_user_101():
    return {
        "user_id": 101,
        "email": "thai.acceptance@tlu.edu.vn",
        "full_name": "Acceptance User 101",
        "is_active": True,
    }


def test_full_ai_pipeline_nlp_to_anomaly_forecast_burn_rate_and_eval_report():
    client = TestClient(app)
    app.dependency_overrides[get_current_user] = _mock_user_101
    try:
        # Bước 1: NLP phân loại mô tả giao dịch tiếng Việt không dấu/viết tắt
        raw_items = [
            {"description": "TT QR GRABFOOD COM TAM TRUA", "direction": "EXPENSE"},
            {"description": "CTY TRA LUONG THANG 10", "direction": "INCOME"},
            {"description": "CHUYEN TIEN NOI BO VCB SANG MOMO", "direction": "TRANSFER"},
            {"description": "THANH TOAN DEM KHUYA 15TR", "direction": "EXPENSE"},
        ]
        nlp_resp = client.post("/api/v1/ai/classify-batch", json={"items": raw_items})
        assert nlp_resp.status_code == 200
        nlp_results = nlp_resp.json()["results"]
        assert len(nlp_results) == 4
        food_cat_id = nlp_results[0]["prediction"]["category_id"]
        income_cat_id = nlp_results[1]["prediction"]["category_id"]
        transfer_cat_id = nlp_results[2]["prediction"]["category_id"]
        assert food_cat_id == 1
        assert income_cat_id in (12, 13, 14)
        assert transfer_cat_id == 15

        # Bước 2: Xây lịch sử 45 ngày từ danh mục NLP đã gán và chạy ZScoreDetector phát hiện đột biến 15M lúc 02:00
        start_d = date(2026, 9, 1)
        tx_rows = []
        for i in range(45):
            d = start_d + timedelta(days=i)
            amt = 120_000.0 + (25_000.0 if d.weekday() >= 5 else 0.0)
            tx_rows.append(
                {
                    "transaction_id": i + 1,
                    "category_id": food_cat_id,
                    "abs_amount": amt,
                    "full_date": d,
                    "hour": 12,
                }
            )
        # Thêm giao dịch đột biến 15M lúc 02:00 ngày 2026-10-12
        tx_rows.append(
            {
                "transaction_id": 999,
                "category_id": food_cat_id,
                "abs_amount": 15_000_000.0,
                "full_date": date(2026, 10, 12),
                "hour": 2,
            }
        )
        tx_df = pd.DataFrame(tx_rows)
        scored_df = ZScoreDetector.compute_category_zscores(tx_df)
        spike_row = scored_df[scored_df["transaction_id"] == 999].iloc[0]
        assert bool(spike_row["is_zscore_anomaly"]) is True
        assert float(spike_row["z_score"]) > ZScoreDetector.Z_THRESHOLD

        # Bước 3: Lọc giao dịch không bất thường làm đầu vào CashflowForecaster dự báo 30 ngày
        regular_df = (
            scored_df[~scored_df["is_zscore_anomaly"]]
            .groupby("full_date", as_index=False)["abs_amount"]
            .sum()
            .rename(columns={"abs_amount": "regular_expense"})
        )
        regular_df["daily_expense"] = regular_df["regular_expense"]
        fc = CashflowForecaster.forecast_series(regular_df, horizon_days=30)
        assert fc["status"] == "ok"
        assert len(fc["daily_forecast"]) == 30
        for row in fc["daily_forecast"]:
            assert 0.0 <= row["lower_bound"] <= row["predicted_amount"] <= row["upper_bound"]

        # Bước 4: Đưa phần dự báo còn lại của tháng 10 vào BurnRateAnalyzer
        oct_remaining_rows = [
            r for r in fc["daily_forecast"] if r["forecast_date"].startswith("2026-10-")
        ]
        remaining_sum = sum(r["predicted_amount"] for r in oct_remaining_rows)
        burn = BurnRateAnalyzer.compute_burn_rate_metrics(
            user_id=101,
            year=2026,
            month=10,
            days_elapsed=15,
            mtd_income=25_000_000.0,
            mtd_expense=2_000_000.0,
            total_budget=15_000_000.0,
            forecast_remaining_sum=remaining_sum,
            forecast_days_count=len(oct_remaining_rows),
        )
        assert burn["projection_source"] == "ai_spending_forecast (SARIMAX/ARIMA)"
        assert burn["forecast_coverage_ratio"] == 1.0
        assert burn["alert_level"] == "SAFE"
        assert burn["projected_eom_balance"] > 0

        # Bước 5: Xác minh endpoint báo cáo đánh giá KPI tổng hợp
        eval_resp = client.get("/api/v1/ai/evaluation-report")
        assert eval_resp.status_code == 200
        eval_body = eval_resp.json()
        assert eval_body["nlp_classifier"]["kpi_passed"] is True
        assert eval_body["cashflow_forecaster"]["evaluation"]["kpi_passed"] is True
    finally:
        app.dependency_overrides.clear()
