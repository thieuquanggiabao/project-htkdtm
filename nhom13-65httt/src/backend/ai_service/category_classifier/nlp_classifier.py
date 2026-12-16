import json
import os
from typing import Dict, Any, Optional
import joblib
import numpy as np

from .rule_based_matcher import (
    CATEGORY_NAMES,
    EXPENSE_CATEGORIES,
    INCOME_CATEGORIES,
    TRANSFER_CATEGORY,
    RuleBasedMatcher,
    is_category_valid_for_direction,
    normalize_direction,
)
from .vietnamese_text import preprocess_banking_text

MODEL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models")
MODEL_PATH = os.path.join(MODEL_DIR, "category_classifier.joblib")
EVAL_PATH = os.path.join(MODEL_DIR, "classifier_eval.json")


class VietnameseTransactionClassifier:
    """
    Mô hình AI kết hợp (Hybrid Rule-based + TF-IDF Word/Char N-gram ML Classifier)
    chuyên xử lý chuỗi chuyển khoản tiếng Việt không dấu, viết tắt, có mã rác ngân hàng.
    """

    def __init__(self, model_path: str = MODEL_PATH):
        self.model_path = model_path
        self.pipeline = None
        self._load_if_exists()

    def _load_if_exists(self):
        if os.path.exists(self.model_path):
            try:
                self.pipeline = joblib.load(self.model_path)
            except Exception:
                self.pipeline = None

    def ensure_trained(self):
        if self.pipeline is None:
            from .train_classifier import train_and_evaluate_classifier
            train_and_evaluate_classifier(save_model=True)
            self._load_if_exists()

    def predict(
        self,
        raw_description: str,
        counterparty: str = "",
        direction: Optional[str] = None,
        use_rules_first: bool = True,
    ) -> Dict[str, Any]:
        """Phân loại 1 mô tả giao dịch tiếng Việt thành danh mục kèm xác suất tin cậy."""
        norm_dir = normalize_direction(direction)

        # Bước 1: Kiểm tra bộ luật độ chính xác cao có xét ràng buộc direction
        if use_rules_first:
            rule_hit = RuleBasedMatcher.match(raw_description, counterparty, direction=norm_dir)
            if rule_hit:
                return rule_hit

        cleaned = preprocess_banking_text(raw_description, counterparty)

        # Không ép giao dịch TRANSFER thành thu nhập hoặc chi tiêu
        if norm_dir == "TRANSFER":
            return {
                "category_id": TRANSFER_CATEGORY,
                "category_name": CATEGORY_NAMES[TRANSFER_CATEGORY],
                "confidence": 0.90 if cleaned else 0.50,
                "method": "direction_transfer" if cleaned else "fallback",
                "preprocessed_text": cleaned,
            }

        # Bước 2: Dùng mô hình Machine Learning NLP (Word + Char N-gram TF-IDF + Calibrated LinearSVC)
        self.ensure_trained()

        if self.pipeline is None or not cleaned:
            fallback_id = 13 if norm_dir == "INCOME" else 1
            return {
                "category_id": fallback_id,
                "category_name": CATEGORY_NAMES[fallback_id],
                "confidence": 0.50,
                "method": "fallback",
                "preprocessed_text": cleaned,
            }

        probs = self.pipeline.predict_proba([cleaned])[0]
        classes = self.pipeline.classes_

        # Ràng buộc chặt chiều dòng tiền trên tập lớp hợp lệ
        valid_mask = np.array(
            [is_category_valid_for_direction(int(c), norm_dir) for c in classes],
            dtype=bool,
        )
        if not valid_mask.any():
            fallback_id = 13 if norm_dir == "INCOME" else 1
            return {
                "category_id": fallback_id,
                "category_name": CATEGORY_NAMES[fallback_id],
                "confidence": 0.50,
                "method": "fallback",
                "preprocessed_text": cleaned,
            }

        masked_probs = np.where(valid_mask, probs, -1.0)
        best_idx = int(np.argmax(masked_probs))

        cat_id = int(classes[best_idx])
        confidence = round(float(probs[best_idx]), 4)

        # Lấy top 3 danh mục gợi ý hợp lệ theo chiều giao dịch
        top3_indices = [int(i) for i in np.argsort(probs)[::-1] if valid_mask[i]][:3]
        top3 = [
            {
                "category_id": int(classes[i]),
                "category_name": CATEGORY_NAMES.get(int(classes[i]), "Khác"),
                "probability": round(float(probs[i]), 4),
            }
            for i in top3_indices
        ]

        return {
            "category_id": cat_id,
            "category_name": CATEGORY_NAMES.get(cat_id, "Khác"),
            "confidence": confidence,
            "method": "ml_nlp_tfidf",
            "preprocessed_text": cleaned,
            "top_predictions": top3,
        }

    @staticmethod
    def load_evaluation_report() -> Optional[Dict[str, Any]]:
        if os.path.exists(EVAL_PATH):
            with open(EVAL_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        return None


_classifier_singleton: Optional[VietnameseTransactionClassifier] = None


def get_classifier() -> VietnameseTransactionClassifier:
    global _classifier_singleton
    if _classifier_singleton is None:
        _classifier_singleton = VietnameseTransactionClassifier()
    return _classifier_singleton
