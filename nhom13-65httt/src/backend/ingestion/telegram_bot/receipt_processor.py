from typing import Any

from etl_pipeline.pipeline_runner import ETLPipelineRunner
from ingestion.models import RawTransactionDTO

from .ocr_engine import ReceiptOCREngine
from .receipt_repository import ReceiptStagingRepository


class TelegramReceiptProcessor:
    """Điều phối OCR, lưu staging và nạp giao dịch mới từ Telegram vào ETL."""

    def __init__(
        self,
        user_id: int,
        ocr_engine: ReceiptOCREngine,
        etl_runner: ETLPipelineRunner,
    ):
        self.user_id = user_id
        self.ocr_engine = ocr_engine
        self.etl_runner = etl_runner

    def handle_image(self, file_id: str, chat_id: int, local_image_path: str) -> dict[str, Any]:
        ocr_text, transaction = self.ocr_engine.process_image(local_image_path, chat_id=chat_id)
        if transaction:
            transaction.user_id = self.user_id

        inserted = ReceiptStagingRepository.save_ocr_result(
            file_id=file_id,
            chat_id=chat_id,
            ocr_text=ocr_text,
            transaction=transaction,
        )
        if not inserted:
            return {
                "status": "duplicate",
                "message": "Ảnh này đã được tiếp nhận trước đó; không nạp lại giao dịch.",
            }

        if not transaction:
            return {
                "status": "failed",
                "message": "Không nhận diện được số tiền hoặc ngày giao dịch hợp lệ từ ảnh biên lai.",
            }

        transaction_status = transaction.raw_metadata.get("transaction_status", "UNKNOWN")
        if transaction_status == "FAILED":
            return self._build_result(
                transaction,
                {
                    "status": "receipt_failed",
                    "message": "Ảnh thể hiện giao dịch thất bại; không nạp giao dịch này vào PostgreSQL.",
                },
            )

        summary = self._run_etl(transaction)
        return self._build_result(transaction, summary)

    def _run_etl(self, transaction: RawTransactionDTO) -> dict[str, Any]:
        return self.etl_runner.run(
            [transaction],
            pipeline_name=f"Ingestion_Telegram_U{self.user_id}",
            user_id=self.user_id,
        )

    @staticmethod
    def _build_result(transaction: RawTransactionDTO, summary: dict[str, Any]) -> dict[str, Any]:
        metadata = transaction.raw_metadata
        extracted = {
            "amount": abs(transaction.amount),
            "date": (
                None
                if metadata.get("transaction_date_inferred", False)
                else transaction.transaction_time.strftime("%Y-%m-%d")
            ),
            "time": (
                None
                if metadata.get("transaction_clock_inferred", False)
                else transaction.transaction_time.strftime("%H:%M:%S")
            ),
            "transaction_status": metadata.get("transaction_status", "UNKNOWN"),
            "merchant": transaction.counterparty_name,
            "description": transaction.raw_description,
            "reference_code": transaction.reference_code,
            "sender_account_number": transaction.sender_account_number,
            "receiver_account_number": transaction.receiver_account_number,
            "unassigned_account_number": transaction.unassigned_account_number,
            "sender_bank_name": transaction.sender_bank_name,
            "receiver_bank_name": transaction.receiver_bank_name,
            "unassigned_bank_name": transaction.unassigned_bank_name,
            "transaction_type": transaction.transaction_type,
            "transaction_message": transaction.transaction_message,
        }
        if summary["status"] == "receipt_failed":
            return {
                "status": "receipt_failed",
                "message": summary["message"],
                "extracted": extracted,
            }
        if summary["failed"]:
            return {
                "status": "failed",
                "message": "Đã đọc ảnh nhưng không thể nạp giao dịch vào PostgreSQL.",
                "extracted": extracted,
                "etl_summary": summary,
            }
        if summary["inserted"] == 0 and summary["deduplicated"] > 0:
            return {
                "status": "duplicate",
                "message": "Giao dịch đã tồn tại; hệ thống đã ghi nhận là trùng và không nạp lại.",
                "extracted": extracted,
                "etl_summary": summary,
            }

        return {
            "status": "success",
            "extracted": extracted,
            "etl_summary": summary,
        }
