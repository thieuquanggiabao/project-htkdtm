import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from etl_pipeline.data_quality import DataQualityChecker


@pytest.mark.parametrize(
    ("source_type", "direction"),
    [(None, "INCOME"), ("EMAIL", None)],
)
def test_data_quality_flags_missing_source_or_direction(source_type, direction):
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE dim_date (date_id INTEGER PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE dim_category (category_id INTEGER PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE dim_account (account_id INTEGER PRIMARY KEY)"))
        connection.execute(text("INSERT INTO dim_date VALUES (20261216)"))
        connection.execute(text("INSERT INTO dim_category VALUES (1)"))
        connection.execute(text("INSERT INTO dim_account VALUES (1)"))
        connection.execute(
            text("""
                CREATE TABLE fact_transactions (
                    date_id INTEGER,
                    category_id INTEGER,
                    account_id INTEGER,
                    amount REAL,
                    direction TEXT,
                    source_type TEXT,
                    raw_description TEXT,
                    reference_code TEXT
                )
            """)
        )
        connection.execute(
            text("""
                INSERT INTO fact_transactions (
                    date_id, category_id, account_id, amount, direction,
                    source_type, raw_description, reference_code
                ) VALUES (20261216, 1, 1, 100, :direction, :source_type, 'income', 'ref-1')
            """),
            {"direction": direction, "source_type": source_type},
        )

    with Session(engine) as db:
        report = DataQualityChecker.run_all_checks(db)

    source_check = report["checks"][4]
    assert source_check["failed_rows"] == 1
    assert source_check["passed"] is False


def test_data_quality_counts_all_rows_with_duplicate_reference_codes():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE dim_date (date_id INTEGER PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE dim_category (category_id INTEGER PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE dim_account (account_id INTEGER PRIMARY KEY)"))
        connection.execute(text("INSERT INTO dim_date VALUES (20261216)"))
        connection.execute(text("INSERT INTO dim_category VALUES (1)"))
        connection.execute(text("INSERT INTO dim_account VALUES (1)"))
        connection.execute(
            text("""
                CREATE TABLE fact_transactions (
                    date_id INTEGER,
                    category_id INTEGER,
                    account_id INTEGER,
                    amount REAL,
                    direction TEXT,
                    source_type TEXT,
                    raw_description TEXT,
                    reference_code TEXT
                )
            """)
        )
        connection.execute(
            text("""
                INSERT INTO fact_transactions (
                    date_id, category_id, account_id, amount, direction,
                    source_type, raw_description, reference_code
                ) VALUES (20261216, 1, 1, 100, 'INCOME', 'EMAIL', 'income', 'ref-1')
            """)
        )
        connection.execute(
            text("""
                INSERT INTO fact_transactions (
                    date_id, category_id, account_id, amount, direction,
                    source_type, raw_description, reference_code
                ) VALUES (20261216, 1, 1, 100, 'INCOME', 'EMAIL', 'income', 'ref-1')
            """)
        )
        connection.execute(
            text("""
                INSERT INTO fact_transactions (
                    date_id, category_id, account_id, amount, direction,
                    source_type, raw_description, reference_code
                ) VALUES (20261216, 1, 1, 100, 'INCOME', 'EMAIL', 'income', 'ref-1')
            """)
        )

    with Session(engine) as db:
        report = DataQualityChecker.run_all_checks(db)

    duplicate_check = report["checks"][3]
    assert duplicate_check["failed_rows"] == 3
    assert duplicate_check["passed"] is False
