from __future__ import annotations

from typing import Any, Dict, Mapping, Optional, Tuple

import pandas as pd
from sqlalchemy import text

from .mysql_client import get_mysql_engine
from .validation_utils import validate_optional_gmail, validate_optional_phone


def _empty_profile() -> pd.DataFrame:
    return pd.DataFrame()


def profile_query_for_user(user_context: Mapping[str, Any]) -> Tuple[str, Dict[str, Any]] | None:
    """Trả về câu SELECT hồ sơ cơ bản theo vai trò đang đăng nhập."""

    role = str(user_context.get("role") or "").strip()
    if role == "patient" and user_context.get("ma_benh_nhan"):
        return (
            """
            SELECT ma_benh_nhan, ho_ten, gioi_tinh, ngay_sinh, so_dien_thoai, email,
                   so_cccd, dia_chi_chi_tiet, phuong_xa, tinh_thanh, nghe_nghiep,
                   nhom_mau, di_ung, tien_su_benh, ngay_tao_ho_so, trang_thai
            FROM benh_nhan
            WHERE ma_benh_nhan = :ma_benh_nhan
            LIMIT 1
            """,
            {"ma_benh_nhan": user_context.get("ma_benh_nhan")},
        )
    if role == "doctor" and user_context.get("ma_bac_si"):
        return (
            """
            SELECT bs.ma_bac_si, bs.ho_ten, bs.gioi_tinh, bs.ngay_sinh,
                   bs.so_dien_thoai, bs.email, bs.so_cccd, ck.ten_chuyen_khoa,
                   kp.ten_khoa_phong, bs.hoc_vi, bs.hoc_ham,
                   bs.so_nam_kinh_nghiem, bs.trang_thai
            FROM bac_si bs
            LEFT JOIN chuyen_khoa ck ON ck.ma_chuyen_khoa = bs.ma_chuyen_khoa
            LEFT JOIN khoa_phong kp ON kp.ma_khoa_phong = bs.ma_khoa_phong
            WHERE bs.ma_bac_si = :ma_bac_si
            LIMIT 1
            """,
            {"ma_bac_si": user_context.get("ma_bac_si")},
        )
    if user_context.get("ma_nhan_vien"):
        return (
            """
            SELECT nv.ma_nhan_vien, nv.ho_ten, nv.gioi_tinh, nv.ngay_sinh,
                   nv.so_dien_thoai, nv.email, nv.so_cccd, kp.ten_khoa_phong,
                   nv.chuc_vu, nv.ngay_vao_lam, nv.trang_thai
            FROM nhan_vien nv
            LEFT JOIN khoa_phong kp ON kp.ma_khoa_phong = nv.ma_khoa_phong
            WHERE nv.ma_nhan_vien = :ma_nhan_vien
            LIMIT 1
            """,
            {"ma_nhan_vien": user_context.get("ma_nhan_vien")},
        )
    return None


def read_my_profile(user_context: Mapping[str, Any]) -> tuple[pd.DataFrame, str | None]:
    query = profile_query_for_user(user_context)
    if not query:
        return _empty_profile(), "Tài khoản hiện tại chưa liên kết với hồ sơ bệnh nhân/nhân viên/bác sĩ."
    sql, params = query
    try:
        engine = get_mysql_engine()
        with engine.connect() as conn:
            return pd.read_sql(text(sql), conn, params=params), None
    except Exception as exc:
        return _empty_profile(), f"Không đọc được thông tin hồ sơ từ CSDL: {exc}"


def update_contact_info(user_context: Mapping[str, Any], *, phone: str, email: str) -> str | None:
    """Cập nhật số điện thoại/email cho hồ sơ liên kết với tài khoản.

    Chỉ cập nhật trường người dùng có nhập giá trị mới. Nếu một ô bị bỏ trống,
    giá trị cũ trong CSDL được giữ nguyên để tránh ghi đè thành NULL/chuỗi rỗng.
    Các thông tin định danh/y tế không được tự sửa tại đây.
    """

    role = str(user_context.get("role") or "").strip()
    phone = (phone or "").strip()
    email = (email or "").strip()

    phone_error = validate_optional_phone(phone)
    if phone_error:
        return phone_error
    email_error = validate_optional_gmail(email)
    if email_error:
        return email_error

    updates: list[str] = []
    params: Dict[str, Any] = {}
    if phone:
        updates.append("so_dien_thoai = :phone")
        params["phone"] = phone
    if email:
        updates.append("email = :email")
        params["email"] = email
    if not updates:
        return "Vui lòng nhập số điện thoại hoặc email cần cập nhật."

    if role == "patient" and user_context.get("ma_benh_nhan"):
        table = "benh_nhan"
        id_column = "ma_benh_nhan"
        params["id"] = user_context.get("ma_benh_nhan")
    elif role == "doctor" and user_context.get("ma_bac_si"):
        table = "bac_si"
        id_column = "ma_bac_si"
        params["id"] = user_context.get("ma_bac_si")
    elif user_context.get("ma_nhan_vien"):
        table = "nhan_vien"
        id_column = "ma_nhan_vien"
        params["id"] = user_context.get("ma_nhan_vien")
    else:
        return "Tài khoản hiện tại chưa liên kết với hồ sơ có thể cập nhật."

    profile_sql = f"UPDATE {table} SET {', '.join(updates)} WHERE {id_column} = :id"

    account_conditions: list[str] = []
    account_params: Dict[str, Any] = {k: v for k, v in params.items() if k in {"phone", "email"}}
    if user_context.get("ma_tai_khoan"):
        account_conditions.append("ma_tai_khoan = :ma_tai_khoan")
        account_params["ma_tai_khoan"] = user_context.get("ma_tai_khoan")
    if role == "patient" and user_context.get("ma_benh_nhan"):
        account_conditions.append("ma_benh_nhan = :account_link_id")
        account_params["account_link_id"] = user_context.get("ma_benh_nhan")
    elif role == "doctor" and user_context.get("ma_bac_si"):
        account_conditions.append("ma_bac_si = :account_link_id")
        account_params["account_link_id"] = user_context.get("ma_bac_si")
    elif user_context.get("ma_nhan_vien"):
        account_conditions.append("ma_nhan_vien = :account_link_id")
        account_params["account_link_id"] = user_context.get("ma_nhan_vien")

    account_sql = ""
    if account_conditions:
        account_sql = (
            f"UPDATE tai_khoan SET {', '.join(updates)} "
            "WHERE " + " OR ".join(f"({condition})" for condition in account_conditions)
        )

    try:
        engine = get_mysql_engine()
        with engine.begin() as conn:
            result = conn.execute(text(profile_sql), params)
            if result.rowcount == 0:
                return "Không tìm thấy hồ sơ cần cập nhật."
            if account_sql:
                conn.execute(text(account_sql), account_params)
        return None
    except Exception as exc:
        return f"Không cập nhật được thông tin liên hệ: {exc}"


def read_patient_basic(ma_benh_nhan: str) -> tuple[Optional[Dict[str, Any]], str | None]:
    ma = (ma_benh_nhan or "").strip()
    if not ma:
        return None, "Vui lòng nhập mã bệnh nhân."
    try:
        engine = get_mysql_engine()
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT ma_benh_nhan, ho_ten, so_dien_thoai, email, so_cccd, trang_thai
                    FROM benh_nhan
                    WHERE ma_benh_nhan = :ma_benh_nhan
                    LIMIT 1
                    """
                ),
                {"ma_benh_nhan": ma},
            ).mappings().first()
        if not row:
            return None, f"Không tìm thấy hồ sơ bệnh nhân `{ma}` trong CSDL."
        return dict(row), None
    except Exception as exc:
        return None, f"Không kiểm tra được hồ sơ bệnh nhân từ CSDL: {exc}"
