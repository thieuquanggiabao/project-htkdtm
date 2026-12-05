"""
Kiểm chứng hợp đồng API AI & tích hợp NLP (Mốc C — Nhiệm vụ 22 & 23):
- Xác thực JWT trên toàn bộ endpoint /api/v1/ai/*.
- Validation tham số query/body (contamination, horizon_days, year/month, direction, batch limit) trả HTTP 422.
- Kiểm chứng luồng phân loại giao dịch tiếng Việt qua HTTP (/classify, /classify-batch) kể cả dữ liệu biên.
- Kiểm chứng /evaluation-report.
"""

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.security import get_current_user


def _mock_user():
    return {
        "user_id": 101,
        "email": "user101@tlu.edu.vn",
        "full_name": "User 101",
        "is_active": True,
    }


def test_all_ai_endpoints_require_authentication():
    client = TestClient(app)
    assert client.post("/api/v1/ai/classify", json={"description": "GRABFOOD"}).status_code == 401
    assert client.post("/api/v1/ai/classify-batch", json={"items": []}).status_code == 401
    assert client.post("/api/v1/ai/train-classifier").status_code == 401
    assert client.post("/api/v1/ai/detect-anomalies").status_code == 401
    assert client.post("/api/v1/ai/forecast").status_code == 401
    assert client.get("/api/v1/ai/burn-rate").status_code == 401
    assert client.get("/api/v1/ai/evaluation-report").status_code == 401


def test_ai_endpoints_validate_query_and_payload_parameters_return_422():
    client = TestClient(app)
    app.dependency_overrides[get_current_user] = _mock_user
    try:
        # contamination ngoài khoảng (0.0, 0.5]
        assert client.post("/api/v1/ai/detect-anomalies?contamination=0.0").status_code == 422
        assert client.post("/api/v1/ai/detect-anomalies?contamination=0.8").status_code == 422
        assert client.post("/api/v1/ai/detect-anomalies?contamination=-0.1").status_code == 422

        # horizon_days ngoài khoảng [1, 365]
        assert client.post("/api/v1/ai/forecast?horizon_days=0").status_code == 422
        assert client.post("/api/v1/ai/forecast?horizon_days=-7").status_code == 422
        assert client.post("/api/v1/ai/forecast?horizon_days=366").status_code == 422

        # burn-rate year/month sai phạm vi hoặc truyền thiếu 1 trong 2
        assert client.get("/api/v1/ai/burn-rate?year=2026&month=13").status_code == 422
        assert client.get("/api/v1/ai/burn-rate?year=2026&month=0").status_code == 422
        assert client.get("/api/v1/ai/burn-rate?year=2026").status_code == 422
        assert client.get("/api/v1/ai/burn-rate?month=11").status_code == 422

        # direction không hợp lệ trong /classify
        resp_dir = client.post(
            "/api/v1/ai/classify",
            json={"description": "GRABFOOD COM TAM", "direction": "INVALID_DIR"},
        )
        assert resp_dir.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_nlp_classify_and_batch_integration_with_vietnamese_and_edge_inputs():
    client = TestClient(app)
    app.dependency_overrides[get_current_user] = _mock_user
    try:
        # 1. Giao dịch ăn uống tiếng Việt không dấu
        r1 = client.post(
            "/api/v1/ai/classify",
            json={"description": "TT QR GRABFOOD COM TAM", "direction": "EXPENSE"},
        )
        assert r1.status_code == 200
        b1 = r1.json()
        assert b1["category_id"] == 1
        assert 0.0 <= b1["confidence"] <= 1.0

        # 2. Giao dịch thu nhập (Lương)
        r2 = client.post(
            "/api/v1/ai/classify",
            json={"description": "CONG TY THANH TOAN LUONG THANG 11", "direction": "INCOME"},
        )
        assert r2.status_code == 200
        b2 = r2.json()
        assert b2["category_id"] in (12, 13, 14)
        assert 0.0 <= b2["confidence"] <= 1.0

        # 3. Giao dịch chuyển tiền nội bộ
        r3 = client.post(
            "/api/v1/ai/classify",
            json={"description": "CHUYEN TIEN NOI BO VCB SANG TCB", "direction": "TRANSFER"},
        )
        assert r3.status_code == 200
        b3 = r3.json()
        assert b3["category_id"] == 15

        # 4. Batch gồm dữ liệu rỗng / ký tự đặc biệt vẫn xử lý an toàn không 500
        rb = client.post(
            "/api/v1/ai/classify-batch",
            json={
                "items": [
                    {"description": "TIEN NHA THANG 11", "direction": "EXPENSE"},
                    {"description": "   ", "direction": "EXPENSE"},
                    {"description": "### 123456 ###", "direction": ""},
                ]
            },
        )
        assert rb.status_code == 200
        bb = rb.json()
        assert bb["total"] == 3
        assert len(bb["results"]) == 3
        for item in bb["results"]:
            pred = item["prediction"]
            assert isinstance(pred["category_id"], int)
            assert 0.0 <= pred["confidence"] <= 1.0
    finally:
        app.dependency_overrides.clear()


def test_evaluation_report_endpoint_returns_nlp_and_forecaster_sections():
    client = TestClient(app)
    app.dependency_overrides[get_current_user] = _mock_user
    try:
        resp = client.get("/api/v1/ai/evaluation-report")
        assert resp.status_code == 200
        body = resp.json()
        assert "nlp_classifier" in body
        assert "cashflow_forecaster" in body
        assert body["nlp_classifier"].get("kpi_passed") is True
        assert body["cashflow_forecaster"].get("evaluation", {}).get("kpi_passed") is True
    finally:
        app.dependency_overrides.clear()
