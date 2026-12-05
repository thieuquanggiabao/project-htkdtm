from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator

from ai_service.anomaly_detection import AnomalyDetectionService
from ai_service.category_classifier import get_classifier
from ai_service.category_classifier.train_classifier import train_and_evaluate_classifier
from ai_service.forecasting import BurnRateAnalyzer, CashflowForecaster
from api.security import get_current_user

router = APIRouter(prefix="/api/v1/ai", tags=["AI Intelligence Layer"])

_ALLOWED_DIRECTIONS = {"INCOME", "EXPENSE", "TRANSFER"}


class ClassifyRequest(BaseModel):
    description: str = Field(..., max_length=2000)
    counterparty: str = Field(default="", max_length=500)
    direction: Optional[str] = None

    @field_validator("direction")
    @classmethod
    def validate_direction(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not cleaned:
            return None
        if cleaned not in _ALLOWED_DIRECTIONS:
            raise ValueError("direction phải thuộc {'INCOME', 'EXPENSE', 'TRANSFER'}.")
        return cleaned


class BatchClassifyRequest(BaseModel):
    items: List[ClassifyRequest] = Field(default_factory=list, max_length=500)


@router.post("/classify")
def classify_transaction(
    payload: ClassifyRequest,
    current_user: dict = Depends(get_current_user),
):
    """Phân loại 1 mô tả giao dịch tiếng Việt (không dấu/viết tắt) thành danh mục kèm xác suất."""
    clf = get_classifier()
    return clf.predict(
        raw_description=payload.description,
        counterparty=payload.counterparty,
        direction=payload.direction,
    )


@router.post("/classify-batch")
def classify_transactions_batch(
    payload: BatchClassifyRequest,
    current_user: dict = Depends(get_current_user),
):
    """Phân loại hàng loạt nhiều mô tả giao dịch."""
    clf = get_classifier()
    results = [
        {
            "input": item.description,
            "prediction": clf.predict(
                raw_description=item.description,
                counterparty=item.counterparty,
                direction=item.direction,
            ),
        }
        for item in payload.items
    ]
    return {"total": len(results), "results": results}


@router.post("/train-classifier")
def retrain_classifier(
    include_db: bool = True,
    current_user: dict = Depends(get_current_user),
):
    """Vô hiệu hóa thao tác huấn luyện lại mô hình dùng chung qua HTTP khi chưa có phân quyền quản trị."""
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Chức năng huấn luyện lại mô hình dùng chung đã bị vô hiệu hóa qua HTTP để bảo vệ mô hình và dữ liệu đa người dùng.",
    )


@router.post("/detect-anomalies")
def run_anomaly_detection(
    persist: bool = True,
    contamination: float = Query(default=0.03, gt=0.0, le=0.5),
    current_user: dict = Depends(get_current_user),
):
    """Chạy mô hình Isolation Forest + Z-Score (>2.5σ) và cập nhật cờ is_anomaly vào fact_transactions theo user_id."""
    user_id = int(current_user["user_id"])
    service = AnomalyDetectionService(contamination=contamination)
    return service.detect_and_update_db(user_id=user_id, persist=persist)


@router.post("/forecast")
def run_cashflow_forecast(
    horizon_days: int = Query(default=30, ge=1, le=365),
    persist: bool = True,
    current_user: dict = Depends(get_current_user),
):
    """Dự báo chi tiêu 30 ngày tới bằng SARIMAX/ARIMA, đánh giá MAPE và lưu vào ai_spending_forecast theo user_id."""
    user_id = int(current_user["user_id"])
    forecaster = CashflowForecaster()
    return forecaster.run_forecast(user_id=user_id, horizon_days=horizon_days, persist=persist)


@router.get("/burn-rate")
def get_burn_rate(
    year: Optional[int] = Query(default=None, ge=1900, le=2100),
    month: Optional[int] = Query(default=None, ge=1, le=12),
    current_user: dict = Depends(get_current_user),
):
    """Tính tốc độ đốt ngân sách (Burn-rate) và dự phóng số dư cuối tháng theo user_id (Câu hỏi nghiệp vụ số 4)."""
    if (year is None) != (month is None):
        raise HTTPException(
            status_code=422,
            detail="Phải truyền đồng thời cả year và month, hoặc bỏ trống cả hai.",
        )
    user_id = int(current_user["user_id"])
    return BurnRateAnalyzer.analyze_month(user_id=user_id, year=year, month=month)


@router.get("/evaluation-report")
def get_ai_evaluation_report(current_user: dict = Depends(get_current_user)):
    """Tổng hợp báo cáo đánh giá KPI của toàn bộ tầng AI (F1-Score >= 85%, MAPE < 15%)."""
    clf = get_classifier()
    clf_eval = clf.load_evaluation_report()
    fc_eval = CashflowForecaster.load_evaluation_report()
    return {
        "nlp_classifier": clf_eval or {"status": "not_trained_yet"},
        "cashflow_forecaster": fc_eval or {"status": "not_evaluated_yet"},
    }
