from contextlib import contextmanager

import scheduler.cron_jobs as cron_jobs


def test_scan_watch_folder_skips_success_and_retries_failed_etl(monkeypatch, tmp_path):
    successful_file = "done.csv"
    retry_file = "retry.csv"
    bad_file = "bad.csv"
    for file_name in (successful_file, retry_file, bad_file):
        (tmp_path / file_name).write_text("statement", encoding="utf-8")

    class Result:
        def __init__(self, rows):
            self.rows = rows

        def fetchall(self):
            return self.rows

    class Session:
        def execute(self, query):
            if "stg_raw_statements" in str(query):
                return Result([(retry_file,), (bad_file,)])
            return Result([(cron_jobs._statement_pipeline_name(successful_file),)])

    @contextmanager
    def fake_db_session():
        yield Session()

    parsed_files = []

    def parse_file(self, file_path, save_to_staging=True):
        file_name = file_path.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        parsed_files.append((file_name, save_to_staging))
        if file_name == bad_file:
            raise ValueError("invalid statement")
        return [file_name]

    class Runner:
        def run(self, dtos, pipeline_name):
            return {"status": "SUCCESS", "total_input": len(dtos)}

    monkeypatch.setattr(cron_jobs, "WATCH_FOLDER", str(tmp_path))
    monkeypatch.setattr(cron_jobs, "get_db_session", fake_db_session)
    monkeypatch.setattr(cron_jobs.StatementTabularParser, "parse_file", parse_file)
    monkeypatch.setattr(cron_jobs, "ETLPipelineRunner", Runner)

    result = cron_jobs.scan_watch_folder()

    assert parsed_files == [(bad_file, False), (retry_file, False)]
    assert result["scanned_files"] == 2
    assert result["failed_files"] == 1
    assert [detail["status"] for detail in result["details"]] == ["failed", "SUCCESS"]


def test_start_scheduler_registers_non_overlapping_batch_jobs(monkeypatch):
    class FakeScheduler:
        running = False

        def __init__(self):
            self.jobs = []

        def add_job(self, func, trigger, **options):
            self.jobs.append((func, trigger, options))

        def start(self):
            self.running = True

    fake_scheduler = FakeScheduler()
    monkeypatch.setattr(cron_jobs, "scheduler", fake_scheduler)
    monkeypatch.setattr(cron_jobs, "EMAIL_POLL_INTERVAL_MINUTES", 7)
    monkeypatch.setattr(cron_jobs, "WATCH_FOLDER_SCAN_INTERVAL_MINUTES", 3)

    cron_jobs.start_scheduler()

    assert [job[2]["id"] for job in fake_scheduler.jobs] == [
        "email_poll_job",
        "watch_folder_job",
        "daily_ai_job",
        "weekly_report_job",
    ]
    assert fake_scheduler.jobs[0][2]["minutes"] == 7
    assert fake_scheduler.jobs[1][2]["minutes"] == 3
    assert all(job[2]["max_instances"] == 1 for job in fake_scheduler.jobs)
    assert fake_scheduler.running is True
