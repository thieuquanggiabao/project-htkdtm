import hashlib
import logging
import os
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import text

from ai_service.anomaly_detection import AnomalyDetectionService
from ai_service.forecasting import CashflowForecaster
from api.dependencies import get_db_session
from etl_pipeline.pipeline_runner import ETLPipelineRunner
from ingestion.email_collector.imap_client import IMAPEmailCollector
from ingestion.statement_parser import StatementPDFParser, StatementTabularParser
from notification import WeeklyReportAgent

logger = logging.getLogger(__name__)

WATCH_FOLDER = os.getenv("WATCH_STATEMENTS_FOLDER", "/app/watch_statements")


def _positive_interval_minutes(env_name: str, default: int) -> int:
    value = os.getenv(env_name)
    if value is None:
        return default
    try:
        interval = int(value)
    except ValueError as exc:
        raise ValueError(f"{env_name} phải là số nguyên dương.") from exc
    if interval < 1:
        raise ValueError(f"{env_name} phải là số nguyên dương.")
    return interval


EMAIL_POLL_INTERVAL_MINUTES = _positive_interval_minutes("EMAIL_POLL_INTERVAL_MINUTES", 15)
WATCH_FOLDER_SCAN_INTERVAL_MINUTES = _positive_interval_minutes("WATCH_FOLDER_SCAN_INTERVAL_MINUTES", 5)
scheduler = BackgroundScheduler(timezone="Asia/Ho_Chi_Minh")


def _statement_pipeline_name(file_name: str) -> str:
    prefix = "WatchFolder_"
    digest = hashlib.sha256(file_name.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}{file_name[:70]}_{digest}"


def job_poll_emails():
    """Tác vụ định kỳ mỗi 15 phút: quét email biến động số dư và đẩy vào Kho dữ liệu."""
    collector = IMAPEmailCollector()
    if not collector.is_configured():
        logger.info("Bỏ qua email batch: chưa cấu hình IMAP.")
        return
    try:
        dtos = collector.collect_and_stage()
        if not dtos:
            logger.info("Email batch hoàn thành: không có giao dịch mới.")
            return
        summary = ETLPipelineRunner().run(dtos, pipeline_name="Scheduled_Email_Collector")
        logger.info("Email batch hoàn thành: %s", summary)
    except Exception:
        logger.exception("Email batch thất bại.")
        raise


def scan_watch_folder(force_rescan: bool = False) -> dict:
    """Quét thư mục watch_statements tìm các file sao kê mới chưa được nạp."""
    if not os.path.isdir(WATCH_FOLDER):
        logger.info("Không tìm thấy thư mục sao kê theo dõi: %s", WATCH_FOLDER)
        return {"scanned_files": 0, "details": [], "failed_files": 0}

    with get_db_session() as db:
        staged_rows = db.execute(text("SELECT DISTINCT file_name FROM stg_raw_statements")).fetchall()
        successful_rows = db.execute(
            text("""
                SELECT pipeline_name
                FROM pipeline_execution_logs
                WHERE status = 'SUCCESS' AND pipeline_name LIKE 'WatchFolder_%'
            """)
        ).fetchall()

    already_staged = {row[0] for row in staged_rows}
    pipeline_prefix = "WatchFolder_"
    successfully_processed = {
        row[0]
        for row in successful_rows
        if row[0].startswith(pipeline_prefix)
    }
    details = []

    for fname in sorted(os.listdir(WATCH_FOLDER)):
        ext = os.path.splitext(fname)[1].lower()
        if ext not in (".xlsx", ".xls", ".csv", ".pdf"):
            continue
        if not os.path.isfile(os.path.join(WATCH_FOLDER, fname)):
            continue
        pipeline_name = _statement_pipeline_name(fname)
        if not force_rescan and pipeline_name in successfully_processed:
            continue

        fpath = os.path.join(WATCH_FOLDER, fname)
        try:
            if ext == ".pdf":
                dtos = StatementPDFParser().parse_file(fpath, save_to_staging=fname not in already_staged)
            else:
                dtos = StatementTabularParser().parse_file(
                    fpath, save_to_staging=fname not in already_staged
                )
            if not dtos:
                details.append({"file_name": fname, "status": "empty"})
                continue

            summary = ETLPipelineRunner().run(dtos, pipeline_name=pipeline_name)
            details.append({"file_name": fname, "status": summary["status"], "summary": summary})
            if summary["status"] == "SUCCESS":
                successfully_processed.add(pipeline_name)
        except Exception as exc:
            logger.exception("Batch sao kê thất bại với file %s.", fname)
            details.append({"file_name": fname, "status": "failed", "error": str(exc)})

    failed_files = sum(detail["status"] in ("failed", "PARTIAL") for detail in details)
    return {"scanned_files": len(details), "failed_files": failed_files, "details": details}


def job_daily_ai_refresh():
    """Tác vụ hằng ngày: chạy lại Phát hiện giao dịch bất thường và Dự báo dòng tiền 30 ngày riêng theo từng user_id."""
    summary = {
        "status": "ok",
        "users_total": 0,
        "total_anomalies": 0,
        "forecasted_users": 0,
        "anomaly_failed": 0,
        "forecast_failed": 0,
    }
    try:
        with get_db_session() as db:
            user_rows = db.execute(
                text("SELECT user_id FROM users WHERE is_active = TRUE ORDER BY user_id")
            ).fetchall()

        summary["users_total"] = len(user_rows)
        for (uid,) in user_rows:
            uid_int = int(uid)
            try:
                anom_res = AnomalyDetectionService().detect_and_update_db(user_id=uid_int, persist=True)
                summary["total_anomalies"] += int(anom_res.get("anomalies_detected", 0))
            except Exception as exc:
                summary["anomaly_failed"] += 1
                logger.error(f"Lỗi anomaly user_id={uid_int} trong job_daily_ai_refresh: {exc}")

            try:
                fc_res = CashflowForecaster().run_forecast(user_id=uid_int, horizon_days=30, persist=True)
                if fc_res.get("status") != "insufficient_data":
                    summary["forecasted_users"] += 1
            except Exception as exc:
                summary["forecast_failed"] += 1
                logger.error(f"Lỗi forecast user_id={uid_int} trong job_daily_ai_refresh: {exc}")

        logger.info(
            f"Daily AI refresh hoàn thành: {summary['total_anomalies']} anomalies, "
            f"forecasted {summary['forecasted_users']}/{summary['users_total']} users"
        )
    except Exception as exc:
        summary["status"] = "error"
        logger.error(f"Lỗi khi chạy job_daily_ai_refresh: {exc}")
    return summary


def job_weekly_report():
    """Tác vụ hằng tuần (Chủ nhật 20:00): tổng hợp bản tin tài chính riêng theo từng user active (fail-closed khi chưa có kênh nhận riêng)."""
    summary = {"status": "ok", "users_total": 0, "processed": 0, "failed": 0}
    try:
        with get_db_session() as db:
            user_rows = db.execute(
                text("SELECT user_id FROM users WHERE is_active = TRUE ORDER BY user_id")
            ).fetchall()

        summary["users_total"] = len(user_rows)
        for (uid,) in user_rows:
            uid_int = int(uid)
            try:
                res = WeeklyReportAgent.send_weekly_report(user_id=uid_int)
                summary["processed"] += 1
                logger.info(f"Weekly report user_id={uid_int}: mode={res.get('delivery', {}).get('mode')}")
            except Exception as exc:
                summary["failed"] += 1
                logger.error(f"Lỗi weekly report user_id={uid_int}: {exc}")

        logger.info(f"Weekly report job hoàn thành cho {summary['processed']}/{summary['users_total']} users.")
    except Exception as exc:
        summary["status"] = "error"
        logger.error(f"Lỗi khi chạy job_weekly_report: {exc}")
    return summary


def start_scheduler():
    if not scheduler.running:
        scheduler.add_job(
            job_poll_emails,
            "interval",
            minutes=EMAIL_POLL_INTERVAL_MINUTES,
            id="email_poll_job",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=300,
        )
        scheduler.add_job(
            scan_watch_folder,
            "interval",
            minutes=WATCH_FOLDER_SCAN_INTERVAL_MINUTES,
            id="watch_folder_job",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=300,
        )
        scheduler.add_job(
            job_daily_ai_refresh,
            "cron",
            hour=2,
            minute=0,
            id="daily_ai_job",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=3600,
        )
        scheduler.add_job(
            job_weekly_report,
            "cron",
            day_of_week="sun",
            hour=20,
            minute=0,
            id="weekly_report_job",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=3600,
        )
        scheduler.start()
        logger.info(
            "APScheduler đã khởi động: Email (%sp), Watch Folder (%sp), "
            "AI Refresh (02:00), Weekly Report (CN 20:00), timezone Asia/Ho_Chi_Minh.",
            EMAIL_POLL_INTERVAL_MINUTES,
            WATCH_FOLDER_SCAN_INTERVAL_MINUTES,
        )


def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)
