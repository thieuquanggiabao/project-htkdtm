import json
import os
from typing import List, Optional

import pdfplumber
from sqlalchemy import text

from api.dependencies import get_db_session
from ingestion.models import RawTransactionDTO
from .csv_parser import StatementTabularParser


class StatementPDFParser:
    """Trích xuất bảng giao dịch từ file sao kê PDF bằng pdfplumber."""

    @staticmethod
    def _header_indexes(headers: List[str]) -> dict:
        normalized = [value.lower().strip() for value in headers]

        def find_index(*terms):
            return next(
                (idx for idx, value in enumerate(normalized) if any(term in value for term in terms)),
                None,
            )

        return {
            "date": find_index("ngày giao dịch", "transaction date", "date", "ngày"),
            "debit": find_index("phát sinh nợ", "debit", "withdrawal", "nợ"),
            "credit": find_index("phát sinh có", "credit", "deposit", "có"),
            "amount": find_index("số tiền", "amount", "transaction amount"),
            "description": find_index("nội dung", "description", "details", "diễn giải", "narration"),
            "reference": find_index("số bút toán", "transaction no", "reference", "mã giao dịch"),
        }

    @staticmethod
    def _cell(cells: List[str], index: Optional[int]) -> str:
        return cells[index] if index is not None and index < len(cells) else ""

    def parse_file(self, file_path: str, bank_name: str = "VCB", save_to_staging: bool = True) -> List[RawTransactionDTO]:
        file_name = os.path.basename(file_path)
        results: List[RawTransactionDTO] = []
        staging_rows = []
        row_counter = 0

        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                for table in page.extract_tables() or []:
                    indexes = {}
                    for row in table:
                        if not row:
                            continue
                        cells = [str(cell).replace("\n", " ").strip() if cell else "" for cell in row]
                        row_text = " ".join(cells).lower()
                        if any(term in row_text for term in ("ngày giao dịch", "transaction date", "date")) and any(
                            term in row_text for term in ("nợ", "có", "debit", "credit", "số tiền", "amount")
                        ):
                            indexes = self._header_indexes(cells)
                            continue

                        date_idx = indexes.get("date")
                        tx_time = StatementTabularParser._parse_vn_datetime(
                            self._cell(cells, date_idx) if date_idx is not None else (cells[0] if cells else "")
                        )
                        if tx_time is None:
                            continue

                        debit_idx = indexes.get("debit")
                        credit_idx = indexes.get("credit")
                        amount_idx = indexes.get("amount")
                        if not indexes and len(cells) >= 5:
                            debit_idx, credit_idx = 2, 3
                        debit = StatementTabularParser._parse_money(self._cell(cells, debit_idx))
                        credit = StatementTabularParser._parse_money(self._cell(cells, credit_idx))

                        if credit > 0:
                            amount, direction = credit, "INCOME"
                        elif debit > 0:
                            amount, direction = -debit, "EXPENSE"
                        else:
                            if amount_idx is None:
                                amount_idx = 2 if len(cells) >= 4 else 1
                            amount = StatementTabularParser._parse_money(self._cell(cells, amount_idx))
                            if amount == 0:
                                continue
                            direction = "INCOME" if amount > 0 else "EXPENSE"

                        ref_idx = indexes.get("reference")
                        raw_ref = self._cell(cells, ref_idx) if ref_idx is not None else (
                            cells[1] if len(cells) >= 4 else ""
                        )
                        reference_code = raw_ref.strip() or None
                        desc_idx = indexes.get("description")
                        raw_desc = self._cell(cells, desc_idx).strip() if desc_idx is not None else cells[-1]
                        raw_desc = raw_desc or "Giao dịch từ sao kê PDF"

                        row_counter += 1
                        dto = RawTransactionDTO(
                            bank_name=bank_name,
                            transaction_time=tx_time,
                            amount=amount,
                            direction=direction,
                            raw_description=raw_desc,
                            reference_code=reference_code,
                            source_type="PDF",
                            raw_metadata={"file_name": file_name, "row_number": row_counter},
                        )
                        results.append(dto)

                        if save_to_staging:
                            staging_rows.append(
                                {
                                    "file_name": file_name,
                                    "file_type": "PDF",
                                    "bank_name": bank_name,
                                    "row_number": row_counter,
                                    "raw_payload": json.dumps({"cells": cells}, ensure_ascii=False),
                                    "parsed_status": "PARSED",
                                }
                            )

        if save_to_staging and staging_rows:
            with get_db_session() as db:
                for stg in staging_rows:
                    db.execute(
                        text("""
                            INSERT INTO stg_raw_statements (file_name, file_type, bank_name, row_number, raw_payload, parsed_status)
                            VALUES (:file_name, :file_type, :bank_name, :row_number, CAST(:raw_payload AS JSONB), :parsed_status)
                        """),
                        stg,
                    )

        return results
