"""
Unit tests cho tính năng Superset Embedded Multi-Tenant Guest Token & Row-Level Security (RLS).
Xác minh:
1. Endpoint /api/v1/analytics/superset-guest-token bắt buộc JWT hợp lệ (401 nếu thiếu).
2. Chỉ chấp nhận 3 dashboard_slug hợp lệ trong allowlist (400 nếu slug lạ).
3. Client không thể giả mạo user_id — Backend luôn gắn cứng RLS theo user_id từ JWT.
4. SupersetEmbeddedClient gửi đúng payload RLS `user_id = <uid>` lên Superset API.
"""

from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient

from api.main import app
from api.security import get_current_user
from api.superset_client import SupersetEmbeddedClient


def test_superset_guest_token_requires_jwt():
    client = TestClient(app)
    resp = client.post(
        "/api/v1/analytics/superset-guest-token",
        json={"dashboard_slug": "cashflow-overview"},
    )
    assert resp.status_code == 401


def test_superset_guest_token_rejects_invalid_slug_and_ignores_spoofed_user_id():
    app.dependency_overrides[get_current_user] = lambda: {
        "user_id": 4,
        "email": "s1@gmail.com",
        "full_name": "thieu quang gia bao",
        "is_active": True,
    }
    try:
        client = TestClient(app)

        # 1. Slug ngoài danh sách allowlist phải bị từ chối (400)
        bad_resp = client.post(
            "/api/v1/analytics/superset-guest-token",
            json={"dashboard_slug": "secret-admin-dashboard"},
        )
        assert bad_resp.status_code == 400

        # 2. Gửi kèm user_id=1 giả mạo trong body -> phải bị bỏ qua, dùng đúng user_id=4 từ JWT
        with patch.object(SupersetEmbeddedClient, "create_guest_token") as mock_create:
            mock_create.return_value = {
                "token": "mock.guest.jwt",
                "dashboard_slug": "cashflow-overview",
                "dashboard_uuid": "11111111-2222-3333-4444-555555555555",
                "superset_domain": "http://localhost:8088",
                "user_id": 4,
                "expires_in_seconds": 300,
            }
            ok_resp = client.post(
                "/api/v1/analytics/superset-guest-token",
                json={"dashboard_slug": "cashflow-overview", "user_id": 1},
            )
            assert ok_resp.status_code == 200
            data = ok_resp.json()
            assert data["user_id"] == 4
            assert data["token"] == "mock.guest.jwt"
            mock_create.assert_called_once()
            _, kwargs = mock_create.call_args
            assert kwargs["user_id"] == 4
            assert kwargs["dashboard_slug"] == "cashflow-overview"
    finally:
        app.dependency_overrides.clear()


def test_superset_client_enforces_hardcoded_rls_clause():
    fake_session = MagicMock()

    login_resp = MagicMock(status_code=200)
    login_resp.json.return_value = {"access_token": "superset-admin-jwt"}

    csrf_resp = MagicMock(status_code=200)
    csrf_resp.json.return_value = {"result": "csrf-token-123"}

    emb_resp = MagicMock(status_code=200)
    emb_resp.json.return_value = {"result": {"uuid": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"}}

    guest_resp = MagicMock(status_code=200)
    guest_resp.json.return_value = {"token": "signed-guest-token-xyz"}

    fake_session.post.side_effect = [login_resp, guest_resp]
    fake_session.get.side_effect = [csrf_resp, emb_resp]

    with patch("api.superset_client.requests.Session", return_value=fake_session):
        superset_client = SupersetEmbeddedClient(
            internal_url="http://superset:8088",
            public_url="http://localhost:8088",
            username="admin",
            password="admin",
        )
        result = superset_client.create_guest_token(
            dashboard_slug="spending-behavior",
            user_id=7,
            full_name="Test User",
            email="u7@test.local",
        )

    assert result["token"] == "signed-guest-token-xyz"
    assert result["dashboard_uuid"] == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    assert result["user_id"] == 7

    # Kiểm tra payload gửi tới /api/v1/security/guest_token/ chứa đúng luật RLS user_id = 7
    guest_call = fake_session.post.call_args_list[1]
    assert guest_call.args[0].endswith("/api/v1/security/guest_token/")
    sent_payload = guest_call.kwargs["json"]
    assert sent_payload["rls"] == [{"clause": "user_id = 7"}]
    assert sent_payload["resources"] == [
        {"type": "dashboard", "id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"}
    ]
