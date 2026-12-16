"""
Unit tests cho AI-NLP-01: Cải thiện tiền xử lý tiếng Việt (vietnamese_text.py).
"""

from ai_service.category_classifier.vietnamese_text import (
    preprocess_banking_text,
    strip_vietnamese_accents,
)


def test_vietnamese_accents_and_d_stroke():
    assert strip_vietnamese_accents("Đi ăn phở bò tái chín ở Hà Nội") == "Di an pho bo tai chin o Ha Noi"
    assert strip_vietnamese_accents("ĐÓNG TIỀN ĐIỆN NƯỚC") == "DONG TIEN DIEN NUOC"
    assert preprocess_banking_text("Đóng tiền điện tháng 11") == "dong tien dien thang 11"


def test_abbreviations_and_month_tokens():
    assert preprocess_banking_text("ck tien cf sang cty t09") == "chuyen khoan tien ca phe sang cong ty thang"
    assert preprocess_banking_text("cty tnhh abc tra luong nv t11") == "cong ty trach nhiem huu han abc tra luong nhan vien thang"
    assert preprocess_banking_text("mua thuoc pk bs") == "mua thuoc phong kham bac si"
    # Không mở rộng các từ viết tắt đa nghĩa (dh, cp, cc, ks) gây sai ngữ cảnh nghiệp vụ
    assert preprocess_banking_text("tt dh shopee") == "thanh toan dh shopee"
    assert preprocess_banking_text("cp kham benh") == "cp kham benh"


def test_word_boundary_prevents_partial_replacement():
    # 'ck' không được thay bên trong 'lock', 'ticket', 'stock'
    cleaned = preprocess_banking_text("mua binh lock lock va ticket")
    assert "chuyen khoan" not in cleaned
    assert "lock" in cleaned
    assert "ticket" in cleaned

    # 'cf' không được thay bên trong 'kfc' hay 'config'
    cleaned_kfc = preprocess_banking_text("an ga ran kfc")
    assert "ca phe" not in cleaned_kfc
    assert "kfc" in cleaned_kfc


def test_bank_codes_removed_while_keeping_business_keywords():
    cleaned = preprocess_banking_text("MB.98765432.Highlands Coffee 123456")
    assert "98765432" not in cleaned
    assert "123456" not in cleaned
    assert "highlands coffee" in cleaned

    # Không xóa chữ 'mb' khi là tên ngân hàng MB Bank
    cleaned_mb = preprocess_banking_text("chuyen tien noi bo mb bank sang vcb")
    assert "mb bank" in cleaned_mb
    assert "vcb" in cleaned_mb


def test_stuck_together_vietnamese_phrases():
    assert preprocess_banking_text("dong tiendien thang 10") == "dong tien dien thang 10"
    assert preprocess_banking_text("ck tiennha phongtro") == "chuyen khoan tien nha phong tro"
    assert preprocess_banking_text("mua trasua") == "mua tra sua"


def test_empty_whitespace_special_chars_and_invalid_inputs():
    assert strip_vietnamese_accents("") == ""
    assert strip_vietnamese_accents(None) == ""  # type: ignore[arg-type]
    assert preprocess_banking_text("") == ""
    assert preprocess_banking_text("   \n\t  --- ***   ") == ""
    assert preprocess_banking_text(None) == ""  # type: ignore[arg-type]
    assert preprocess_banking_text(float("nan")) == ""  # type: ignore[arg-type]
    assert preprocess_banking_text("  Ăn   trưa!!  @cơm#văn   phòng  ", None) == "an trua com van phong"  # type: ignore[arg-type]
