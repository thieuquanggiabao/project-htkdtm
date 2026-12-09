import re
import unicodedata
from typing import Optional

from ingestion.models import RawTransactionDTO

from .receipt_description_extractor import ReceiptDescriptionExtractor
from .receipt_text_normalizer import AMOUNT_PATTERN, VN_TZ


class ReceiptTextParser(ReceiptDescriptionExtractor):
    """Điều phối chuẩn hóa và trích xuất giao dịch từ văn bản OCR."""

    def parse_receipt_text(self, ocr_text: str, chat_id: int = 0) -> Optional[RawTransactionDTO]:
        if not ocr_text or not ocr_text.strip():
            return None

        amount_val = self._extract_amount(ocr_text)
        if amount_val is None:
            return None

        tx_time, inferred_date, inferred_clock = self._parse_transaction_time_details(ocr_text)
        if tx_time is None:
            return None

        normalized_text = unicodedata.normalize("NFC", ocr_text)
        merchant = self._extract_merchant(normalized_text)
        transaction_status = self._extract_transaction_status(normalized_text)
        details = self._extract_receipt_details(normalized_text)
        message_description = details["transaction_message"]
        if message_description:
            message_description = re.sub(r"\s+", " ", message_description).strip()
        if message_description and re.match(
            r"^(?:Ma\s*(?:giao\s*dich|GD)|Transaction\s*ID|Reference)\b",
            self._fold_diacritics(message_description),
            re.IGNORECASE,
        ):
            message_description = None
        description = message_description or self._extract_description(normalized_text, merchant)
        reference_code = details["reference_code"]
        if reference_code:
            reference_code = re.split(r"\s+", reference_code.strip(), maxsplit=1)[0]
            reference_code = reference_code.strip(".,;:")

        return RawTransactionDTO(
            bank_name="CASH",
            account_number_mask="N/A",
            transaction_time=tx_time,
            amount=-amount_val,
            direction="EXPENSE",
            raw_description=description,
            counterparty_name=merchant,
            reference_code=reference_code,
            source_type="TELEGRAM",
            raw_metadata={
                "chat_id": chat_id,
                "ocr_length": len(ocr_text),
                "transaction_time_inferred": inferred_date or inferred_clock,
                "transaction_date_inferred": inferred_date,
                "transaction_clock_inferred": inferred_clock,
                "transaction_status": transaction_status,
            },
            sender_account_number=details["sender_account_number"],
            receiver_account_number=details["receiver_account_number"],
            unassigned_account_number=details["unassigned_account_number"],
            sender_bank_name=details["sender_bank_name"],
            receiver_bank_name=details["receiver_bank_name"],
            unassigned_bank_name=details["unassigned_bank_name"],
            transaction_type=details["transaction_type"],
            transaction_message=details["transaction_message"],
        )
