from __future__ import annotations

import re
import unicodedata
from typing import Any

import pandas as pd
from pandas.api.types import is_bool_dtype, is_datetime64_any_dtype, is_numeric_dtype


_TECHNICAL_HINT_PATTERNS = [
    r"Gợi ý debug:.*$",
    r"Goi y debug:.*$",
    r"kiểm tra artifacts_online/.*$",
    r"kiem tra artifacts_online/.*$",
]

_COLUMN_LABELS = {
    # Common identifiers
    "ma_khoa_phong": "Mã khoa/phòng",
    "ten_khoa_phong": "Tên khoa/phòng",
    "loai_khoa_phong": "Loại khoa/phòng",
    "ma_chuyen_khoa": "Mã chuyên khoa",
    "ten_chuyen_khoa": "Tên chuyên khoa",
    "ma_phong_kham": "Mã phòng khám",
    "ten_phong_kham": "Tên phòng khám",
    "ma_bac_si": "Mã bác sĩ",
    "ma_bac_si_chi_dinh": "Mã bác sĩ chỉ định",
    "ma_bac_si_ke_don": "Mã bác sĩ kê đơn",
    "ma_nhan_vien": "Mã nhân viên",
    "ma_nhan_vien_thu": "Mã nhân viên thu",
    "ma_benh_nhan": "Mã bệnh nhân",
    "ma_cong_ty_bao_hiem": "Mã công ty bảo hiểm",
    "ten_cong_ty_bao_hiem": "Tên công ty bảo hiểm",
    "ma_bao_hiem_benh_nhan": "Mã bảo hiểm bệnh nhân",
    "ma_lich_hen": "Mã lịch hẹn",
    "ma_phieu_kham": "Mã phiếu khám",
    "ma_sinh_hieu": "Mã sinh hiệu",
    "ma_chan_doan": "Mã chẩn đoán",
    "ma_dich_vu": "Mã dịch vụ",
    "ma_chi_dinh": "Mã chỉ định",
    "ma_ket_qua": "Mã kết quả",
    "ma_thuoc": "Mã thuốc",
    "ma_don_thuoc": "Mã đơn thuốc",
    "ma_chi_tiet_don_thuoc": "Mã chi tiết đơn thuốc",
    "ma_hoa_don": "Mã hóa đơn",
    "ma_chi_tiet_hoa_don": "Mã chi tiết hóa đơn",
    "ma_thanh_toan": "Mã thanh toán",
    "ma_giao_dich": "Mã giao dịch",
    "ma_icd10": "Mã ICD-10",
    # Person/contact
    "ho_ten": "Họ tên",
    "gioi_tinh": "Giới tính",
    "ngay_sinh": "Ngày sinh",
    "so_dien_thoai": "Số điện thoại",
    "email": "Email",
    "so_cccd": "Số CCCD",
    "dia_chi_chi_tiet": "Địa chỉ chi tiết",
    "phuong_xa": "Phường/Xã",
    "tinh_thanh": "Tỉnh/Thành phố",
    "nghe_nghiep": "Nghề nghiệp",
    "nhom_mau": "Nhóm máu",
    "di_ung": "Dị ứng",
    "tien_su_benh": "Tiền sử bệnh",
    # Hospital/admin
    "tang": "Tầng",
    "so_phong": "Số phòng",
    "hoc_vi": "Học vị",
    "hoc_ham": "Học hàm",
    "so_nam_kinh_nghiem": "Số năm kinh nghiệm",
    "chung_chi_hanh_nghe": "Chứng chỉ hành nghề",
    "chuc_vu": "Chức vụ",
    "ngay_vao_lam": "Ngày vào làm",
    "mo_ta": "Mô tả",
    "ghi_chu": "Ghi chú",
    "trang_thai": "Trạng thái",
    # Appointment/examination
    "ngay_tao_ho_so": "Ngày tạo hồ sơ",
    "ngay_gio_hen": "Ngày giờ hẹn",
    "ly_do_kham": "Lý do khám",
    "kenh_dat_lich": "Kênh đặt lịch",
    "nguoi_dat_lich": "Người đặt lịch",
    "so_dien_thoai_nguoi_dat": "SĐT người đặt",
    "ngay_gio_kham": "Ngày giờ khám",
    "trieu_chung": "Triệu chứng",
    "ket_luan_so_bo": "Kết luận sơ bộ",
    # Vitals/diagnosis
    "nhiet_do": "Nhiệt độ",
    "huyet_ap_tam_thu": "Huyết áp tâm thu",
    "huyet_ap_tam_truong": "Huyết áp tâm trương",
    "mach": "Mạch",
    "nhip_tho": "Nhịp thở",
    "spo2": "SpO2",
    "chieu_cao_cm": "Chiều cao (cm)",
    "can_nang_kg": "Cân nặng (kg)",
    "bmi": "BMI",
    "thoi_diem_do": "Thời điểm đo",
    "ten_chan_doan": "Tên chẩn đoán",
    "loai_chan_doan": "Loại chẩn đoán",
    "muc_do": "Mức độ",
    # Services/labs/medicine
    "ten_dich_vu": "Tên dịch vụ",
    "nhom_dich_vu": "Nhóm dịch vụ",
    "don_gia": "Đơn giá",
    "co_bao_hiem": "Có bảo hiểm",
    "thoi_diem_chi_dinh": "Thời điểm chỉ định",
    "so_luong": "Số lượng",
    "ten_chi_so": "Tên chỉ số",
    "gia_tri": "Giá trị",
    "don_vi": "Đơn vị",
    "khoang_tham_chieu": "Khoảng tham chiếu",
    "nhan_xet": "Nhận xét",
    "thoi_diem_co_ket_qua": "Thời điểm có kết quả",
    "ten_thuoc": "Tên thuốc",
    "hoat_chat": "Hoạt chất",
    "dang_bao_che": "Dạng bào chế",
    "don_vi_tinh": "Đơn vị tính",
    "so_luong_ton": "Số lượng tồn",
    "nguong_canh_bao_ton": "Ngưỡng cảnh báo tồn",
    "ngay_ke_don": "Ngày kê đơn",
    "loi_dan": "Lời dặn",
    "lieu_dung": "Liều dùng",
    "cach_dung": "Cách dùng",
    "so_ngay_dung": "Số ngày dùng",
    # Insurance/invoice/payment
    "loai_bao_hiem": "Loại bảo hiểm",
    "so_the_bao_hiem": "Số thẻ bảo hiểm",
    "ngay_bat_dau": "Ngày bắt đầu",
    "ngay_het_han": "Ngày hết hạn",
    "muc_chi_tra_mac_dinh": "Mức chi trả mặc định",
    "han_muc_nam": "Hạn mức năm",
    "so_tien_da_su_dung": "Số tiền đã sử dụng",
    "ngay_lap_hoa_don": "Ngày lập hóa đơn",
    "tong_tien_dich_vu": "Tổng tiền dịch vụ",
    "tong_tien_thuoc": "Tổng tiền thuốc",
    "tong_tien": "Tổng tiền",
    "tien_bao_hiem_du_kien": "Tiền bảo hiểm dự kiến",
    "tien_bao_hiem_duyet": "Tiền bảo hiểm duyệt",
    "tien_bao_hiem_da_thanh_toan": "Tiền bảo hiểm đã thanh toán",
    "tien_bao_hiem_tu_choi": "Tiền bảo hiểm từ chối",
    "ly_do_tu_choi_bao_hiem": "Lý do từ chối bảo hiểm",
    "tien_giam_gia": "Tiền giảm giá",
    "tien_benh_nhan_phai_tra": "Tiền bệnh nhân phải trả",
    "tien_benh_nhan_da_tra": "Tiền bệnh nhân đã trả",
    "so_tien_con_lai": "Số tiền còn lại",
    "trang_thai_bao_hiem": "Trạng thái bảo hiểm",
    "trang_thai_thanh_toan": "Trạng thái thanh toán",
    "loai_muc_phi": "Loại mục phí",
    "thanh_tien": "Thành tiền",
    "duoc_bao_hiem_chi_tra": "Được bảo hiểm chi trả",
    "ngay_thanh_toan": "Ngày thanh toán",
    "loai_thanh_toan": "Loại thanh toán",
    "so_tien": "Số tiền",
    "phuong_thuc_thanh_toan": "Phương thức thanh toán",
    # Common aggregate aliases
    "so_luong_benh_nhan": "Số lượng bệnh nhân",
    "so_luong_lich_hen": "Số lượng lịch hẹn",
    "so_luong_phieu_kham": "Số lượng phiếu khám",
    "so_luong_don_thuoc": "Số lượng đơn thuốc",
    "so_luong_hoa_don": "Số lượng hóa đơn",
    "so_luong_thanh_toan": "Số lượng thanh toán",
    "doanh_thu": "Doanh thu",
    "tong_doanh_thu": "Tổng doanh thu",
    "tong_so_tien": "Tổng số tiền",
    "so_benh_nhan": "Số bệnh nhân",
    "so_luot_dat_lich": "Số lượt đặt lịch",
    "so_phieu_kham": "Số phiếu khám",
    "so_luot_kham": "Số lượt khám",
    "so_don_thuoc": "Số đơn thuốc",
    "so_hoa_don": "Số hóa đơn",
    "so_giao_dich": "Số giao dịch",
    "ten_benh_nhan": "Tên bệnh nhân",
    "ten_bac_si": "Tên bác sĩ",
    "ten_bac_si_ke_don": "Tên bác sĩ kê đơn",
    "ten_phong_kham": "Tên phòng khám",
}

_BOOLEAN_COLUMNS = {
    "co_bao_hiem",
    "duoc_bao_hiem_chi_tra",
}

_DATE_TOKENS = (
    "ngay",
    "thoi_diem",
)

_MONEY_TOKEN_WORDS = {"tien", "gia", "phi"}
_MONEY_EXACT_COLUMNS = {
    "don_gia",
    "thanh_tien",
    "so_tien",
    "tong_tien",
    "tong_doanh_thu",
    "doanh_thu",
    "han_muc",
    "han_muc_nam",
    "tong_so_tien",
}


def _strip_accents_local(text: str) -> str:
    text = (text or "").replace("Đ", "D").replace("đ", "d")
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFC", text)


def _canonical_column_key(column_name: str) -> str:
    key = _strip_accents_local(str(column_name)).lower().strip()
    key = re.sub(r"[^a-z0-9_]+", "_", key)
    key = re.sub(r"_+", "_", key).strip("_")
    return key


def format_duration(seconds: float) -> str:
    """Format a duration for monitoring and result metadata."""
    if seconds < 1:
        return f"{seconds * 1000:.0f} ms"
    return f"{seconds:.2f} giây"


def format_row_count(n: int) -> str:
    return f"{int(n):,}".replace(",", ".")


def friendly_column_name(column_name: str) -> str:
    """Return a user-facing Vietnamese label for a database/result column."""
    name = str(column_name).strip()
    if not name:
        return name
    key = _canonical_column_key(name)
    if key in _COLUMN_LABELS:
        return _COLUMN_LABELS[key]
    # Friendly fallback for generated aliases such as count, total, avg_bmi.
    fallback = key.replace("_", " ").strip()
    if fallback:
        return fallback[:1].upper() + fallback[1:]
    return name


def looks_like_money_column(column_name: str) -> bool:
    key = _canonical_column_key(column_name)
    if key in _MONEY_EXACT_COLUMNS:
        return True
    if key.startswith("tien_") or key.startswith("tong_tien_") or key.startswith("so_tien_"):
        return True
    if key.endswith("_tien") or key.endswith("_phi") or key.endswith("_gia"):
        return True
    tokens = [t for t in key.split("_") if t]
    return any(token in _MONEY_TOKEN_WORDS for token in tokens)


def looks_like_boolean_column(column_name: str, series: pd.Series | None = None) -> bool:
    name = str(column_name).lower()
    if name in _BOOLEAN_COLUMNS or name.startswith("co_") or name.startswith("duoc_"):
        return True
    if series is not None and is_bool_dtype(series):
        return True
    return False


def looks_like_datetime_column(column_name: str) -> bool:
    name = str(column_name).lower()
    return any(token in name for token in _DATE_TOKENS)


def format_vnd(value: Any) -> str:
    try:
        if pd.isna(value):
            return ""
        number = float(value)
        if abs(number - round(number)) < 1e-9:
            return f"{int(round(number)):,} đ".replace(",", ".")
        return f"{number:,.2f} đ".replace(",", "_").replace(".", ",").replace("_", ".")
    except Exception:
        return str(value)


def format_boolean(value: Any) -> str:
    if pd.isna(value):
        return ""
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "y", "có", "co"}:
            return "Có"
        if normalized in {"0", "false", "no", "n", "không", "khong"}:
            return "Không"
        return value
    try:
        return "Có" if bool(int(value)) else "Không"
    except Exception:
        return "Có" if bool(value) else "Không"


def format_datetime_value(value: Any) -> str:
    if pd.isna(value):
        return ""
    dt = pd.to_datetime(value, errors="coerce")
    if pd.isna(dt):
        return str(value)
    if dt.hour == 0 and dt.minute == 0 and dt.second == 0:
        return dt.strftime("%d/%m/%Y")
    return dt.strftime("%d/%m/%Y %H:%M")


def dataframe_for_display(df: pd.DataFrame) -> pd.DataFrame:
    """Return a readable copy for the UI without changing result.csv."""
    if df is None or df.empty:
        return pd.DataFrame()

    out = df.copy()
    for col in out.columns:
        col_name = str(col)
        if looks_like_boolean_column(col_name, out[col]):
            out[col] = out[col].map(format_boolean)
        elif looks_like_money_column(col_name) and is_numeric_dtype(out[col]):
            out[col] = out[col].map(format_vnd)
        elif looks_like_datetime_column(col_name) or is_datetime64_any_dtype(out[col]):
            out[col] = out[col].map(format_datetime_value)
    out = out.rename(columns={col: friendly_column_name(str(col)) for col in out.columns})
    return out


def strip_technical_hints(answer: str) -> str:
    """Remove technical advice from pipeline answers before showing to end users."""
    text = (answer or "").strip()
    for pattern in _TECHNICAL_HINT_PATTERNS:
        text = re.sub(pattern, "", text, flags=re.IGNORECASE | re.DOTALL).strip()
    return text


def compact_answer(answer: str, max_chars: int = 4000) -> str:
    answer = (answer or "").strip()
    if len(answer) <= max_chars:
        return answer
    return answer[:max_chars].rstrip() + "\n..."


def user_answer(answer: str, *, row_count: int, has_table: bool) -> str:
    """Return a clean, non-technical answer for the main chat UI."""
    if row_count <= 0:
        return "Tôi chưa tìm thấy bản ghi phù hợp với câu hỏi này trong cơ sở dữ liệu."
    if has_table:
        if row_count == 1:
            return "Tôi tìm thấy 1 kết quả phù hợp. Thông tin chi tiết được hiển thị trong bảng bên dưới."
        return f"Tôi tìm thấy {format_row_count(row_count)} kết quả phù hợp. Kết quả chi tiết được hiển thị trong bảng bên dưới."

    clean = strip_technical_hints(answer)
    if clean:
        return clean
    return f"Tôi tìm thấy {format_row_count(row_count)} kết quả phù hợp."
