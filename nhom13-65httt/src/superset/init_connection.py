# pyright: reportMissingImports=false
"""
Script khởi tạo và kiểm tra kết nối PostgreSQL Data Warehouse cho Apache Superset.

Tác giả: Nguyễn Thị Khanh (MSV: 2351160531 - Lớp: 65HTTT - Nhóm: nhom13-65httt)
Đề tài: Hệ thống Quản lý Tài chính Cá nhân Thông minh tích hợp thu thập dữ liệu
        tự động, AI phân loại và dự báo, trực quan hóa bằng Apache Superset.

Chức năng chính:
1. Xây dựng SQLAlchemy URI an toàn từ biến môi trường (không hardcode mật khẩu).
2. Kiểm tra kết nối tới PostgreSQL qua mạng nội bộ Docker (`postgres_db:5432`).
3. Xác minh cấu trúc Star Schema (5 bảng cốt lõi + bảng hỗ trợ) và tầng ngữ nghĩa
   (8 Semantic Views từ `04_semantic_views.sql` + 4 BI Views từ `metrics.sql`),
   bao gồm kiểm tra cột `user_id` phục vụ Row-Level Security (RLS).
4. Tạo mới hoặc cập nhật (idempotent) kết nối Database trong Apache Superset
   (trực tiếp qua Superset App Context bên trong container hoặc qua REST API).

Ví dụ sử dụng:
- Chạy bên trong container Apache Superset:
    docker exec htkdtm_superset python /app/finance_bi/init_connection.py
- Chạy đồng thời áp dụng `metrics.sql` và đồng bộ 12 Semantic Datasets:
    docker exec htkdtm_superset python /app/finance_bi/init_connection.py --apply-metrics-sql --sync-datasets
- Chỉ kiểm tra kết nối PostgreSQL & Star Schema (không ghi metadata Superset):
    docker exec htkdtm_superset python /app/finance_bi/init_connection.py --check-only
- Đăng ký & kiểm thử kết nối qua Superset REST API từ bên ngoài:
    python nhom13-65httt/src/superset/init_connection.py --via-api
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import SQLAlchemyError

DEFAULT_DATABASE_NAME = "Personal Finance DW (PostgreSQL)"
DEFAULT_SCHEMA = "public"

STAR_SCHEMA_TABLES: tuple[str, ...] = (
    "dim_date",
    "dim_category",
    "dim_account",
    "dim_merchant",
    "fact_transactions",
)

SUPPORTING_TABLES: tuple[str, ...] = (
    "users",
    "ai_spending_forecast",
    "log_dedup",
)

CORE_SEMANTIC_VIEWS: tuple[tuple[str, Optional[str]], ...] = (
    ("vw_clean_transactions", "full_date"),
    ("vw_monthly_savings_rate", "report_month"),
    ("vw_category_budget_monitoring", "report_month"),
    ("vw_spending_heatmap", None),
    ("vw_anomaly_feed", "full_date"),
    ("vw_cashflow_sankey", None),
    ("vw_ai_forecast_combined", "record_date"),
    ("vw_burn_rate_gauge", "report_month"),
)

EXTENDED_BI_VIEWS: tuple[tuple[str, Optional[str]], ...] = (
    ("vw_bi_cashflow_daily", "full_date"),
    ("vw_bi_category_spending", "report_month"),
    ("vw_bi_forecast_variance", "record_date"),
    ("vw_bi_anomaly_rate", "full_date"),
)

ALL_SEMANTIC_VIEWS: tuple[tuple[str, Optional[str]], ...] = (
    CORE_SEMANTIC_VIEWS + EXTENDED_BI_VIEWS
)


@dataclass(frozen=True)
class ConnectionSettings:
    """Thông số kết nối PostgreSQL DW đọc hoàn toàn từ biến môi trường."""

    database_name: str
    sqlalchemy_uri: str
    masked_uri: str
    schema: str = DEFAULT_SCHEMA


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(
            f"Thiếu biến môi trường bắt buộc '{name}'. "
            "Vui lòng tạo tệp .env từ .env.example và nạp biến môi trường trước khi chạy."
        )
    return value


def build_connection_settings() -> ConnectionSettings:
    """
    Xây dựng SQLAlchemy URI chuẩn cho PostgreSQL (`postgresql+psycopg2`).
    Ưu tiên `SUPERSET_DW_SQLALCHEMY_URI` nếu được khai báo tường minh;
    ngược lại tự ghép an toàn bằng `sqlalchemy.engine.URL.create` để mã hóa
    đúng các ký tự đặc biệt trong mật khẩu.
    """
    database_name = (
        os.getenv("SUPERSET_DW_DATABASE_NAME", DEFAULT_DATABASE_NAME).strip()
        or DEFAULT_DATABASE_NAME
    )
    explicit_uri = os.getenv("SUPERSET_DW_SQLALCHEMY_URI", "").strip()

    if explicit_uri:
        parsed = make_url(explicit_uri)
        return ConnectionSettings(
            database_name=database_name,
            sqlalchemy_uri=parsed.render_as_string(hide_password=False),
            masked_uri=parsed.render_as_string(hide_password=True),
        )

    pg_user = _require_env("POSTGRES_USER")
    pg_password = _require_env("POSTGRES_PASSWORD")
    pg_db = _require_env("POSTGRES_DB")
    pg_host = os.getenv("POSTGRES_HOST", "postgres_db").strip() or "postgres_db"
    pg_port_raw = (
        os.getenv("POSTGRES_INTERNAL_PORT")
        or os.getenv("POSTGRES_PORT")
        or "5432"
    ).strip()

    try:
        pg_port = int(pg_port_raw)
    except ValueError as exc:
        raise ValueError(f"Cổng PostgreSQL không hợp lệ: '{pg_port_raw}'") from exc

    url_obj = URL.create(
        drivername="postgresql+psycopg2",
        username=pg_user,
        password=pg_password,
        host=pg_host,
        port=pg_port,
        database=pg_db,
    )
    return ConnectionSettings(
        database_name=database_name,
        sqlalchemy_uri=url_obj.render_as_string(hide_password=False),
        masked_uri=url_obj.render_as_string(hide_password=True),
    )


def verify_postgres_and_schema(
    settings: ConnectionSettings,
    apply_metrics_sql: bool = False,
    retries: int = 10,
    retry_delay: float = 2.0,
) -> dict[str, list[str]]:
    """
    Kiểm tra kết nối PostgreSQL, tùy chọn áp dụng `metrics.sql`,
    và xác minh sự tồn tại của các bảng Star Schema + Semantic Views.
    """
    engine = create_engine(settings.sqlalchemy_uri, pool_pre_ping=True)
    last_error: Optional[Exception] = None

    try:
        for attempt in range(1, max(retries, 1) + 1):
            try:
                with engine.connect() as conn:
                    row = conn.execute(
                        text(
                            "SELECT version(), current_database(), current_user, current_schema()"
                        )
                    ).one()
                print(f"[✓] Kết nối PostgreSQL thành công: {settings.masked_uri}")
                print(f"    - Database : {row[1]} (user={row[2]}, schema={row[3]})")
                print(f"    - Version  : {row[0].splitlines()[0]}")
                last_error = None
                break
            except SQLAlchemyError as exc:
                last_error = exc
                if attempt < retries:
                    print(
                        f"[!] Lần thử {attempt}/{retries} chưa kết nối được PostgreSQL "
                        f"({exc.__class__.__name__}). Thử lại sau {retry_delay:.1f}s..."
                    )
                    time.sleep(retry_delay)

        if last_error is not None:
            raise RuntimeError(
                f"Không thể kết nối tới PostgreSQL sau {retries} lần thử ({settings.masked_uri}): {last_error}"
            ) from last_error

        if apply_metrics_sql:
            metrics_path = Path(__file__).resolve().parent / "metrics.sql"
            if metrics_path.is_file():
                sql_script = metrics_path.read_text(encoding="utf-8")
                with engine.begin() as conn:
                    conn.exec_driver_sql(sql_script)
                print(f"[✓] Đã thực thi tầng ngữ nghĩa bổ sung: {metrics_path.name}")
            else:
                print(f"[!] Không tìm thấy tệp {metrics_path}, bỏ qua --apply-metrics-sql.")

        with engine.connect() as conn:
            existing_tables = {
                r[0]
                for r in conn.execute(
                    text(
                        """
                        SELECT table_name
                        FROM information_schema.tables
                        WHERE table_schema = :schema AND table_type = 'BASE TABLE'
                        """
                    ),
                    {"schema": settings.schema},
                )
            }
            existing_views = {
                r[0]
                for r in conn.execute(
                    text(
                        """
                        SELECT table_name
                        FROM information_schema.views
                        WHERE table_schema = :schema
                        """
                    ),
                    {"schema": settings.schema},
                )
            }

            print("\n[*] Kiểm tra các bảng Star Schema & bảng hỗ trợ:")
            missing_star_tables: list[str] = []
            for table_name in STAR_SCHEMA_TABLES + SUPPORTING_TABLES:
                if table_name in existing_tables:
                    count_val = conn.execute(
                        text(f'SELECT COUNT(*) FROM "{settings.schema}"."{table_name}"')
                    ).scalar_one()
                    tag = "Star Schema" if table_name in STAR_SCHEMA_TABLES else "Hỗ trợ"
                    print(f"    [✓] {table_name:<24} ({tag:<11}) -> {count_val:>6} bản ghi")
                else:
                    print(f"    [✗] {table_name:<24} -> THIẾU BẢNG")
                    if table_name in STAR_SCHEMA_TABLES:
                        missing_star_tables.append(table_name)

            print("\n[*] Kiểm tra Semantic Views & cột user_id (phục vụ RLS):")
            available_views: list[str] = []
            missing_core_views: list[str] = []
            missing_rls_views: list[str] = []

            for view_name, _ in ALL_SEMANTIC_VIEWS:
                if view_name in existing_views:
                    available_views.append(view_name)
                    has_user_id = conn.execute(
                        text(
                            """
                            SELECT EXISTS (
                                SELECT 1
                                FROM information_schema.columns
                                WHERE table_schema = :schema
                                  AND table_name = :view_name
                                  AND column_name = 'user_id'
                            )
                            """
                        ),
                        {"schema": settings.schema, "view_name": view_name},
                    ).scalar_one()
                    rls_status = "RLS OK (có user_id)" if has_user_id else "CẢNH BÁO: thiếu user_id"
                    if not has_user_id:
                        missing_rls_views.append(view_name)
                    print(f"    [✓] {view_name:<32} -> {rls_status}")
                else:
                    is_core = any(v == view_name for v, _ in CORE_SEMANTIC_VIEWS)
                    note = "THIẾU VIEW CỐT LÕI" if is_core else "chưa chạy metrics.sql"
                    print(f"    [!] {view_name:<32} -> {note}")
                    if is_core:
                        missing_core_views.append(view_name)

        if missing_star_tables:
            raise RuntimeError(
                "Thiếu bảng Star Schema bắt buộc trong PostgreSQL: "
                + ", ".join(missing_star_tables)
                + ". Hãy chạy src/database/init_database.sql trước."
            )

        return {
            "available_views": available_views,
            "missing_core_views": missing_core_views,
            "missing_rls_views": missing_rls_views,
        }
    finally:
        engine.dispose()


def register_connection_in_superset_app(
    settings: ConnectionSettings,
    sync_datasets: bool = False,
    available_views: Optional[list[str]] = None,
) -> bool:
    """
    Khởi tạo/cập nhật kết nối Database trực tiếp trong metadata của Apache Superset
    (chạy bên trong container `htkdtm_superset`).
    Trả về False nếu môi trường hiện tại không cài gói `superset`.
    """
    try:
        create_app = importlib.import_module("superset.app").create_app
    except ModuleNotFoundError:
        return False

    app = create_app()
    with app.app_context():
        superset_ext = importlib.import_module("superset.extensions")
        db = superset_ext.db
        security_manager = superset_ext.security_manager
        Database = importlib.import_module("superset.models.core").Database
        SqlaTable = importlib.import_module("superset.connectors.sqla.models").SqlaTable

        database = (
            db.session.query(Database)
            .filter_by(database_name=settings.database_name)
            .first()
        )
        if database is None:
            database = Database(
                database_name=settings.database_name,
                sqlalchemy_uri=settings.sqlalchemy_uri,
                expose_in_sqllab=True,
                allow_ctas=True,
                allow_cvas=True,
                allow_dml=False,
                allow_file_upload=True,
            )
            db.session.add(database)
            db.session.commit()
            print(
                f"\n[+] Đã tạo mới kết nối Database trong Superset: "
                f"'{settings.database_name}' (id={database.id})"
            )
        else:
            database.sqlalchemy_uri = settings.sqlalchemy_uri
            database.expose_in_sqllab = True
            database.allow_ctas = True
            database.allow_cvas = True
            database.allow_dml = False
            database.allow_file_upload = True
            db.session.commit()
            print(
                f"\n[=] Đã cập nhật kết nối Database trong Superset: "
                f"'{settings.database_name}' (id={database.id})"
            )

        # Kiểm thử thực thi truy vấn qua chính Engine của Superset Database model
        with database.get_sqla_engine() as sqla_engine:
            with sqla_engine.connect() as conn:
                check_val = conn.execute(text("SELECT 1")).scalar_one()
        if check_val != 1:
            raise RuntimeError("Kiểm thử SELECT 1 qua Superset Database engine thất bại.")
        print("[✓] Kiểm thử kết nối qua Superset Database engine thành công (SELECT 1 = 1).")

        if sync_datasets:
            admin_username = os.getenv("SUPERSET_ADMIN_USERNAME", "admin")
            admin_user = security_manager.find_user(username=admin_username)
            owners = [admin_user] if admin_user else []
            allowed_set = set(available_views) if available_views is not None else None

            print("\n[*] Đồng bộ Semantic Datasets trong Superset:")
            for view_name, main_dttm in ALL_SEMANTIC_VIEWS:
                if allowed_set is not None and view_name not in allowed_set:
                    continue
                dataset = (
                    db.session.query(SqlaTable)
                    .filter_by(table_name=view_name, database_id=database.id)
                    .first()
                )
                if dataset is None:
                    dataset = SqlaTable(
                        table_name=view_name,
                        database_id=database.id,
                        schema=settings.schema,
                        owners=owners,
                    )
                    db.session.add(dataset)
                    db.session.commit()
                dataset.fetch_metadata()
                if main_dttm:
                    dataset.main_dttm_col = main_dttm
                db.session.commit()
                print(
                    f"    [✓] Dataset '{view_name}' "
                    f"(id={dataset.id}, columns={len(dataset.columns)}, main_dttm={main_dttm or 'N/A'})"
                )

    return True


def _http_json_request(
    url: str,
    method: str = "GET",
    payload: Optional[dict] = None,
    headers: Optional[dict[str, str]] = None,
    timeout: int = 15,
) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} khi gọi {method} {url}: {detail}") from exc


def register_connection_via_api(
    settings: ConnectionSettings,
    superset_url: Optional[str] = None,
) -> None:
    """
    Đăng ký/cập nhật và kiểm thử kết nối PostgreSQL thông qua Superset REST API.
    Phù hợp khi chạy script từ máy host hoặc dịch vụ ngoài container Superset.
    """
    base_url = (
        superset_url
        or os.getenv("SUPERSET_INTERNAL_URL")
        or os.getenv("SUPERSET_PUBLIC_URL")
        or "http://localhost:8088"
    ).rstrip("/")
    username = _require_env("SUPERSET_ADMIN_USERNAME")
    password = _require_env("SUPERSET_ADMIN_PASSWORD")

    login_resp = _http_json_request(
        f"{base_url}/api/v1/security/login",
        method="POST",
        payload={
            "username": username,
            "password": password,
            "provider": "db",
            "refresh": True,
        },
    )
    access_token = login_resp.get("access_token")
    if not access_token:
        raise RuntimeError("Không nhận được access_token từ Superset /api/v1/security/login.")

    auth_headers = {"Authorization": f"Bearer {access_token}"}

    # Lấy CSRF token nếu Superset bật CSRF
    try:
        csrf_resp = _http_json_request(
            f"{base_url}/api/v1/security/csrf_token/",
            method="GET",
            headers=auth_headers,
        )
        csrf_token = csrf_resp.get("result")
        if csrf_token:
            auth_headers["X-CSRFToken"] = csrf_token
    except RuntimeError:
        pass

    # Kiểm thử kết nối trước qua API test_connection
    _http_json_request(
        f"{base_url}/api/v1/database/test_connection/",
        method="POST",
        headers=auth_headers,
        payload={
            "database_name": settings.database_name,
            "sqlalchemy_uri": settings.sqlalchemy_uri,
        },
    )
    print(f"[✓] Superset API test_connection thành công tại {base_url}")

    # Tra cứu xem database đã tồn tại chưa
    query_param = urllib.parse.quote(
        json.dumps(
            {
                "filters": [
                    {
                        "col": "database_name",
                        "opr": "eq",
                        "value": settings.database_name,
                    }
                ]
            }
        )
    )
    existing_resp = _http_json_request(
        f"{base_url}/api/v1/database/?q={query_param}",
        method="GET",
        headers=auth_headers,
    )
    existing_ids = existing_resp.get("ids") or []

    db_payload = {
        "database_name": settings.database_name,
        "sqlalchemy_uri": settings.sqlalchemy_uri,
        "expose_in_sqllab": True,
        "allow_ctas": True,
        "allow_cvas": True,
        "allow_dml": False,
        "allow_file_upload": True,
    }

    if existing_ids:
        db_id = existing_ids[0]
        _http_json_request(
            f"{base_url}/api/v1/database/{db_id}",
            method="PUT",
            headers=auth_headers,
            payload=db_payload,
        )
        print(
            f"[=] Đã cập nhật kết nối Database qua Superset API: "
            f"'{settings.database_name}' (id={db_id})"
        )
    else:
        created = _http_json_request(
            f"{base_url}/api/v1/database/",
            method="POST",
            headers=auth_headers,
            payload=db_payload,
        )
        print(
            f"[+] Đã tạo mới kết nối Database qua Superset API: "
            f"'{settings.database_name}' (id={created.get('id')})"
        )


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Khởi tạo & kiểm tra kết nối PostgreSQL Data Warehouse cho Apache Superset "
            "(Nhóm 13 - 65HTTT)."
        )
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Chỉ kiểm tra kết nối PostgreSQL, Star Schema và Semantic Views; không ghi metadata Superset.",
    )
    parser.add_argument(
        "--apply-metrics-sql",
        action="store_true",
        help="Chạy tệp metrics.sql để tạo/cập nhật 4 BI Semantic Views trước khi kiểm tra.",
    )
    parser.add_argument(
        "--sync-datasets",
        action="store_true",
        help="Đồng bộ metadata các Semantic Views vào Superset (khi chạy trong container Superset).",
    )
    parser.add_argument(
        "--via-api",
        action="store_true",
        help="Đăng ký/cập nhật kết nối thông qua Superset REST API thay vì App Context nội bộ.",
    )
    parser.add_argument(
        "--superset-url",
        default=None,
        help="URL gốc của Apache Superset khi dùng --via-api (mặc định đọc SUPERSET_INTERNAL_URL / SUPERSET_PUBLIC_URL).",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=10,
        help="Số lần thử kết nối PostgreSQL tối đa khi DB đang khởi động (mặc định: 10).",
    )
    parser.add_argument(
        "--retry-delay",
        type=float,
        default=2.0,
        help="Thời gian chờ (giây) giữa các lần thử lại (mặc định: 2.0).",
    )
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    print("======================================================================")
    print("  KHỞI TẠO & KIỂM TRA KẾT NỐI POSTGRESQL <-> APACHE SUPERSET (NHÓM 13)")
    print("======================================================================")

    settings = build_connection_settings()
    schema_report = verify_postgres_and_schema(
        settings=settings,
        apply_metrics_sql=args.apply_metrics_sql,
        retries=args.retries,
        retry_delay=args.retry_delay,
    )

    if schema_report["missing_core_views"]:
        print(
            "\n[!] Cảnh báo: Thiếu các Semantic View cốt lõi: "
            + ", ".join(schema_report["missing_core_views"])
        )
    if schema_report["missing_rls_views"]:
        print(
            "[!] Cảnh báo: Các view sau chưa có cột user_id cho RLS: "
            + ", ".join(schema_report["missing_rls_views"])
        )

    if args.check_only:
        print("\n[DONE] Hoàn tất chế độ kiểm tra (--check-only).")
        return 0

    if args.via_api:
        register_connection_via_api(settings=settings, superset_url=args.superset_url)
    else:
        registered = register_connection_in_superset_app(
            settings=settings,
            sync_datasets=args.sync_datasets,
            available_views=schema_report["available_views"],
        )
        if not registered:
            print(
                "\n[!] Môi trường Python hiện tại chưa cài gói `apache-superset`.\n"
                "    -> Kết nối PostgreSQL & Star Schema đã được xác minh hợp lệ.\n"
                "    -> Để ghi cấu hình vào metadata Superset, hãy chạy:\n"
                "       docker exec htkdtm_superset python /app/finance_bi/init_connection.py\n"
                "       hoặc chạy kèm cờ --via-api với Superset đang hoạt động."
            )

    print("\n[DONE] Hoàn tất khởi tạo và kiểm tra kết nối PostgreSQL -> Apache Superset.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"\n[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
