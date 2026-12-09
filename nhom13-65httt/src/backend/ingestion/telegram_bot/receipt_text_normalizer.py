import re
import unicodedata
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Optional, Tuple

VN_TZ = timezone(timedelta(hours=7))
AMOUNT_PATTERN = r"(?:\d{1,3}(?:[.,\s]\d{3})+|\d+)(?:[.,]\d{1,2})?"


class ReceiptTextNormalizer:
    """Chuẩn hóa các giá trị cơ bản được nhận diện từ OCR."""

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

    @classmethod
    def _parse_transaction_time(cls, ocr_text: str) -> Tuple[Optional[datetime], bool]:
        parsed_time, inferred_date, inferred_time = cls._parse_transaction_time_details(
            ocr_text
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

    @staticmethod
    def _fold_diacritics(value: str) -> str:
        decomposed = unicodedata.normalize("NFD", value)
        without_marks = "".join(
            character
            for character in decomposed
            if unicodedata.category(character) != "Mn"
        )
        return without_marks.replace("đ", "d").replace("Đ", "D")
