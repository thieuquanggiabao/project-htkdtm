from contextlib import contextmanager
from datetime import datetime

import ingestion.email_collector.imap_client as imap_client
import ingestion.statement_parser.csv_parser as csv_parser
from ingestion.models import RawTransactionDTO
from ingestion.statement_parser import StatementPDFParser, StatementTabularParser


def test_csv_parser_stages_invalid_amount_and_keeps_valid_rows(monkeypatch, tmp_path):
    statement = tmp_path / "statement.csv"
    statement.write_text(
        "Date,Amount,Description\n"
        "2026-12-01,not-money,Malformed amount\n"
        "2026-12-02,12000,Valid transaction\n",
        encoding="utf-8",
    )
    staged_rows = []

    class Session:
        def execute(self, query, params):
            staged_rows.append((str(query), params))

    @contextmanager
    def get_session():
        yield Session()

    monkeypatch.setattr(csv_parser, "get_db_session", get_session)

    transactions = StatementTabularParser().parse_file(str(statement))

    assert len(transactions) == 1
    assert transactions[0].amount == 12000
    assert len(staged_rows) == 2
    failed_sql, failed_row = staged_rows[0]
    assert "error_message" in failed_sql
    assert failed_row["parsed_status"] == "FAILED"
    assert failed_row["row_number"] == 1
    assert "Số tiền không hợp lệ" in failed_row["error_message"]


def test_csv_parser_handles_semicolon_vietnamese_amounts_and_skips_invalid_dates(tmp_path):
    statement = tmp_path / "vcb_statement.csv"
    statement.write_text(
        "Vietcombank\n"
        "Account No: 0011001234\n"
        "Ngày giao dịch;Số bút toán;Phát sinh nợ;Phát sinh có;Nội dung\n"
        "23/11/2026 10:00;REF-01;1.234.567;;Mua đồ\n"
        "24/11/2026 11:00;REF-02;;250.000;Nhận tiền\n"
        "ngày lỗi;REF-03;20.000;;Dòng lỗi ngày\n",
        encoding="utf-8",
    )

    transactions = StatementTabularParser().parse_file(str(statement), save_to_staging=False)

    assert len(transactions) == 2
    assert transactions[0].bank_name == "VCB"
    assert transactions[0].account_number_mask == "****1234"
    assert transactions[0].amount == -1234567
    assert transactions[0].direction == "EXPENSE"
    assert transactions[1].amount == 250000
    assert transactions[1].direction == "INCOME"


def test_csv_parser_applies_transaction_type_to_unsigned_amount(tmp_path):
    statement = tmp_path / "statement.csv"
    statement.write_text(
        "Date,Amount,Type,Description\n"
        "2026-11-25,125000,Debit,Purchase\n"
        "2026-11-26,250000,Credit,Refund\n",
        encoding="utf-8",
    )

    transactions = StatementTabularParser().parse_file(str(statement), save_to_staging=False)

    assert [transaction.amount for transaction in transactions] == [-125000, 250000]
    assert [transaction.direction for transaction in transactions] == ["EXPENSE", "INCOME"]


def test_pdf_parser_maps_debit_and_credit_columns(monkeypatch, tmp_path):
    table = [
        ["Ngày giao dịch", "Mã GD", "Phát sinh nợ", "Phát sinh có", "Nội dung"],
        ["23/11/2026 10:00", "REF-01", "1.234.567", "", "Mua đồ"],
        ["24/11/2026 11:00", "REF-02", "", "250.000", "Nhận tiền"],
    ]
    unheaded_table = [["25/11/2026 12:00", "REF-03", "", "75.000", "Hoàn tiền"]]

    class Page:
        def extract_tables(self):
            return [table, unheaded_table]

    class Pdf:
        pages = [Page()]

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    monkeypatch.setattr("ingestion.statement_parser.pdf_parser.pdfplumber.open", lambda _: Pdf())

    transactions = StatementPDFParser().parse_file(str(tmp_path / "statement.pdf"), save_to_staging=False)

    assert [transaction.amount for transaction in transactions] == [-1234567, 250000, 75000]
    assert [transaction.direction for transaction in transactions] == ["EXPENSE", "INCOME", "INCOME"]
    assert [transaction.reference_code for transaction in transactions] == ["REF-01", "REF-02", "REF-03"]


def test_email_collector_does_not_reprocess_staged_message(monkeypatch):
    dto = RawTransactionDTO(
        bank_name="VCB",
        transaction_time=datetime(2026, 11, 23, 10, 0),
        amount=-1000,
        direction="EXPENSE",
        raw_description="Coffee",
        source_type="EMAIL",
    )

    class Result:
        def __init__(self, row):
            self.row = row

        def first(self):
            return self.row

    class Session:
        def __init__(self):
            self.message_ids = set()

        def execute(self, _query, params):
            message_id = params["msg_id"]
            if message_id in self.message_ids:
                return Result(None)
            self.message_ids.add(message_id)
            return Result((1,))

    session = Session()

    @contextmanager
    def get_session():
        yield session

    monkeypatch.setattr(imap_client, "get_db_session", get_session)
    monkeypatch.setattr(imap_client, "parse_bank_email", lambda *_: dto)

    raw_email = ("message-1", "alerts@vcb.com.vn", "Balance update", "", "text", datetime.now())
    transactions = imap_client.IMAPEmailCollector().process_raw_emails([raw_email, raw_email])

    assert transactions == [dto]
    assert len(session.message_ids) == 1
