import csv
import json
import logging
import os
import re
from datetime import datetime
from typing import List, Optional, Tuple
import pandas as pd
from sqlalchemy import text

from api.dependencies import get_db_session
from ingestion.models import RawTransactionDTO

logger = logging.getLogger(__name__)


class StatementTabularParser:
    """
    Bộ phân tích sao kê dạng bảng (Excel .xlsx / .xls và CSV).
    Hỗ trợ trực tiếp mẫu Sổ phụ chi tiết của MB Bank (SAO_KE_TAI_KHOAN_1.xlsx),
    cũng như các bảng sao kê chuẩn hóa (VCB, Techcombank, MoMo).
    """

    @staticmethod
    def _parse_money(val) -> float:
        if val is None or (isinstance(val, float) and pd.isna(val)):
            return 0.0
        s = str(val).strip()
        if not s or s == "-":
            return 0.0
        negative = s.startswith("(") and s.endswith(")")
        s_clean = re.sub(r"[^\d,.\-]", "", s)
        if s_clean.count("-") > 1 or ("-" in s_clean and not s_clean.startswith("-")):
            raise ValueError(f"Số tiền không hợp lệ: {s!r}")
        negative = negative or s_clean.startswith("-")
        s_clean = s_clean.lstrip("-")
        if not s_clean:
            raise ValueError(f"Số tiền không hợp lệ: {s!r}")

        if "," in s_clean and "." in s_clean:
            decimal_sep = "," if s_clean.rfind(",") > s_clean.rfind(".") else "."
            grouping_sep = "." if decimal_sep == "," else ","
            s_clean = s_clean.replace(grouping_sep, "").replace(decimal_sep, ".")
        elif "," in s_clean or "." in s_clean:
            separator = "," if "," in s_clean else "."
            parts = s_clean.split(separator)
            if len(parts) > 2 or len(parts[-1]) == 3:
                s_clean = "".join(parts)
            else:
                s_clean = ".".join(parts)
        try:
            amount = float(s_clean)
            return -amount if negative else amount
        except ValueError as exc:
            raise ValueError(f"Số tiền không hợp lệ: {s!r}") from exc

    @staticmethod
    def _parse_vn_datetime(val) -> Optional[datetime]:
        if isinstance(val, datetime):
            return val
        s = str(val).strip()
        for fmt in (
            "%d/%m/%Y %H:%M:%S",
            "%d/%m/%Y %H:%M",
            "%d/%m/%Y",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d",
        ):
            try:
                return datetime.strptime(s, fmt)
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(s)
        except ValueError:
            return None

    @staticmethod
    def _detect_bank_and_header(df_raw: pd.DataFrame) -> Tuple[str, Optional[str], int]:
        """Tự động nhận diện ngân hàng, số tài khoản và dòng chứa tiêu đề cột trong file Excel/CSV."""
        bank_name = "MBBank"
        acc_mask = None
        header_idx = 0

        for idx, row in df_raw.head(30).iterrows():
            row_text = " ".join(str(x) for x in row.values if pd.notna(x))
            low = row_text.lower()

            if "quân đội" in low or "military commercial" in low or "mbbank" in low:
                bank_name = "MBBank"
            elif "vietcombank" in low or "ngoại thương" in low:
                bank_name = "VCB"
            elif "techcombank" in low or "kỹ thương" in low:
                bank_name = "Techcombank"
            elif "momo" in low:
                bank_name = "MoMo"

            acc_m = re.search(r"(?:Tài khoản|Account No)\s*[:/\-]*\s*(\d{6,20})", row_text, re.IGNORECASE)
            if acc_m:
                acc_mask = f"****{acc_m.group(1)[-4:]}"

            # Dòng tiêu đề chuẩn của bảng giao dịch
            has_date = any(term in low for term in ("ngày giao dịch", "transaction date", "date"))
            has_amount = any(
                term in low
                for term in ("phát sinh nợ", "phát sinh có", "debit", "credit", "số tiền", "amount")
            )
            if has_date and has_amount:
                header_idx = int(idx)
                break

        return bank_name, acc_mask, header_idx

    def parse_file(self, file_path: str, save_to_staging: bool = True) -> List[RawTransactionDTO]:
        ext = os.path.splitext(file_path)[1].lower()
        file_name = os.path.basename(file_path)

        if ext in (".xlsx", ".xls"):
            df_raw = pd.read_excel(file_path, header=None, dtype=str)
        elif ext == ".csv":
            df_raw = None
            last_error = None
            for encoding in ("utf-8-sig", "cp1258", "latin1"):
                try:
                    with open(file_path, "r", encoding=encoding) as csv_file:
                        sample = csv_file.read(8192)
                    try:
                        delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
                    except csv.Error:
                        sample_lines = sample.splitlines()
                        candidate_line = max(
                            sample_lines,
                            key=lambda line: sum(line.count(separator) for separator in ",;\t|"),
                            default="",
                        )
                        delimiter = max(",;\t|", key=candidate_line.count)
                        if candidate_line.count(delimiter) == 0:
                            raise
                    with open(file_path, "r", encoding=encoding, newline="") as csv_file:
                        df_raw = pd.DataFrame(csv.reader(csv_file, delimiter=delimiter))
                    break
                except (UnicodeDecodeError, csv.Error) as exc:
                    last_error = exc
            if df_raw is None:
                if last_error:
                    raise last_error
                raise ValueError("Không thể đọc nội dung CSV.")
        else:
            raise ValueError(f"Định dạng file không được hỗ trợ: {ext}")

        if df_raw.empty:
            raise ValueError("File sao kê không có dữ liệu.")

        bank_name, acc_mask, header_idx = self._detect_bank_and_header(df_raw)

        # Đặt dòng header chuẩn và đọc dữ liệu từ phía dưới
        headers = [str(c).strip() if pd.notna(c) else f"col_{i}" for i, c in enumerate(df_raw.iloc[header_idx])]
        df = df_raw.iloc[header_idx + 1 :].copy()
        df.columns = headers
        df = df.reset_index(drop=True)

        # Bỏ qua dòng phụ đề tiếng Anh nếu có (VD: dòng ngay dưới header có chữ 'Transaction date')
        if not df.empty and str(df.iloc[0, 0]).strip().lower() in ("transaction date", "date"):
            df = df.iloc[1:].reset_index(drop=True)

        results: List[RawTransactionDTO] = []
        staging_rows = []

        # Xác định tên cột linh hoạt theo nhiều ngân hàng
        col_map = {c.lower(): c for c in df.columns}

        def find_column(*names):
            return next((col_map[name] for name in names if name in col_map), None)

        date_col = find_column("ngày giao dịch", "transaction date", "date", "ngày")
        ref_col = find_column(
            "số bút toán", "transaction no", "reference_code", "transaction id", "reference", "mã giao dịch"
        )
        debit_col = find_column("phát sinh nợ", "debit", "debit amount", "withdrawal", "withdrawals")
        credit_col = find_column("phát sinh có", "credit", "credit amount", "deposit", "deposits")
        amount_col = find_column("số tiền", "amount", "transaction amount")
        direction_col = find_column(
            "loại giao dịch", "transaction type", "type", "dr/cr", "debit/credit", "direction"
        )
        desc_col = find_column(
            "nội dung",
            "details",
            "description",
            "raw_description",
            "transaction details",
            "narration",
        )
        counterparty_col = find_column("đơn vị thụ hưởng/ đơn vị chuyển", "beneficiary/applicant")
        counterparty_acc_col = find_column("tài khoản", "account")
        counterparty_bank_col = find_column("ngân hàng đối tác", "remitter bank")

        for idx, row in df.iterrows():
            raw_date = row.get(date_col) if date_col else None
            if pd.isna(raw_date) or not str(raw_date).strip():
                continue

            # Bỏ qua dòng tổng kết cuối bảng sao kê nếu có
            date_str = str(raw_date).strip()
            if any(k in date_str.lower() for k in ["tổng", "total", "số dư cuối", "ending balance", "ghi chú"]):
                continue

            clean_payload = {str(k): (None if pd.isna(v) else str(v)) for k, v in row.to_dict().items()}
            try:
                debit = self._parse_money(row.get(debit_col)) if debit_col else 0.0
                credit = self._parse_money(row.get(credit_col)) if credit_col else 0.0
                single_amt = self._parse_money(row.get(amount_col)) if amount_col else 0.0
            except ValueError as exc:
                logger.warning(
                    "Bỏ qua dòng %s trong sao kê %s: %s",
                    int(idx) + 1,
                    file_name,
                    exc,
                )
                if save_to_staging:
                    staging_rows.append(
                        {
                            "file_name": file_name,
                            "file_type": "EXCEL" if ext in (".xlsx", ".xls") else "CSV",
                            "bank_name": bank_name,
                            "row_number": int(idx) + 1,
                            "raw_payload": json.dumps(clean_payload, ensure_ascii=False),
                            "parsed_status": "FAILED",
                            "error_message": str(exc),
                        }
                    )
                continue

            if not debit_col and not credit_col and single_amt != 0 and direction_col:
                transaction_type = str(row.get(direction_col)).strip().lower()
                if any(term in transaction_type for term in ("debit", "withdraw", "expense", "nợ", "dr")):
                    single_amt = -abs(single_amt)
                elif any(term in transaction_type for term in ("credit", "deposit", "income", "có", "cr")):
                    single_amt = abs(single_amt)

            if credit > 0:
                amount = credit
                direction = "INCOME"
            elif debit > 0:
                amount = -debit
                direction = "EXPENSE"
            elif single_amt != 0:
                amount = single_amt
                direction = "INCOME" if amount > 0 else "EXPENSE"
            else:
                continue

            tx_time = self._parse_vn_datetime(date_str)
            if tx_time is None:
                continue
            ref_code = str(row.get(ref_col)).strip() if ref_col and pd.notna(row.get(ref_col)) else None
            raw_desc = str(row.get(desc_col)).strip() if desc_col and pd.notna(row.get(desc_col)) else "Giao dịch sao kê"
            counterparty = str(row.get(counterparty_col)).strip() if counterparty_col and pd.notna(row.get(counterparty_col)) else None

            raw_cp_acc = (
                str(row.get(counterparty_acc_col)).strip()
                if counterparty_acc_col and pd.notna(row.get(counterparty_acc_col))
                else ""
            )
            cp_acc_mask = f"****{raw_cp_acc[-4:]}" if len(raw_cp_acc) >= 4 else (raw_cp_acc or None)
            cp_bank = str(row.get(counterparty_bank_col)).strip() if counterparty_bank_col and pd.notna(row.get(counterparty_bank_col)) else None

            dto = RawTransactionDTO(
                bank_name=bank_name,
                account_number_mask=acc_mask,
                transaction_time=tx_time,
                amount=amount,
                direction=direction,
                raw_description=raw_desc,
                counterparty_name=counterparty,
                counterparty_account_mask=cp_acc_mask,
                counterparty_bank=cp_bank,
                reference_code=ref_code,
                source_type="CSV",
                raw_metadata={"file_name": file_name, "row_number": int(idx) + 1},
            )
            results.append(dto)

            if save_to_staging:
                staging_rows.append(
                    {
                        "file_name": file_name,
                        "file_type": "EXCEL" if ext in (".xlsx", ".xls") else "CSV",
                        "bank_name": bank_name,
                        "row_number": int(idx) + 1,
                        "raw_payload": json.dumps(clean_payload, ensure_ascii=False),
                        "parsed_status": "PARSED",
                        "error_message": None,
                    }
                )

        if save_to_staging and staging_rows:
            with get_db_session() as db:
                for stg in staging_rows:
                    db.execute(
                        text("""
                            INSERT INTO stg_raw_statements (
                                file_name, file_type, bank_name, row_number, raw_payload, parsed_status, error_message
                            ) VALUES (
                                :file_name, :file_type, :bank_name, :row_number,
                                CAST(:raw_payload AS JSONB), :parsed_status, :error_message
                            )
                        """),
                        stg,
                    )

        return results
