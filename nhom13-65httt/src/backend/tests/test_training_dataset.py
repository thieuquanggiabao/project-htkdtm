"""
Unit tests cho AI-NLP-03: Kiểm tra dữ liệu huấn luyện danh mục giao dịch (đặc biệt ID 9 và ID 11),
tính nhất quán nhãn với seed database, không trùng lặp mâu thuẫn và huấn luyện tạm trong bộ nhớ.
"""

from collections import Counter, defaultdict

from ai_service.category_classifier.rule_based_matcher import (
    CATEGORY_NAMES,
    EXPENSE_CATEGORIES,
    INCOME_CATEGORIES,
    TRANSFER_CATEGORY,
)
from ai_service.category_classifier.train_classifier import (
    CURATED_VN_DATASET,
    build_training_dataset,
    train_and_evaluate_classifier,
)
from ai_service.category_classifier.vietnamese_text import preprocess_banking_text


def test_curated_dataset_covers_all_15_seed_categories_with_sufficient_samples():
    counts = Counter(cat_id for _, cat_id in CURATED_VN_DATASET)
    assert set(counts.keys()) == set(CATEGORY_NAMES.keys())
    assert counts[9] >= 15
    assert counts[11] >= 15
    assert all(cnt >= 15 for cnt in counts.values())


def test_all_training_labels_match_seed_and_direction_groups():
    valid_all = INCOME_CATEGORIES | EXPENSE_CATEGORIES | {TRANSFER_CATEGORY}
    for raw_text, cat_id in CURATED_VN_DATASET:
        assert isinstance(raw_text, str) and raw_text.strip()
        assert cat_id in CATEGORY_NAMES
        assert cat_id in valid_all


def test_no_duplicate_or_conflicting_preprocessed_samples():
    by_proc = defaultdict(set)
    proc_list = []
    for raw_text, cat_id in CURATED_VN_DATASET:
        proc = preprocess_banking_text(raw_text)
        assert proc, f"Mẫu bị rỗng sau tiền xử lý: {raw_text}"
        by_proc[proc].add(cat_id)
        proc_list.append(proc)

    conflicts = {k: v for k, v in by_proc.items() if len(v) > 1}
    assert conflicts == {}
    assert len(proc_list) == len(set(proc_list))


def test_build_training_dataset_without_db_includes_9_and_11():
    texts, labels = build_training_dataset(include_db=False)
    assert len(texts) == len(CURATED_VN_DATASET)
    assert 9 in set(labels)
    assert 11 in set(labels)


def test_in_memory_training_supports_all_15_classes_without_saving_artifact():
    report = train_and_evaluate_classifier(save_model=False, include_db=False)
    trained_ids = {item["category_id"] for item in report["class_labels"]}
    assert trained_ids == set(CATEGORY_NAMES.keys())
    assert 9 in trained_ids
    assert 11 in trained_ids
    assert report["metrics"]["curated_unseen_f1_weighted"] >= 0.85
