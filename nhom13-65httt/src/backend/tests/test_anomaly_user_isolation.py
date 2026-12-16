"""
Regression tests cho AI-SEC-01: Cô lập dữ liệu AnomalyDetectionService theo user_id,
bảo vệ endpoint /api/v1/ai/detect-anomalies bằng JWT và kiểm tra caller scheduler.
"""

from contextlib import contextmanager
from datetime import date
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from ai_service.anomaly_detection import isolation_forest as iso_mod
from ai_service.anomaly_detection.isolation_forest import AnomalyDetectionService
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


class _FakeDBSession:
    """Mô phỏng hành vi đọc/ghi PostgreSQL trên fact_transactions và users để kiểm chứng SQL isolation."""

    def __init__(self, transactions, users=None):
        self.transactions = transactions
        self.users = users or [{"user_id": 101, "is_active": True}, {"user_id": 202, "is_active": True}]
        self.executed_queries = []
        self.write_queries = []
        self.pipeline_logs = []

    def execute(self, statement, params=None):
        sql = str(statement)
        params = params or {}
        self.executed_queries.append((sql, dict(params)))

        sql_upper = " ".join(sql.upper().split())

        if sql_upper.startswith("SELECT USER_ID FROM USERS"):
            active = [(u["user_id"],) for u in self.users if u.get("is_active", True)]
            return _FakeResult(active)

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
                        "category_name": tx["category_name"],
                        "abs_amount": abs(tx["amount"]),
                        "signed_amount": tx["amount"],
                        "clean_description": tx["clean_description"],
                        "raw_description": tx["raw_description"],
                        "full_date": tx["full_date"],
                        "hour": tx["hour"],
                        "is_weekend": tx["is_weekend"],
                        "account_name": tx["account_name"],
                    }
                )
            return _FakeResult(rows)

        if sql_upper.startswith("UPDATE FACT_TRANSACTIONS SET IS_ANOMALY = FALSE"):
            self.write_queries.append((sql, dict(params)))
            has_user_filter = "WHERE USER_ID = :UID" in sql_upper
            for tx in self.transactions:
                if has_user_filter and tx["user_id"] != params.get("uid"):
                    continue
                tx["is_anomaly"] = False
                tx["anomaly_score"] = 0.0
            return _FakeResult([])

        if sql_upper.startswith("UPDATE FACT_TRANSACTIONS SET IS_ANOMALY = :IS_ANOM"):
            self.write_queries.append((sql, dict(params)))
            has_user_filter = "USER_ID = :UID" in sql_upper
            for tx in self.transactions:
                if tx["transaction_id"] != params.get("tx_id"):
                    continue
                if has_user_filter and tx["user_id"] != params.get("uid"):
                    continue
                tx["is_anomaly"] = bool(params["is_anom"])
                tx["anomaly_score"] = float(params["score"])
            return _FakeResult([])

        if sql_upper.startswith("INSERT INTO PIPELINE_EXECUTION_LOGS"):
            self.write_queries.append((sql, dict(params)))
            self.pipeline_logs.append(dict(params))
            return _FakeResult([])

        return _FakeResult([])


def _build_two_user_transactions():
    txs = []
    # User 101 (A): 10 giao dịch bình thường (~50k) + 1 giao dịch đột biến 5,000,000 lúc 2h sáng
    for i in range(1, 11):
        txs.append(
            {
                "transaction_id": 100 + i,
                "user_id": 101,
                "category_id": 1,
                "category_name": "Ăn uống & Cà phê",
                "amount": -(45000.0 + i * 1000.0),
                "direction": "EXPENSE",
                "is_internal_transfer": False,
                "clean_description": f"An trua user 101 #{i}",
                "raw_description": f"An trua user 101 #{i}",
                "full_date": date(2026, 11, i),
                "hour": 12,
                "is_weekend": False,
                "account_name": "VCB User A",
                "is_anomaly": False,
                "anomaly_score": 0.0,
            }
        )
    txs.append(
        {
            "transaction_id": 199,
            "user_id": 101,
            "category_id": 1,
            "category_name": "Ăn uống & Cà phê",
            "amount": -5000000.0,
            "direction": "EXPENSE",
            "is_internal_transfer": False,
            "clean_description": "Chuyen tien bat thuong user 101",
            "raw_description": "Chuyen tien bat thuong user 101",
            "full_date": date(2026, 11, 15),
            "hour": 2,
            "is_weekend": True,
            "account_name": "VCB User A",
            "is_anomaly": False,
            "anomaly_score": 0.0,
        }
    )

    # User 202 (B): 10 giao dịch bình thường (~60k) + 1 giao dịch đã gắn cờ anomaly trước đó
    for i in range(1, 11):
        txs.append(
            {
                "transaction_id": 200 + i,
                "user_id": 202,
                "category_id": 1,
                "category_name": "Ăn uống & Cà phê",
                "amount": -(55000.0 + i * 1000.0),
                "direction": "EXPENSE",
                "is_internal_transfer": False,
                "clean_description": f"An trua user 202 #{i}",
                "raw_description": f"An trua user 202 #{i}",
                "full_date": date(2026, 11, i),
                "hour": 13,
                "is_weekend": False,
                "account_name": "MB User B",
                "is_anomaly": False,
                "anomaly_score": 0.0,
            }
        )
    txs.append(
        {
            "transaction_id": 299,
            "user_id": 202,
            "category_id": 1,
            "category_name": "Ăn uống & Cà phê",
            "amount": -4500000.0,
            "direction": "EXPENSE",
            "is_internal_transfer": False,
            "clean_description": "Giao dich rieng user 202",
            "raw_description": "Giao dich rieng user 202",
            "full_date": date(2026, 11, 16),
            "hour": 23,
            "is_weekend": False,
            "account_name": "MB User B",
            "is_anomaly": True,
            "anomaly_score": 0.95,
        }
    )
    return txs


def _make_fake_ctx(fake_db):
    @contextmanager
    def _ctx():
        yield fake_db

    return _ctx


def test_service_isolates_read_reset_and_update_for_user_a_without_affecting_user_b():
    txs = _build_two_user_transactions()
    fake_db = _FakeDBSession(txs)

    with patch.object(iso_mod, "get_db_session", _make_fake_ctx(fake_db)):
        res = AnomalyDetectionService().detect_and_update_db(user_id=101, persist=True)

    # 1 & 2: Chỉ đọc và trả về giao dịch của user 101 (11 giao dịch), không chứa giao dịch user 202
    assert res["user_id"] == 101
    assert res["total_evaluated"] == 11
    returned_ids = {item["transaction_id"] for item in res["anomalies"]}
    assert 199 in returned_ids
    assert 299 not in returned_ids

    # Kiểm tra SQL SELECT, RESET và UPDATE đều có tham số uid=101
    select_queries = [q for q in fake_db.executed_queries if "FROM FACT_TRANSACTIONS" in q[0].upper()]
    assert len(select_queries) == 1
    assert "USER_ID = :UID" in select_queries[0][0].upper()
    assert select_queries[0][1]["uid"] == 101

    reset_queries = [q for q in fake_db.write_queries if "IS_ANOMALY = FALSE" in q[0].upper()]
    assert len(reset_queries) == 1
    assert "WHERE USER_ID = :UID" in reset_queries[0][0].upper()
    assert reset_queries[0][1]["uid"] == 101

    update_queries = [q for q in fake_db.write_queries if "WHERE TRANSACTION_ID = :TX_ID" in q[0].upper()]
    assert len(update_queries) == 11
    assert all("AND USER_ID = :UID" in q[0].upper() and q[1]["uid"] == 101 for q in update_queries)

    # 3, 4 & 5: Dữ liệu của user 202 giữ nguyên hoàn toàn (tx 299 vẫn is_anomaly=True, score=0.95)
    user_b_outlier = next(t for t in txs if t["transaction_id"] == 299)
    assert user_b_outlier["is_anomaly"] is True
    assert user_b_outlier["anomaly_score"] == 0.95

    user_a_outlier = next(t for t in txs if t["transaction_id"] == 199)
    assert user_a_outlier["is_anomaly"] is True
    assert user_a_outlier["anomaly_score"] >= 0.82


def test_service_persist_false_performs_zero_db_writes():
    txs = _build_two_user_transactions()
    fake_db = _FakeDBSession(txs)

    with patch.object(iso_mod, "get_db_session", _make_fake_ctx(fake_db)):
        res = AnomalyDetectionService().detect_and_update_db(user_id=101, persist=False)

    assert res["persisted_to_db"] is False
    assert res["total_evaluated"] == 11
    assert fake_db.write_queries == []
    assert next(t for t in txs if t["transaction_id"] == 199)["is_anomaly"] is False
    assert next(t for t in txs if t["transaction_id"] == 299)["is_anomaly"] is True


def test_service_handles_empty_user_transactions_safely():
    txs = _build_two_user_transactions()
    fake_db = _FakeDBSession(txs)

    with patch.object(iso_mod, "get_db_session", _make_fake_ctx(fake_db)):
        res = AnomalyDetectionService().detect_and_update_db(user_id=999, persist=True)

    assert res["status"] == "empty"
    assert res["user_id"] == 999
    assert res["total_evaluated"] == 0
    assert res["anomalies_detected"] == 0
    assert res["anomalies"] == []
    assert fake_db.write_queries == []


def test_service_rejects_missing_or_invalid_user_id():
    service = AnomalyDetectionService()
    with pytest.raises(TypeError):
        service.detect_and_update_db()  # type: ignore[call-arg]

    for bad_uid in (None, 0, -5, True, "101"):
        with pytest.raises(ValueError):
            service.detect_and_update_db(user_id=bad_uid)  # type: ignore[arg-type]


def test_endpoint_requires_valid_jwt_and_ignores_client_user_id_tampering():
    client = TestClient(app)

    # 10: Thiếu token -> 401
    resp_no_auth = client.post("/api/v1/ai/detect-anomalies")
    assert resp_no_auth.status_code == 401

    # 10: Token không hợp lệ -> 401
    resp_bad_auth = client.post(
        "/api/v1/ai/detect-anomalies",
        headers={"Authorization": "Bearer invalid.jwt.token"},
    )
    assert resp_bad_auth.status_code == 401

    # 9 & 11: Token hợp lệ của user 101; ngay cả khi client truyền ?user_id=202 vẫn chỉ xử lý user 101
    txs = _build_two_user_transactions()
    fake_db = _FakeDBSession(txs)
    app.dependency_overrides[get_current_user] = lambda: {
        "user_id": 101,
        "email": "user101@tlu.edu.vn",
        "full_name": "User 101",
        "is_active": True,
    }
    try:
        with patch.object(iso_mod, "get_db_session", _make_fake_ctx(fake_db)):
            resp_ok = client.post(
                "/api/v1/ai/detect-anomalies?persist=true&user_id=202",
                headers={"Authorization": f"Bearer {create_access_token(101, 'user101@tlu.edu.vn', 'User 101')}"},
            )
        assert resp_ok.status_code == 200
        body = resp_ok.json()
        assert body["user_id"] == 101
        assert body["total_evaluated"] == 11
        assert all(a["transaction_id"] != 299 for a in body["anomalies"])
        assert next(t for t in txs if t["transaction_id"] == 299)["is_anomaly"] is True
    finally:
        app.dependency_overrides.clear()


def test_scheduler_daily_ai_refresh_processes_each_user_separately():
    txs = _build_two_user_transactions()
    fake_db = _FakeDBSession(txs, users=[{"user_id": 101, "is_active": True}, {"user_id": 202, "is_active": True}])
    called_user_ids = []

    orig_detect = AnomalyDetectionService.detect_and_update_db

    def _spy_detect(self, user_id, persist=True):
        called_user_ids.append((user_id, persist))
        return orig_detect(self, user_id=user_id, persist=persist)

    with (
        patch.object(cron_jobs, "get_db_session", _make_fake_ctx(fake_db)),
        patch.object(iso_mod, "get_db_session", _make_fake_ctx(fake_db)),
        patch.object(AnomalyDetectionService, "detect_and_update_db", _spy_detect),
        patch.object(cron_jobs.CashflowForecaster, "run_forecast", return_value={"evaluation": {"mape_pct": 8.5}}),
    ):
        cron_jobs.job_daily_ai_refresh()

    assert called_user_ids == [(101, True), (202, True)]
    assert next(t for t in txs if t["transaction_id"] == 199)["is_anomaly"] is True
    assert next(t for t in txs if t["transaction_id"] == 299)["is_anomaly"] is True
