"""
Superset Guest Token Broker (Server-to-Server) cho mô hình Multi-Tenant Embedded BI.
FastAPI xác thực người dùng bằng JWT, sau đó gọi Superset nội bộ để cấp Guest Token
có gắn cứng luật Row-Level Security: `user_id = <current_user_id>`.
"""

import logging
from typing import Any, Dict, Tuple

import requests

from api.config import settings

logger = logging.getLogger(__name__)

ALLOWED_DASHBOARD_SLUGS = (
    "cashflow-overview",
    "spending-behavior",
    "ai-forecast-anomalies",
)


class SupersetClientError(RuntimeError):
    """Lỗi khi giao tiếp với Apache Superset REST API."""


class SupersetEmbeddedClient:
    """Quản lý xác thực service account nội bộ và xin Guest Token có RLS theo user_id."""

    def __init__(
        self,
        internal_url: str | None = None,
        public_url: str | None = None,
        username: str | None = None,
        password: str | None = None,
    ):
        self.internal_url = (internal_url or settings.SUPERSET_INTERNAL_URL).rstrip("/")
        self.public_url = (public_url or settings.SUPERSET_PUBLIC_URL).rstrip("/")
        self.username = username or settings.SUPERSET_ADMIN_USERNAME
        self.password = password or settings.SUPERSET_ADMIN_PASSWORD

    def _authenticate(self) -> Tuple[requests.Session, Dict[str, str]]:
        session = requests.Session()
        login_resp = session.post(
            f"{self.internal_url}/api/v1/security/login",
            json={
                "username": self.username,
                "password": self.password,
                "provider": "db",
                "refresh": True,
            },
            timeout=10,
        )
        if login_resp.status_code != 200:
            raise SupersetClientError(
                f"Không thể đăng nhập Superset nội bộ (HTTP {login_resp.status_code}): {login_resp.text[:200]}"
            )
        access_token = login_resp.json().get("access_token")
        if not access_token:
            raise SupersetClientError("Superset không trả về access_token.")

        headers = {"Authorization": f"Bearer {access_token}"}

        # Lấy CSRF token (cần khi WTF_CSRF_ENABLED=True hoặc một số endpoint POST của Superset)
        csrf_resp = session.get(
            f"{self.internal_url}/api/v1/security/csrf_token/",
            headers=headers,
            timeout=10,
        )
        if csrf_resp.status_code == 200:
            csrf_token = csrf_resp.json().get("result")
            if csrf_token:
                headers["X-CSRFToken"] = csrf_token
                headers["Referer"] = self.internal_url

        return session, headers

    def _get_embedded_uuid(self, session: requests.Session, headers: Dict[str, str], dashboard_slug: str) -> str:
        resp = session.get(
            f"{self.internal_url}/api/v1/dashboard/{dashboard_slug}/embedded",
            headers=headers,
            timeout=10,
        )
        if resp.status_code != 200:
            raise SupersetClientError(
                f"Dashboard '{dashboard_slug}' chưa bật chế độ Embedded trên Superset (HTTP {resp.status_code})."
            )
        uuid = resp.json().get("result", {}).get("uuid")
        if not uuid:
            raise SupersetClientError(f"Không tìm thấy embedded UUID cho dashboard '{dashboard_slug}'.")
        return str(uuid)

    def create_guest_token(
        self,
        dashboard_slug: str,
        user_id: int,
        full_name: str = "",
        email: str = "",
    ) -> Dict[str, Any]:
        """Cấp Guest Token ngắn hạn gắn cứng RLS `user_id = <user_id>` cho đúng 1 dashboard được phép."""
        slug = (dashboard_slug or "").strip()
        if slug not in ALLOWED_DASHBOARD_SLUGS:
            raise ValueError(
                f"dashboard_slug '{slug}' không hợp lệ. Chỉ chấp nhận: {', '.join(ALLOWED_DASHBOARD_SLUGS)}"
            )
        uid = int(user_id)
        if uid < 1:
            raise ValueError("user_id phải là số nguyên dương.")

        session, headers = self._authenticate()
        embedded_uuid = self._get_embedded_uuid(session, headers, slug)

        # Khóa cứng điều kiện Row-Level Security ở tầng Server-to-Server (Zero-Trust)
        payload = {
            "user": {
                "username": f"portal_user_{uid}",
                "first_name": (full_name or email or f"User {uid}")[:64],
                "last_name": "",
            },
            "resources": [
                {
                    "type": "dashboard",
                    "id": embedded_uuid,
                }
            ],
            "rls": [
                {
                    "clause": f"user_id = {uid}",
                }
            ],
        }

        token_resp = session.post(
            f"{self.internal_url}/api/v1/security/guest_token/",
            headers=headers,
            json=payload,
            timeout=10,
        )
        if token_resp.status_code != 200:
            raise SupersetClientError(
                f"Superset từ chối cấp Guest Token (HTTP {token_resp.status_code}): {token_resp.text[:250]}"
            )

        guest_token = token_resp.json().get("token")
        if not guest_token:
            raise SupersetClientError("Superset không trả về trường token trong phản hồi guest_token.")

        return {
            "token": guest_token,
            "dashboard_slug": slug,
            "dashboard_uuid": embedded_uuid,
            "superset_domain": self.public_url,
            "user_id": uid,
            "expires_in_seconds": 300,
        }
