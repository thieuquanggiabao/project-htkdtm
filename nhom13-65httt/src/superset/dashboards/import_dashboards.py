# pyright: reportMissingImports=false
"""
Script import trực tiếp các tệp cấu hình Dashboard & Charts YAML chuẩn hóa
vào Apache Superset (Idempotent - giải quyết Dataset theo tên thay vì ID cứng).

Tác giả : Nguyễn Thị Khanh (MSV: 2351160531 - Nhóm 13 - 65HTTT)
Đề tài  : Hệ thống Quản lý Tài chính Cá nhân Thông minh tích hợp thu thập
          dữ liệu tự động, AI phân loại và dự báo, trực quan hóa Superset.

Cách sử dụng bên trong container Apache Superset:
    docker exec htkdtm_superset python /app/finance_bi/dashboards/import_dashboards.py
    docker exec htkdtm_superset python /app/finance_bi/dashboards/import_dashboards.py --dry-run
    docker exec htkdtm_superset python /app/finance_bi/dashboards/import_dashboards.py --slug cashflow-overview
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Optional

DASHBOARD_DIR = Path(__file__).resolve().parent
YAML_FILES: tuple[str, ...] = (
    "01_cashflow_overview.yaml",
    "02_spending_behavior.yaml",
    "03_ai_forecast_anomalies.yaml",
)


def load_yaml_file(path: Path) -> dict[str, Any]:
    try:
        yaml_mod = importlib.import_module("yaml")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Thiếu thư viện PyYAML (`yaml`). Hãy chạy script này bên trong "
            "container `htkdtm_superset` nơi PyYAML đã được cài sẵn."
        ) from exc
    data = yaml_mod.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Tệp cấu hình dashboard không hợp lệ: {path.name}")
    return data


def build_position_json(
    dashboard_title: str,
    layout_rows: list[dict[str, Any]],
    slices_by_uuid: dict[str, Any],
) -> dict[str, Any]:
    """Chuyển cấu trúc layout lưới 12 cột trong YAML thành position_json chuẩn Superset v2."""
    pos: dict[str, Any] = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
        "GRID_ID": {
            "type": "GRID",
            "id": "GRID_ID",
            "children": [],
            "parents": ["ROOT_ID"],
        },
        "HEADER_ID": {
            "id": "HEADER_ID",
            "type": "HEADER",
            "meta": {"text": dashboard_title},
        },
    }

    for r_idx, row_cfg in enumerate(layout_rows):
        row_id = f"ROW-row-{r_idx}"
        pos["GRID_ID"]["children"].append(row_id)
        pos[row_id] = {
            "type": "ROW",
            "id": row_id,
            "children": [],
            "parents": ["ROOT_ID", "GRID_ID"],
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        }
        for c_idx, item in enumerate(row_cfg.get("charts", [])):
            chart_uuid = item["chart_uuid"]
            slc = slices_by_uuid[chart_uuid]
            chart_key = f"CHART-c-{r_idx}-{c_idx}-{slc.id}"
            pos[row_id]["children"].append(chart_key)
            pos[chart_key] = {
                "type": "CHART",
                "id": chart_key,
                "children": [],
                "parents": ["ROOT_ID", "GRID_ID", row_id],
                "meta": {
                    "width": int(item.get("width", 12)),
                    "height": int(item.get("height", 48)),
                    "chartId": slc.id,
                    "sliceName": slc.slice_name,
                    "uuid": str(slc.uuid) if slc.uuid else chart_uuid,
                },
            }
    return pos


def build_native_filters(
    filter_specs: list[dict[str, Any]],
    datasets_by_name: dict[str, Any],
) -> list[dict[str, Any]]:
    """Ánh xạ `dataset_name` trong YAML sang `datasetId` thực tế của Superset."""
    resolved: list[dict[str, Any]] = []
    for f_spec in filter_specs:
        targets = []
        for tgt in f_spec.get("targets", []):
            ds = datasets_by_name.get(tgt["dataset_name"])
            if ds is None:
                continue
            target_obj: dict[str, Any] = {"datasetId": ds.id}
            if tgt.get("column"):
                target_obj["column"] = {"name": tgt["column"]}
            targets.append(target_obj)
        if not targets:
            continue
        resolved.append(
            {
                "id": f_spec["id"],
                "name": f_spec["name"],
                "filterType": f_spec["filterType"],
                "targets": targets,
                "defaultDataMask": f_spec.get("defaultDataMask", {}),
                "controlValues": f_spec.get("controlValues", {}),
                "cascadeParentIds": [],
                "scope": {"rootPath": ["ROOT_ID"], "excluded": []},
                "type": "NATIVE_FILTER",
            }
        )
    return resolved


def import_dashboards(target_slug: Optional[str] = None, dry_run: bool = False) -> int:
    specs: list[dict[str, Any]] = []
    for filename in YAML_FILES:
        file_path = DASHBOARD_DIR / filename
        if not file_path.is_file():
            raise FileNotFoundError(f"Không tìm thấy tệp cấu hình dashboard: {file_path}")
        spec = load_yaml_file(file_path)
        if target_slug and spec.get("slug") != target_slug:
            continue
        specs.append(spec)

    if not specs:
        raise ValueError(f"Không tìm thấy dashboard nào khớp với slug '{target_slug}'.")

    if dry_run:
        print("[DRY-RUN] Xác thực cấu trúc các tệp cấu hình Dashboard YAML:")
        for spec in specs:
            charts = spec.get("charts", [])
            filters = spec.get("metadata", {}).get("native_filter_configuration", [])
            print(
                f"  [✓] {spec['dashboard_title']} (slug={spec['slug']}, "
                f"charts={len(charts)}, native_filters={len(filters)})"
            )
        return 0

    try:
        create_app = importlib.import_module("superset.app").create_app
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Không tìm thấy gói `superset` trong môi trường hiện tại. "
            "Vui lòng chạy lệnh bên trong container:\n"
            "  docker exec htkdtm_superset python /app/finance_bi/dashboards/import_dashboards.py"
        ) from exc

    app = create_app()
    with app.app_context():
        superset_ext = importlib.import_module("superset.extensions")
        db = superset_ext.db
        security_manager = superset_ext.security_manager
        Database = importlib.import_module("superset.models.core").Database
        SqlaTable = importlib.import_module("superset.connectors.sqla.models").SqlaTable
        Slice = importlib.import_module("superset.models.slice").Slice
        Dashboard = importlib.import_module("superset.models.dashboard").Dashboard

        admin_user = security_manager.find_user(
            username=os.getenv("SUPERSET_ADMIN_USERNAME", "admin")
        )
        owners = [admin_user] if admin_user else []

        for spec in specs:
            db_name = os.getenv(
                "SUPERSET_DW_DATABASE_NAME",
                spec.get("database_name", "Personal Finance DW (PostgreSQL)"),
            )
            database = db.session.query(Database).filter_by(database_name=db_name).first()
            if database is None:
                raise RuntimeError(
                    f"Chưa tìm thấy Database '{db_name}' trong Superset. "
                    "Hãy chạy /app/finance_bi/init_connection.py trước."
                )

            schema_name = spec.get("schema", "public")
            needed_datasets = {
                ch["dataset_name"] for ch in spec.get("charts", [])
            }
            for nf in spec.get("metadata", {}).get("native_filter_configuration", []):
                for tgt in nf.get("targets", []):
                    needed_datasets.add(tgt["dataset_name"])

            datasets_by_name: dict[str, Any] = {}
            for ds_name in sorted(needed_datasets):
                tbl = (
                    db.session.query(SqlaTable)
                    .filter_by(table_name=ds_name, database_id=database.id)
                    .first()
                )
                if tbl is None:
                    tbl = SqlaTable(
                        table_name=ds_name,
                        database_id=database.id,
                        schema=schema_name,
                        owners=owners,
                    )
                    db.session.add(tbl)
                    db.session.commit()
                tbl.fetch_metadata()
                db.session.commit()
                datasets_by_name[ds_name] = tbl

            slices_by_uuid: dict[str, Any] = {}
            dash_slices: list[Any] = []
            for ch in spec.get("charts", []):
                ds = datasets_by_name[ch["dataset_name"]]
                params = dict(ch.get("params", {}))
                params["datasource"] = f"{ds.id}__table"
                params["viz_type"] = ch["viz_type"]

                slc = (
                    db.session.query(Slice)
                    .filter_by(slice_name=ch["slice_name"], datasource_id=ds.id)
                    .first()
                )
                if slc is None:
                    slc = Slice(
                        slice_name=ch["slice_name"],
                        viz_type=ch["viz_type"],
                        datasource_id=ds.id,
                        datasource_type="table",
                        params=json.dumps(params, ensure_ascii=False),
                        owners=owners,
                    )
                    try:
                        slc.uuid = uuid.UUID(ch["uuid"])
                    except (ValueError, KeyError):
                        pass
                    db.session.add(slc)
                else:
                    slc.viz_type = ch["viz_type"]
                    slc.params = json.dumps(params, ensure_ascii=False)
                db.session.commit()
                slices_by_uuid[ch["uuid"]] = slc
                dash_slices.append(slc)

            pos_json = build_position_json(
                dashboard_title=spec["dashboard_title"],
                layout_rows=spec.get("layout", {}).get("rows", []),
                slices_by_uuid=slices_by_uuid,
            )
            meta_cfg = spec.get("metadata", {})
            native_filters = build_native_filters(
                meta_cfg.get("native_filter_configuration", []),
                datasets_by_name,
            )
            meta_json = {
                "cross_filters_enabled": bool(meta_cfg.get("cross_filters_enabled", True)),
                "color_scheme": meta_cfg.get("color_scheme", "supersetColors"),
                "refresh_frequency": int(meta_cfg.get("refresh_frequency", 0)),
                "timed_refresh_immune_slices": [],
                "expanded_slices": {},
                "shared_label_colors": {},
                "native_filter_configuration": native_filters,
            }

            dash = db.session.query(Dashboard).filter_by(slug=spec["slug"]).first()
            if dash is None:
                dash = Dashboard(
                    dashboard_title=spec["dashboard_title"],
                    slug=spec["slug"],
                    published=bool(spec.get("published", True)),
                    position_json=json.dumps(pos_json, ensure_ascii=False),
                    json_metadata=json.dumps(meta_json, ensure_ascii=False),
                    slices=dash_slices,
                    owners=owners,
                )
                db.session.add(dash)
            else:
                dash.dashboard_title = spec["dashboard_title"]
                dash.published = bool(spec.get("published", True))
                dash.position_json = json.dumps(pos_json, ensure_ascii=False)
                dash.json_metadata = json.dumps(meta_json, ensure_ascii=False)
                dash.slices = dash_slices
            db.session.commit()
            print(
                f"[✓] Đã import Dashboard: '{dash.dashboard_title}' "
                f"(slug={dash.slug}, charts={len(dash_slices)}, filters={len(native_filters)})"
            )

    print("\n[DONE] Hoàn tất import cấu hình Dashboards & Charts vào Apache Superset.")
    return 0


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Import cấu hình Dashboard & Charts YAML chuẩn hóa vào Apache Superset."
    )
    parser.add_argument(
        "--slug",
        default=None,
        help="Chỉ import một dashboard cụ thể theo slug (vd: cashflow-overview).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chỉ kiểm tra cấu trúc tệp YAML, không ghi vào metadata Superset.",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    try:
        args = parse_args()
        sys.exit(import_dashboards(target_slug=args.slug, dry_run=args.dry_run))
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
