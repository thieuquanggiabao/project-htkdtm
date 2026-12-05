"""
Cấu hình môi trường kiểm thử cục bộ (chỉ dùng cho pytest, tách biệt với cấu hình dev/production).

Lý do: Trong api/config.py, _DEV_FALLBACK_SECRET ("supersecretkeyforfinanceapp2026") chỉ dài
31 bytes (thiếu 1 byte so với khuyến nghị tối thiểu 32 bytes của RFC 7518 Section 3.2 cho HS256),
gây cảnh báo InsecureKeyLengthWarning trong pytest. Khóa kiểm thử bên dưới chỉ áp dụng khi chạy
pytest để không làm thay đổi cơ chế xác thực hay cấu hình production.
"""

import os

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault(
    "SECRET_KEY",
    "nhom13-pytest-only-hmac-key-at-least-32-bytes-0001",
)
