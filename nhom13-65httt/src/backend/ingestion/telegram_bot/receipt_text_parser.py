import re
import unicodedata
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Optional, Tuple

from ingestion.models import RawTransactionDTO

VN_TZ = timezone(timedelta(hours=7))
AMOUNT_PATTERN = r"(?:\d{1,3}(?:[.,\s]\d{3})+|\d+)(?:[.,]\d{1,2})?"


class ReceiptTextParser:
    """Phân tích số tiền, thời gian, đơn vị bán hàng và nội dung từ văn bản OCR."""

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

    KNOWN_MERCHANTS = [
        "Highlands Coffee",
        "Phuc Long",
        "WinMart",
        "Circle K",
        "GS25",
        "Grab",
        "Shopee",
        "CGV",
        "Lotte",
        "Long Chau",
        "Co.opmart",
        "Bach Hoa Xanh",
    ]

    @staticmethod
    def _parse_amount(raw_amount: str) -> Optional[float]:
        value = re.sub(r"\s+", "", raw_amount)
        if not value:
            return None

        separators = [separator for separator in (".", ",") if separator in value]
        if len(separators) == 2:
            decimal_separator = max(separators, key=value.rfind)
            decimal_digits = len(value) - value.rfind(decimal_separator) - 1
            if decimal_digits in (1, 2):
                value = value.replace("." if decimal_separator == "," else ",", "")
                value = value.replace(decimal_separator, ".")
            else:
                value = value.replace(".", "").replace(",", "")
        elif separators:
            separator = separators[0]
            decimal_digits = len(value) - value.rfind(separator) - 1
            if value.count(separator) > 1 or decimal_digits == 3:
                value = value.replace(separator, "")
            else:
                value = value.replace(separator, ".")

        try:
            amount = Decimal(value)
        except InvalidOperation:
            return None
        if amount <= 0 or amount > Decimal("500000000"):
            return None
        return float(amount)

    @staticmethod
    def _parse_transaction_time_details(
        ocr_text: str,
    ) -> Tuple[Optional[datetime], bool, bool]:
        date_patterns = (
            re.compile(r"(?<!\d)(\d{4})[./-](\d{1,2})[./-](\d{1,2})(?!\d)"),
            re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})(?!\d)"),
            re.compile(
                r"(?<!\d)(\d{1,2})\s*(?:thg|tháng|thang)\s*"
                r"(\d{1,2})(?:\s*,?\s*(\d{4}))?",
                re.IGNORECASE,
            ),
        )
        time_pattern = re.compile(
            r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?!\d)"
        )
        lines = ocr_text.splitlines()
        parsed_date = None
        date_line_index = None

        for index, line in enumerate(lines):
            for pattern_index, pattern in enumerate(date_patterns):
                match = pattern.search(line)
                if not match:
                    continue
                try:
                    parts = [int(part) for part in match.groups() if part is not None]
                    if pattern_index == 0:
                        year, month, day = parts
                    elif pattern_index == 1:
                        day, month, year = parts
                        if year < 100:
                            year += 2000
                    else:
                        day, month = parts[:2]
                        year = parts[2] if len(parts) == 3 else datetime.now(VN_TZ).year
                    parsed_date = datetime(year, month, day, tzinfo=VN_TZ)
                    date_line_index = index
                except ValueError:
                    return None, False, False
                break
            if date_line_index is not None:
                break

        time_match = None
        if date_line_index is not None:
            nearby_line_indexes = (
                date_line_index,
                date_line_index - 1,
                date_line_index + 1,
            )
            for index in nearby_line_indexes:
                if index < 0 or index >= len(lines):
                    continue
                time_match = time_pattern.search(lines[index])
                if time_match:
                    break
        else:
            labeled_time = re.compile(
                r"^\s*(?:giờ|thời\s*gian(?:\s*giao\s*dịch|\s*thực\s*hiện)?|time)"
                r"(?:\s*[:：\-–]\s*|\s+)(.*)$",
                re.IGNORECASE,
            )
            for line in lines:
                label_match = labeled_time.match(line)
                if label_match:
                    time_match = time_pattern.search(label_match.group(1))
                    if time_match:
                        break

        inferred_date = parsed_date is None
        inferred_time = time_match is None
        if parsed_date is None:
            parsed_date = datetime.now(VN_TZ)
        if time_match:
            hour, minute, second = time_match.groups()
            parsed_time = parsed_date.replace(
                hour=int(hour), minute=int(minute), second=int(second or 0)
            )
        elif inferred_date:
            parsed_time = parsed_date
        else:
            parsed_time = parsed_date.replace(hour=0, minute=0, second=0)

        return parsed_time, inferred_date, inferred_time

    @staticmethod
    def _parse_transaction_time(ocr_text: str) -> Tuple[Optional[datetime], bool]:
        parsed_time, inferred_date, inferred_time = (
            ReceiptTextParser._parse_transaction_time_details(ocr_text)
        )
        return parsed_time, inferred_date or inferred_time

    @classmethod
    def _extract_amount(cls, ocr_text: str) -> Optional[float]:
        total_match = re.search(
            rf"(?:Tổng\s*tiền|Tong\s*tien|Thành\s*tiền|Thanh\s*tien|Tổng\s*cộng|Tong\s*cong|Grand\s*total|Total|Số\s*tiền|So\s*tien|Amount)\s*[:\-]?\s*({AMOUNT_PATTERN})\s*(?:VND|VNĐ|đ|d)?",
            ocr_text,
            re.IGNORECASE,
        )
        amount_val = None
        if total_match:
            amount_val = cls._parse_amount(total_match.group(1))
        else:
            candidates = re.findall(r"\b(\d{1,3}(?:[.,]\d{3})+)\b", ocr_text)
            parsed_nums = [cls._parse_amount(candidate) for candidate in candidates]
            valid_nums = [number for number in parsed_nums if number is not None and number >= 1000]
            if valid_nums:
                amount_val = max(valid_nums)
        return amount_val

    @classmethod
    def _extract_merchant(cls, normalized_text: str) -> Optional[str]:
        low_text = normalized_text.lower()
        for merchant_name in cls.KNOWN_MERCHANTS:
            if merchant_name.lower() in low_text:
                return merchant_name
        return None

    @staticmethod
    def _extract_transaction_status(normalized_text: str) -> str:
        status_text = unicodedata.normalize("NFD", normalized_text)
        status_text = "".join(
            character for character in status_text if unicodedata.category(character) != "Mn"
        ).replace("đ", "d").replace("Đ", "D").lower()

        failure_patterns = (
            r"\bthat bai\b",
            r"\bkhong thanh cong\b",
            r"\bbi tu choi\b",
            r"\btu choi giao dich\b",
            r"\bfailed\b",
            r"\bfailure\b",
            r"\bdeclined\b",
            r"\brejected\b",
            r"\bcancelled\b",
            r"\bcanceled\b",
            r"\btransaction unsuccessful\b",
            r"\bpayment unsuccessful\b",
        )
        if any(re.search(pattern, status_text) for pattern in failure_patterns):
            return "FAILED"

        success_patterns = (
            r"\bthanh cong\b",
            r"\bda thanh toan\b",
            r"\bsuccessful\b",
            r"\bsuccess\b",
            r"\bcompleted\b",
            r"\bpayment complete\b",
        )
        if any(re.search(pattern, status_text) for pattern in success_patterns):
            return "SUCCESS"
        return "UNKNOWN"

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
    def _fold_diacritics(value: str) -> str:
        decomposed = unicodedata.normalize("NFD", value)
        without_marks = "".join(
            character
            for character in decomposed
            if unicodedata.category(character) != "Mn"
        )
        return without_marks.replace("đ", "d").replace("Đ", "D")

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

    @staticmethod
    def _extract_description(normalized_text: str, merchant: Optional[str]) -> str:
        content_match = re.search(
            r"(?:Nội\s*dung|Noi\s*dung|Ghi\s*chú|Ghi\s*chu|Mô\s*tả|Mo\s*ta|Description|Details)\s*[:\-]\s*(.+)",
            normalized_text,
            re.IGNORECASE,
        )
        if content_match:
            description = content_match.group(1).strip()
        else:
            description = ""

        description = re.sub(
            r"^(?:Thanh\s*toán|Payment|Nội\s*dung|Noi\s*dung)\s*[:\-]\s*",
            "",
            description,
            flags=re.IGNORECASE,
        ).strip()
        if re.match(
            r"^(?:Mã\s*(?:giao\s*dịch|GD)|Transaction\s*ID|Reference|Ref(?:erence)?\s*(?:No\.?)?)\b",
            description,
            flags=re.IGNORECASE,
        ):
            description = ""

        if not description:
            ignored_line = re.compile(
                r"(?:tổng\s*(?:tiền|cộng)|tong\s*(?:tien|cong)|thành\s*tiền|"
                r"total|số\s*tiền|so\s*tien|amount|cashier|receipt|biên\s*lai|"
                r"cảm\s*ơn|cam\s*on|mã\s*(?:giao\s*dịch|gd)|transaction\s*id|"
                r"reference|trạng\s*thái|trang\s*thai|thành\s*công|thất\s*bại|"
                r"success|failed|declined)",
                re.IGNORECASE,
            )
            date_pattern = re.compile(r"\d{1,4}[./-]\d{1,2}[./-]\d{2,4}")
            field_line_re = re.compile(
                rf"^\s*(?:{ReceiptTextParser._fold_diacritics(ReceiptTextParser.RECEIPT_FIELD_LABELS)})"
                r"(?:\s*[:：\-–]\s*|\s+|$)(.*?)\s*$",
                re.IGNORECASE,
            )
            candidates = []
            skip_next_value = False
            for line in normalized_text.splitlines():
                stripped_line = line.strip()
                if skip_next_value:
                    if stripped_line:
                        skip_next_value = False
                    continue
                field_match = field_line_re.match(ReceiptTextParser._fold_diacritics(line))
                if field_match:
                    skip_next_value = not bool(field_match.group(1).strip())
                    continue
                if (
                    len(stripped_line) > 2
                    and not ignored_line.search(stripped_line)
                    and not date_pattern.search(stripped_line)
                    and not (merchant and stripped_line.lower() == merchant.lower())
                ):
                    candidates.append(stripped_line)
            description = candidates[0] if candidates else "Giao dịch tại cửa hàng"

        if merchant and merchant.lower() not in description.lower():
            description = f"{merchant} - {description}"
        description = re.sub(r"\s+", " ", description).strip()
        return description[:180]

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
