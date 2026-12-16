import os

# Cấu hình Secret key cho Superset
SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]

# Lưu metadata của Superset trong SQLite riêng biệt
SQLALCHEMY_DATABASE_URI = "sqlite:////app/superset_home/superset.db"

# Tắt Talisman CSP & CSRF trong môi trường phát triển để tránh chặn script/iframe/API
TALISMAN_ENABLED = False
WTF_CSRF_ENABLED = False

# Cho phép nhúng iframe từ React Portal (:3000)
HTTP_HEADERS = {}
OVERRIDE_HTTP_HEADERS = {"X-Frame-Options": "ALLOWALL"}
SESSION_COOKIE_SAMESITE = "Lax"

# Cấu hình CORS cho Superset Embedded SDK từ React Portal
ENABLE_CORS = True
CORS_OPTIONS = {
    "supports_credentials": True,
    "allow_headers": ["*"],
    "resources": ["*"],
    "origins": [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
}

# Hỗ trợ cả tiếng Anh và tiếng Việt
LANGUAGES = {
    "en": {"flag": "us", "name": "English"},
    "vi": {"flag": "vn", "name": "Vietnamese"},
}
BABEL_DEFAULT_LOCALE = "en"

# Cấu hình webserver
SUPERSET_WEBSERVER_TIMEOUT = 120
ROW_LIMIT = 50000

# Bật Embedded Superset + Template SQL cho mô hình Multi-Tenant Guest Token + RLS
FEATURE_FLAGS = {
    "ENABLE_TEMPLATE_PROCESSING": True,
    "EMBEDDED_SUPERSET": True,
}

# Cấu hình Guest Token (chỉ đọc, tự động áp dụng RLS theo user_id)
GUEST_ROLE_NAME = "EmbeddedViewer"
GUEST_TOKEN_JWT_SECRET = os.environ["SUPERSET_GUEST_TOKEN_SECRET"]
GUEST_TOKEN_JWT_ALGO = "HS256"
GUEST_TOKEN_HEADER_NAME = "X-GuestToken"
GUEST_TOKEN_JWT_EXP_SECONDS = 300
