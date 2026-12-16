import re
from typing import Optional, Dict, Any
from .vietnamese_text import preprocess_banking_text

INCOME_CATEGORIES = {12, 13, 14}
EXPENSE_CATEGORIES = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11}
TRANSFER_CATEGORY = 15
VALID_DIRECTIONS = {"INCOME", "EXPENSE", "TRANSFER"}


def normalize_direction(direction: Optional[str]) -> Optional[str]:
    """Chuẩn hóa chiều giao dịch hợp lệ; trả về None nếu thiếu hoặc không hợp lệ."""
    if not isinstance(direction, str):
        return None
    cleaned = direction.strip().upper()
    return cleaned if cleaned in VALID_DIRECTIONS else None


def is_category_valid_for_direction(category_id: int, direction: Optional[str]) -> bool:
    """Kiểm tra category_id có khớp loại danh mục của chiều giao dịch theo seed database hay không."""
    if category_id not in CATEGORY_NAMES:
        return False
    norm_dir = normalize_direction(direction)
    if norm_dir is None:
        return True
    if norm_dir == "INCOME":
        return category_id in INCOME_CATEGORIES
    if norm_dir == "EXPENSE":
        return category_id in EXPENSE_CATEGORIES
    if norm_dir == "TRANSFER":
        return category_id == TRANSFER_CATEGORY
    return False

CATEGORY_NAMES = {
    1: "Ăn uống & Cà phê",
    2: "Tiền thuê nhà & Phòng trọ",
    3: "Điện nước & Internet",
    4: "Xăng xe & Đi lại",
    5: "Chăm sóc sức khỏe & Y tế",
    6: "Mua sắm & Đồ dùng",
    7: "Giải trí & Phim ảnh",
    8: "Gặp gỡ bạn bè & Tiệc tùng",
    9: "Du lịch & Nghỉ dưỡng",
    10: "Quỹ tiết kiệm dự phòng",
    11: "Chứng khoán & Tích lũy",
    12: "Lương cố định hàng tháng",
    13: "Thưởng & Thu nhập ngoài (Freelance)",
    14: "Lãi tiền gửi & Cổ tức",
    15: "Chuyển tiền nội bộ giữa các ví",
}


class RuleBasedMatcher:
    """
    Bộ phân loại nhanh bằng luật từ khóa có độ chính xác cao (High-Precision Fast Path)
    trước khi chuyển các mô tả phức tạp sang mô hình Machine Learning NLP.
    """

    HIGH_PRECISION_RULES = [
        (["momo cashin", "ap cashin", "bank2wallet", "nap tien vi", "nap vi momo", "chuyen tien noi bo"], 15, 0.99),
        (["tra lai tien gui", "lai tien gui", "co tuc chung khoan"], 14, 0.99),
        (["tra luong thang", "thanh toan luong", "nhan luong", "salary"], 12, 0.98),
        (["highlands coffee", "phuc long", "starbucks", "the coffee house", "winmart"], 1, 0.97),
        (["evn", "hoa don tien dien", "tien nuoc sinh hoat", "viettel topup", "iris topup", "muathecao"], 3, 0.97),
        (["cgv cinemas", "lotte cinema", "galaxy cinema", "netflix"], 7, 0.97),
        (["petrolimex", "pvoil", "grabbike", "grabcar", "xanh sm"], 4, 0.96),
        (["nha thuoc long chau", "pharmacity", "thu phi gia han bao hiem"], 5, 0.96),
        (["gui tiet kiem online", "trich gui tiet kiem"], 10, 0.98),
    ]

    @classmethod
    def match(
        cls,
        raw_description: str,
        counterparty: str = "",
        direction: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        cleaned = preprocess_banking_text(raw_description, counterparty)
        if not cleaned:
            return None

        norm_dir = normalize_direction(direction)
        for keywords, cat_id, conf in cls.HIGH_PRECISION_RULES:
            if not is_category_valid_for_direction(cat_id, norm_dir):
                continue
            for kw in keywords:
                if re.search(rf"\b{re.escape(kw)}\b", cleaned):
                    return {
                        "category_id": cat_id,
                        "category_name": CATEGORY_NAMES.get(cat_id, "Khác"),
                        "confidence": conf,
                        "method": "rule_based",
                        "matched_keyword": kw,
                        "preprocessed_text": cleaned,
                    }
        return None
