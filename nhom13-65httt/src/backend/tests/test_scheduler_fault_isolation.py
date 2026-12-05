"""
Kiểm chứng cô lập lỗi trong Scheduler (Mốc C — Nhiệm vụ 27):
- Lỗi Anomaly ở user A không chặn Forecast của user A và không chặn user B.
- Lỗi Forecast ở user A không chặn Forecast của user B.
- Lỗi WeeklyReport ở user A không chặn user B và không bao giờ gửi Telegram thật.
"""

from contextlib import contextmanager
from unittest.mock import patch

from scheduler import cron_jobs


class _FakeUserDB:
    def __init__(self, user_ids):
        self._user_ids = user_ids

    def execute(self, statement, params=None):
        class _Res:
            def __init__(self, rows):
                self._rows = rows

            def fetchall(self):
                return self._rows

        return _Res([(uid,) for uid in self._user_ids])


def _make_ctx(fake_db):
    @contextmanager
    def _ctx():
        yield fake_db

    return _ctx


def test_daily_ai_refresh_isolates_anomaly_and_forecast_failures_across_modules_and_users():
    fake_db = _FakeUserDB([101, 202])
    anomaly_calls = []
    forecast_calls = []

    def _anom(self, user_id, persist=True):
        anomaly_calls.append(user_id)
        if user_id == 101:
            raise RuntimeError("simulated anomaly error for user 101")
        return {"user_id": user_id, "anomalies_detected": 2}

    def _fc(self, user_id, horizon_days=30, persist=True):
        forecast_calls.append(user_id)
        if user_id == 202:
            raise RuntimeError("simulated forecast error for user 202")
        return {"user_id": user_id, "status": "ok"}

    with (
        patch.object(cron_jobs, "get_db_session", _make_ctx(fake_db)),
        patch.object(cron_jobs.AnomalyDetectionService, "detect_and_update_db", _anom),
        patch.object(cron_jobs.CashflowForecaster, "run_forecast", _fc),
    ):
        summary = cron_jobs.job_daily_ai_refresh()

    assert anomaly_calls == [101, 202]
    assert forecast_calls == [101, 202]
    assert summary["status"] == "ok"
    assert summary["users_total"] == 2
    assert summary["total_anomalies"] == 2
    assert summary["forecasted_users"] == 1
    assert summary["anomaly_failed"] == 1
    assert summary["forecast_failed"] == 1


def test_weekly_report_job_isolates_user_failure_without_external_telegram_calls():
    fake_db = _FakeUserDB([101, 202])
    called_users = []

    def _send(user_id):
        called_users.append(user_id)
        if user_id == 101:
            raise RuntimeError("simulated weekly report error for user 101")
        return {"user_id": user_id, "delivery": {"mode": "fail_closed_no_private_channel"}}

    with (
        patch.object(cron_jobs, "get_db_session", _make_ctx(fake_db)),
        patch.object(cron_jobs.WeeklyReportAgent, "send_weekly_report", side_effect=_send),
    ):
        summary = cron_jobs.job_weekly_report()

    assert called_users == [101, 202]
    assert summary["status"] == "ok"
    assert summary["users_total"] == 2
    assert summary["processed"] == 1
    assert summary["failed"] == 1
