from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional

import pandas as pd
from sqlalchemy import text

from .mysql_client import get_mysql_engine, read_sql_df

VALID_STATUSES = ["Đang áp dụng", "Ngừng áp dụng"]


class DiseaseCatalogError(ValueError):
    pass


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _validate_icd10(value: str) -> str:
    icd = _clean(value).upper()
    if not icd:
        raise DiseaseCatalogError("Vui lòng nhập mã ICD10.")
    if not re.fullmatch(r"[A-Z][0-9][0-9A-Z](?:\.[0-9A-Z]{1,4})?", icd):
        raise DiseaseCatalogError("Mã ICD10 không đúng định dạng cơ bản, ví dụ I10, J06.9, E11.")
    return icd


def _validate_payload(payload: Mapping[str, Any], *, require_code: bool = False) -> Dict[str, str]:
    ma_benh = _clean(payload.get("ma_benh"))
    if require_code and not ma_benh:
        raise DiseaseCatalogError("Thiếu mã bệnh cần cập nhật.")
    ma_icd10 = _validate_icd10(_clean(payload.get("ma_icd10")))
    ten_benh = _clean(payload.get("ten_benh"))
    nhom_benh = _clean(payload.get("nhom_benh"))
    mo_ta = _clean(payload.get("mo_ta"))
    trang_thai = _clean(payload.get("trang_thai")) or VALID_STATUSES[0]
    if not ten_benh:
        raise DiseaseCatalogError("Vui lòng nhập tên bệnh.")
    if not nhom_benh:
        raise DiseaseCatalogError("Vui lòng nhập nhóm bệnh.")
    if trang_thai not in VALID_STATUSES:
        raise DiseaseCatalogError("Trạng thái danh mục bệnh không hợp lệ.")
    return {
        "ma_benh": ma_benh,
        "ma_icd10": ma_icd10,
        "ten_benh": ten_benh,
        "nhom_benh": nhom_benh,
        "mo_ta": mo_ta,
        "trang_thai": trang_thai,
    }


def list_diseases(keyword: str = "", group: str = "", status: str = "", limit: int = 500) -> pd.DataFrame:
    clauses: List[str] = []
    params: Dict[str, Any] = {"limit": max(1, min(int(limit or 500), 1000))}
    kw = _clean(keyword)
    if kw:
        clauses.append("(ma_benh LIKE :kw OR ma_icd10 LIKE :kw OR ten_benh LIKE :kw OR nhom_benh LIKE :kw OR mo_ta LIKE :kw)")
        params["kw"] = f"%{kw}%"
    group_value = _clean(group)
    if group_value:
        clauses.append("nhom_benh = :group")
        params["group"] = group_value
    status_value = _clean(status)
    if status_value:
        clauses.append("trang_thai = :status")
        params["status"] = status_value
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    sql = (
        "SELECT ma_benh, ma_icd10, ten_benh, nhom_benh, mo_ta, trang_thai "
        f"FROM danh_muc_benh{where} "
        "ORDER BY nhom_benh, ma_icd10 LIMIT :limit"
    )
    return read_sql_df(sql, params)


def list_disease_groups() -> List[str]:
    df = read_sql_df("SELECT DISTINCT nhom_benh FROM danh_muc_benh ORDER BY nhom_benh")
    return [str(v) for v in df.get("nhom_benh", pd.Series(dtype=str)).dropna().tolist()]


def _next_disease_code() -> str:
    engine = get_mysql_engine()
    with engine.connect() as conn:
        raw = conn.execute(text("SELECT MAX(CAST(SUBSTRING(ma_benh, 5) AS UNSIGNED)) FROM danh_muc_benh WHERE ma_benh REGEXP '^BENH[0-9]+$'"))
        next_num = int(raw.scalar() or 0) + 1
    return f"BENH{next_num:03d}"


def create_disease(payload: Mapping[str, Any]) -> str:
    data = _validate_payload(payload)
    data["ma_benh"] = data["ma_benh"] or _next_disease_code()
    engine = get_mysql_engine()
    try:
        with engine.begin() as conn:
            exists = conn.execute(
                text("SELECT COUNT(*) FROM danh_muc_benh WHERE ma_benh = :ma_benh OR ma_icd10 = :ma_icd10"),
                data,
            ).scalar()
            if exists:
                raise DiseaseCatalogError("Mã bệnh hoặc mã ICD10 đã tồn tại trong danh mục.")
            conn.execute(
                text(
                    "INSERT INTO danh_muc_benh (ma_benh, ma_icd10, ten_benh, nhom_benh, mo_ta, trang_thai) "
                    "VALUES (:ma_benh, :ma_icd10, :ten_benh, :nhom_benh, :mo_ta, :trang_thai)"
                ),
                data,
            )
    except DiseaseCatalogError:
        raise
    except Exception as exc:
        raise DiseaseCatalogError(f"Không tạo được danh mục bệnh: {exc}") from exc
    return data["ma_benh"]


def update_disease(ma_benh: str, payload: Mapping[str, Any]) -> None:
    data = _validate_payload({**dict(payload), "ma_benh": ma_benh}, require_code=True)
    engine = get_mysql_engine()
    try:
        with engine.begin() as conn:
            exists = conn.execute(text("SELECT COUNT(*) FROM danh_muc_benh WHERE ma_benh = :ma_benh"), data).scalar()
            if not exists:
                raise DiseaseCatalogError("Không tìm thấy mã bệnh cần cập nhật.")
            duplicate = conn.execute(
                text("SELECT COUNT(*) FROM danh_muc_benh WHERE ma_icd10 = :ma_icd10 AND ma_benh <> :ma_benh"),
                data,
            ).scalar()
            if duplicate:
                raise DiseaseCatalogError("Mã ICD10 đã được sử dụng cho bệnh khác.")
            conn.execute(
                text(
                    "UPDATE danh_muc_benh SET ma_icd10 = :ma_icd10, ten_benh = :ten_benh, "
                    "nhom_benh = :nhom_benh, mo_ta = :mo_ta, trang_thai = :trang_thai "
                    "WHERE ma_benh = :ma_benh"
                ),
                data,
            )
    except DiseaseCatalogError:
        raise
    except Exception as exc:
        raise DiseaseCatalogError(f"Không cập nhật được danh mục bệnh: {exc}") from exc
