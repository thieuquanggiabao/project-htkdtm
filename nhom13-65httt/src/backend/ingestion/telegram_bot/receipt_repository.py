from typing import Optional

from sqlalchemy import text

from api.dependencies import get_db_session
from ingestion.models import RawTransactionDTO


class ReceiptStagingRepository:
    """Lưu kết quả OCR của biên lai vào bảng staging."""

    @staticmethod
    def save_ocr_result(
        file_id: str,
        chat_id: int,
        ocr_text: str,
        transaction: Optional[RawTransactionDTO],
    ) -> bool:
        with get_db_session() as db:
            inserted = db.execute(
                text("""
                    INSERT INTO stg_raw_receipts (
                        telegram_file_id, telegram_chat_id, image_url, ocr_raw_text,
                        extracted_amount, extracted_date, extracted_merchant, parsed_status,
                        extracted_reference_code, extracted_sender_account_number,
                        extracted_receiver_account_number, extracted_unassigned_account_number,
                        extracted_sender_bank_name, extracted_receiver_bank_name,
                        extracted_unassigned_bank_name, extracted_transaction_type,
                        extracted_transaction_message, extracted_transaction_status
                    ) VALUES (
                        :file_id, :chat_id, :image_url, :ocr_text,
                        :amount, :tx_time, :merchant, :status, :reference_code,
                        :sender_account, :receiver_account, :unassigned_account,
                        :sender_bank, :receiver_bank, :unassigned_bank,
                        :transaction_type, :transaction_message, :transaction_status
                    )
                    ON CONFLICT (telegram_file_id) DO NOTHING
                    RETURNING id
                """),
                {
                    "file_id": file_id,
                    "chat_id": chat_id,
                    "image_url": f"telegram://{file_id}",
                    "ocr_text": ocr_text,
                    "amount": abs(transaction.amount) if transaction else None,
                    "tx_time": transaction.transaction_time if transaction else None,
                    "merchant": transaction.counterparty_name if transaction else None,
                    "status": "PARSED" if transaction else "FAILED",
                    "reference_code": transaction.reference_code if transaction else None,
                    "sender_account": transaction.sender_account_number if transaction else None,
                    "receiver_account": transaction.receiver_account_number if transaction else None,
                    "unassigned_account": transaction.unassigned_account_number if transaction else None,
                    "sender_bank": transaction.sender_bank_name if transaction else None,
                    "receiver_bank": transaction.receiver_bank_name if transaction else None,
                    "unassigned_bank": transaction.unassigned_bank_name if transaction else None,
                    "transaction_type": transaction.transaction_type if transaction else None,
                    "transaction_message": transaction.transaction_message if transaction else None,
                    "transaction_status": (
                        transaction.raw_metadata.get("transaction_status", "UNKNOWN")
                        if transaction else None
                    ),
                },
            ).first()
        return bool(inserted)
