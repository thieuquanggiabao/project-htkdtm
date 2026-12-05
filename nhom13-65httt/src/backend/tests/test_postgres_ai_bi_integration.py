"""
Kiểm thử tích hợp thực tế trên PostgreSQL biệt lập (Mốc C — Nhiệm vụ 24, 25, 28):
- Chỉ chạy khi đặt biến môi trường `RUN_PG_INTEGRATION=1` (tự động skip khi chạy pytest offline `--network none`).
- Sử dụng user_id giả lập riêng biệt (9001, 9002, 9003) trên PostgreSQL test biệt lập,
  kiểm chứng toàn trình: JWT Auth -> FastAPI -> Anomaly/Forecast/Burn-rate -> PostgreSQL -> 8 BI Semantic Views.
"""

import os
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from ai_service.forecasting.burn_rate_analyzer import BurnRateAnalyzer
from ai_service.forecasting.prophet_forecaster import FORECAST_EVAL_PATH
from api.dependencies import get_db_session
from api.main import app
from api.security import create_access_token, hash_password

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_PG_INTEGRATION") != "1",
    reason="PostgreSQL integration tests require isolated test DB with RUN_PG_INTEGRATION=1",
)

TEST_USERS = (9001, 9002, 9003)


def _date_id(d: date, hour: int = 12) -> int:
    return int(f"{d.strftime('%Y%m%d')}{hour:02d}")


@pytest.fixture(scope="module")
def seeded_pg_users():
    """Khởi tạo dữ liệu giả lập cho 3 user kiểm thử (9001, 9002, 9003) và dọn sạch sau module."""
    with get_db_session() as db:
        # Dọn dữ liệu cũ của riêng 3 user kiểm thử nếu có
        db.execute(text("DELETE FROM ai_spending_forecast WHERE user_id = ANY(:uids)"), {"uids": list(TEST_USERS)})
        db.execute(text("DELETE FROM fact_transactions WHERE user_id = ANY(:uids)"), {"uids": list(TEST_USERS)})
        db.execute(text("DELETE FROM dim_account WHERE user_id = ANY(:uids)"), {"uids": list(TEST_USERS)})
        db.execute(text("DELETE FROM users WHERE user_id = ANY(:uids)"), {"uids": list(TEST_USERS)})

        pw_hash = hash_password("TestPass@2026")
        for uid in TEST_USERS:
            db.execute(
                text("""
                    INSERT INTO users (user_id, email, password_hash, full_name, is_active)
                    VALUES (:uid, :email, :ph, :name, TRUE)
                """),
                {"uid": uid, "email": f"pgtest_{uid}@tlu.edu.vn", "ph": pw_hash, "name": f"PG Test {uid}"},
            )
            db.execute(
                text("""
                    INSERT INTO dim_account (account_id, user_id, account_name, bank_name, account_number_mask, account_type)
                    VALUES (:aid, :uid, :aname, 'VCB', '****9000', 'BANK')
                """),
                {"aid": uid, "uid": uid, "aname": f"VCB Test {uid}"},
            )

        # User 9001: 45 ngày lịch sử (2026-09-01 .. 2026-10-15) + thu nhập 25M + 1 giao dịch đột biến 15M lúc 02:00
        start_9001 = date(2026, 9, 1)
        for i in range(45):
            d = start_9001 + timedelta(days=i)
            amt = -120_000.0 - (20_000.0 if d.weekday() >= 5 else 0.0)
            db.execute(
                text("""
                    INSERT INTO fact_transactions (
                        user_id, date_id, category_id, account_id, amount, direction,
                        raw_description, clean_description, is_internal_transfer, is_anomaly, anomaly_score, source_type
                    ) VALUES (
                        9001, :did, 1, 9001, :amt, 'EXPENSE',
                        'GRABFOOD COM TRUA', 'Ăn trưa văn phòng', FALSE, FALSE, 0.0, 'CSV'
                    )
                """),
                {"did": _date_id(d, 12), "amt": amt},
            )
        # Thu nhập tháng 10 cho user 9001
        db.execute(
            text("""
                INSERT INTO fact_transactions (
                    user_id, date_id, category_id, account_id, amount, direction,
                    raw_description, clean_description, is_internal_transfer, is_anomaly, anomaly_score, source_type
                ) VALUES (
                    9001, :did, 12, 9001, 25000000.0, 'INCOME',
                    'TRA LUONG THANG 10', 'Lương tháng 10/2026', FALSE, FALSE, 0.0, 'EMAIL'
                )
            """),
            {"did": _date_id(date(2026, 10, 5), 9)},
        )
        # 1 giao dịch bất thường cực lớn 15M lúc 02:00 ngày 2026-10-12 cho user 9001
        db.execute(
            text("""
                INSERT INTO fact_transactions (
                    user_id, date_id, category_id, account_id, amount, direction,
                    raw_description, clean_description, is_internal_transfer, is_anomaly, anomaly_score, source_type
                ) VALUES (
                    9001, :did, 1, 9001, -15000000.0, 'EXPENSE',
                    'THANH TOAN DEM KHUYA BAT THUONG', 'Giao dịch bất thường 15M', FALSE, FALSE, 0.0, 'CSV'
                )
            """),
            {"did": _date_id(date(2026, 10, 12), 2)},
        )

        # User 9002: dữ liệu riêng biệt kèm 1 anomaly có sẵn + 1 forecast có sẵn để chứng minh không bị ảnh hưởng
        for i in range(20):
            d = date(2026, 9, 20) + timedelta(days=i)
            db.execute(
                text("""
                    INSERT INTO fact_transactions (
                        user_id, date_id, category_id, account_id, amount, direction,
                        raw_description, clean_description, is_internal_transfer, is_anomaly, anomaly_score, source_type
                    ) VALUES (
                        9002, :did, 6, 9002, -500000.0, 'EXPENSE',
                        'SHOPEE USER 9002', 'Mua sắm 9002', FALSE, :anom, :score, 'CSV'
                    )
                """),
                {"did": _date_id(d, 15), "anom": (i == 19), "score": (0.91 if i == 19 else 0.05)},
            )
        db.execute(
            text("""
                INSERT INTO ai_spending_forecast (
                    user_id, forecast_date, category_id, predicted_amount, lower_bound, upper_bound, model_version
                ) VALUES (
                    9002, '2026-10-20', NULL, 777777.0, 700000.0, 850000.0, 'SENTINEL_9002'
                )
            """)
        )

        # User 9003: dữ liệu ít (chỉ 5 ngày)
        for i in range(5):
            d = date(2026, 10, 1) + timedelta(days=i)
            db.execute(
                text("""
                    INSERT INTO fact_transactions (
                        user_id, date_id, category_id, account_id, amount, direction,
                        raw_description, clean_description, is_internal_transfer, is_anomaly, anomaly_score, source_type
                    ) VALUES (
                        9003, :did, 1, 9003, -80000.0, 'EXPENSE',
                        'AN SANG 9003', 'Ăn sáng', FALSE, FALSE, 0.0, 'MANUAL'
                    )
                """),
                {"did": _date_id(d, 8)},
            )

    yield

    with get_db_session() as db:
        db.execute(text("DELETE FROM ai_spending_forecast WHERE user_id = ANY(:uids)"), {"uids": list(TEST_USERS)})
        db.execute(text("DELETE FROM fact_transactions WHERE user_id = ANY(:uids)"), {"uids": list(TEST_USERS)})
        db.execute(text("DELETE FROM dim_account WHERE user_id = ANY(:uids)"), {"uids": list(TEST_USERS)})
        db.execute(text("DELETE FROM users WHERE user_id = ANY(:uids)"), {"uids": list(TEST_USERS)})


def _auth_header(uid: int) -> dict:
    token = create_access_token(uid, f"pgtest_{uid}@tlu.edu.vn", f"PG Test {uid}")
    return {"Authorization": f"Bearer {token}"}


def test_pg_anomaly_detection_persists_and_isolates_users(seeded_pg_users):
    client = TestClient(app)
    resp = client.post("/api/v1/ai/detect-anomalies?persist=true", headers=_auth_header(9001))
    assert resp.status_code == 200
    body = resp.json()
    assert body["user_id"] == 9001
    assert body["anomalies_detected"] >= 1

    with get_db_session() as db:
        # Kiểm tra giao dịch đột biến 15M của user 9001 đã được gắn cờ
        spike = db.execute(
            text("""
                SELECT is_anomaly, anomaly_score::FLOAT
                FROM fact_transactions
                WHERE user_id = 9001 AND ABS(amount) = 15000000
            """)
        ).first()
        assert spike is not None
        assert spike[0] is True
        assert spike[1] > 0.0

        # Kiểm tra dữ liệu anomaly sẵn có của user 9002 không bị ảnh hưởng
        u9002 = db.execute(
            text("""
                SELECT COUNT(*), MAX(anomaly_score)::FLOAT
                FROM fact_transactions
                WHERE user_id = 9002 AND is_anomaly = TRUE
            """)
        ).first()
        assert u9002[0] == 1
        assert u9002[1] == pytest.approx(0.91, rel=1e-3)

        # Kiểm tra BI view vw_anomaly_feed lọc đúng user_id = 9001
        feed_9001 = db.execute(
            text("SELECT user_id, abs_amount::FLOAT FROM vw_anomaly_feed WHERE user_id = 9001")
        ).fetchall()
        assert len(feed_9001) >= 1
        assert all(row[0] == 9001 for row in feed_9001)


def test_pg_forecasting_burn_rate_and_sparse_user_integration(seeded_pg_users):
    client = TestClient(app)
    with open(FORECAST_EVAL_PATH, "r", encoding="utf-8") as f:
        eval_before = f.read()

    # 1. Dự báo 30 ngày cho user 9001
    resp_fc = client.post("/api/v1/ai/forecast?horizon_days=30&persist=true", headers=_auth_header(9001))
    assert resp_fc.status_code == 200
    fc_body = resp_fc.json()
    assert fc_body["user_id"] == 9001
    assert len(fc_body["daily_forecast"]) == 30

    with get_db_session() as db:
        rows_9001 = db.execute(
            text("""
                SELECT predicted_amount::FLOAT, lower_bound::FLOAT, upper_bound::FLOAT
                FROM ai_spending_forecast
                WHERE user_id = 9001
                ORDER BY forecast_date
            """)
        ).fetchall()
        assert len(rows_9001) == 30
        for pred, low, high in rows_9001:
            assert 0.0 <= low <= pred <= high

        # Forecast sentinel của user 9002 phải còn nguyên vẹn
        rows_9002 = db.execute(
            text("SELECT predicted_amount::FLOAT FROM ai_spending_forecast WHERE user_id = 9002")
        ).fetchall()
        assert len(rows_9002) == 1
        assert rows_9002[0][0] == pytest.approx(777777.0)

    # 2. User 9003 ít dữ liệu (< 14 ngày) -> insufficient_data
    resp_sparse = client.post("/api/v1/ai/forecast?horizon_days=30&persist=true", headers=_auth_header(9003))
    assert resp_sparse.status_code == 200
    assert resp_sparse.json()["status"] == "insufficient_data"

    # 3. Burn-rate API khớp 100% với BurnRateAnalyzer và dùng dự báo AI cho 9001, linear fallback cho 9003
    resp_br_9001 = client.get("/api/v1/ai/burn-rate?year=2026&month=10", headers=_auth_header(9001))
    assert resp_br_9001.status_code == 200
    br_9001 = resp_br_9001.json()
    direct_9001 = BurnRateAnalyzer.analyze_month(user_id=9001, year=2026, month=10)
    assert br_9001 == direct_9001
    assert br_9001["projection_source"] == "ai_spending_forecast (SARIMAX/ARIMA)"
    assert br_9001["forecast_coverage_ratio"] > 0.0

    resp_br_9003 = client.get("/api/v1/ai/burn-rate?year=2026&month=10", headers=_auth_header(9003))
    assert resp_br_9003.status_code == 200
    assert resp_br_9003.json()["projection_source"] == "linear_daily_burn_rate"

    # Không ghi đè file forecast_eval.json dùng chung
    with open(FORECAST_EVAL_PATH, "r", encoding="utf-8") as f:
        assert f.read() == eval_before


def test_pg_api_bi_semantic_views_contract_and_rls_user_id(seeded_pg_users):
    client = TestClient(app)

    # 1. Endpoint /api/v1/analytics/kpi-summary trả đủ 5 câu hỏi nghiệp vụ cho đúng user 9001
    resp_kpi = client.get("/api/v1/analytics/kpi-summary?year=2026&month=10", headers=_auth_header(9001))
    assert resp_kpi.status_code == 200
    kpi = resp_kpi.json()
    assert kpi["user_id"] == 9001
    assert len(kpi["q1_monthly_net_savings"]) >= 1
    assert len(kpi["q3_peak_spending_slots"]) >= 1
    assert kpi["q4_projected_end_of_month_balance"]["mtd_income"] == 25_000_000.0
    assert len(kpi["q5_recent_anomalies"]) >= 1

    # 2. Xác minh toàn bộ 8 BI Semantic Views tồn tại, có cột user_id cho Superset RLS và trả dữ liệu đúng user 9001
    bi_views = [
        "vw_clean_transactions",
        "vw_monthly_savings_rate",
        "vw_category_budget_monitoring",
        "vw_spending_heatmap",
        "vw_anomaly_feed",
        "vw_cashflow_sankey",
        "vw_ai_forecast_combined",
        "vw_burn_rate_gauge",
    ]
    with get_db_session() as db:
        for view_name in bi_views:
            cnt = db.execute(
                text(f"SELECT COUNT(*) FROM {view_name} WHERE user_id = 9001")
            ).scalar()
            assert cnt is not None and cnt >= 1, f"BI view {view_name} không có dữ liệu cho user 9001"

        # Kiểm tra vw_ai_forecast_combined có đủ cả 2 chuỗi 'Thực tế' và 'Dự báo AI (30 ngày)'
        series_types = {
            r[0]
            for r in db.execute(
                text("SELECT DISTINCT series_type FROM vw_ai_forecast_combined WHERE user_id = 9001")
            ).fetchall()
        }
        assert series_types == {"Thực tế", "Dự báo AI (30 ngày)"}
