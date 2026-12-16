"""
Regression tests cho AI-SEC-04: Bảo mật AI API (/api/v1/ai/*), vô hiệu hóa train-classifier qua HTTP,
cô lập WeeklyReportAgent & /api/v1/analytics/{weekly-report,send-alerts} theo user_id, và fail-closed Telegram.
"""

from contextlib import contextmanager
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from ai_service.forecasting import burn_rate_analyzer as br_mod
from api.main import app
from api.routers import ai_routes as ai_router_mod
from api.security import create_access_token, get_current_user
from notification import weekly_report_agent as wr_mod
from notification.weekly_report_agent import WeeklyReportAgent
from scheduler import cron_jobs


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

    def fetchall(self):
        return self._rows


class _FakeWeeklyDBSession:
    """Mô phỏng PostgreSQL cho vw_clean_transactions, fact_transactions, users."""

    def __init__(self, transactions, users=None):
        self.transactions = transactions
        self.users = users if users is not None else [{"user_id": 101, "is_active": True}, {"user_id": 202, "is_active": True}]
        self.executed_queries = []

    def execute(self, statement, params=None):
        sql = str(statement)
        params = params or {}
        self.executed_queries.append((sql, dict(params)))
        sql_upper = " ".join(sql.upper().split())

        if sql_upper.startswith("SELECT USER_ID FROM USERS"):
            return _FakeResult([(u["user_id"],) for u in self.users if u.get("is_active", True)])

        if "FROM VW_CLEAN_TRANSACTIONS" in sql_upper and "GROUP BY DAY_NAME" in sql_upper:
            has_uid = "USER_ID = :UID" in sql_upper
            uid = params.get("uid")
            grouped = {}
            for tx in self.transactions:
                if has_uid and tx["user_id"] != uid:
                    continue
                if tx["direction"] != "EXPENSE":
                    continue
                key = (tx["day_name"], tx["hour"])
                if key not in grouped:
                    grouped[key] = {
                        "day_name": tx["day_name"],
                        "hour_label": f"{tx['hour']:02d}h",
                        "total_spending": 0.0,
                        "transaction_count": 0,
                    }
                grouped[key]["total_spending"] += abs(tx["amount"])
                grouped[key]["transaction_count"] += 1
            rows = sorted(grouped.values(), key=lambda r: r["total_spending"], reverse=True)[:1]
            return _FakeResult(rows)

        if "FROM VW_CLEAN_TRANSACTIONS" in sql_upper and "IS_ANOMALY = TRUE" in sql_upper:
            has_uid = "USER_ID = :UID" in sql_upper
            uid = params.get("uid")
            rows = [
                {
                    "transaction_id": tx["transaction_id"],
                    "full_date": tx["full_date"],
                    "category_name": tx["category_name"],
                    "amount": float(tx["amount"]),
                    "clean_description": tx["clean_description"],
                    "anomaly_score": float(tx["anomaly_score"]),
                }
                for tx in self.transactions
                if (not has_uid or tx["user_id"] == uid) and tx.get("is_anomaly", False)
            ]
            return _FakeResult(rows)

        if "FROM VW_SPENDING_HEATMAP" in sql_upper or "FROM VW_ANOMALY_FEED" in sql_upper:
            # Nếu code vẫn gọi view toàn hệ thống không lọc user_id -> trả về dữ liệu của user khác để test bắt lỗi
            if "FROM VW_SPENDING_HEATMAP" in sql_upper:
                return _FakeResult(
                    [{"day_name": "Thứ Bảy", "hour_label": "23h", "total_spending": 99999999.0, "transaction_count": 1}]
                )
            return _FakeResult(
                [
                    {
                        "transaction_id": 299,
                        "full_date": "2026-11-20",
                        "category_name": "Mua sắm",
                        "amount": -88888888.0,
                        "clean_description": "LEAKED_USER_202_ANOMALY",
                        "anomaly_score": 0.99,
                    }
                ]
            )

        return _FakeResult([])


def _build_two_user_weekly_data():
    return [
        {
            "transaction_id": 1011,
            "user_id": 101,
            "day_name": "Thứ Hai",
            "hour": 12,
            "full_date": "2026-11-10",
            "category_name": "Ăn uống & Cà phê",
            "amount": -50000.0,
            "direction": "EXPENSE",
            "clean_description": "Com trua user 101",
            "is_anomaly": False,
            "anomaly_score": 0.1,
        },
        {
            "transaction_id": 1012,
            "user_id": 101,
            "day_name": "Thứ Ba",
            "hour": 14,
            "full_date": "2026-11-11",
            "category_name": "Ăn uống & Cà phê",
            "amount": -3500000.0,
            "direction": "EXPENSE",
            "clean_description": "USER_101_ANOMALY_ONLY",
            "is_anomaly": True,
            "anomaly_score": 0.91,
        },
        {
            "transaction_id": 2021,
            "user_id": 202,
            "day_name": "Chủ Nhật",
            "hour": 23,
            "full_date": "2026-11-12",
            "category_name": "Mua sắm & Đồ dùng",
            "amount": -75000000.0,
            "direction": "EXPENSE",
            "clean_description": "LEAKED_USER_202_ANOMALY",
            "is_anomaly": True,
            "anomaly_score": 0.99,
        },
    ]


def _make_ctx(fake_db):
    @contextmanager
    def _ctx():
        yield fake_db

    return _ctx


def test_ai_and_weekly_endpoints_reject_missing_or_invalid_jwt():
    client = TestClient(app)

    protected_calls = [
        ("POST", "/api/v1/ai/classify", {"description": "Highlands Coffee"}),
        ("POST", "/api/v1/ai/classify-batch", {"items": [{"description": "Highlands Coffee"}]}),
        ("POST", "/api/v1/ai/train-classifier", None),
        ("GET", "/api/v1/ai/evaluation-report", None),
        ("POST", "/api/v1/analytics/weekly-report", None),
        ("POST", "/api/v1/analytics/send-alerts", None),
    ]

    for method, url, payload in protected_calls:
        r_no_auth = client.request(method, url, json=payload)
        assert r_no_auth.status_code == 401, f"{method} {url} phải từ chối thiếu token"

        r_bad_auth = client.request(
            method,
            url,
            json=payload,
            headers={"Authorization": "Bearer invalid.jwt.token"},
        )
        assert r_bad_auth.status_code == 401, f"{method} {url} phải từ chối token sai"


def test_train_classifier_endpoint_is_disabled_for_regular_users():
    client = TestClient(app)
    app.dependency_overrides[get_current_user] = lambda: {
        "user_id": 101,
        "email": "user101@tlu.edu.vn",
        "full_name": "User 101",
        "is_active": True,
    }
    try:
        with patch.object(ai_router_mod, "train_and_evaluate_classifier") as mock_train:
            resp = client.post(
                "/api/v1/ai/train-classifier?include_db=true",
                headers={"Authorization": f"Bearer {create_access_token(101, 'user101@tlu.edu.vn', 'User 101')}"},
            )
        assert resp.status_code == 403
        mock_train.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_weekly_report_agent_isolates_user_data_and_rejects_invalid_user_id():
    with pytest.raises(TypeError):
        WeeklyReportAgent.build_weekly_report()  # type: ignore[call-arg]

    for bad_uid in (None, 0, -1, True, "101"):
        with pytest.raises(ValueError):
            WeeklyReportAgent.build_weekly_report(user_id=bad_uid)  # type: ignore[arg-type]

    txs = _build_two_user_weekly_data()
    fake_db = _FakeWeeklyDBSession(txs)

    with (
        patch.object(wr_mod, "get_db_session", _make_ctx(fake_db)),
        patch.object(
            br_mod.BurnRateAnalyzer,
            "analyze_month",
            side_effect=lambda user_id, year=None, month=None: {
                "user_id": user_id,
                "period": "2026-11",
                "mtd_income": 10_000_000 if user_id == 101 else 5_000_000,
                "mtd_expense": 3_550_000 if user_id == 101 else 75_000_000,
                "daily_burn_rate": 100_000,
                "projected_eom_balance": 6_000_000,
                "projected_savings_rate_pct": 60.0,
                "alert_level": "SAFE",
                "advice": "OK",
                "over_budget_categories": [],
            },
        ),
    ):
        report_101 = WeeklyReportAgent.build_weekly_report(user_id=101)

    assert report_101["user_id"] == 101
    assert "USER_101_ANOMALY_ONLY" in report_101["report_markdown"]
    assert "LEAKED_USER_202_ANOMALY" not in report_101["report_markdown"]
    assert "75,000,000" not in report_101["report_markdown"]
    assert "Thứ Ba" in report_101["report_markdown"]
    assert "Chủ Nhật" not in report_101["report_markdown"]


def test_weekly_report_and_alerts_fail_closed_without_sending_to_shared_telegram():
    txs = _build_two_user_weekly_data()
    fake_db = _FakeWeeklyDBSession(txs)
    client = TestClient(app)

    app.dependency_overrides[get_current_user] = lambda: {
        "user_id": 101,
        "email": "user101@tlu.edu.vn",
        "full_name": "User 101",
        "is_active": True,
    }
    try:
        with (
            patch.object(wr_mod, "get_db_session", _make_ctx(fake_db)),
            patch.object(
                br_mod.BurnRateAnalyzer,
                "analyze_month",
                return_value={
                    "user_id": 101,
                    "period": "2026-11",
                    "mtd_income": 10_000_000,
                    "mtd_expense": 3_550_000,
                    "daily_burn_rate": 100_000,
                    "projected_eom_balance": 6_000_000,
                    "projected_savings_rate_pct": 60.0,
                    "alert_level": "SAFE",
                    "advice": "OK",
                    "over_budget_categories": [],
                },
            ),
            patch.object(wr_mod.TelegramNotifier, "send_message") as mock_tg_send,
        ):
            r_report = client.post(
                "/api/v1/analytics/weekly-report?user_id=202",
                headers={"Authorization": f"Bearer {create_access_token(101, 'user101@tlu.edu.vn', 'User 101')}"},
            )
            r_alerts = client.post(
                "/api/v1/analytics/send-alerts?user_id=202",
                headers={"Authorization": f"Bearer {create_access_token(101, 'user101@tlu.edu.vn', 'User 101')}"},
            )

        mock_tg_send.assert_not_called()

        assert r_report.status_code == 200
        body_rep = r_report.json()
        assert body_rep["user_id"] == 101
        assert body_rep["delivery"]["sent"] is False
        assert "USER_101_ANOMALY_ONLY" in body_rep["report_markdown"]
        assert "LEAKED_USER_202_ANOMALY" not in body_rep["report_markdown"]

        assert r_alerts.status_code == 200
        body_al = r_alerts.json()
        assert body_al["user_id"] == 101
        assert body_al["anomalies_count"] == 1
        assert body_al["delivery"]["sent"] is False
        assert "USER_101_ANOMALY_ONLY" in body_al["delivery"]["preview_message"]
        assert "LEAKED_USER_202_ANOMALY" not in body_al["delivery"]["preview_message"]
    finally:
        app.dependency_overrides.clear()


def test_scheduler_weekly_report_processes_users_separately_and_never_sends_shared_telegram():
    txs = _build_two_user_weekly_data()
    fake_db = _FakeWeeklyDBSession(txs, users=[{"user_id": 101, "is_active": True}, {"user_id": 202, "is_active": True}])
    called_uids = []

    orig_send = WeeklyReportAgent.send_weekly_report

    def _spy_send(user_id):
        called_uids.append(user_id)
        return orig_send(user_id=user_id)

    with (
        patch.object(cron_jobs, "get_db_session", _make_ctx(fake_db)),
        patch.object(wr_mod, "get_db_session", _make_ctx(fake_db)),
        patch.object(
            br_mod.BurnRateAnalyzer,
            "analyze_month",
            side_effect=lambda user_id, year=None, month=None: {
                "user_id": user_id,
                "period": "2026-11",
                "mtd_income": 10_000_000,
                "mtd_expense": 1_000_000,
                "daily_burn_rate": 50_000,
                "projected_eom_balance": 9_000_000,
                "projected_savings_rate_pct": 90.0,
                "alert_level": "SAFE",
                "advice": "OK",
                "over_budget_categories": [],
            },
        ),
        patch.object(WeeklyReportAgent, "send_weekly_report", side_effect=_spy_send),
        patch.object(wr_mod.TelegramNotifier, "send_message") as mock_tg_send,
    ):
        cron_jobs.job_weekly_report()

    assert called_uids == [101, 202]
    mock_tg_send.assert_not_called()
