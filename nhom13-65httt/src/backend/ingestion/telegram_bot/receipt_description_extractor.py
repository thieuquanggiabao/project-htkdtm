import re
from typing import Optional

from .receipt_field_extractor import ReceiptFieldExtractor


class ReceiptDescriptionExtractor(ReceiptFieldExtractor):
    """Làm sạch mô tả giao dịch và tìm nội dung thay thế khi thiếu nhãn."""

    @classmethod
    def _extract_description(cls, normalized_text: str, merchant: Optional[str]) -> str:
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
                rf"^\s*(?:{cls._fold_diacritics(cls.RECEIPT_FIELD_LABELS)})"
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
                field_match = field_line_re.match(cls._fold_diacritics(line))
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
