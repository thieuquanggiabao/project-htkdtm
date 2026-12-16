"""
Regression tests cho AI-NLP-02: Ràng buộc phân loại theo chiều giao dịch (INCOME / EXPENSE / TRANSFER)
cho cả RuleBasedMatcher và VietnameseTransactionClassifier (ML + Fallback).
"""

import numpy as np

from ai_service.category_classifier.nlp_classifier import (
    EXPENSE_CATEGORIES,
    INCOME_CATEGORIES,
    TRANSFER_CATEGORY,
    VietnameseTransactionClassifier,
)
from ai_service.category_classifier.rule_based_matcher import RuleBasedMatcher


def test_same_description_different_direction_produces_valid_category_type():
    clf = VietnameseTransactionClassifier()
    clf.ensure_trained()

    # Mô tả có từ khóa lương: INCOME -> phải thuộc nhóm thu nhập (12..14); EXPENSE -> không được trả nhóm thu nhập
    res_in = clf.predict("cong ty thanh toan luong thang 11", direction="INCOME")
    res_out = clf.predict("cong ty thanh toan luong thang 11", direction="EXPENSE")

    assert res_in["category_id"] in INCOME_CATEGORIES
    assert res_out["category_id"] in EXPENSE_CATEGORIES


def test_rule_based_matcher_respects_direction_and_word_boundary():
    # 'evn' là EXPENSE (3) -> không được match khi direction='INCOME'
    assert RuleBasedMatcher.match("hoan tien hoa don evn", direction="EXPENSE")["category_id"] == 3
    assert RuleBasedMatcher.match("hoan tien hoa don evn", direction="INCOME") is None

    # 'evn' không được match nhầm vào substring trong từ khác (vd: 'sevenn' / 'devnet')
    assert RuleBasedMatcher.match("thanh toan devnet solution", direction="EXPENSE") is None

    # 'tra luong' là INCOME (12) -> không được match khi direction='EXPENSE'
    assert RuleBasedMatcher.match("tra luong thang 10", direction="INCOME")["category_id"] == 12
    assert RuleBasedMatcher.match("tra luong thang 10", direction="EXPENSE") is None


def test_ml_prediction_respects_direction_even_when_low_probability():
    clf = VietnameseTransactionClassifier()
    clf.ensure_trained()

    # Nếu direction='INCOME', kể cả mô tả giống chi tiêu ăn uống vẫn phải ra danh mục INCOME
    res_income = clf.predict("highlands coffee ca phe sang", direction="INCOME")
    assert res_income["category_id"] in INCOME_CATEGORIES
    assert all(p["category_id"] in INCOME_CATEGORIES for p in res_income.get("top_predictions", []))

    # Nếu direction='EXPENSE', kể cả mô tả giống thu nhập vẫn phải ra danh mục EXPENSE
    res_expense = clf.predict("nhan co tuc chung khoan vnm", direction="EXPENSE")
    assert res_expense["category_id"] in EXPENSE_CATEGORIES
    assert all(p["category_id"] in EXPENSE_CATEGORIES for p in res_expense.get("top_predictions", []))


def test_transfer_direction_stays_internal_transfer():
    clf = VietnameseTransactionClassifier()
    clf.ensure_trained()

    res_rule = clf.predict("chuyen tien noi bo vcb sang mb", direction="TRANSFER")
    assert res_rule["category_id"] == TRANSFER_CATEGORY

    res_ml = clf.predict("chuyen khoan giua hai tai khoan ca nhan", direction="TRANSFER")
    assert res_ml["category_id"] == TRANSFER_CATEGORY

    res_empty = clf.predict("", direction="TRANSFER")
    assert res_empty["category_id"] == TRANSFER_CATEGORY


def test_fallback_when_empty_or_invalid_direction():
    clf = VietnameseTransactionClassifier()
    clf.ensure_trained()

    res_empty_in = clf.predict("   ", direction="INCOME")
    assert res_empty_in["category_id"] == 13
    assert res_empty_in["method"] == "fallback"

    res_empty_out = clf.predict("   ", direction="EXPENSE")
    assert res_empty_out["category_id"] == 1
    assert res_empty_out["method"] == "fallback"

    # Direction không hợp lệ hoặc thiếu -> xử lý an toàn theo hợp đồng API
    res_bad_dir = clf.predict("Highlands Coffee ca phe sang", direction="INVALID_DIR")
    assert res_bad_dir["category_id"] == 1


def test_ml_fallback_when_pipeline_has_zero_matching_classes():
    class _DummyExpenseOnlyPipeline:
        classes_ = np.array([1, 4, 6])

        def predict_proba(self, texts):
            return np.array([[0.6, 0.3, 0.1]])

    clf = VietnameseTransactionClassifier()
    clf.pipeline = _DummyExpenseOnlyPipeline()
    res = clf.predict("mo ta bat ky", direction="INCOME", use_rules_first=False)
    assert res["category_id"] == 13
    assert res["method"] == "fallback"


def test_compatible_with_existing_model_artifact():
    clf = VietnameseTransactionClassifier()
    assert clf.pipeline is not None
    res = clf.predict("MBVCB.112233.ck tien com trua van phong", direction="EXPENSE")
    assert res["category_id"] == 1
    assert res["confidence"] >= 0.5
