"""
Regression tests cho AI-SEC-03: Cô lập dữ liệu BurnRateAnalyzer theo user_id,
bảo vệ endpoint GET /api/v1/ai/burn-rate bằng JWT và kiểm tra caller Analytics / Gemini.
"""

from contextlib import contextmanager
from datetime import date
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from ai_service.chat_agent.gemini_agent import GeminiFinanceChatAgent
from ai_service.forecasting import burn_rate_analyzer as br_mod
from ai_service.forecasting.burn_rate_analyzer import BurnRateAnalyzer
from api.dependencies import get_db
from api.main import app
from api.security import create_access_token, get_current_user, get_optional_user


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def first(self):
        return self._rows[0] if self._rows else None

    def scalar(self):
        if not self._rows:
            return None
        row = self._rows[0]
        return row[0] if isinstance(row, (tuple, list)) else row

    def mappings(self):
        return self

    def all(self):
        return self._rows


class _FakeBurnRateDBSession:
    """Mô phỏng PostgreSQL cho fact_transactions, vw_clean_transactions, dim_category, ai_spending_forecast."""

    def __init__(self, transactions, forecasts=None):
        self.transactions = transactions
        self.forecasts = forecasts if forecasts is not None else []
        self.executed_queries = []

    def execute(self, statement, params=None):
        sql = str(statement)
        params = params or {}
        self.executed_queries.append((sql, dict(params)))
        sql_upper = " ".join(sql.upper().split())

        if "FROM FACT_TRANSACTIONS F" in sql_upper and "MAX(D.DAY)" in sql_upper:
            uid = params.get("uid")
            matching = [
                tx
                for tx in self.transactions
                if tx["user_id"] == uid
                and not tx.get("is_internal_transfer", False)
                and (params.get("y") is None or tx["year"] == params.get("y"))
                and (params.get("m") is None or tx["month"] == params.get("m"))
            ]
            if not matching:
                return _FakeResult([]) if "GROUP BY" in sql_upper else _FakeResult([(1,)])
            if "GROUP BY" in sql_upper:
                latest_ym = max((tx["year"], tx["month"]) for tx in matching)
                max_day = max(tx["day"] for tx in matching if (tx["year"], tx["month"]) == latest_ym)
                return _FakeResult([(latest_ym[0], latest_ym[1], max_day)])
            return _FakeResult([(max(tx["day"] for tx in matching),)])

        if "FROM VW_CLEAN_TRANSACTIONS" in sql_upper and "MTD_INCOME" in sql_upper:
            uid = params.get("uid")
            y, m = params.get("y"), params.get("m")
            matching = [
                tx
                for tx in self.transactions
                if tx["user_id"] == uid and tx["year"] == y and tx["month"] == m and not tx.get("is_internal_transfer", False)
            ]
            inc = sum(tx["amount"] for tx in matching if tx["direction"] == "INCOME")
            exp = sum(abs(tx["amount"]) for tx in matching if tx["direction"] == "EXPENSE")
            return _FakeResult([(float(inc), float(exp))])

        if "FROM DIM_CATEGORY" in sql_upper and "MONTHLY_BUDGET" in sql_upper:
            return _FakeResult([(10_000_000.0,)])

        if "FROM AI_SPENDING_FORECAST" in sql_upper:
            has_uid = "USER_ID = :UID" in sql_upper
            uid = params.get("uid")
            y, m, d_elapsed = params.get("y"), params.get("m"), params.get("d_elapsed", 0)
            matching = [
                fc
                for fc in self.forecasts
                if (not has_uid or fc["user_id"] == uid)
                and fc["forecast_date"].year == y
                and fc["forecast_date"].month == m
                and fc["forecast_date"].day > d_elapsed
            ]
            return _FakeResult([(float(sum(fc["predicted_amount"] for fc in matching)), len(matching))])

        if "FROM VW_CLEAN_TRANSACTIONS" in sql_upper and "OVER_BUDGET_PCT" in sql_upper:
            return _FakeResult([])

        if "FROM VW_CLEAN_TRANSACTIONS" in sql_upper and "NET_SAVINGS_RATE_PCT" in sql_upper:
            return _FakeResult([])

        if "FROM VW_CLEAN_TRANSACTIONS" in sql_upper and "TOTAL_SPENDING DESC" in sql_upper:
            return _FakeResult([])

        if "FROM VW_CLEAN_TRANSACTIONS" in sql_upper and "IS_ANOMALY = TRUE" in sql_upper:
            return _FakeResult([])

        return _FakeResult([])


def _build_two_user_data():
    txs = [
        # User 101: Thu 20,000,000, Chi 2,000,000 trong 10 ngày đầu tháng 11/2026
        {"user_id": 101, "year": 2026, "month": 11, "day": 5, "amount": 20_000_000.0, "direction": "INCOME", "is_internal_transfer": False},
        {"user_id": 101, "year": 2026, "month": 11, "day": 10, "amount": -2_000_000.0, "direction": "EXPENSE", "is_internal_transfer": False},
        # User 202: Thu 5,000,000, Chi 50,000,000 trong tháng 11/2026
        {"user_id": 202, "year": 2026, "month": 11, "day": 5, "amount": 5_000_000.0, "direction": "INCOME", "is_internal_transfer": False},
        {"user_id": 202, "year": 2026, "month": 11, "day": 10, "amount": -50_000_000.0, "direction": "EXPENSE", "is_internal_transfer": False},
    ]
    forecasts = [
        # Dự báo của User 101: còn 1,000,000
        {"user_id": 101, "forecast_date": date(2026, 11, 15), "predicted_amount": 1_000_000.0},
        # Dự báo của User 202: còn 90,000,000 (nếu bị trộn vào user 101 sẽ làm user 101 âm nặng)
        {"user_id": 202, "forecast_date": date(2026, 11, 15), "predicted_amount": 90_000_000.0},
    ]
    return txs, forecasts


def _make_ctx(fake_db):
    @contextmanager
    def _ctx():
        yield fake_db

    return _ctx


def test_burn_rate_isolates_transactions_and_forecasts_between_users():
    txs, forecasts = _build_two_user_data()
    fake_db = _FakeBurnRateDBSession(txs, forecasts)

    with patch.object(br_mod, "get_db_session", _make_ctx(fake_db)):
        res_a = BurnRateAnalyzer.analyze_month(user_id=101, year=2026, month=11)

    assert res_a["user_id"] == 101
    assert res_a["mtd_income"] == 20_000_000
    assert res_a["mtd_expense"] == 2_000_000
    assert res_a["projected_eom_expense"] == 3_000_000
    assert res_a["projected_eom_balance"] == 17_000_000
    assert res_a["alert_level"] == "SAFE"

    # Kiểm tra mọi truy vấn đều lọc user_id = :uid
    for sql, params in fake_db.executed_queries:
        if "DIM_CATEGORY" in sql.upper():
            continue
        assert params.get("uid") == 101


def test_burn_rate_handles_empty_user_and_missing_forecast_safely():
    txs, _ = _build_two_user_data()
    fake_db = _FakeBurnRateDBSession(txs, forecasts=[])

    with patch.object(br_mod, "get_db_session", _make_ctx(fake_db)):
        res_empty = BurnRateAnalyzer.analyze_month(user_id=999)
        res_no_fc = BurnRateAnalyzer.analyze_month(user_id=101, year=2026, month=11)

    assert res_empty["status"] == "empty"
    assert res_empty["user_id"] == 999
    assert res_empty["projected_eom_balance"] == 0

    assert res_no_fc["projection_source"] == "linear_daily_burn_rate"
    assert res_no_fc["mtd_expense"] == 2_000_000


def test_burn_rate_rejects_missing_or_invalid_user_id():
    with pytest.raises(TypeError):
        BurnRateAnalyzer.analyze_month()  # type: ignore[call-arg]

    for bad_uid in (None, 0, -5, True, "101"):
        with pytest.raises(ValueError):
            BurnRateAnalyzer.analyze_month(user_id=bad_uid)  # type: ignore[arg-type]


def test_burn_rate_endpoint_requires_jwt_and_ignores_spoofed_user_id():
    client = TestClient(app)

    assert client.get("/api/v1/ai/burn-rate").status_code == 401
    assert (
        client.get("/api/v1/ai/burn-rate", headers={"Authorization": "Bearer invalid.token"}).status_code == 401
    )

    txs, forecasts = _build_two_user_data()
    fake_db = _FakeBurnRateDBSession(txs, forecasts)
    app.dependency_overrides[get_current_user] = lambda: {
        "user_id": 101,
        "email": "user101@tlu.edu.vn",
        "full_name": "User 101",
        "is_active": True,
    }
    try:
        with patch.object(br_mod, "get_db_session", _make_ctx(fake_db)):
            resp = client.get(
                "/api/v1/ai/burn-rate?year=2026&month=11&user_id=202",
                headers={"Authorization": f"Bearer {create_access_token(101, 'user101@tlu.edu.vn', 'User 101')}"},
            )
        assert resp.status_code == 200
        body = resp.json()
        assert body["user_id"] == 101
        assert body["mtd_income"] == 20_000_000
        assert body["projected_eom_balance"] == 17_000_000
    finally:
        app.dependency_overrides.clear()


def test_analytics_and_gemini_callers_pass_bound_user_id():
    txs, forecasts = _build_two_user_data()
    fake_db = _FakeBurnRateDBSession(txs, forecasts)

    # 1. Gemini tool get_burn_rate_and_forecast
    agent = GeminiFinanceChatAgent(user_id=101)
    tools = {fn.__name__: fn for fn in agent._build_tools()}
    with patch.object(br_mod, "get_db_session", _make_ctx(fake_db)):
        gemini_res = tools["get_burn_rate_and_forecast"](year=2026, month=11)
    assert gemini_res["user_id"] == 101
    assert gemini_res["mtd_income"] == 20_000_000

    # 2. Analytics /api/v1/analytics/kpi-summary
    client = TestClient(app)
    app.dependency_overrides[get_optional_user] = lambda: {"user_id": 101, "email": "u101@tlu.edu.vn", "is_active": True}
    app.dependency_overrides[get_db] = lambda: fake_db
    try:
        with patch.object(br_mod, "get_db_session", _make_ctx(fake_db)):
            resp = client.get("/api/v1/analytics/kpi-summary?year=2026&month=11")
        assert resp.status_code == 200
        data = resp.json()
        assert data["user_id"] == 101
        assert data["q4_projected_end_of_month_balance"]["projected_eom_balance"] == 17_000_000
    finally:
        app.dependency_overrides.clear()
