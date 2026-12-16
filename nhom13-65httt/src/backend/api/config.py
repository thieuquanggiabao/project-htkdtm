import os
from pathlib import Path
from typing import Optional

_DEV_FALLBACK_SECRET = "supersecretkeyforfinanceapp2026"
_INSECURE_DEFAULT_KEYS = {
    "supersecretkeyforfinanceapp2026",
    "htkdtm-nhom13-super-secret-jwt-key-2026!",
    "changeme",
    "secret",
    "default",
}


def normalize_environment(raw_env: Optional[str]) -> str:
    """Chuẩn hóa tên môi trường để tránh bỏ qua kiểm tra do chữ hoa/thường hoặc khoảng trắng."""
    cleaned = (raw_env or "development").strip().lower()
    return cleaned or "development"


def validate_secret_key(environment: str, secret_key: Optional[str]) -> str:
    """Từ chối khởi động ở môi trường production nếu SECRET_KEY thiếu, rỗng, mặc định hoặc < 32 bytes."""
    env = normalize_environment(environment)
    key = (secret_key or "").strip()

    if env in ("production", "prod"):
        if not key:
            raise RuntimeError("Cấu hình bảo mật không hợp lệ: thiếu SECRET_KEY trong môi trường production.")
        if key.lower() in _INSECURE_DEFAULT_KEYS or key.lower().startswith("your_"):
            raise RuntimeError(
                "Cấu hình bảo mật không hợp lệ: không được sử dụng SECRET_KEY mặc định hoặc khóa mẫu trong môi trường production."
            )
        if len(key.encode("utf-8")) < 32:
            raise RuntimeError(
                "Cấu hình bảo mật không hợp lệ: SECRET_KEY trong môi trường production phải có độ dài tối thiểu 32 bytes."
            )
        return key

    return key or _DEV_FALLBACK_SECRET


def _load_env_file():
    """Tự động đọc file .env bằng thư viện chuẩn Python."""
    current_dir = Path(__file__).resolve().parent
    env_path = current_dir.parent.parent.parent / ".env"

    if env_path.is_file():
        try:
            with open(env_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, val = line.split("=", 1)
                        key = key.strip()
                        val = val.strip().strip("'\"")
                        os.environ.setdefault(key, val)
        except Exception:
            pass


_load_env_file()


class Settings:
    def __init__(self):
        self.PROJECT_NAME: str = "Personal Finance Intelligence API"
        self.VERSION: str = "2.0.0"
        self.ENVIRONMENT: str = normalize_environment(os.getenv("ENVIRONMENT", "development"))

        # Security & JWT
        self.SECRET_KEY: str = validate_secret_key(self.ENVIRONMENT, os.getenv("SECRET_KEY"))
        self.JWT_ALGORITHM: str = "HS256"
        self.JWT_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 ngày

        # Google Gemini AI
        self.GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
        self.GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")

        # Apache Superset Embedded BI (Guest Token Broker)
        self.SUPERSET_INTERNAL_URL: str = os.getenv("SUPERSET_INTERNAL_URL", "http://superset:8088")
        self.SUPERSET_PUBLIC_URL: str = os.getenv("SUPERSET_PUBLIC_URL", "http://localhost:8088")
        self.SUPERSET_ADMIN_USERNAME: str = os.getenv("SUPERSET_ADMIN_USERNAME", "admin")
        self.SUPERSET_ADMIN_PASSWORD: str = os.getenv("SUPERSET_ADMIN_PASSWORD", "admin")

        # Cấu hình CSDL PostgreSQL Data Warehouse
        self.POSTGRES_USER: str = os.getenv("POSTGRES_USER", "finance_user")
        self.POSTGRES_PASSWORD: str = os.getenv("POSTGRES_PASSWORD", "SecurePassword123!")
        self.POSTGRES_HOST: str = os.getenv("POSTGRES_HOST", "postgres_db")
        self.POSTGRES_PORT: str = os.getenv("POSTGRES_PORT", "5432")
        self.POSTGRES_DB: str = os.getenv("POSTGRES_DB", "personal_finance_dw")

    @property
    def DATABASE_URL(self) -> str:
        return (
            f"postgresql+psycopg2://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@"
            f"{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )


settings = Settings()
