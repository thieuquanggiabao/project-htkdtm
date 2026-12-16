"""
Regression tests cho AI-SEC-02: Cô lập dữ liệu CashflowForecaster theo user_id,
bảo vệ endpoint /api/v1/ai/forecast bằng JWT, bảo vệ forecast_eval.json và kiểm tra scheduler.
"""

from contextlib import contextmanager
from datetime import date, timedelta
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from ai_service.anomaly_detection import isolation_forest as iso_mod
from ai_service.forecasting import prophet_forecaster as fc_mod
from ai_service.forecasting.prophet_forecaster import FORECAST_EVAL_PATH, CashflowForecaster
from api.main import app
from api.security import create_access_token, get_current_user
from scheduler import cron_jobs


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return self

    def all(self):
        return self._rows

    def fetchall(self):
        return self._rows


class _FakeForecastDBSession:
    """Mô phỏng hành vi đọc/ghi PostgreSQL cho fact_transactions, ai_spending_forecast và users."""

    def __init__(self, transactions, forecasts=None, users=None):
        self.transactions = transactions
        self.forecasts = forecasts if forecasts is not None else []
        self.users = users if users is not None else [{"user_id": 101, "is_active": True}, {"user_id": 202, "is_active": True}]
        self.executed_queries = []
        self.write_queries = []

    def execute(self, statement, params=None):
        sql = str(statement)
        params = params or {}
        self.executed_queries.append((sql, dict(params)))
        sql_upper = " ".join(sql.upper().split())

        if sql_upper.startswith("SELECT USER_ID FROM USERS"):
            return _FakeResult([(u["user_id"],) for u in self.users if u.get("is_active", True)])

        if "FROM FACT_TRANSACTIONS" in sql_upper and "GROUP BY D.FULL_DATE" in sql_upper:
            has_user_filter = "F.USER_ID = :UID" in sql_upper or "USER_ID = :UID" in sql_upper
            grouped = {}
            for tx in self.transactions:
                if has_user_filter and tx["user_id"] != params.get("uid"):
                    continue
                if tx["direction"] != "EXPENSE" or tx["is_internal_transfer"]:
                    continue
                d = tx["full_date"]
                if d not in grouped:
                    grouped[d] = {"full_date": d, "daily_expense": 0.0, "regular_expense": 0.0}
                amt = abs(float(tx["amount"]))
                grouped[d]["daily_expense"] += amt
                if not tx.get("is_anomaly", False):
                    grouped[d]["regular_expense"] += amt
            rows = [grouped[d] for d in sorted(grouped.keys())]
            return _FakeResult(rows)

        if "FROM FACT_TRANSACTIONS" in sql_upper and "GROUP BY D.DAY" in sql_upper:
            has_user_filter = "F.USER_ID = :UID" in sql_upper or "USER_ID = :UID" in sql_upper
            by_day = {}
            for tx in self.transactions:
                if has_user_filter and tx["user_id"] != params.get("uid"):
                    continue
                if tx["direction"] != "EXPENSE" or tx["is_internal_transfer"]:
                    continue
                if tx["category_id"] not in (2, 3, 10):
                    continue
                day_num = tx["full_date"].day
                by_day.setdefault(day_num, []).append((abs(float(tx["amount"])), tx["full_date"].month))
            rows = []
            for day_num, items in by_day.items():
                months = {m for _, m in items}
                if len(months) >= 3:
                    avg_amt = sum(a for a, _ in items) / len(items)
                    rows.append((day_num, avg_amt, len(months)))
            return _FakeResult(rows)

        if "FROM FACT_TRANSACTIONS" in sql_upper and sql_upper.startswith("SELECT"):
            has_user_filter = "F.USER_ID = :UID" in sql_upper or "USER_ID = :UID" in sql_upper
            rows = []
            for tx in self.transactions:
                if has_user_filter and tx["user_id"] != params.get("uid"):
                    continue
                if tx["direction"] != "EXPENSE" or tx["is_internal_transfer"]:
                    continue
                rows.append(
                    {
                        "transaction_id": tx["transaction_id"],
                        "category_id": tx["category_id"],
                        "category_name": tx.get("category_name", "Ăn uống & Cà phê"),
                        "abs_amount": abs(tx["amount"]),
                        "signed_amount": tx["amount"],
                        "clean_description": tx.get("clean_description", ""),
                        "raw_description": tx.get("raw_description", ""),
                        "full_date": tx["full_date"],
                        "hour": tx.get("hour", 12),
                        "is_weekend": tx.get("is_weekend", False),
                        "account_name": tx.get("account_name", "VCB"),
                    }
                )
            return _FakeResult(rows)

        if sql_upper.startswith("UPDATE FACT_TRANSACTIONS"):
            self.write_queries.append((sql, dict(params)))
            return _FakeResult([])

        if sql_upper.startswith("DELETE FROM AI_SPENDING_FORECAST"):
            self.write_queries.append((sql, dict(params)))
            has_user_filter = "USER_ID = :UID" in sql_upper
            start_d = params.get("start_date")
            kept = []
            for row in self.forecasts:
                same_user = (not has_user_filter) or (row["user_id"] == params.get("uid"))
                if same_user and row["forecast_date"] >= start_d:
                    continue
                kept.append(row)
            self.forecasts[:] = kept
            return _FakeResult([])

        if sql_upper.startswith("INSERT INTO AI_SPENDING_FORECAST"):
            self.write_queries.append((sql, dict(params)))
            uid_val = params["uid"] if "UID" in sql_upper and "uid" in params else 1
            f_date = params["f_date"]
            if isinstance(f_date, str):
                f_date = date.fromisoformat(f_date)
            self.forecasts.append(
                {
                    "user_id": uid_val,
                    "forecast_date": f_date,
                    "predicted_amount": float(params["pred"]),
                    "lower_bound": float(params["low"]),
                    "upper_bound": float(params["high"]),
                    "model_version": params["ver"],
                }
            )
            return _FakeResult([])

        if sql_upper.startswith("INSERT INTO PIPELINE_EXECUTION_LOGS"):
            self.write_queries.append((sql, dict(params)))
            return _FakeResult([])

        return _FakeResult([])


def _build_two_user_history():
    txs = []
    start = date(2026, 9, 1)
    # User 101: 60 ngày chi tiêu nhỏ (~50,000 VND/ngày)
    for i in range(60):
        d = start + timedelta(days=i)
        txs.append(
            {
                "transaction_id": 1000 + i,
                "user_id": 101,
                "category_id": 1,
                "amount": -50000.0,
                "direction": "EXPENSE",
                "is_internal_transfer": False,
                "is_anomaly": False,
                "full_date": d,
            }
        )
    # User 202: 60 ngày chi tiêu rất lớn (~5,000,000 VND/ngày) để phân biệt rõ nếu bị trộn dữ liệu
    for i in range(60):
        d = start + timedelta(days=i)
        txs.append(
            {
                "transaction_id": 2000 + i,
                "user_id": 202,
                "category_id": 1,
                "amount": -5000000.0,
                "direction": "EXPENSE",
                "is_internal_transfer": False,
                "is_anomaly": False,
                "full_date": d,
            }
        )
    return txs


def _make_ctx(fake_db):
    @contextmanager
    def _ctx():
        yield fake_db

    return _ctx


def test_forecaster_isolates_history_delete_insert_and_preserves_user_b():
    txs = _build_two_user_history()
    existing_forecasts = [
        {
            "user_id": 202,
            "forecast_date": date(2026, 11, 5),
            "predicted_amount": 5000000.0,
            "lower_bound": 4500000.0,
            "upper_bound": 5500000.0,
            "model_version": "SARIMAX_ARIMA_v1.0",
        },
        {
            "user_id": 101,
            "forecast_date": date(2026, 11, 5),
            "predicted_amount": 99999.0,
            "lower_bound": 90000.0,
            "upper_bound": 110000.0,
            "model_version": "OLD",
        },
    ]
    fake_db = _FakeForecastDBSession(txs, forecasts=existing_forecasts)

    with open(FORECAST_EVAL_PATH, "r", encoding="utf-8") as f:
        eval_before = f.read()

    with patch.object(fc_mod, "get_db_session", _make_ctx(fake_db)):
        res = CashflowForecaster().run_forecast(user_id=101, horizon_days=10, persist=True)

    # 1 & 2: Đầu vào và dự báo của user 101 không bị ảnh hưởng bởi chi tiêu 5M/ngày của user 202
    assert res["user_id"] == 101
    assert res["avg_daily_predicted_expense"] < 200000.0

    # Kiểm tra SELECT lịch sử có lọc user_id = :uid
    select_daily = [q for q in fake_db.executed_queries if "GROUP BY D.FULL_DATE" in q[0].upper()]
    assert len(select_daily) == 1
    assert "F.USER_ID = :UID" in select_daily[0][0].upper()
    assert select_daily[0][1]["uid"] == 101

    # 3: DELETE chỉ xóa của user 101
    delete_q = [q for q in fake_db.write_queries if q[0].strip().upper().startswith("DELETE FROM AI_SPENDING_FORECAST")]
    assert len(delete_q) == 1
    assert "USER_ID = :UID" in delete_q[0][0].upper()
    assert delete_q[0][1]["uid"] == 101

    # 4 & 5: INSERT lưu đúng user_id=101 và dữ liệu của user 202 vẫn nguyên vẹn
    user_101_rows = [r for r in fake_db.forecasts if r["user_id"] == 101]
    user_202_rows = [r for r in fake_db.forecasts if r["user_id"] == 202]
    assert len(user_101_rows) == 10
    assert len(user_202_rows) == 1
    assert user_202_rows[0]["predicted_amount"] == 5000000.0

    # 14: Không ghi đè file forecast_eval.json dùng chung
    with open(FORECAST_EVAL_PATH, "r", encoding="utf-8") as f:
        assert f.read() == eval_before


def test_forecaster_persist_false_and_insufficient_data_do_not_write_db_or_artifact():
    txs = _build_two_user_history()
    # User 303 chỉ có 5 ngày dữ liệu (< 14 ngày)
    for i in range(5):
        txs.append(
            {
                "transaction_id": 3000 + i,
                "user_id": 303,
                "category_id": 1,
                "amount": -40000.0,
                "direction": "EXPENSE",
                "is_internal_transfer": False,
                "is_anomaly": False,
                "full_date": date(2026, 10, 1) + timedelta(days=i),
            }
        )

    fake_db = _FakeForecastDBSession(txs)
    with open(FORECAST_EVAL_PATH, "r", encoding="utf-8") as f:
        eval_before = f.read()

    with patch.object(fc_mod, "get_db_session", _make_ctx(fake_db)):
        res_dry = CashflowForecaster().run_forecast(user_id=101, horizon_days=7, persist=False)
        res_short = CashflowForecaster().run_forecast(user_id=303, horizon_days=7, persist=True)

    assert res_dry["persisted_to_db"] is False
    assert res_short["status"] == "insufficient_data"
    assert res_short["user_id"] == 303
    assert fake_db.write_queries == []

    with open(FORECAST_EVAL_PATH, "r", encoding="utf-8") as f:
        assert f.read() == eval_before


def test_forecaster_rejects_missing_or_invalid_user_id():
    forecaster = CashflowForecaster()
    with pytest.raises(TypeError):
        forecaster.run_forecast()  # type: ignore[call-arg]

    for bad_uid in (None, 0, -1, True, "101"):
        with pytest.raises(ValueError):
            forecaster.run_forecast(user_id=bad_uid)  # type: ignore[arg-type]


def test_forecast_endpoint_requires_jwt_and_ignores_spoofed_user_id():
    client = TestClient(app)

    assert client.post("/api/v1/ai/forecast").status_code == 401
    assert (
        client.post("/api/v1/ai/forecast", headers={"Authorization": "Bearer invalid.token"}).status_code == 401
    )

    txs = _build_two_user_history()
    fake_db = _FakeForecastDBSession(txs)
    app.dependency_overrides[get_current_user] = lambda: {
        "user_id": 101,
        "email": "user101@tlu.edu.vn",
        "full_name": "User 101",
        "is_active": True,
    }
    try:
        with patch.object(fc_mod, "get_db_session", _make_ctx(fake_db)):
            resp = client.post(
                "/api/v1/ai/forecast?horizon_days=7&persist=true&user_id=202",
                headers={"Authorization": f"Bearer {create_access_token(101, 'user101@tlu.edu.vn', 'User 101')}"},
            )
        assert resp.status_code == 200
        body = resp.json()
        assert body["user_id"] == 101
        assert body["avg_daily_predicted_expense"] < 200000.0
        assert all(r["user_id"] == 101 for r in fake_db.forecasts)
    finally:
        app.dependency_overrides.clear()


def test_scheduler_runs_forecast_and_anomaly_independently_per_user():
    txs = _build_two_user_history()
    fake_db = _FakeForecastDBSession(txs, users=[{"user_id": 101, "is_active": True}, {"user_id": 202, "is_active": True}])
    forecast_calls = []
    anomaly_calls = []

    orig_fc = CashflowForecaster.run_forecast

    def _spy_fc(self, user_id, horizon_days=30, persist=True):
        forecast_calls.append((user_id, horizon_days, persist))
        return orig_fc(self, user_id=user_id, horizon_days=horizon_days, persist=persist)

    def _spy_anom(self, user_id, persist=True):
        anomaly_calls.append((user_id, persist))
        return {"user_id": user_id, "anomalies_detected": 0}

    with (
        patch.object(cron_jobs, "get_db_session", _make_ctx(fake_db)),
        patch.object(fc_mod, "get_db_session", _make_ctx(fake_db)),
        patch.object(iso_mod, "get_db_session", _make_ctx(fake_db)),
        patch.object(CashflowForecaster, "run_forecast", _spy_fc),
        patch.object(cron_jobs.AnomalyDetectionService, "detect_and_update_db", _spy_anom),
    ):
        cron_jobs.job_daily_ai_refresh()

    assert anomaly_calls == [(101, True), (202, True)]
    assert forecast_calls == [(101, 30, True), (202, 30, True)]
    assert len([r for r in fake_db.forecasts if r["user_id"] == 101]) == 30
    assert len([r for r in fake_db.forecasts if r["user_id"] == 202]) == 30
