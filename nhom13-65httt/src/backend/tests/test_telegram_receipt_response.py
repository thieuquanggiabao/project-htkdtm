from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from ingestion.models import RawTransactionDTO
from ingestion.telegram_bot.bot import FinanceTelegramBot
from ingestion.telegram_bot.receipt_processor import TelegramReceiptProcessor
from ingestion.telegram_bot.receipt_repository import ReceiptStagingRepository
from ingestion.telegram_bot import receipt_repository


def _transaction(status: str) -> RawTransactionDTO:
    return RawTransactionDTO(
        bank_name="CASH",
        transaction_time=datetime(2026, 11, 23, 9, 15, tzinfo=timezone(timedelta(hours=7))),
        amount=-55000,
        direction="EXPENSE",
        raw_description="Highlands Coffee Phin Sua Da",
        source_type="TELEGRAM",
        raw_metadata={"transaction_status": status},
    )


def test_failed_receipt_is_not_sent_to_etl(monkeypatch):
    class OCREngine:
        def process_image(self, image_path, chat_id):
            return "Trạng thái: Thất bại", _transaction("FAILED")

    class ETLRunner:
        def run(self, *args, **kwargs):
            raise AssertionError("Failed receipt must not be loaded into ETL.")

    monkeypatch.setattr(ReceiptStagingRepository, "save_ocr_result", lambda **kwargs: True)
    result = TelegramReceiptProcessor(1, OCREngine(), ETLRunner()).handle_image(
        "file-id", 123, "receipt.jpg"
    )

    assert result["status"] == "receipt_failed"
    assert result["extracted"]["date"] == "2026-11-23"
    assert result["extracted"]["time"] == "09:15:00"


def test_success_response_shows_image_date_time_and_payment_status():
    response = FinanceTelegramBot.format_receipt_response(
        {
            "status": "success",
            "extracted": {
                "amount": 55000,
                "date": "2026-11-23",
                "time": "09:15:00",
                "transaction_status": "SUCCESS",
                "reference_code": "TX-123",
                "sender_account_number": "0123456789",
                "receiver_account_number": "9876543210",
                "sender_bank_name": "Vietcombank",
                "receiver_bank_name": "Techcombank",
                "transaction_type": "Chuyển tiền",
                "transaction_message": "Thanh toán tiền nhà",
            },
        },
        message_id=42,
    )

    assert "tin nhắn #42" in response
    assert "Trạng thái trên ảnh: Thành công" in response
    assert "Ngày: 2026-11-23" in response
    assert "Giờ: 09:15:00" in response
    assert "Mã giao dịch: TX-123" in response
    assert "Tài khoản người gửi: 0123456789" in response
    assert "Tài khoản người nhận: 9876543210" in response
    assert "Ngân hàng gửi: Vietcombank" in response
    assert "Ngân hàng nhận: Techcombank" in response
    assert "Loại giao dịch: Chuyển tiền" in response
    assert "Nội dung/lời nhắn: Thanh toán tiền nhà" in response
    assert "Thanh toán: Thanh toán:" not in response


def test_receipt_response_labels_missing_details_instead_of_leaving_them_blank():
    response = FinanceTelegramBot.format_receipt_response(
        {
            "status": "success",
            "extracted": {
                "amount": 20000,
                "date": "2026-11-23",
                "time": "09:15:00",
                "transaction_status": "UNKNOWN",
            },
        },
        message_id=45,
    )

    assert "Mã giao dịch: Chưa rõ" in response
    assert "Đơn vị/cửa hàng: Chưa rõ" in response
    assert "Tài khoản người gửi: Chưa rõ" in response
    assert "Tài khoản người nhận: Chưa rõ" in response
    assert "Ngân hàng gửi: Chưa rõ" in response
    assert "Ngân hàng nhận: Chưa rõ" in response
    assert "Loại giao dịch: Chưa rõ" in response
    assert "Nội dung/lời nhắn: Không có/không nhận diện được" in response


def test_staging_repository_saves_structured_receipt_fields(monkeypatch):
    class Result:
        def first(self):
            return 1

    class Session:
        def execute(self, query, params):
            self.query = str(query)
            self.params = params
            return Result()

    session = Session()

    @contextmanager
    def fake_session():
        yield session

    monkeypatch.setattr(receipt_repository, "get_db_session", fake_session)
    transaction = _transaction("SUCCESS")
    transaction.reference_code = "TX-123"
    transaction.sender_account_number = "0123456789"
    transaction.receiver_account_number = "9876543210"
    transaction.sender_bank_name = "Vietcombank"
    transaction.receiver_bank_name = "Techcombank"
    transaction.transaction_type = "Chuyển tiền"
    transaction.transaction_message = "Thanh toán tiền nhà"

    assert ReceiptStagingRepository.save_ocr_result("file-id", 123, "ocr", transaction)
    assert "extracted_sender_account_number" in session.query
    assert session.params["reference_code"] == "TX-123"
    assert session.params["sender_account"] == "0123456789"
    assert session.params["receiver_account"] == "9876543210"
    assert session.params["sender_bank"] == "Vietcombank"
    assert session.params["receiver_bank"] == "Techcombank"
    assert session.params["transaction_type"] == "Chuyển tiền"
    assert session.params["transaction_message"] == "Thanh toán tiền nhà"


def test_unknown_payment_status_is_not_reported_as_success():
    response = FinanceTelegramBot.format_receipt_response(
        {
            "status": "success",
            "extracted": {
                "amount": 55000,
                "date": "2026-11-23",
                "time": "09:15:00",
                "transaction_status": "UNKNOWN",
                "description": "Highlands Coffee Phin Sua Da",
            },
        },
        message_id=43,
    )

    assert "TRẠNG THÁI CHƯA XÁC ĐỊNH" in response
    assert "Không xác định được từ ảnh" in response


def test_failed_image_response_says_it_was_not_recorded():
    response = FinanceTelegramBot.format_receipt_response(
        {
            "status": "receipt_failed",
            "extracted": {
                "amount": 55000,
                "date": "2026-11-23",
                "time": "09:15:00",
            },
        },
        message_id=44,
    )

    assert "tin nhắn #44" in response
    assert "GIAO DỊCH THẤT BẠI" in response
    assert "Không ghi giao dịch này vào hệ thống." in response


def test_receipt_response_does_not_show_inferred_clock_as_transaction_time():
    transaction = _transaction("SUCCESS")
    transaction.raw_metadata["transaction_clock_inferred"] = True
    result = TelegramReceiptProcessor._build_result(
        transaction,
        {"status": "success", "failed": False, "inserted": 1, "deduplicated": 0},
    )

    response = FinanceTelegramBot.format_receipt_response(result, message_id=46)

    assert result["extracted"]["time"] is None
    assert "Giờ: Chưa nhận diện được từ ảnh" in response
