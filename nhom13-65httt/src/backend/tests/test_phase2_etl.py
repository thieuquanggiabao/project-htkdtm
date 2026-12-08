from datetime import datetime
from rapidfuzz.distance import JaroWinkler
from ingestion.email_collector.parsers import parse_bank_email
from ingestion.telegram_bot.ocr_engine import ReceiptOCREngine
from etl_pipeline.cleaner import DataCleaner


def test_parse_vcb_email():
    dto = parse_bank_email(
        sender="VCBDigibank@vietcombank.com.vn",
        subject="Thong bao bien dong so du TK VCB",
        body_text="Số dư TK VCB 0011001234 thay đổi -45,000 VND lúc 23/11/2026 08:30:15. Nội dung: Highlands Coffee sang. Mã GD: VCB99887766",
    )
    assert dto is not None
    assert dto.bank_name == "VCB"
    assert dto.amount == -45000.0
    assert dto.direction == "EXPENSE"
    assert dto.reference_code == "VCB99887766"


def test_parse_mbbank_email():
    dto = parse_bank_email(
        sender="noreply@mbbank.com.vn",
        subject="Bien dong so du MB Bank",
        body_text="TK 028205890000 | GD: +3,000,000 VND | 08/09/2026 07:48:40 | ND: DAO THI THIET chuyen tien nha tro | FT26251040310082",
    )
    assert dto is not None
    assert dto.bank_name == "MBBank"
    assert dto.amount == 3000000.0
    assert dto.direction == "INCOME"
    assert dto.reference_code == "FT26251040310082"


def test_parse_momo_email():
    dto = parse_bank_email(
        sender="no-reply@momo.vn",
        subject="Xac nhan thanh toan MoMo",
        body_text="Thanh toán: -55.000đ tại Phúc Long lúc 23/11/2026 14:15. Mã giao dịch: 4512345678. Nội dung: Tra sua oolong",
    )
    assert dto is not None
    assert dto.bank_name == "MoMo"
    assert dto.amount == -55000.0
    assert dto.reference_code == "4512345678"


def test_receipt_ocr_text_parser():
    ocr_sample = """
    HIGHLANDS COFFEE
    23/11/2026 09:15:00
    Phin Sua Da (L)   55,000
    Tong tien:        55,000 VND
    Cam on quy khach!
    """
    dto = ReceiptOCREngine().parse_receipt_text(ocr_sample, chat_id=12345)
    assert dto is not None
    assert dto.amount == -55000.0
    assert dto.counterparty_name == "Highlands Coffee"
    assert dto.source_type == "TELEGRAM"
    assert dto.transaction_time.isoformat() == "2026-11-23T09:15:00+07:00"
    assert "Phin Sua Da" in dto.raw_description
    assert dto.raw_metadata["transaction_time_inferred"] is False


def test_receipt_ocr_normalizes_localized_amount_and_iso_date():
    dto = ReceiptOCREngine().parse_receipt_text(
        "Description: Taxi to airport\nDate: 2026-11-23 09:15\nTotal: 1.234.567 VND"
    )
    assert dto is not None
    assert dto.amount == -1234567.0
    assert dto.transaction_time.isoformat() == "2026-11-23T09:15:00+07:00"
    assert "Taxi to airport" in dto.raw_description


def test_receipt_ocr_rejects_invalid_explicit_date():
    dto = ReceiptOCREngine().parse_receipt_text(
        "Highlands Coffee\n31/02/2026 09:15\nTotal: 55,000 VND"
    )
    assert dto is None


def test_receipt_ocr_marks_missing_date_as_inferred():
    dto = ReceiptOCREngine().parse_receipt_text("Highlands Coffee\nTotal: 55,000 VND")
    assert dto is not None
    assert dto.transaction_time.utcoffset().total_seconds() == 7 * 60 * 60
    assert dto.raw_metadata["transaction_time_inferred"] is True
    assert dto.raw_metadata["transaction_status"] == "UNKNOWN"


def test_receipt_ocr_parses_time_before_numeric_date_and_multiline_message():
    dto = ReceiptOCREngine().parse_receipt_text(
        "Số tiền: 2,000,000 VND\n"
        "12:17 Chủ Nhật 08/11/2026\n"
        "Nội dung giao dịch:\n"
        "Thanh toán hóa đơn tiền điện\n"
        "Mã giao dịch: TX-123"
    )

    assert dto is not None
    assert dto.transaction_time.isoformat() == "2026-11-08T12:17:00+07:00"
    assert dto.transaction_message == "Thanh toán hóa đơn tiền điện"
    assert dto.raw_metadata["transaction_clock_inferred"] is False


def test_receipt_ocr_parses_vietnamese_month_and_ignores_status_bar_time():
    dto = ReceiptOCREngine().parse_receipt_text(
        "09:14\n"
        "Lời nhắn\n"
        "Thanh toán QR\n"
        "Ngày thực hiện\n"
        "1 thg 11, 2026 lúc 23:27\n"
        "Số tiền: 1,080,000 VND"
    )

    assert dto is not None
    assert dto.transaction_time.isoformat() == "2026-11-01T23:27:00+07:00"
    assert dto.transaction_message == "Thanh toán QR"


def test_receipt_ocr_does_not_use_status_bar_clock_when_receipt_has_no_time():
    dto = ReceiptOCREngine().parse_receipt_text(
        "14:02\n"
        "Mã giao dịch: TX-456\n"
        "Ngày giao dịch\n"
        "07/11/2026\n"
        "Số tiền: 311,400 VND"
    )

    assert dto is not None
    assert dto.transaction_time.isoformat() == "2026-11-07T00:00:00+07:00"
    assert dto.raw_metadata["transaction_date_inferred"] is False
    assert dto.raw_metadata["transaction_clock_inferred"] is True


def test_receipt_ocr_joins_wrapped_transaction_message_without_next_field():
    dto = ReceiptOCREngine().parse_receipt_text(
        "Nội dung giao dịch:\n"
        "MBVCB.16914588119.6311BFTVG\n"
        "UDHGR837.HRG.CT tu 73701691453388119\n"
        "HO KINH DOANH NHA HANG\n"
        "Mã giao dịch\nTX-789\n"
        "Tổng tiền: 311,400 VND"
    )

    assert dto is not None
    assert dto.transaction_message == (
        "MBVCB.16914588119.6311BFTVG UDHGR837.HRG.CT tu "
        "73701691453388119 HO KINH DOANH NHA HANG"
    )


def test_receipt_ocr_detects_failed_status_and_avoids_transaction_code_description():
    dto = ReceiptOCREngine().parse_receipt_text(
        "Highlands Coffee\n"
        "23/11/2026 09:15\n"
        "Nội dung: Mã giao dịch đang xử lý\n"
        "Mã giao dịch: ABC123\n"
        "Trạng thái: Giao dịch không thành công\n"
        "Tổng tiền: 55,000 VND"
    )
    assert dto is not None
    assert dto.raw_metadata["transaction_status"] == "FAILED"
    assert "Mã giao dịch" not in dto.raw_description
    assert "Thanh toán:" not in dto.raw_description


def test_receipt_ocr_detects_explicit_success_status():
    dto = ReceiptOCREngine().parse_receipt_text(
        "Highlands Coffee\n"
        "23/11/2026 09:15\n"
        "Trạng thái giao dịch: Thành công\n"
        "Tổng tiền: 55,000 VND"
    )
    assert dto is not None
    assert dto.raw_metadata["transaction_status"] == "SUCCESS"


def test_receipt_parser_extracts_labeled_transaction_details():
    dto = ReceiptOCREngine().parse_receipt_text(
        "23/11/2026 09:15\n"
        "Mã giao dịch\nTX-ABC123\n"
        "Tài khoản người gửi: 0123456789\n"
        "Ngân hàng gửi: Vietcombank\n"
        "Tài khoản người nhận\n9876543210\n"
        "Ngân hàng nhận\nTechcombank\n"
        "Loại giao dịch\nChuyển tiền\n"
        "Nội dung giao dịch:\nThanh toan tien nha\n"
        "Tổng tiền: 125,000 VND"
    )

    assert dto is not None
    assert dto.reference_code == "TX-ABC123"
    assert dto.sender_account_number == "0123456789"
    assert dto.receiver_account_number == "9876543210"
    assert dto.sender_bank_name == "Vietcombank"
    assert dto.receiver_bank_name == "Techcombank"
    assert dto.transaction_type == "Chuyển tiền"
    assert dto.transaction_message == "Thanh toan tien nha"
    assert "Thanh toan tien nha" in dto.raw_description


def test_receipt_parser_does_not_assign_unlabeled_account_to_a_party():
    dto = ReceiptOCREngine().parse_receipt_text(
        "Tài khoản\n197370273646\n"
        "Loại giao dịch\nNạp tiền\n"
        "Tổng tiền: 20.000 VND"
    )

    assert dto is not None
    assert dto.sender_account_number is None
    assert dto.receiver_account_number is None
    assert dto.unassigned_account_number == "197370273646"
    assert dto.transaction_type == "Nạp tiền"
    assert dto.transaction_message is None


def test_receipt_parser_recognizes_unaccented_field_labels():
    dto = ReceiptOCREngine().parse_receipt_text(
        "Ma giao dich: TX-999\n"
        "Tai khoan nguoi gui: 0123456789\n"
        "Ngan hang gui: VCB\n"
        "Loai giao dich: Chuyen tien\n"
        "Noi dung: Tra tien dien\n"
        "Tong tien: 75.000 VND"
    )

    assert dto is not None
    assert dto.reference_code == "TX-999"
    assert dto.sender_account_number == "0123456789"
    assert dto.sender_bank_name == "VCB"
    assert dto.transaction_type == "Chuyen tien"
    assert dto.transaction_message == "Tra tien dien"


def test_deduplicator_uses_exact_ten_minute_window():
    from datetime import timedelta, timezone
    from etl_pipeline.deduplicator import DeduplicationEngine

    tx_time = datetime(2026, 11, 23, 9, 15, tzinfo=timezone(timedelta(hours=7)))

    class Result:
        def first(self):
            return None

        def fetchall(self):
            return []

    class Session:
        def __init__(self):
            self.queries = []

        def execute(self, query, params):
            self.queries.append((str(query), params))
            return Result()

    db = Session()
    DeduplicationEngine.check_duplicate(db, 2, -55000, tx_time, None, "Coffee")
    sql, params = db.queries[0]
    assert "created_at BETWEEN :start_time AND :end_time" in sql
    assert params["start_time"] == tx_time - timedelta(minutes=10)
    assert params["end_time"] == tx_time + timedelta(minutes=10)


def test_cleaner_internal_transfer_and_jaro_winkler():
    assert DataCleaner.is_internal_transfer("CUSTOMER MOMO-CASHIN-0977294663") is True
    assert DataCleaner.is_internal_transfer("CUSTOMER THIEU QUANG GIA BAO chuyen tien") is False

    sim = JaroWinkler.similarity("thanh toan tien an trua", "thanh toan tien an trua cty")
    assert sim >= 0.80
