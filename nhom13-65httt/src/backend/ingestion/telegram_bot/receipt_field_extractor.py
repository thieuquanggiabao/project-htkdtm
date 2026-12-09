import re
from typing import Optional, Tuple

from .receipt_text_normalizer import ReceiptTextNormalizer


class ReceiptFieldExtractor(ReceiptTextNormalizer):
    """Trích xuất các trường có nhãn từ văn bản OCR."""

    RECEIPT_FIELD_LABELS = (
        r"Mã\s*(?:giao\s*dịch|GD)|Transaction\s*(?:ID|code)|"
        r"Mã\s*tham\s*chiếu|Reference(?:\s*(?:No\.?|number))?|"
        r"Số\s*tài\s*khoản|Tài\s*khoản|Account(?:\s*(?:number|no\.?))?|"
        r"Tên\s*người\s*nhận|Người\s*nhận|Recipient|Ngân\s*hàng|Bank|"
        r"Loại\s*giao\s*dịch|Transaction\s*type|Type\s*of\s*transaction|"
        r"Nội\s*dung(?:\s*giao\s*dịch)?|Lời\s*nhắn(?:\s*giao\s*dịch)?|"
        r"Message|Description|Details|"
        r"Trạng\s*thái(?:\s*giao\s*dịch)?|Status|"
        r"Tổng\s*tiền|Tổng\s*cộng|Thành\s*tiền|Total|Grand\s*total|"
        r"Số\s*tiền|Amount|Ngày(?:\s*(?:giao\s*dịch|thực\s*hiện))?|Date|Giờ|Time|"
        r"Phí(?:\s*(?:giao\s*dịch|dịch\s*vụ|chuyển\s*tiền))?|Fee|"
        r"Hình\s*thức(?:\s*chuyển)?"
    )

    @classmethod
    def _extract_labeled_value(
        cls,
        normalized_text: str,
        label_pattern: str,
        excluded_label_patterns: Tuple[str, ...] = (),
        include_continuation: bool = False,
    ) -> Optional[str]:
        fold_diacritics = cls._fold_diacritics
        label_re = re.compile(
            rf"^\s*(?:{fold_diacritics(label_pattern)})(?:\s*[:：\-–]\s*|\s+|$)(.*?)\s*$",
            re.IGNORECASE,
        )
        excluded_res = tuple(
            re.compile(
                rf"^\s*(?:{fold_diacritics(pattern)})(?:\s*[:：\-–]|\s|$)",
                re.IGNORECASE,
            )
            for pattern in excluded_label_patterns
        )
        known_label_re = re.compile(
            rf"^\s*(?:{fold_diacritics(cls.RECEIPT_FIELD_LABELS)})(?:\s*[:：\-–]|\s|$)",
            re.IGNORECASE,
        )
        lines = normalized_text.splitlines()

        for index, line in enumerate(lines):
            folded_line = fold_diacritics(line)
            if any(pattern.match(folded_line) for pattern in excluded_res):
                continue
            match = label_re.match(folded_line)
            if not match:
                continue
            value = line[match.start(1):match.end(1)].strip(" \t:：-–")
            if value and not include_continuation:
                return value

            values = [value] if value else []
            for next_line in lines[index + 1:]:
                candidate = next_line.strip()
                if not candidate:
                    continue
                if known_label_re.match(fold_diacritics(candidate)):
                    break
                values.append(candidate)
                if not include_continuation:
                    break
            if values:
                return " ".join(values)
        return None

    @staticmethod
    def _extract_account_number(value: Optional[str]) -> Optional[str]:
        if not value:
            return None
        match = re.search(r"(?<!\w)[\d*Xx][\d*Xx\s.-]*[\d*Xx](?!\w)", value)
        if not match:
            return None
        return re.sub(r"\s+", "", match.group(0))

    @classmethod
    def _extract_receipt_details(cls, normalized_text: str) -> dict[str, Optional[str]]:
        sender_account_labels = (
            r"Số\s*tài\s*khoản\s*(?:người\s*gửi|gửi|chuyển)|"
            r"Tài\s*khoản\s*(?:người\s*gửi|gửi|chuyển)|"
            r"From\s*account|Sender\s*account|Từ\s*tài\s*khoản"
        )
        receiver_account_labels = (
            r"Số\s*tài\s*khoản\s*(?:người\s*nhận|nhận)|"
            r"Tài\s*khoản\s*(?:người\s*nhận|nhận)|"
            r"To\s*account|Receiver\s*account|Đến\s*tài\s*khoản"
        )
        sender_bank_labels = (
            r"Ngân\s*hàng\s*(?:người\s*gửi|gửi|chuyển)|"
            r"From\s*bank|Sender\s*bank|Ngân\s*hàng\s*chuyển"
        )
        receiver_bank_labels = (
            r"Ngân\s*hàng\s*(?:người\s*nhận|nhận)|"
            r"To\s*bank|Receiver\s*bank"
        )
        sender_account = cls._extract_labeled_value(
            normalized_text, sender_account_labels
        )
        receiver_account = cls._extract_labeled_value(
            normalized_text, receiver_account_labels
        )
        sender_bank = cls._extract_labeled_value(normalized_text, sender_bank_labels)
        receiver_bank = cls._extract_labeled_value(normalized_text, receiver_bank_labels)

        return {
            "reference_code": cls._extract_labeled_value(
                normalized_text,
                r"Mã\s*(?:giao\s*dịch|GD)|Transaction\s*(?:ID|code)|"
                r"Reference(?:\s*(?:No\.?|number))?",
            ),
            "sender_account_number": cls._extract_account_number(sender_account),
            "receiver_account_number": cls._extract_account_number(receiver_account),
            "unassigned_account_number": cls._extract_account_number(
                cls._extract_labeled_value(
                    normalized_text,
                    r"Số\s*tài\s*khoản|Tài\s*khoản|Account(?:\s*(?:number|no\.?))?",
                    (sender_account_labels, receiver_account_labels),
                )
            ),
            "sender_bank_name": sender_bank,
            "receiver_bank_name": receiver_bank,
            "unassigned_bank_name": cls._extract_labeled_value(
                normalized_text,
                r"Ngân\s*hàng|Bank",
                (sender_bank_labels, receiver_bank_labels),
            ),
            "transaction_type": cls._extract_labeled_value(
                normalized_text,
                r"Loại\s*giao\s*dịch|Transaction\s*type|Type\s*of\s*transaction",
            ),
            "transaction_message": cls._extract_labeled_value(
                normalized_text,
                r"Nội\s*dung(?:\s*giao\s*dịch)?|Lời\s*nhắn(?:\s*giao\s*dịch)?|"
                r"Message|Description|Details",
                include_continuation=True,
            ),
        }
