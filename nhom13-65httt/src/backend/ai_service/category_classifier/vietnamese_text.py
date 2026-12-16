import math
import re
import unicodedata
from typing import Any, Optional

# Từ điển mở rộng viết tắt và cụm viết dính phổ biến trong nội dung chuyển khoản tiếng Việt
VN_ABBREVIATIONS = {
    "ck": "chuyen khoan",
    "cty": "cong ty",
    "tnhh": "trach nhiem huu han",
    "cf": "ca phe",
    "cafe": "ca phe",
    "caphe": "ca phe",
    "ts": "tra sua",
    "trasua": "tra sua",
    "bh": "bao hiem",
    "gd": "giao dich",
    "hd": "hoa don",
    "tt": "thanh toan",
    "dv": "dich vu",
    "dt": "dien thoai",
    "nh": "ngan hang",
    "tk": "tai khoan",
    "nt": "nha tro",
    "ql": "quan ly",
    "vp": "van phong",
    "sv": "sinh vien",
    "nv": "nhan vien",
    "kh": "khach hang",
    "sp": "san pham",
    "bv": "benh vien",
    "pk": "phong kham",
    "bs": "bac si",
    "st": "sieu thi",
    "tx": "taxi",
    "xn": "xet nghiem",
    "tiendien": "tien dien",
    "tiennuoc": "tien nuoc",
    "tiennha": "tien nha",
    "phongtro": "phong tro",
    "traluong": "tra luong",
}


def _safe_str(value: Any) -> str:
    """Chuyển đổi an toàn đầu vào sang chuỗi, bỏ qua None và NaN."""
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    if not isinstance(value, str):
        return str(value)
    return value


def strip_vietnamese_accents(text: Optional[str]) -> str:
    """Chuyển chuỗi tiếng Việt có dấu (NFC/NFD) và chữ Đ/đ sang không dấu đồng nhất cho NLP."""
    raw = _safe_str(text)
    if not raw:
        return ""
    nfc = unicodedata.normalize("NFC", raw)
    nfc = nfc.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", nfc)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def preprocess_banking_text(text: Optional[str], counterparty: Optional[str] = "") -> str:
    """
    Tiền xử lý chuỗi mô tả chuyển khoản ngân hàng Việt Nam:
    - Xử lý an toàn chuỗi rỗng, None, NaN và đầu vào không hợp lệ
    - Gộp thông tin đối tác thụ hưởng (nếu có)
    - Chuẩn hóa không dấu, chữ thường, bỏ khoảng trắng và ký tự thừa
    - Loại bỏ mã giao dịch tự sinh (MBVCB.*, MB.123456, FT26244..., số dài >= 5 chữ số)
    - Mở rộng các từ viết tắt phổ biến theo đúng ranh giới từ
    """
    text_str = _safe_str(text).strip()
    cp_str = _safe_str(counterparty).strip()
    combined = f"{text_str} {cp_str}".strip()
    if not combined:
        return ""

    normalized = strip_vietnamese_accents(combined).lower()

    # Loại bỏ mã tham chiếu ngân hàng và chuỗi số dài (giữ nguyên tên ngân hàng khi đứng độc lập như 'mb bank')
    normalized = re.sub(r"\b(?:mbvcb|vcb|mbct|mb|ft|acsp|trace|ref)(?:[.\-/]?\d+)+\b", " ", normalized)
    normalized = re.sub(r"\b(?:mbvcb|mbct|acsp|ma\s*gd)\b", " ", normalized)
    normalized = re.sub(r"\b\d{5,}\b", " ", normalized)
    normalized = re.sub(r"\bcustomer\b", " ", normalized)
    normalized = re.sub(r"[^a-z0-9\s]", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()

    # Mở rộng từ viết tắt theo ranh giới từ (từng token riêng biệt)
    tokens = []
    for tok in normalized.split():
        # Chuẩn hóa dạng t1..t12 và t01..t09 -> thang
        if re.match(r"^t(?:1[0-2]|0?[1-9])$", tok):
            tokens.append("thang")
        elif tok in VN_ABBREVIATIONS:
            tokens.append(VN_ABBREVIATIONS[tok])
        else:
            tokens.append(tok)

    return " ".join(tokens)
