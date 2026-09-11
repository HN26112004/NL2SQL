from __future__ import annotations

import base64
from datetime import date
import hashlib
import hmac
import re
import secrets
from typing import Any, Dict, List, Optional

from .validation_utils import is_valid_cccd, is_valid_gmail, is_valid_phone



class AuthenticationError(ValueError):
    """Lỗi xác thực người dùng."""


class AccountManagementError(ValueError):
    """Lỗi nghiệp vụ khi quản lý tài khoản."""


DEFAULT_TEMPORARY_PASSWORD = "123456"
FRONT_DESK_ROLES = {"front_desk", "receptionist", "cashier"}
STAFF_ACCOUNT_ROLES: Dict[str, str] = {
    "doctor": "Bác sĩ",
    "front_desk": "Lễ tân/Thu ngân",
    "nurse": "Điều dưỡng",
    "lab_staff": "Nhân viên xét nghiệm/Cận lâm sàng",
    "pharmacist": "Dược sĩ",
}


def _db_dependencies():
    """Import DB dependencies lazily so unit tests can run without SQLAlchemy/MySQL."""

    from sqlalchemy import text  # type: ignore

    from .mysql_client import get_mysql_engine

    return get_mysql_engine, text


# ---------------------------------------------------------------------------
# Password helpers
# ---------------------------------------------------------------------------


def _parse_hash(password_hash: str) -> tuple[str, int, bytes, bytes]:
    parts = (password_hash or "").split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        raise AuthenticationError("Định dạng mật khẩu đã mã hóa không hợp lệ.")
    algorithm = parts[0]
    iterations = int(parts[1])
    salt = base64.b64decode(parts[2].encode("ascii"))
    expected = base64.b64decode(parts[3].encode("ascii"))
    return algorithm, iterations, salt, expected


def make_password_hash(password: str, *, iterations: int = 200000) -> str:
    if not password:
        raise AccountManagementError("Mật khẩu không được để trống.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256${iterations}${salt}${digest}".format(
        iterations=iterations,
        salt=base64.b64encode(salt).decode("ascii"),
        digest=base64.b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, password_hash: str) -> bool:
    """Kiểm tra mật khẩu theo PBKDF2-SHA256."""

    try:
        _, iterations, salt, expected = _parse_hash(password_hash)
        actual = hashlib.pbkdf2_hmac("sha256", (password or "").encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _normalize_username(username: str) -> str:
    return (username or "").strip().lower()


def normalize_role(role: str | None) -> str:
    """Chuẩn hóa vai trò lễ tân/thu ngân mới nhưng vẫn tương thích dữ liệu cũ."""

    value = (role or "").strip()
    if value in {"receptionist", "cashier"}:
        return "front_desk"
    return value


def _password_value(user: Dict[str, Any]) -> str:
    return str(user.get("mat_khau") or user.get("password_hash") or "")


# ---------------------------------------------------------------------------
# MySQL account store
# ---------------------------------------------------------------------------


def _db_account_row_to_user(row: Any) -> Dict[str, Any]:
    data = dict(row)
    return {
        "ma_tai_khoan": data.get("ma_tai_khoan"),
        "username": data.get("ten_dang_nhap"),
        "ten_dang_nhap": data.get("ten_dang_nhap"),
        "mat_khau": data.get("mat_khau"),
        "display_name": data.get("ten_hien_thi"),
        "ten_hien_thi": data.get("ten_hien_thi"),
        "role": normalize_role(str(data.get("vai_tro") or "")),
        "vai_tro": normalize_role(str(data.get("vai_tro") or "")),
        "ma_bac_si": data.get("ma_bac_si"),
        "ma_benh_nhan": data.get("ma_benh_nhan"),
        "ma_nhan_vien": data.get("ma_nhan_vien"),
        "email": data.get("email"),
        "so_dien_thoai": data.get("so_dien_thoai"),
        "nguoi_tao": data.get("nguoi_tao"),
        "_source": "db",
    }


def _db_find_user(username: str) -> Optional[Dict[str, Any]]:
    normalized = _normalize_username(username)
    if not normalized:
        return None
    get_mysql_engine, text = _db_dependencies()
    engine = get_mysql_engine()
    with engine.connect() as conn:
        row = conn.execute(
            text(
                """
                SELECT ma_tai_khoan, ten_dang_nhap, mat_khau, ten_hien_thi, vai_tro,
                       ma_benh_nhan, ma_bac_si, ma_nhan_vien, email, so_dien_thoai,
                       ngay_tao, lan_dang_nhap_cuoi, nguoi_tao
                FROM tai_khoan
                WHERE LOWER(ten_dang_nhap) = :username
                LIMIT 1
                """
            ),
            {"username": normalized},
        ).mappings().first()
    return _db_account_row_to_user(row) if row else None


def _db_user_exists(username: str) -> bool:
    return _db_find_user(username) is not None


def _update_last_login(username: str) -> None:
    try:
        get_mysql_engine, text = _db_dependencies()
        engine = get_mysql_engine()
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE tai_khoan SET lan_dang_nhap_cuoi = NOW() WHERE LOWER(ten_dang_nhap) = :username"),
                {"username": _normalize_username(username)},
            )
    except Exception:
        pass


def _next_code(conn: Any, *, table: str, column: str, prefix: str, width: int = 4) -> str:
    _, text = _db_dependencies()
    pattern = f"^{prefix}[0-9]+$"
    row = conn.execute(
        text(
            f"""
            SELECT MAX(CAST(SUBSTRING({column}, :prefix_len_plus_one) AS UNSIGNED)) AS max_no
            FROM {table}
            WHERE {column} REGEXP :pattern
            """
        ),
        {"prefix_len_plus_one": len(prefix) + 1, "pattern": pattern},
    ).mappings().first()
    next_no = int((row or {}).get("max_no") or 0) + 1
    return f"{prefix}{next_no:0{width}d}"


def _creator_display_name(creator_context: Dict[str, Any]) -> str:
    return str(
        (creator_context or {}).get("display_name")
        or (creator_context or {}).get("ten_hien_thi")
        or (creator_context or {}).get("username")
        or "Hệ thống"
    )


def list_system_accounts() -> List[Dict[str, Any]]:
    """Trả danh sách tài khoản trong bảng tai_khoan để admin xem/lọc."""

    try:
        get_mysql_engine, text = _db_dependencies()
        engine = get_mysql_engine()
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    """
                    SELECT ma_tai_khoan, ten_dang_nhap, ten_hien_thi, vai_tro,
                           ma_benh_nhan, ma_bac_si, ma_nhan_vien,
                           so_dien_thoai, email, ngay_tao, lan_dang_nhap_cuoi, nguoi_tao
                    FROM tai_khoan
                    ORDER BY ngay_tao DESC, ten_dang_nhap ASC
                    """
                )
            ).mappings().all()
        return [dict(row, vai_tro=normalize_role(str(row.get("vai_tro") or "")), source="db") for row in rows]
    except Exception:
        return []




# ---------------------------------------------------------------------------
# Public authentication and management API
# ---------------------------------------------------------------------------


def find_user(username: str) -> Optional[Dict[str, Any]]:
    normalized = _normalize_username(username)
    if not normalized:
        return None
    return _db_find_user(normalized)


def authenticate_user(username: str, password: str) -> Dict[str, Any]:
    """Xác thực tài khoản và trả về user context an toàn cho pipeline."""

    normalized = _normalize_username(username)
    if not normalized:
        raise AuthenticationError("Vui lòng nhập tên đăng nhập.")

    try:
        user = find_user(normalized)
    except Exception as exc:
        raise AuthenticationError(f"Không đọc được tài khoản từ CSDL: {exc}") from exc
    if not user:
        raise AuthenticationError("Tên đăng nhập hoặc mật khẩu không đúng.")
    if not verify_password(password, _password_value(user)):
        raise AuthenticationError("Tên đăng nhập hoặc mật khẩu không đúng.")
    if user.get("_source") == "db":
        _update_last_login(normalized)
    return public_user_context(user)


def public_user_context(user: Dict[str, Any]) -> Dict[str, Any]:
    """Loại bỏ mật khẩu đã hash trước khi lưu vào session/artifact."""

    allowed_keys = {
        "ma_tai_khoan",
        "username",
        "ten_dang_nhap",
        "display_name",
        "ten_hien_thi",
        "role",
        "vai_tro",
        "ma_bac_si",
        "ma_benh_nhan",
        "ma_nhan_vien",
        "ma_khoa_phong",
        "email",
        "so_dien_thoai",
        "nguoi_tao",
    }
    safe = {key: user[key] for key in allowed_keys if key in user and user[key] is not None}
    if "role" in safe:
        safe["role"] = normalize_role(str(safe["role"]))
    elif "vai_tro" in safe:
        safe["role"] = normalize_role(str(safe["vai_tro"]))
    if "display_name" not in safe and "ten_hien_thi" in safe:
        safe["display_name"] = safe["ten_hien_thi"]
    if "username" not in safe and "ten_dang_nhap" in safe:
        safe["username"] = safe["ten_dang_nhap"]
    return safe



def change_password(username: str, current_password: str, new_password: str) -> None:
    normalized = _normalize_username(username)
    if len(new_password or "") < 6:
        raise AccountManagementError("Mật khẩu mới cần có ít nhất 6 ký tự.")

    user = find_user(normalized)
    if not user:
        raise AccountManagementError("Không tìm thấy tài khoản.")
    if not verify_password(current_password, _password_value(user)):
        raise AccountManagementError("Mật khẩu hiện tại không đúng.")

    try:
        get_mysql_engine, text = _db_dependencies()
        engine = get_mysql_engine()
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE tai_khoan SET mat_khau = :mat_khau WHERE LOWER(ten_dang_nhap) = :username"),
                {"mat_khau": make_password_hash(new_password), "username": normalized},
            )
    except Exception as exc:
        raise AccountManagementError(f"Không đổi được mật khẩu trong CSDL: {exc}") from exc


def create_patient_account(
    *,
    creator_context: Dict[str, Any],
    ho_ten: str,
    ngay_sinh: Any,
    so_dien_thoai: str,
    email: str = "",
    so_cccd: str = "",
    gioi_tinh: str = "",
    dia_chi_chi_tiet: str = "",
    phuong_xa: str = "",
    tinh_thanh: str = "",
    temporary_password: str = DEFAULT_TEMPORARY_PASSWORD,
) -> Dict[str, Any]:
    """Tạo hồ sơ bệnh nhân cơ bản và tài khoản bệnh nhân trong MySQL.

    Theo nghiệp vụ đã chốt: admin không tạo tài khoản bệnh nhân; lễ tân/thu ngân
    tạo tài khoản bệnh nhân. Tên đăng nhập mặc định luôn là mã bệnh nhân mới sinh.
    """

    creator_role = normalize_role(str((creator_context or {}).get("role") or ""))
    if creator_role != "front_desk":
        raise AccountManagementError("Chỉ tài khoản lễ tân/thu ngân được tạo tài khoản bệnh nhân.")

    full_name = (ho_ten or "").strip()
    if not full_name:
        raise AccountManagementError("Vui lòng nhập họ và tên bệnh nhân.")
    if not ngay_sinh:
        raise AccountManagementError("Vui lòng nhập ngày sinh bệnh nhân.")
    gender = (gioi_tinh or "").strip()
    if gender not in {"Nam", "Nữ", "Khác"}:
        raise AccountManagementError("Vui lòng chọn giới tính bệnh nhân.")
    phone = (so_dien_thoai or "").strip()
    if not phone:
        raise AccountManagementError("Vui lòng nhập số điện thoại bệnh nhân.")
    if not is_valid_phone(phone):
        raise AccountManagementError("Số điện thoại phải gồm đúng 10 chữ số.")
    email_value = (email or "").strip()
    if email_value and not is_valid_gmail(email_value):
        raise AccountManagementError("Email phải có dạng ...@gmail.com.")
    citizen_id = (so_cccd or "").strip()
    if not citizen_id:
        raise AccountManagementError("Vui lòng nhập CCCD bệnh nhân.")
    if not is_valid_cccd(citizen_id):
        raise AccountManagementError("CCCD phải gồm đúng 12 chữ số.")
    province = (tinh_thanh or "").strip()
    if not province:
        raise AccountManagementError("Vui lòng chọn tỉnh/thành phố của bệnh nhân.")
    ward = (phuong_xa or "").strip()
    if not ward:
        raise AccountManagementError("Vui lòng chọn phường/xã của bệnh nhân.")
    address = (dia_chi_chi_tiet or "").strip()
    if not address:
        raise AccountManagementError("Vui lòng nhập địa chỉ chi tiết của bệnh nhân.")
    if len(temporary_password or "") < 6:
        raise AccountManagementError("Mật khẩu mặc định cần có ít nhất 6 ký tự.")

    try:
        get_mysql_engine, text = _db_dependencies()
        engine = get_mysql_engine()
        with engine.begin() as conn:
            existing_cccd = None
            existing_cccd = conn.execute(
                text("SELECT ma_benh_nhan FROM benh_nhan WHERE so_cccd = :cccd LIMIT 1"),
                {"cccd": citizen_id},
            ).mappings().first()
            if existing_cccd:
                raise AccountManagementError("CCCD đã tồn tại trong hồ sơ bệnh nhân.")

            ma_benh_nhan = _next_code(conn, table="benh_nhan", column="ma_benh_nhan", prefix="BN", width=4)
            ma_tai_khoan = _next_code(conn, table="tai_khoan", column="ma_tai_khoan", prefix="TK", width=4)
            username = ma_benh_nhan

            conn.execute(
                text(
                    """
                    INSERT INTO benh_nhan (
                        ma_benh_nhan, ho_ten, gioi_tinh, ngay_sinh, so_dien_thoai,
                        email, so_cccd, dia_chi_chi_tiet, phuong_xa, tinh_thanh,
                        ngay_tao_ho_so, trang_thai, ghi_chu
                    ) VALUES (
                        :ma_benh_nhan, :ho_ten, :gioi_tinh, :ngay_sinh, :so_dien_thoai,
                        :email, :so_cccd, :dia_chi_chi_tiet, :phuong_xa, :tinh_thanh,
                        NOW(), 'Đang theo dõi', 'Tạo từ màn hình tạo tài khoản bệnh nhân'
                    )
                    """
                ),
                {
                    "ma_benh_nhan": ma_benh_nhan,
                    "ho_ten": full_name,
                    "gioi_tinh": gender,
                    "ngay_sinh": ngay_sinh,
                    "so_dien_thoai": phone,
                    "email": email_value or None,
                    "so_cccd": citizen_id,
                    "dia_chi_chi_tiet": address,
                    "phuong_xa": ward,
                    "tinh_thanh": province,
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO tai_khoan (
                        ma_tai_khoan, ten_dang_nhap, mat_khau, ten_hien_thi, vai_tro,
                        ma_benh_nhan, email, so_dien_thoai, ngay_tao, nguoi_tao
                    ) VALUES (
                        :ma_tai_khoan, :ten_dang_nhap, :mat_khau, :ten_hien_thi, 'patient',
                        :ma_benh_nhan, :email, :so_dien_thoai, NOW(), :nguoi_tao
                    )
                    """
                ),
                {
                    "ma_tai_khoan": ma_tai_khoan,
                    "ten_dang_nhap": username,
                    "mat_khau": make_password_hash(temporary_password),
                    "ten_hien_thi": full_name,
                    "ma_benh_nhan": ma_benh_nhan,
                    "email": email_value or None,
                    "so_dien_thoai": phone,
                    "nguoi_tao": _creator_display_name(creator_context),
                },
            )
        return public_user_context({
            "ma_tai_khoan": ma_tai_khoan,
            "username": username,
            "display_name": full_name,
            "role": "patient",
            "ma_benh_nhan": ma_benh_nhan,
            "email": email_value or None,
            "so_dien_thoai": phone,
            "_source": "db",
        })
    except AccountManagementError:
        raise
    except Exception as exc:
        raise AccountManagementError(f"Không tạo được tài khoản bệnh nhân trong CSDL: {exc}") from exc



def list_khoa_phong_options() -> List[Dict[str, Any]]:
    """Liệt kê khoa/phòng đang hoạt động để tạo hồ sơ nhân sự mới."""

    try:
        get_mysql_engine, text = _db_dependencies()
        engine = get_mysql_engine()
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    """
                    SELECT ma_khoa_phong, ten_khoa_phong
                    FROM khoa_phong
                    WHERE trang_thai = 'Đang hoạt động'
                    ORDER BY ma_khoa_phong ASC
                    """
                )
            ).mappings().all()
        return [dict(row) for row in rows]
    except Exception:
        return []


def list_chuyen_khoa_options() -> List[Dict[str, Any]]:
    """Liệt kê chuyên khoa đang hoạt động để tạo hồ sơ bác sĩ mới."""

    try:
        get_mysql_engine, text = _db_dependencies()
        engine = get_mysql_engine()
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    """
                    SELECT ma_chuyen_khoa, ten_chuyen_khoa
                    FROM chuyen_khoa
                    WHERE trang_thai = 'Đang hoạt động'
                    ORDER BY ma_chuyen_khoa ASC
                    """
                )
            ).mappings().all()
        return [dict(row) for row in rows]
    except Exception:
        return []


def _default_staff_position(account_role: str) -> str:
    if account_role == "front_desk":
        return "Lễ tân"
    if account_role == "nurse":
        return "Điều dưỡng"
    if account_role == "lab_staff":
        return "Kỹ thuật viên xét nghiệm"
    if account_role == "pharmacist":
        return "Dược sĩ"
    return STAFF_ACCOUNT_ROLES.get(account_role, "Nhân viên")


def _normalize_optional_date(value: Any) -> Any:
    return value or None


def create_staff_account(
    *,
    creator_context: Dict[str, Any],
    role: str,
    ho_ten: str,
    ngay_sinh: Any,
    gioi_tinh: str,
    so_dien_thoai: str,
    email: str = "",
    so_cccd: str = "",
    ma_khoa_phong: str = "",
    ma_chuyen_khoa: str = "",
    chuc_vu: str = "",
    hoc_vi: str = "",
    hoc_ham: str = "",
    so_nam_kinh_nghiem: int = 0,
    chung_chi_hanh_nghe: str = "",
    temporary_password: str = DEFAULT_TEMPORARY_PASSWORD,
) -> Dict[str, Any]:
    """Admin tạo mới hồ sơ bác sĩ/nhân viên và tài khoản đăng nhập cùng lúc.

    Username mặc định là mã bác sĩ hoặc mã nhân viên do hệ thống tự sinh. Hàm này
    không tạo tài khoản bệnh nhân, vì bệnh nhân do lễ tân/thu ngân tạo bằng luồng
    create_patient_account.
    """

    creator_role = normalize_role(str((creator_context or {}).get("role") or ""))
    if creator_role != "admin":
        raise AccountManagementError("Chỉ quản trị viên được tạo tài khoản nhân viên bệnh viện.")

    account_role = normalize_role(role)
    if account_role not in STAFF_ACCOUNT_ROLES:
        raise AccountManagementError("Vai trò tài khoản nhân viên không hợp lệ.")
    if account_role == "patient":
        raise AccountManagementError("Admin không tạo tài khoản bệnh nhân.")

    full_name = (ho_ten or "").strip()
    if not full_name:
        raise AccountManagementError("Vui lòng nhập họ và tên nhân viên/bác sĩ.")
    if not ngay_sinh:
        raise AccountManagementError("Vui lòng nhập ngày sinh nhân viên/bác sĩ.")
    gender = (gioi_tinh or "").strip()
    if gender not in {"Nam", "Nữ", "Khác"}:
        raise AccountManagementError("Vui lòng chọn giới tính hợp lệ.")
    phone = (so_dien_thoai or "").strip()
    if not phone:
        raise AccountManagementError("Vui lòng nhập số điện thoại nhân viên/bác sĩ.")
    if not is_valid_phone(phone):
        raise AccountManagementError("Số điện thoại phải gồm đúng 10 chữ số.")
    email_value = (email or "").strip()
    if email_value and not is_valid_gmail(email_value):
        raise AccountManagementError("Email phải có dạng ...@gmail.com.")
    citizen_id = (so_cccd or "").strip()
    if not citizen_id:
        raise AccountManagementError("Vui lòng nhập CCCD nhân viên/bác sĩ.")
    if not is_valid_cccd(citizen_id):
        raise AccountManagementError("CCCD phải gồm đúng 12 chữ số.")
    department_code = (ma_khoa_phong or "").strip().upper()
    if not department_code:
        raise AccountManagementError("Vui lòng chọn khoa/phòng liên kết.")
    if len(temporary_password or "") < 6:
        raise AccountManagementError("Mật khẩu mặc định cần có ít nhất 6 ký tự.")

    try:
        experience_years = int(so_nam_kinh_nghiem or 0)
    except Exception:
        raise AccountManagementError("Số năm kinh nghiệm phải là số nguyên.")
    if experience_years < 0:
        raise AccountManagementError("Số năm kinh nghiệm không được âm.")

    try:
        get_mysql_engine, text = _db_dependencies()
        engine = get_mysql_engine()
        with engine.begin() as conn:
            department = conn.execute(
                text("SELECT ma_khoa_phong FROM khoa_phong WHERE ma_khoa_phong = :code LIMIT 1"),
                {"code": department_code},
            ).first()
            if not department:
                raise AccountManagementError("Không tìm thấy khoa/phòng đã chọn trong CSDL.")

            existing_cccd = conn.execute(
                text(
                    """
                    SELECT 'bac_si' AS source_table FROM bac_si WHERE so_cccd = :cccd
                    UNION ALL
                    SELECT 'nhan_vien' AS source_table FROM nhan_vien WHERE so_cccd = :cccd
                    UNION ALL
                    SELECT 'benh_nhan' AS source_table FROM benh_nhan WHERE so_cccd = :cccd
                    LIMIT 1
                    """
                ),
                {"cccd": citizen_id},
            ).mappings().first()
            if existing_cccd:
                raise AccountManagementError("CCCD đã tồn tại trong CSDL.")

            ma_tai_khoan = _next_code(conn, table="tai_khoan", column="ma_tai_khoan", prefix="TK", width=4)

            if account_role == "doctor":
                specialty_code = (ma_chuyen_khoa or "").strip().upper()
                if not specialty_code:
                    raise AccountManagementError("Vui lòng chọn chuyên khoa cho bác sĩ.")
                specialty = conn.execute(
                    text("SELECT ma_chuyen_khoa FROM chuyen_khoa WHERE ma_chuyen_khoa = :code LIMIT 1"),
                    {"code": specialty_code},
                ).first()
                if not specialty:
                    raise AccountManagementError("Không tìm thấy chuyên khoa đã chọn trong CSDL.")

                ma_bac_si = _next_code(conn, table="bac_si", column="ma_bac_si", prefix="BS", width=3)
                ma_nhan_vien = None
                username = ma_bac_si
                conn.execute(
                    text(
                        """
                        INSERT INTO bac_si (
                            ma_bac_si, ho_ten, gioi_tinh, ngay_sinh, so_dien_thoai,
                            email, so_cccd, ma_chuyen_khoa, ma_khoa_phong, hoc_vi,
                            hoc_ham, so_nam_kinh_nghiem, chung_chi_hanh_nghe,
                            trang_thai, ghi_chu
                        ) VALUES (
                            :ma_bac_si, :ho_ten, :gioi_tinh, :ngay_sinh, :so_dien_thoai,
                            :email, :so_cccd, :ma_chuyen_khoa, :ma_khoa_phong, :hoc_vi,
                            :hoc_ham, :so_nam_kinh_nghiem, :chung_chi_hanh_nghe,
                            'Đang làm việc', 'Tạo từ màn hình tạo hồ sơ và tài khoản nhân viên'
                        )
                        """
                    ),
                    {
                        "ma_bac_si": ma_bac_si,
                        "ho_ten": full_name,
                        "gioi_tinh": gender,
                        "ngay_sinh": _normalize_optional_date(ngay_sinh),
                        "so_dien_thoai": phone,
                        "email": email_value or None,
                        "so_cccd": citizen_id,
                        "ma_chuyen_khoa": specialty_code,
                        "ma_khoa_phong": department_code,
                        "hoc_vi": (hoc_vi or "").strip() or None,
                        "hoc_ham": (hoc_ham or "").strip() or None,
                        "so_nam_kinh_nghiem": experience_years,
                        "chung_chi_hanh_nghe": (chung_chi_hanh_nghe or "").strip() or None,
                    },
                )
            else:
                ma_bac_si = None
                ma_nhan_vien = _next_code(conn, table="nhan_vien", column="ma_nhan_vien", prefix="NV", width=3)
                username = ma_nhan_vien
                position = (chuc_vu or _default_staff_position(account_role)).strip()
                conn.execute(
                    text(
                        """
                        INSERT INTO nhan_vien (
                            ma_nhan_vien, ho_ten, gioi_tinh, ngay_sinh, so_dien_thoai,
                            email, so_cccd, ma_khoa_phong, chuc_vu, ngay_vao_lam,
                            trang_thai, ghi_chu
                        ) VALUES (
                            :ma_nhan_vien, :ho_ten, :gioi_tinh, :ngay_sinh, :so_dien_thoai,
                            :email, :so_cccd, :ma_khoa_phong, :chuc_vu, :ngay_vao_lam,
                            'Đang làm việc', 'Tạo từ màn hình tạo hồ sơ và tài khoản nhân viên'
                        )
                        """
                    ),
                    {
                        "ma_nhan_vien": ma_nhan_vien,
                        "ho_ten": full_name,
                        "gioi_tinh": gender,
                        "ngay_sinh": _normalize_optional_date(ngay_sinh),
                        "so_dien_thoai": phone,
                        "email": email_value or None,
                        "so_cccd": citizen_id,
                        "ma_khoa_phong": department_code,
                        "chuc_vu": position,
                        "ngay_vao_lam": date.today(),
                    },
                )

            conn.execute(
                text(
                    """
                    INSERT INTO tai_khoan (
                        ma_tai_khoan, ten_dang_nhap, mat_khau, ten_hien_thi, vai_tro,
                        ma_bac_si, ma_nhan_vien, email, so_dien_thoai, ngay_tao, nguoi_tao
                    ) VALUES (
                        :ma_tai_khoan, :ten_dang_nhap, :mat_khau, :ten_hien_thi, :vai_tro,
                        :ma_bac_si, :ma_nhan_vien, :email, :so_dien_thoai, NOW(), :nguoi_tao
                    )
                    """
                ),
                {
                    "ma_tai_khoan": ma_tai_khoan,
                    "ten_dang_nhap": username,
                    "mat_khau": make_password_hash(temporary_password),
                    "ten_hien_thi": full_name,
                    "vai_tro": account_role,
                    "ma_bac_si": ma_bac_si,
                    "ma_nhan_vien": ma_nhan_vien,
                    "email": email_value or None,
                    "so_dien_thoai": phone,
                    "nguoi_tao": _creator_display_name(creator_context),
                },
            )

        return public_user_context({
            "ma_tai_khoan": ma_tai_khoan,
            "username": username,
            "display_name": full_name,
            "role": account_role,
            "ma_bac_si": ma_bac_si,
            "ma_nhan_vien": ma_nhan_vien,
            "email": email_value or None,
            "so_dien_thoai": phone,
            "_source": "db",
        })
    except AccountManagementError:
        raise
    except Exception as exc:
        raise AccountManagementError(f"Không tạo được hồ sơ và tài khoản nhân viên trong CSDL: {exc}") from exc
