def _display_value(value, fallback: str) -> str:
    return str(value).strip() if value is not None and str(value).strip() else fallback


def _format_receipt_details(extracted: dict) -> str:
    return (
        f"Mã giao dịch: {_display_value(extracted.get('reference_code'), 'Chưa rõ')}\n"
        f"Đơn vị/cửa hàng: {_display_value(extracted.get('merchant'), 'Chưa rõ')}\n"
        f"Tài khoản người gửi: {_display_value(extracted.get('sender_account_number'), 'Chưa rõ')}\n"
        f"Tài khoản người nhận: {_display_value(extracted.get('receiver_account_number'), 'Chưa rõ')}\n"
        f"Tài khoản chưa rõ vai trò: {_display_value(extracted.get('unassigned_account_number'), 'Chưa rõ')}\n"
        f"Ngân hàng gửi: {_display_value(extracted.get('sender_bank_name'), 'Chưa rõ')}\n"
        f"Ngân hàng nhận: {_display_value(extracted.get('receiver_bank_name'), 'Chưa rõ')}\n"
        f"Ngân hàng chưa rõ vai trò: {_display_value(extracted.get('unassigned_bank_name'), 'Chưa rõ')}\n"
        f"Loại giao dịch: {_display_value(extracted.get('transaction_type'), 'Chưa rõ')}\n"
        "Nội dung/lời nhắn: "
        f"{_display_value(extracted.get('transaction_message'), 'Không có/không nhận diện được')}"
    )


def format_receipt_response(result: dict, message_id: int) -> str:
    image_ref = f"Ảnh trong tin nhắn #{message_id}"

    if result["status"] == "success":
        extracted = result["extracted"]
        status_labels = {
            "SUCCESS": "Thành công (theo nội dung nhận diện trên ảnh)",
            "UNKNOWN": "Không xác định được từ ảnh",
        }
        transaction_status = status_labels.get(
            extracted.get("transaction_status", "UNKNOWN"),
            "Không xác định được từ ảnh",
        )
        header = "✅ ĐÃ GHI NHẬN VÀO HỆ THỐNG"
        if extracted.get("transaction_status") == "UNKNOWN":
            header = "⚠️ ĐÃ GHI NHẬN BIÊN LAI; TRẠNG THÁI CHƯA XÁC ĐỊNH"
        return (
            f"{image_ref}: {header}\n"
            f"Trạng thái trên ảnh: {transaction_status}\n"
            f"Số tiền: {extracted['amount']:,.0f} VND\n"
            f"Ngày: {_display_value(extracted.get('date'), 'Chưa nhận diện được từ ảnh')}\n"
            f"Giờ: {_display_value(extracted.get('time'), 'Chưa nhận diện được từ ảnh')}\n"
            f"{_format_receipt_details(extracted)}"
        )

    if result["status"] == "receipt_failed":
        extracted = result["extracted"]
        return (
            f"❌ {image_ref}: ẢNH THỂ HIỆN GIAO DỊCH THẤT BẠI\n"
            "Không ghi giao dịch này vào hệ thống.\n"
            f"Số tiền nhận diện: {extracted['amount']:,.0f} VND\n"
            f"Ngày: {_display_value(extracted.get('date'), 'Chưa nhận diện được từ ảnh')}\n"
            f"Giờ: {_display_value(extracted.get('time'), 'Chưa nhận diện được từ ảnh')}\n"
            f"{_format_receipt_details(extracted)}"
        )

    if result["status"] == "duplicate":
        response = f"ℹ️ {image_ref}: {result['message']}"
        if result.get("extracted"):
            response += f"\n{_format_receipt_details(result['extracted'])}"
        return response

    response = f"⚠️ {image_ref}: Không ghi nhận được giao dịch. {result['message']}"
    if result.get("extracted"):
        response += f"\n{_format_receipt_details(result['extracted'])}"
    return response
