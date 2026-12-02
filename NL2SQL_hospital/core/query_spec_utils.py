from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Optional

from .advanced_filter_support import AdvancedFilterMatch, match_advanced_filters
from .domain_lexicon import location_alias_matches, thai_binh_wards
from .text_utils import contains_any_phrase, extract_threshold_int, infer_requested_limit, norm_text, phrase_in_text


def _uniq(values: Iterable[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        out.append(value)
    return out


@dataclass
class QuerySpec:
    question: str
    intent: str = "lookup"
    hint_tables: List[str] = field(default_factory=list)
    hint_qualified_columns: List[str] = field(default_factory=list)
    required_outputs: List[str] = field(default_factory=list)
    filters: List[Dict[str, Any]] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    group_by: List[str] = field(default_factory=list)
    order_by: List[str] = field(default_factory=list)
    limit: Optional[int] = None
    safe_sql: Optional[str] = None
    answer_style: str = "table"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_PATIENT_TERMS = ["benh nhan", "nguoi benh", "ho so benh nhan", "bn"]
_SERVICE_TERMS = ["dich vu", "dich vu y te"]
_DRUG_TERMS = ["thuoc", "duoc pham"]
_INSURANCE_TERMS = ["bao hiem", "chi tra"]
_INVOICE_TERMS = ["hoa don", "vien phi", "chi phi", "thanh toan", "con no", "no vien phi"]
_APPOINTMENT_TERMS = ["lich hen", "lich kham", "dat lich"]
_DOCTOR_TERMS = ["bac si", "bac sy", "bs", "y bac si"]
_DISEASE_TERMS = ["benh", "chan doan", "icd10", "nhom benh", "danh muc benh"]
_DISEASE_GROUP_ALIASES = {
    "ho hap": ["ho hap", "duong ho hap", "benh ho hap"],
    "tim mach": ["tim mach", "tim", "huyet ap", "tang huyet ap"],
    "tieu hoa": ["tieu hoa", "da day", "viem da day"],
    "noi tiet": ["noi tiet", "dai thao duong", "tieu duong"],
    "da lieu": ["da lieu", "viem da", "da co dia"],
    "co xuong khop": ["co xuong khop", "xuong khop", "khop", "that lung", "dau that lung"],
    "trieu chung chung": ["trieu chung chung", "sot", "sot chua ro"],
    "roi loan chuyen hoa": ["roi loan chuyen hoa", "lipid", "mo mau", "roi loan lipid"],
}
_LIST_TERMS = ["liet ke", "danh sach", "xem cac", "cho toi xem", "hien thi", "dua ra"]

_PATIENT_DEFAULT_OUTPUTS = [
    "benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "benh_nhan.gioi_tinh",
    "benh_nhan.ngay_sinh", "benh_nhan.so_dien_thoai", "benh_nhan.phuong_xa",
    "benh_nhan.tinh_thanh",
]
_PATIENT_EXTENDED_OUTPUTS = {
    "blood": ["benh_nhan.nhom_mau"],
    "status": ["benh_nhan.trang_thai"],
}
_DOCTOR_DEFAULT_OUTPUTS = [
    "bac_si.ma_bac_si", "bac_si.ho_ten", "bac_si.gioi_tinh", "bac_si.ngay_sinh",
    "bac_si.so_dien_thoai", "bac_si.hoc_vi", "bac_si.hoc_ham",
    "bac_si.so_nam_kinh_nghiem", "bac_si.trang_thai",
]
_APPOINTMENT_DEFAULT_OUTPUTS = [
    "lich_hen_kham.ma_lich_hen", "benh_nhan.ho_ten", "bac_si.ho_ten",
    "phong_kham.ten_phong_kham", "lich_hen_kham.ngay_gio_hen",
    "lich_hen_kham.ly_do_kham", "lich_hen_kham.kenh_dat_lich",
    "lich_hen_kham.trang_thai",
]


def _sql_list(values: Iterable[str]) -> str:
    return ", ".join("'" + str(v).replace("'", "''") + "'" for v in values)


def _select_limit(limit: Optional[int]) -> str:
    n = limit if isinstance(limit, int) and limit > 0 else 100
    return f"LIMIT {min(n, 1000)}"


def _is_count(qn: str) -> bool:
    return contains_any_phrase(qn, ["bao nhieu", "so luong", "dem", "tong so"])


def _is_list_request(qn: str) -> bool:
    return contains_any_phrase(qn, _LIST_TERMS)


def _is_count_and_list(qn: str) -> bool:
    return _is_count(qn) and _is_list_request(qn)


def _is_restrictive_output_request(qn: str) -> bool:
    return contains_any_phrase(qn, [
        "chi gom", "chi lay", "chi hien thi", "chi can", "chi dua ra",
        "gom cac cot", "gom nhung cot", "cac cot",
    ])


def _mentions_patient(qn: str) -> bool:
    return contains_any_phrase(qn, _PATIENT_TERMS)


def _mentions_doctor(qn: str) -> bool:
    return contains_any_phrase(qn, _DOCTOR_TERMS)


def _mentions_disease(qn: str) -> bool:
    return contains_any_phrase(qn, _DISEASE_TERMS)


def _extract_disease_group(qn: str) -> Optional[str]:
    for canonical, aliases in _DISEASE_GROUP_ALIASES.items():
        if contains_any_phrase(qn, aliases):
            return canonical
    match = re.search(r"nhom benh\s+([a-z0-9 ]{2,40})", qn)
    if match:
        value = match.group(1).strip()
        value = re.split(r"\b(trong|gan|cua|va|co|duoc|dang|da|theo)\b", value)[0].strip()
        if value:
            return value
    return None


def _sql_like_literal(value: str) -> str:
    return "'%" + str(value or "").replace("'", "''") + "%'"


def _add_outputs(spec: QuerySpec, columns: Iterable[str], *, required: bool = True) -> None:
    cols = list(columns)
    spec.hint_qualified_columns = _uniq([*spec.hint_qualified_columns, *cols])
    if required:
        spec.required_outputs = _uniq([*spec.required_outputs, *cols])


def _patient_lookup_columns(qn: str, question: str) -> List[str]:
    columns = list(_PATIENT_DEFAULT_OUTPUTS)
    if contains_any_phrase(qn, ["nhom mau", "mau a", "mau b", "mau ab", "mau o"]):
        columns.extend(_PATIENT_EXTENDED_OUTPUTS["blood"])
    if contains_any_phrase(qn, ["trang thai", "tinh trang"]):
        columns.extend(_PATIENT_EXTENDED_OUTPUTS["status"])
    if location_alias_matches(question):
        columns.extend(["benh_nhan.phuong_xa", "benh_nhan.tinh_thanh"])
    return _uniq(columns)


def _patient_where_clauses(qn: str, question: str) -> List[str]:
    clauses: List[str] = []
    if contains_any_phrase(qn, ["benh nhan nu", "gioi tinh nu", "la nu", "nu"]):
        clauses.append("bn.gioi_tinh = 'Nữ'")
    elif contains_any_phrase(qn, ["benh nhan nam", "gioi tinh nam", "la nam"]):
        clauses.append("bn.gioi_tinh = 'Nam'")

    blood_match = re.search(r"\b(?:nhom\s+mau|mau)\s+(ab|a|b|o)\b", qn)
    if blood_match:
        clauses.append(f"bn.nhom_mau = '{blood_match.group(1).upper()}'")

    for loc in location_alias_matches(question):
        filters = loc.get("filters") or {}
        if loc.get("key") == "thai_binh":
            # Thái Bình có rule riêng ở dưới vì cần phuong_xa_in theo dữ liệu sau sáp nhập.
            continue
        tinh_thanh = filters.get("tinh_thanh")
        if tinh_thanh:
            clauses.append("bn.tinh_thanh = '" + str(tinh_thanh).replace("'", "''") + "'")
    return _uniq(clauses)


def _patient_select_sql(columns: Iterable[str]) -> str:
    alias_map = {
        "benh_nhan.ma_benh_nhan": "bn.ma_benh_nhan",
        "benh_nhan.ho_ten": "bn.ho_ten",
        "benh_nhan.gioi_tinh": "bn.gioi_tinh",
        "benh_nhan.ngay_sinh": "bn.ngay_sinh",
        "benh_nhan.so_dien_thoai": "bn.so_dien_thoai",
        "benh_nhan.phuong_xa": "bn.phuong_xa",
        "benh_nhan.tinh_thanh": "bn.tinh_thanh",
        "benh_nhan.nhom_mau": "bn.nhom_mau",
        "benh_nhan.trang_thai": "bn.trang_thai",
    }
    selected = [alias_map[c] for c in columns if c in alias_map]
    return ",\n    ".join(selected)


def _build_patient_lookup_sql(columns: Iterable[str], clauses: Iterable[str], limit: Optional[int]) -> str:
    where_clause = ""
    conditions = list(clauses)
    if conditions:
        where_clause = "WHERE " + " AND ".join(conditions) + "\n"
    return (
        "SELECT\n"
        f"    {_patient_select_sql(columns)}\n"
        "FROM benh_nhan AS bn\n"
        f"{where_clause}"
        "ORDER BY bn.ma_benh_nhan ASC\n"
        f"{_select_limit(limit)};"
    )


def _build_patient_count_sql(clauses: Iterable[str]) -> str:
    conditions = list(clauses)
    where_clause = ""
    if conditions:
        where_clause = "\nWHERE " + " AND ".join(conditions)
    return f"SELECT COUNT(*) AS so_benh_nhan\nFROM benh_nhan AS bn{where_clause};"


def _extract_month_range(qn: str) -> Optional[tuple[str, str]]:
    patterns = [
        r"\bthang\s+(\d{1,2})\s+(?:nam\s+)?(20\d{2})\b",
        r"\b(\d{1,2})\s+(20\d{2})\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, qn)
        if not match:
            continue
        month = int(match.group(1))
        year = int(match.group(2))
        if not 1 <= month <= 12:
            continue
        next_month = month + 1
        next_year = year
        if next_month == 13:
            next_month = 1
            next_year += 1
        return f"{year:04d}-{month:02d}-01", f"{next_year:04d}-{next_month:02d}-01"
    return None


def _appointment_channel_value(qn: str) -> Optional[str]:
    if contains_any_phrase(qn, ["zalo"]):
        return "Zalo"
    if contains_any_phrase(qn, ["dien thoai", "phone", "goi dien"]):
        return "Điện thoại"
    if contains_any_phrase(qn, ["website", "web"]):
        return "Website"
    if contains_any_phrase(qn, ["truc tiep"]):
        return "Trực tiếp"
    return None


def _appointment_where_clauses(qn: str) -> List[str]:
    clauses: List[str] = []
    channel = _appointment_channel_value(qn)
    if channel:
        clauses.append("lhk.kenh_dat_lich = '" + channel.replace("'", "''") + "'")
    month_range = _extract_month_range(qn)
    if month_range:
        start, end = month_range
        clauses.append(f"lhk.ngay_gio_hen >= '{start}'")
        clauses.append(f"lhk.ngay_gio_hen < '{end}'")
    return clauses


def _build_appointment_list_sql(clauses: Iterable[str], limit: Optional[int]) -> str:
    conditions = list(clauses)
    where_clause = ""
    if conditions:
        where_clause = "WHERE " + " AND ".join(conditions) + "\n"
    return (
        "SELECT\n"
        "    lhk.ma_lich_hen,\n"
        "    bn.ho_ten AS ten_benh_nhan,\n"
        "    bs.ho_ten AS ten_bac_si,\n"
        "    pkham.ten_phong_kham,\n"
        "    lhk.ngay_gio_hen,\n"
        "    lhk.ly_do_kham,\n"
        "    lhk.kenh_dat_lich,\n"
        "    lhk.trang_thai\n"
        "FROM lich_hen_kham AS lhk\n"
        "JOIN benh_nhan AS bn ON lhk.ma_benh_nhan = bn.ma_benh_nhan\n"
        "JOIN bac_si AS bs ON lhk.ma_bac_si = bs.ma_bac_si\n"
        "JOIN phong_kham AS pkham ON lhk.ma_phong_kham = pkham.ma_phong_kham\n"
        f"{where_clause}"
        "ORDER BY lhk.ngay_gio_hen ASC, lhk.ma_lich_hen ASC\n"
        f"{_select_limit(limit)};"
    )


def _add_filter_notes(spec: QuerySpec, filters: List[AdvancedFilterMatch]) -> None:
    spec.filters = [f.to_dict() for f in filters]
    for f in filters:
        spec.hint_tables.extend(f.tables)
        spec.hint_qualified_columns.extend(f.columns)
        if f.note:
            spec.notes.append(f.note)


def _mentions_self(qn: str) -> bool:
    return contains_any_phrase(qn, [
        "cua toi", "toi", "cho toi", "thong tin ca nhan", "ho so cua toi",
        "lich hen cua toi", "phieu kham cua toi", "don thuoc cua toi",
        "ket qua xet nghiem cua toi", "vien phi cua toi", "bao hiem cua toi",
    ])


def _patient_self_query_spec(question: str, qn: str, limit: Optional[int]) -> QuerySpec | None:
    """Safe SQL cho các nút tra cứu nhanh của bệnh nhân.

    Các SQL này luôn đi qua access_control nên vẫn được chèn row-level filter theo
    ma_benh_nhan hiện tại. Mục tiêu là tránh phụ thuộc LLM cho các truy vấn cá nhân
    có JOIN qua bảng cha như phieu_kham/hoa_don.
    """

    if not _mentions_self(qn):
        return None

    if contains_any_phrase(qn, ["thong tin ca nhan", "thong tin cua toi", "ho so cua toi"]):
        spec = QuerySpec(question=question, intent="patient_self_profile", limit=limit)
        spec.hint_tables = ["benh_nhan"]
        spec.hint_qualified_columns = [
            "benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "benh_nhan.gioi_tinh",
            "benh_nhan.ngay_sinh", "benh_nhan.so_dien_thoai", "benh_nhan.email",
            "benh_nhan.so_cccd", "benh_nhan.dia_chi_chi_tiet", "benh_nhan.phuong_xa",
            "benh_nhan.tinh_thanh", "benh_nhan.nhom_mau", "benh_nhan.di_ung",
            "benh_nhan.tien_su_benh", "benh_nhan.trang_thai",
        ]
        spec.required_outputs = list(spec.hint_qualified_columns)
        spec.notes.append("Tra cứu hồ sơ cá nhân bệnh nhân: access_control sẽ giới hạn theo ma_benh_nhan đang đăng nhập.")
        spec.safe_sql = (
            "SELECT\n"
            "    bn.ma_benh_nhan,\n"
            "    bn.ho_ten,\n"
            "    bn.gioi_tinh,\n"
            "    bn.ngay_sinh,\n"
            "    bn.so_dien_thoai,\n"
            "    bn.email,\n"
            "    bn.so_cccd,\n"
            "    bn.dia_chi_chi_tiet,\n"
            "    bn.phuong_xa,\n"
            "    bn.tinh_thanh,\n"
            "    bn.nhom_mau,\n"
            "    bn.di_ung,\n"
            "    bn.tien_su_benh,\n"
            "    bn.trang_thai\n"
            "FROM benh_nhan AS bn\n"
            "ORDER BY bn.ma_benh_nhan ASC\n"
            "LIMIT 1;"
        )
        return _finalize_spec(spec)

    if contains_any_phrase(qn, ["bao hiem", "the bao hiem"]):
        spec = QuerySpec(question=question, intent="patient_self_insurance", limit=limit)
        spec.hint_tables = ["benh_nhan", "bao_hiem_benh_nhan", "cong_ty_bao_hiem"]
        spec.hint_qualified_columns = [
            "benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "bao_hiem_benh_nhan.so_the_bao_hiem",
            "cong_ty_bao_hiem.ten_cong_ty_bao_hiem", "cong_ty_bao_hiem.loai_bao_hiem",
            "bao_hiem_benh_nhan.ngay_bat_dau", "bao_hiem_benh_nhan.ngay_het_han",
            "bao_hiem_benh_nhan.muc_chi_tra_mac_dinh", "bao_hiem_benh_nhan.han_muc_nam",
            "bao_hiem_benh_nhan.so_tien_da_su_dung", "bao_hiem_benh_nhan.trang_thai",
        ]
        spec.required_outputs = list(spec.hint_qualified_columns)
        spec.notes.append("Tra cứu bảo hiểm cá nhân: JOIN bao_hiem_benh_nhan với benh_nhan và cong_ty_bao_hiem.")
        spec.safe_sql = (
            "SELECT\n"
            "    bn.ma_benh_nhan,\n"
            "    bn.ho_ten,\n"
            "    bhbn.so_the_bao_hiem,\n"
            "    cty.ten_cong_ty_bao_hiem,\n"
            "    cty.loai_bao_hiem,\n"
            "    bhbn.ngay_bat_dau,\n"
            "    bhbn.ngay_het_han,\n"
            "    bhbn.muc_chi_tra_mac_dinh,\n"
            "    bhbn.han_muc_nam,\n"
            "    bhbn.so_tien_da_su_dung,\n"
            "    bhbn.trang_thai\n"
            "FROM bao_hiem_benh_nhan AS bhbn\n"
            "JOIN benh_nhan AS bn ON bhbn.ma_benh_nhan = bn.ma_benh_nhan\n"
            "JOIN cong_ty_bao_hiem AS cty ON bhbn.ma_cong_ty_bao_hiem = cty.ma_cong_ty_bao_hiem\n"
            "ORDER BY bhbn.ngay_het_han DESC, bhbn.ma_bao_hiem_benh_nhan ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    if contains_any_phrase(qn, ["lich hen", "lich kham"]):
        spec = QuerySpec(question=question, intent="patient_self_appointments", limit=limit)
        spec.hint_tables = ["lich_hen_kham", "bac_si", "phong_kham"]
        spec.hint_qualified_columns = [
            "lich_hen_kham.ma_lich_hen", "lich_hen_kham.ngay_gio_hen", "lich_hen_kham.ly_do_kham",
            "bac_si.ho_ten", "phong_kham.ten_phong_kham", "lich_hen_kham.trang_thai",
            "lich_hen_kham.kenh_dat_lich",
        ]
        spec.required_outputs = list(spec.hint_qualified_columns)
        spec.safe_sql = (
            "SELECT\n"
            "    lhk.ma_lich_hen,\n"
            "    lhk.ngay_gio_hen,\n"
            "    lhk.ly_do_kham,\n"
            "    bs.ho_ten AS ten_bac_si,\n"
            "    pkham.ten_phong_kham,\n"
            "    lhk.trang_thai,\n"
            "    lhk.kenh_dat_lich\n"
            "FROM lich_hen_kham AS lhk\n"
            "JOIN bac_si AS bs ON lhk.ma_bac_si = bs.ma_bac_si\n"
            "JOIN phong_kham AS pkham ON lhk.ma_phong_kham = pkham.ma_phong_kham\n"
            "ORDER BY lhk.ngay_gio_hen DESC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    if contains_any_phrase(qn, ["phieu kham", "luot kham", "lan kham"]):
        spec = QuerySpec(question=question, intent="patient_self_examinations", limit=limit)
        spec.hint_tables = ["phieu_kham", "bac_si", "phong_kham"]
        spec.hint_qualified_columns = [
            "phieu_kham.ma_phieu_kham", "phieu_kham.ngay_gio_kham", "phieu_kham.trieu_chung",
            "phieu_kham.ket_luan_so_bo", "bac_si.ho_ten", "phong_kham.ten_phong_kham", "phieu_kham.trang_thai",
        ]
        spec.required_outputs = list(spec.hint_qualified_columns)
        spec.safe_sql = (
            "SELECT\n"
            "    pk.ma_phieu_kham,\n"
            "    pk.ngay_gio_kham,\n"
            "    pk.trieu_chung,\n"
            "    pk.ket_luan_so_bo,\n"
            "    bs.ho_ten AS ten_bac_si,\n"
            "    pkham.ten_phong_kham,\n"
            "    pk.trang_thai\n"
            "FROM phieu_kham AS pk\n"
            "JOIN bac_si AS bs ON pk.ma_bac_si = bs.ma_bac_si\n"
            "JOIN phong_kham AS pkham ON pk.ma_phong_kham = pkham.ma_phong_kham\n"
            "ORDER BY pk.ngay_gio_kham DESC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    if contains_any_phrase(qn, ["don thuoc", "thuoc cua toi", "toa thuoc"]):
        spec = QuerySpec(question=question, intent="patient_self_prescriptions", limit=limit)
        spec.hint_tables = ["phieu_kham", "don_thuoc", "chi_tiet_don_thuoc", "thuoc", "bac_si"]
        spec.hint_qualified_columns = [
            "don_thuoc.ma_don_thuoc", "don_thuoc.ngay_ke_don", "bac_si.ho_ten",
            "thuoc.ten_thuoc", "chi_tiet_don_thuoc.so_luong", "chi_tiet_don_thuoc.lieu_dung",
            "chi_tiet_don_thuoc.cach_dung", "chi_tiet_don_thuoc.so_ngay_dung", "don_thuoc.loi_dan",
            "don_thuoc.trang_thai", "phieu_kham.ma_benh_nhan",
        ]
        spec.required_outputs = list(spec.hint_qualified_columns)
        spec.notes.append("Đơn thuốc của bệnh nhân phải JOIN qua phieu_kham để access_control lọc theo ma_benh_nhan.")
        spec.safe_sql = (
            "SELECT\n"
            "    dt.ma_don_thuoc,\n"
            "    dt.ngay_ke_don,\n"
            "    bs.ho_ten AS ten_bac_si,\n"
            "    t.ten_thuoc,\n"
            "    ctdt.so_luong,\n"
            "    ctdt.lieu_dung,\n"
            "    ctdt.cach_dung,\n"
            "    ctdt.so_ngay_dung,\n"
            "    dt.loi_dan,\n"
            "    dt.trang_thai\n"
            "FROM don_thuoc AS dt\n"
            "JOIN phieu_kham AS pk ON dt.ma_phieu_kham = pk.ma_phieu_kham\n"
            "LEFT JOIN bac_si AS bs ON dt.ma_bac_si_ke_don = bs.ma_bac_si\n"
            "LEFT JOIN chi_tiet_don_thuoc AS ctdt ON dt.ma_don_thuoc = ctdt.ma_don_thuoc\n"
            "LEFT JOIN thuoc AS t ON ctdt.ma_thuoc = t.ma_thuoc\n"
            "ORDER BY dt.ngay_ke_don DESC, dt.ma_don_thuoc ASC, t.ten_thuoc ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    if contains_any_phrase(qn, ["xet nghiem", "ket qua xet nghiem", "can lam sang"]):
        spec = QuerySpec(question=question, intent="patient_self_lab_results", limit=limit)
        spec.hint_tables = ["phieu_kham", "chi_dinh_dich_vu", "dich_vu_y_te", "ket_qua_xet_nghiem"]
        spec.hint_qualified_columns = [
            "phieu_kham.ngay_gio_kham", "dich_vu_y_te.ten_dich_vu", "ket_qua_xet_nghiem.ten_chi_so",
            "ket_qua_xet_nghiem.gia_tri", "ket_qua_xet_nghiem.don_vi", "ket_qua_xet_nghiem.khoang_tham_chieu",
            "ket_qua_xet_nghiem.nhan_xet", "ket_qua_xet_nghiem.thoi_diem_co_ket_qua", "phieu_kham.ma_benh_nhan",
        ]
        spec.required_outputs = list(spec.hint_qualified_columns)
        spec.notes.append("Kết quả xét nghiệm của bệnh nhân phải JOIN qua chi_dinh_dich_vu và phieu_kham để lọc row-level.")
        spec.safe_sql = (
            "SELECT\n"
            "    pk.ngay_gio_kham,\n"
            "    dv.ten_dich_vu,\n"
            "    kq.ten_chi_so,\n"
            "    kq.gia_tri,\n"
            "    kq.don_vi,\n"
            "    kq.khoang_tham_chieu,\n"
            "    kq.nhan_xet,\n"
            "    kq.thoi_diem_co_ket_qua\n"
            "FROM ket_qua_xet_nghiem AS kq\n"
            "JOIN chi_dinh_dich_vu AS cd ON kq.ma_chi_dinh = cd.ma_chi_dinh\n"
            "JOIN phieu_kham AS pk ON cd.ma_phieu_kham = pk.ma_phieu_kham\n"
            "JOIN dich_vu_y_te AS dv ON cd.ma_dich_vu = dv.ma_dich_vu\n"
            "ORDER BY kq.thoi_diem_co_ket_qua DESC, dv.ten_dich_vu ASC, kq.ten_chi_so ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    if contains_any_phrase(qn, ["vien phi", "hoa don", "chi phi", "thanh toan", "con no", "no vien phi"]):
        debt_only = contains_any_phrase(qn, ["con no", "no vien phi", "chua thanh toan het", "chua tra het"])
        spec = QuerySpec(question=question, intent="patient_self_debt_status" if debt_only else "patient_self_bills", limit=limit)
        spec.hint_tables = ["hoa_don", "bao_hiem_benh_nhan"]
        spec.hint_qualified_columns = [
            "hoa_don.ma_hoa_don", "hoa_don.ngay_lap_hoa_don", "hoa_don.tong_tien",
            "hoa_don.tien_bao_hiem_duyet", "hoa_don.tien_benh_nhan_phai_tra",
            "hoa_don.tien_benh_nhan_da_tra", "hoa_don.so_tien_con_lai",
            "hoa_don.trang_thai_bao_hiem", "hoa_don.trang_thai_thanh_toan",
        ]
        spec.required_outputs = ["hoa_don.so_tien_con_lai"] if debt_only else list(spec.hint_qualified_columns)
        if debt_only:
            spec.answer_style = "count"
            spec.notes.append("Câu hỏi còn nợ viện phí cần trả tổng nợ, kể cả khi bằng 0, để không biến kết quả hợp lệ thành 'không tìm thấy bản ghi'.")
            spec.safe_sql = (
                "SELECT\n"
                "    COALESCE(SUM(hd.so_tien_con_lai), 0) AS tong_no_vien_phi\n"
                "FROM hoa_don AS hd;"
            )
        else:
            spec.safe_sql = (
                "SELECT\n"
                "    hd.ma_hoa_don,\n"
                "    hd.ngay_lap_hoa_don,\n"
                "    hd.tong_tien,\n"
                "    hd.tien_bao_hiem_duyet,\n"
                "    hd.tien_benh_nhan_phai_tra,\n"
                "    hd.tien_benh_nhan_da_tra,\n"
                "    hd.so_tien_con_lai,\n"
                "    hd.trang_thai_bao_hiem,\n"
                "    hd.trang_thai_thanh_toan\n"
                "FROM hoa_don AS hd\n"
                "ORDER BY hd.ngay_lap_hoa_don DESC, hd.ma_hoa_don ASC\n"
                f"{_select_limit(limit)};"
            )
        return _finalize_spec(spec)

    return None


def _mentions_doctor_self_scope(qn: str) -> bool:
    """Nhận diện câu hỏi bác sĩ đang hỏi trong phạm vi của chính mình.

    Hàm chỉ dùng tín hiệu ngôn ngữ về phạm vi cá nhân, không gắn cứng mã bác sĩ.
    Điều kiện row-level cụ thể vẫn do access_control thêm từ user_context.
    """

    return contains_any_phrase(qn, [
        "cua toi", "toi da", "toi phu trach", "toi ke", "toi chi dinh",
        "toi kham", "benh nhan toi", "lich kham cua toi", "don thuoc toi",
        "trong pham vi cua toi", "phu trach", "da ke", "da kham",
    ])


def _doctor_self_query_spec(question: str, qn: str, limit: Optional[int]) -> QuerySpec | None:
    """Safe SQL cho các truy vấn thường gặp của bác sĩ trong phạm vi tài khoản.

    Các SQL ở đây chỉ dựng đúng JOIN nghiệp vụ và bảng neo phân quyền. Hàm không
    gắn cứng BS001/BS002; access_control sẽ tự thêm điều kiện row-level theo
    ma_bac_si của tài khoản đăng nhập trước khi execute.
    """

    if not _mentions_doctor_self_scope(qn):
        return None

    if contains_any_phrase(qn, ["lich kham", "lich hen"]):
        spec = QuerySpec(question=question, intent="doctor_self_appointments", limit=limit)
        spec.hint_tables = ["lich_hen_kham", "benh_nhan", "phong_kham"]
        spec.hint_qualified_columns = [
            "lich_hen_kham.ma_lich_hen", "lich_hen_kham.ngay_gio_hen", "lich_hen_kham.ly_do_kham",
            "lich_hen_kham.trang_thai", "benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten",
            "phong_kham.ten_phong_kham", "lich_hen_kham.ma_bac_si",
        ]
        spec.required_outputs = list(spec.hint_qualified_columns)
        spec.notes.append("Lịch khám của bác sĩ phải dùng lich_hen_kham làm bảng neo để access_control lọc theo ma_bac_si hiện tại.")
        date_clause = "WHERE DATE(lhk.ngay_gio_hen) = CURRENT_DATE\n" if contains_any_phrase(qn, ["hom nay", "ngay hom nay"]) else ""
        spec.safe_sql = (
            "SELECT\n"
            "    lhk.ma_lich_hen,\n"
            "    lhk.ngay_gio_hen,\n"
            "    bn.ma_benh_nhan,\n"
            "    bn.ho_ten AS ten_benh_nhan,\n"
            "    pkham.ten_phong_kham,\n"
            "    lhk.ly_do_kham,\n"
            "    lhk.trang_thai\n"
            "FROM lich_hen_kham AS lhk\n"
            "JOIN benh_nhan AS bn ON lhk.ma_benh_nhan = bn.ma_benh_nhan\n"
            "JOIN phong_kham AS pkham ON lhk.ma_phong_kham = pkham.ma_phong_kham\n"
            f"{date_clause}"
            "ORDER BY lhk.ngay_gio_hen DESC, lhk.ma_lich_hen ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    disease_group = _extract_disease_group(qn)
    if _mentions_patient(qn) and ("nhom benh" in qn or disease_group is not None):
        spec = QuerySpec(question=question, intent="doctor_patients_by_disease_group", limit=limit)
        spec.hint_tables = ["phieu_kham", "benh_nhan", "chan_doan", "danh_muc_benh"]
        spec.hint_qualified_columns = [
            "benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "benh_nhan.gioi_tinh",
            "benh_nhan.ngay_sinh", "phieu_kham.ngay_gio_kham", "phieu_kham.ma_bac_si",
            "chan_doan.ma_icd10", "chan_doan.ten_chan_doan", "danh_muc_benh.nhom_benh",
        ]
        spec.required_outputs = list(spec.hint_qualified_columns)
        spec.notes.append("Bác sĩ tra cứu bệnh nhân theo nhóm bệnh phải JOIN qua phieu_kham để access_control giới hạn theo ma_bac_si hiện tại.")
        group_clause = f"WHERE LOWER(dmb.nhom_benh) LIKE {_sql_like_literal(disease_group)}\n" if disease_group else ""
        spec.safe_sql = (
            "SELECT DISTINCT\n"
            "    bn.ma_benh_nhan,\n"
            "    bn.ho_ten,\n"
            "    bn.gioi_tinh,\n"
            "    bn.ngay_sinh,\n"
            "    dmb.nhom_benh,\n"
            "    cd.ma_icd10,\n"
            "    cd.ten_chan_doan,\n"
            "    pk.ngay_gio_kham\n"
            "FROM phieu_kham AS pk\n"
            "JOIN benh_nhan AS bn ON pk.ma_benh_nhan = bn.ma_benh_nhan\n"
            "JOIN chan_doan AS cd ON cd.ma_phieu_kham = pk.ma_phieu_kham\n"
            "LEFT JOIN danh_muc_benh AS dmb ON dmb.ma_icd10 = cd.ma_icd10\n"
            f"{group_clause}"
            "ORDER BY pk.ngay_gio_kham DESC, bn.ma_benh_nhan ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    patient_list_context = contains_any_phrase(qn, ["da kham", "phu trach", "gan day", "benh nhan cua toi"])
    patient_detail_context = contains_any_phrase(qn, ["chan doan", "icd10", "xet nghiem", "ket qua xet nghiem", "can lam sang", "don thuoc", "toa thuoc"])
    if _mentions_patient(qn) and patient_list_context and not patient_detail_context:
        spec = QuerySpec(question=question, intent="doctor_self_patients", limit=limit)
        spec.hint_tables = ["phieu_kham", "benh_nhan"]
        spec.hint_qualified_columns = [
            "benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "benh_nhan.gioi_tinh",
            "benh_nhan.ngay_sinh", "benh_nhan.so_dien_thoai", "phieu_kham.ngay_gio_kham",
            "phieu_kham.ma_bac_si",
        ]
        spec.required_outputs = list(spec.hint_qualified_columns)
        spec.notes.append("Danh sách bệnh nhân của bác sĩ phải lấy qua phieu_kham để access_control lọc theo ma_bac_si hiện tại.")
        spec.safe_sql = (
            "SELECT\n"
            "    bn.ma_benh_nhan,\n"
            "    bn.ho_ten,\n"
            "    bn.gioi_tinh,\n"
            "    bn.ngay_sinh,\n"
            "    bn.so_dien_thoai,\n"
            "    MAX(pk.ngay_gio_kham) AS lan_kham_gan_nhat\n"
            "FROM phieu_kham AS pk\n"
            "JOIN benh_nhan AS bn ON pk.ma_benh_nhan = bn.ma_benh_nhan\n"
            "GROUP BY bn.ma_benh_nhan, bn.ho_ten, bn.gioi_tinh, bn.ngay_sinh, bn.so_dien_thoai\n"
            "ORDER BY lan_kham_gan_nhat DESC, bn.ma_benh_nhan ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    if contains_any_phrase(qn, ["chan doan", "icd10"]):
        spec = QuerySpec(question=question, intent="doctor_self_diagnoses", limit=limit)
        spec.hint_tables = ["phieu_kham", "benh_nhan", "chan_doan", "danh_muc_benh"]
        spec.hint_qualified_columns = [
            "benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "phieu_kham.ma_phieu_kham",
            "phieu_kham.ngay_gio_kham", "phieu_kham.ma_bac_si", "chan_doan.ma_icd10",
            "chan_doan.ten_chan_doan", "chan_doan.loai_chan_doan", "chan_doan.muc_do",
            "danh_muc_benh.nhom_benh",
        ]
        spec.required_outputs = list(spec.hint_qualified_columns)
        spec.notes.append("Chẩn đoán bệnh nhân của bác sĩ phải JOIN qua phieu_kham để access_control lọc theo ma_bac_si hiện tại.")
        spec.safe_sql = (
            "SELECT\n"
            "    bn.ma_benh_nhan,\n"
            "    bn.ho_ten AS ten_benh_nhan,\n"
            "    pk.ma_phieu_kham,\n"
            "    pk.ngay_gio_kham,\n"
            "    cd.ma_icd10,\n"
            "    cd.ten_chan_doan,\n"
            "    dmb.nhom_benh,\n"
            "    cd.loai_chan_doan,\n"
            "    cd.muc_do\n"
            "FROM chan_doan AS cd\n"
            "JOIN phieu_kham AS pk ON cd.ma_phieu_kham = pk.ma_phieu_kham\n"
            "JOIN benh_nhan AS bn ON pk.ma_benh_nhan = bn.ma_benh_nhan\n"
            "LEFT JOIN danh_muc_benh AS dmb ON dmb.ma_icd10 = cd.ma_icd10\n"
            "ORDER BY pk.ngay_gio_kham DESC, bn.ma_benh_nhan ASC, cd.ma_chan_doan ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    if contains_any_phrase(qn, ["xet nghiem", "ket qua xet nghiem", "can lam sang"]):
        spec = QuerySpec(question=question, intent="doctor_self_lab_results", limit=limit)
        spec.hint_tables = ["phieu_kham", "benh_nhan", "chi_dinh_dich_vu", "dich_vu_y_te", "ket_qua_xet_nghiem"]
        spec.hint_qualified_columns = [
            "benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "phieu_kham.ma_phieu_kham",
            "phieu_kham.ngay_gio_kham", "phieu_kham.ma_bac_si", "chi_dinh_dich_vu.ma_bac_si_chi_dinh",
            "dich_vu_y_te.ten_dich_vu", "ket_qua_xet_nghiem.ten_chi_so", "ket_qua_xet_nghiem.gia_tri",
            "ket_qua_xet_nghiem.don_vi", "ket_qua_xet_nghiem.khoang_tham_chieu",
            "ket_qua_xet_nghiem.nhan_xet", "ket_qua_xet_nghiem.thoi_diem_co_ket_qua",
        ]
        spec.required_outputs = list(spec.hint_qualified_columns)
        spec.notes.append("Kết quả xét nghiệm trong phạm vi bác sĩ phải JOIN qua phieu_kham/chi_dinh_dich_vu để access_control lọc theo ma_bac_si hiện tại.")
        spec.safe_sql = (
            "SELECT\n"
            "    bn.ma_benh_nhan,\n"
            "    bn.ho_ten AS ten_benh_nhan,\n"
            "    pk.ma_phieu_kham,\n"
            "    pk.ngay_gio_kham,\n"
            "    dv.ten_dich_vu,\n"
            "    kq.ten_chi_so,\n"
            "    kq.gia_tri,\n"
            "    kq.don_vi,\n"
            "    kq.khoang_tham_chieu,\n"
            "    kq.nhan_xet,\n"
            "    kq.thoi_diem_co_ket_qua\n"
            "FROM ket_qua_xet_nghiem AS kq\n"
            "JOIN chi_dinh_dich_vu AS cdv ON kq.ma_chi_dinh = cdv.ma_chi_dinh\n"
            "JOIN phieu_kham AS pk ON cdv.ma_phieu_kham = pk.ma_phieu_kham\n"
            "JOIN benh_nhan AS bn ON pk.ma_benh_nhan = bn.ma_benh_nhan\n"
            "JOIN dich_vu_y_te AS dv ON cdv.ma_dich_vu = dv.ma_dich_vu\n"
            "ORDER BY kq.thoi_diem_co_ket_qua DESC, bn.ma_benh_nhan ASC, dv.ten_dich_vu ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    if contains_any_phrase(qn, ["don thuoc", "toa thuoc", "thuoc da ke", "da ke"]):
        spec = QuerySpec(question=question, intent="doctor_self_prescriptions", limit=limit)
        spec.hint_tables = ["don_thuoc", "phieu_kham", "benh_nhan", "chi_tiet_don_thuoc", "thuoc"]
        spec.hint_qualified_columns = [
            "don_thuoc.ma_don_thuoc", "don_thuoc.ngay_ke_don", "don_thuoc.ma_bac_si_ke_don",
            "phieu_kham.ma_phieu_kham", "phieu_kham.ma_bac_si", "benh_nhan.ma_benh_nhan",
            "benh_nhan.ho_ten", "thuoc.ten_thuoc", "chi_tiet_don_thuoc.so_luong",
            "chi_tiet_don_thuoc.lieu_dung", "chi_tiet_don_thuoc.cach_dung",
            "chi_tiet_don_thuoc.so_ngay_dung", "don_thuoc.loi_dan", "don_thuoc.trang_thai",
        ]
        spec.required_outputs = list(spec.hint_qualified_columns)
        spec.notes.append("Đơn thuốc bác sĩ đã kê phải dùng don_thuoc.ma_bac_si_ke_don, không lấy ma_bac_si_ke_don từ chi_tiet_don_thuoc.")
        spec.safe_sql = (
            "SELECT\n"
            "    dt.ma_don_thuoc,\n"
            "    dt.ngay_ke_don,\n"
            "    bn.ma_benh_nhan,\n"
            "    bn.ho_ten AS ten_benh_nhan,\n"
            "    t.ten_thuoc,\n"
            "    ctdt.so_luong,\n"
            "    ctdt.lieu_dung,\n"
            "    ctdt.cach_dung,\n"
            "    ctdt.so_ngay_dung,\n"
            "    dt.loi_dan,\n"
            "    dt.trang_thai\n"
            "FROM don_thuoc AS dt\n"
            "JOIN phieu_kham AS pk ON dt.ma_phieu_kham = pk.ma_phieu_kham\n"
            "JOIN benh_nhan AS bn ON pk.ma_benh_nhan = bn.ma_benh_nhan\n"
            "LEFT JOIN chi_tiet_don_thuoc AS ctdt ON dt.ma_don_thuoc = ctdt.ma_don_thuoc\n"
            "LEFT JOIN thuoc AS t ON ctdt.ma_thuoc = t.ma_thuoc\n"
            "ORDER BY dt.ngay_ke_don DESC, dt.ma_don_thuoc ASC, t.ten_thuoc ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    return None


def _context_role(user_context: Optional[Dict[str, Any]]) -> Optional[str]:
    if user_context is None:
        return None
    role = str(user_context.get("role") or user_context.get("vai_tro") or "").strip()
    if role in {"receptionist", "cashier"}:
        return "front_desk"
    return role or "anonymous"


def infer_query_spec(question: str, user_context: Optional[Dict[str, Any]] = None) -> QuerySpec:
    qn = norm_text(question)
    limit = infer_requested_limit(question)
    filters = match_advanced_filters(question)
    spec = QuerySpec(question=question, limit=limit)
    _add_filter_notes(spec, filters)

    is_count_query = _is_count(qn)
    count_and_list_query = _is_count_and_list(qn)
    if count_and_list_query:
        spec.intent = "count_and_list"
        spec.answer_style = "table"
    elif is_count_query:
        spec.intent = "count"
        spec.answer_style = "count"

    # Chỉ route câu "của tôi" sang safe SQL bệnh nhân khi biết user là patient.
    # Nếu user_context bị bỏ trống (unit test/CLI cũ), giữ hành vi legacy để không
    # phá các luồng debug không truyền context.
    role = _context_role(user_context)
    if role in {None, "patient"}:
        patient_self_spec = _patient_self_query_spec(question, qn, limit)
        if patient_self_spec is not None:
            return patient_self_spec

    # Route các câu bác sĩ hỏi trong phạm vi của mình sang safe SQL có bảng neo
    # phân quyền. Không hard-code mã bác sĩ; access_control sẽ tự chèn từ session.
    if role == "doctor":
        doctor_self_spec = _doctor_self_query_spec(question, qn, limit)
        if doctor_self_spec is not None:
            return doctor_self_spec

    # 1) Bác sĩ: trạng thái làm việc và số phiếu khám là nghiệp vụ của bảng bac_si/phieu_kham,
    # không suy luận qua tai_khoan nếu câu hỏi không hỏi trực tiếp về tài khoản.
    if _mentions_doctor(qn) and contains_any_phrase(qn, ["moi bac si", "theo bac si", "da kham bao nhieu", "bao nhieu phieu kham", "so phieu kham", "so luot kham"]):
        spec.intent = "doctor_exam_count"
        spec.answer_style = "table"
        spec.hint_tables = _uniq(["bac_si", "phieu_kham", *spec.hint_tables])
        _add_outputs(spec, ["bac_si.ma_bac_si", "bac_si.ho_ten", "phieu_kham.ma_phieu_kham"])
        spec.group_by = ["bac_si.ma_bac_si", "bac_si.ho_ten"]
        spec.order_by = ["so_phieu_kham DESC", "bac_si.ma_bac_si ASC"]
        spec.notes.append("Bác sĩ đã khám bao nhiêu phiếu khám: đếm phieu_kham.ma_phieu_kham theo phieu_kham.ma_bac_si; không dùng chi_dinh_dich_vu.ma_bac_si_chi_dinh.")
        spec.safe_sql = (
            "SELECT\n"
            "    bs.ma_bac_si,\n"
            "    bs.ho_ten AS ten_bac_si,\n"
            "    COUNT(pk.ma_phieu_kham) AS so_phieu_kham\n"
            "FROM bac_si AS bs\n"
            "LEFT JOIN phieu_kham AS pk ON bs.ma_bac_si = pk.ma_bac_si\n"
            "GROUP BY bs.ma_bac_si, bs.ho_ten\n"
            "ORDER BY so_phieu_kham DESC, bs.ma_bac_si ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    if _mentions_doctor(qn) and contains_any_phrase(qn, ["dang lam viec", "con lam viec", "trang thai lam viec"]):
        spec.intent = "doctor_status_lookup"
        spec.answer_style = "table"
        spec.hint_tables = _uniq(["bac_si", *spec.hint_tables])
        _add_outputs(spec, _DOCTOR_DEFAULT_OUTPUTS)
        spec.notes.append("Câu hỏi nghiệp vụ về bác sĩ đang làm việc dùng bac_si.trang_thai = 'Đang làm việc', không JOIN tai_khoan.")
        spec.safe_sql = (
            "SELECT\n"
            "    bs.ma_bac_si,\n"
            "    bs.ho_ten,\n"
            "    bs.gioi_tinh,\n"
            "    bs.ngay_sinh,\n"
            "    bs.so_dien_thoai,\n"
            "    bs.hoc_vi,\n"
            "    bs.hoc_ham,\n"
            "    bs.so_nam_kinh_nghiem,\n"
            "    bs.trang_thai\n"
            "FROM bac_si AS bs\n"
            "WHERE bs.trang_thai = 'Đang làm việc'\n"
            "ORDER BY bs.ma_bac_si ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    # 2) Thuốc tồn kho dưới X / thấp hơn ngưỡng cảnh báo.
    if contains_any_phrase(qn, _DRUG_TERMS) and contains_any_phrase(qn, ["ton kho", "con ton", "so luong ton", "sap het", "duoi nguong", "canh bao"]):
        spec.intent = "low_drug_stock"
        spec.hint_tables = _uniq(["thuoc", *spec.hint_tables])
        spec.hint_qualified_columns = _uniq([
            "thuoc.ma_thuoc", "thuoc.ten_thuoc", "thuoc.so_luong_ton", "thuoc.nguong_canh_bao_ton", *spec.hint_qualified_columns
        ])
        spec.required_outputs = ["thuoc.ma_thuoc", "thuoc.ten_thuoc", "thuoc.so_luong_ton", "thuoc.nguong_canh_bao_ton"]
        spec.notes.append("Khi liệt kê thuốc tồn kho, phải trả mã thuốc, tên thuốc, số lượng tồn và ngưỡng cảnh báo.")
        spec.order_by = ["thuoc.so_luong_ton ASC", "thuoc.ma_thuoc ASC"]
        threshold = extract_threshold_int(question)
        if contains_any_phrase(qn, ["duoi nguong", "canh bao ton kho", "nguong canh bao"]):
            spec.safe_sql = (
                "SELECT\n"
                "    t.ma_thuoc,\n"
                "    t.ten_thuoc,\n"
                "    t.so_luong_ton,\n"
                "    t.nguong_canh_bao_ton\n"
                "FROM thuoc AS t\n"
                "WHERE t.so_luong_ton <= t.nguong_canh_bao_ton\n"
                "ORDER BY t.so_luong_ton ASC, t.ma_thuoc ASC\n"
                f"{_select_limit(limit)};"
            )
        elif threshold is not None:
            spec.safe_sql = (
                "SELECT\n"
                "    t.ma_thuoc,\n"
                "    t.ten_thuoc,\n"
                "    t.so_luong_ton,\n"
                "    t.nguong_canh_bao_ton\n"
                "FROM thuoc AS t\n"
                f"WHERE t.so_luong_ton < {threshold}\n"
                "ORDER BY t.so_luong_ton ASC, t.ma_thuoc ASC\n"
                f"{_select_limit(limit)};"
            )
        return _finalize_spec(spec)

    # 2) Danh mục bệnh và tra cứu bệnh nhân theo nhóm bệnh.
    disease_catalog_request = contains_any_phrase(qn, ["danh muc benh", "bang benh", "ma icd10", "icd10", "nhom benh dang ap dung"])
    if disease_catalog_request and not _mentions_patient(qn):
        spec.intent = "disease_catalog_lookup"
        spec.hint_tables = _uniq(["danh_muc_benh", *spec.hint_tables])
        _add_outputs(spec, [
            "danh_muc_benh.ma_benh", "danh_muc_benh.ma_icd10", "danh_muc_benh.ten_benh",
            "danh_muc_benh.nhom_benh", "danh_muc_benh.trang_thai",
        ])
        spec.notes.append("Danh mục bệnh là bảng tham chiếu chuẩn hóa ICD10/nhóm bệnh; chỉ xem, không sửa qua NL2SQL.")
        spec.safe_sql = (
            "SELECT\n"
            "    dmb.ma_benh,\n"
            "    dmb.ma_icd10,\n"
            "    dmb.ten_benh,\n"
            "    dmb.nhom_benh,\n"
            "    dmb.trang_thai\n"
            "FROM danh_muc_benh AS dmb\n"
            "WHERE dmb.trang_thai = 'Đang áp dụng'\n"
            "ORDER BY dmb.nhom_benh ASC, dmb.ma_icd10 ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    disease_group = _extract_disease_group(qn)
    disease_patient_request = _mentions_patient(qn) and ("nhom benh" in qn or disease_group is not None)
    if disease_patient_request:
        spec.intent = "patients_by_disease_group"
        spec.answer_style = "count" if is_count_query else "table"
        spec.hint_tables = _uniq(["benh_nhan", "phieu_kham", "chan_doan", "danh_muc_benh", *spec.hint_tables])
        _add_outputs(spec, [
            "benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "benh_nhan.gioi_tinh", "benh_nhan.ngay_sinh",
            "phieu_kham.ngay_gio_kham", "chan_doan.ma_icd10", "chan_doan.ten_chan_doan",
            "danh_muc_benh.nhom_benh",
        ])
        spec.notes.append("Tra cứu bệnh nhân theo nhóm bệnh: JOIN benh_nhan -> phieu_kham -> chan_doan -> danh_muc_benh qua ma_icd10.")
        if disease_group:
            group_like = _sql_like_literal(disease_group)
            if is_count_query:
                spec.safe_sql = (
                    "SELECT COUNT(DISTINCT bn.ma_benh_nhan) AS so_benh_nhan\n"
                    "FROM benh_nhan AS bn\n"
                    "JOIN phieu_kham AS pk ON pk.ma_benh_nhan = bn.ma_benh_nhan\n"
                    "JOIN chan_doan AS cd ON cd.ma_phieu_kham = pk.ma_phieu_kham\n"
                    "JOIN danh_muc_benh AS dmb ON dmb.ma_icd10 = cd.ma_icd10\n"
                    f"WHERE LOWER(dmb.nhom_benh) LIKE {group_like};"
                )
            else:
                spec.safe_sql = (
                    "SELECT DISTINCT\n"
                    "    bn.ma_benh_nhan,\n"
                    "    bn.ho_ten,\n"
                    "    bn.gioi_tinh,\n"
                    "    bn.ngay_sinh,\n"
                    "    dmb.nhom_benh,\n"
                    "    cd.ma_icd10,\n"
                    "    cd.ten_chan_doan,\n"
                    "    pk.ngay_gio_kham\n"
                    "FROM benh_nhan AS bn\n"
                    "JOIN phieu_kham AS pk ON pk.ma_benh_nhan = bn.ma_benh_nhan\n"
                    "JOIN chan_doan AS cd ON cd.ma_phieu_kham = pk.ma_phieu_kham\n"
                    "JOIN danh_muc_benh AS dmb ON dmb.ma_icd10 = cd.ma_icd10\n"
                    f"WHERE LOWER(dmb.nhom_benh) LIKE {group_like}\n"
                    "ORDER BY pk.ngay_gio_kham DESC, bn.ma_benh_nhan ASC\n"
                    f"{_select_limit(limit)};"
                )
        return _finalize_spec(spec)

    # 2) Dịch vụ danh mục không được bảo hiểm.
    service_uncovered = contains_any_phrase(qn, _SERVICE_TERMS) and contains_any_phrase(qn, [
        "khong duoc bao hiem", "khong co bao hiem", "khong bao hiem", "bao hiem khong chi tra", "khong duoc bao hiem chi tra"
    ])
    billed_context = contains_any_phrase(qn, ["phat sinh", "hoa don", "dong phi", "khoan phi", "da su dung", "da lam", "benh nhan nao", "ai"])
    if service_uncovered and not billed_context:
        spec.intent = "uncovered_service_catalog"
        spec.hint_tables = _uniq(["dich_vu_y_te", *spec.hint_tables])
        spec.hint_qualified_columns = _uniq([
            "dich_vu_y_te.ma_dich_vu", "dich_vu_y_te.ten_dich_vu", "dich_vu_y_te.nhom_dich_vu", "dich_vu_y_te.don_gia", "dich_vu_y_te.co_bao_hiem", *spec.hint_qualified_columns
        ])
        spec.required_outputs = ["dich_vu_y_te.ma_dich_vu", "dich_vu_y_te.ten_dich_vu", "dich_vu_y_te.nhom_dich_vu", "dich_vu_y_te.don_gia", "dich_vu_y_te.co_bao_hiem"]
        spec.notes.append("Câu hỏi danh mục dịch vụ không bảo hiểm: chỉ dùng dich_vu_y_te.co_bao_hiem = 0, không JOIN hóa đơn để tránh lặp.")
        spec.safe_sql = (
            "SELECT\n"
            "    dv.ma_dich_vu,\n"
            "    dv.ten_dich_vu,\n"
            "    dv.nhom_dich_vu,\n"
            "    dv.don_gia,\n"
            "    dv.co_bao_hiem\n"
            "FROM dich_vu_y_te AS dv\n"
            "WHERE dv.co_bao_hiem = 0\n"
            "ORDER BY dv.ma_dich_vu ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    if service_uncovered and billed_context:
        spec.intent = "uncovered_billed_item"
        spec.hint_tables = _uniq(["benh_nhan", "hoa_don", "chi_tiet_hoa_don", "dich_vu_y_te", *spec.hint_tables])
        spec.hint_qualified_columns = _uniq([
            "benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "hoa_don.ma_hoa_don", "chi_tiet_hoa_don.duoc_bao_hiem_chi_tra", "dich_vu_y_te.ten_dich_vu", "chi_tiet_hoa_don.mo_ta", "chi_tiet_hoa_don.thanh_tien", *spec.hint_qualified_columns
        ])
        spec.required_outputs = ["benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "hoa_don.ma_hoa_don", "dich_vu_y_te.ten_dich_vu", "chi_tiet_hoa_don.thanh_tien"]
        spec.notes.append("Dịch vụ/dòng phí phát sinh không được bảo hiểm: dùng chi_tiet_hoa_don.duoc_bao_hiem_chi_tra = 0 và DISTINCT để tránh lặp dịch vụ.")
        spec.safe_sql = (
            "SELECT DISTINCT\n"
            "    bn.ma_benh_nhan,\n"
            "    bn.ho_ten,\n"
            "    hd.ma_hoa_don,\n"
            "    COALESCE(dv.ma_dich_vu, cthd.ma_dich_vu) AS ma_dich_vu,\n"
            "    COALESCE(dv.ten_dich_vu, cthd.mo_ta) AS ten_dich_vu,\n"
            "    cthd.thanh_tien\n"
            "FROM chi_tiet_hoa_don AS cthd\n"
            "JOIN hoa_don AS hd ON cthd.ma_hoa_don = hd.ma_hoa_don\n"
            "JOIN benh_nhan AS bn ON hd.ma_benh_nhan = bn.ma_benh_nhan\n"
            "LEFT JOIN dich_vu_y_te AS dv ON cthd.ma_dich_vu = dv.ma_dich_vu\n"
            "WHERE cthd.loai_muc_phi = 'Dịch vụ'\n"
            "  AND cthd.duoc_bao_hiem_chi_tra = 0\n"
            "ORDER BY bn.ma_benh_nhan ASC, hd.ma_hoa_don ASC, ten_dich_vu ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    # 3) Bệnh nhân còn nợ viện phí.
    if contains_any_phrase(qn, ["con no", "no vien phi", "chua thanh toan het", "chua tra het"]):
        spec.intent = "patient_debt"
        spec.hint_tables = _uniq(["benh_nhan", "hoa_don", *spec.hint_tables])
        spec.hint_qualified_columns = _uniq([
            "benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "hoa_don.ma_hoa_don", "hoa_don.tong_tien", "hoa_don.tien_benh_nhan_phai_tra", "hoa_don.tien_benh_nhan_da_tra", "hoa_don.so_tien_con_lai", "hoa_don.trang_thai_thanh_toan", *spec.hint_qualified_columns
        ])
        spec.required_outputs = ["benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "hoa_don.ma_hoa_don", "hoa_don.tong_tien", "hoa_don.tien_benh_nhan_phai_tra", "hoa_don.tien_benh_nhan_da_tra", "hoa_don.so_tien_con_lai", "hoa_don.trang_thai_thanh_toan"]
        spec.notes.append("Còn nợ viện phí bắt buộc lọc hoa_don.so_tien_con_lai > 0.")
        if is_count_query:
            spec.safe_sql = (
                "SELECT COUNT(DISTINCT bn.ma_benh_nhan) AS so_benh_nhan_con_no\n"
                "FROM hoa_don AS hd\n"
                "JOIN benh_nhan AS bn ON hd.ma_benh_nhan = bn.ma_benh_nhan\n"
                "WHERE hd.so_tien_con_lai > 0;"
            )
        else:
            spec.safe_sql = (
                "SELECT\n"
                "    bn.ma_benh_nhan,\n"
                "    bn.ho_ten,\n"
                "    hd.ma_hoa_don,\n"
                "    hd.tong_tien,\n"
                "    hd.tien_benh_nhan_phai_tra,\n"
                "    hd.tien_benh_nhan_da_tra,\n"
                "    hd.so_tien_con_lai,\n"
                "    hd.trang_thai_thanh_toan\n"
                "FROM hoa_don AS hd\n"
                "JOIN benh_nhan AS bn ON hd.ma_benh_nhan = bn.ma_benh_nhan\n"
                "WHERE hd.so_tien_con_lai > 0\n"
                "ORDER BY hd.so_tien_con_lai DESC, bn.ma_benh_nhan ASC\n"
                f"{_select_limit(limit)};"
            )
        return _finalize_spec(spec)

    # 4) Bảo hiểm từ chối.
    if contains_any_phrase(qn, ["bao hiem tu choi", "tu choi bao hiem", "ly do tu choi bao hiem", "khong duoc bao hiem duyet"]):
        spec.intent = "insurance_denied"
        spec.hint_tables = _uniq(["benh_nhan", "hoa_don", *spec.hint_tables])
        spec.hint_qualified_columns = _uniq([
            "benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "hoa_don.ma_hoa_don", "hoa_don.tien_bao_hiem_duyet", "hoa_don.tien_bao_hiem_tu_choi", "hoa_don.ly_do_tu_choi_bao_hiem", "hoa_don.trang_thai_bao_hiem", *spec.hint_qualified_columns
        ])
        spec.required_outputs = ["benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "hoa_don.ma_hoa_don", "hoa_don.tien_bao_hiem_duyet", "hoa_don.tien_bao_hiem_tu_choi", "hoa_don.ly_do_tu_choi_bao_hiem", "hoa_don.trang_thai_bao_hiem"]
        spec.notes.append("Bảo hiểm từ chối: dùng tien_bao_hiem_tu_choi > 0 hoặc ly_do_tu_choi_bao_hiem IS NOT NULL.")
        spec.safe_sql = (
            "SELECT\n"
            "    bn.ma_benh_nhan,\n"
            "    bn.ho_ten,\n"
            "    hd.ma_hoa_don,\n"
            "    hd.tien_bao_hiem_duyet,\n"
            "    hd.tien_bao_hiem_tu_choi,\n"
            "    hd.ly_do_tu_choi_bao_hiem,\n"
            "    hd.trang_thai_bao_hiem\n"
            "FROM hoa_don AS hd\n"
            "JOIN benh_nhan AS bn ON hd.ma_benh_nhan = bn.ma_benh_nhan\n"
            "WHERE hd.tien_bao_hiem_tu_choi > 0\n"
            "   OR hd.ly_do_tu_choi_bao_hiem IS NOT NULL\n"
            "ORDER BY hd.tien_bao_hiem_tu_choi DESC, hd.ma_hoa_don ASC\n"
            f"{_select_limit(limit)};"
        )
        return _finalize_spec(spec)

    # 5) Thái Bình theo mapping hiện hành.
    locations = location_alias_matches(question)
    if any(x.get("key") == "thai_binh" for x in locations):
        spec.intent = "patient_location"
        spec.hint_tables = _uniq(["benh_nhan", *spec.hint_tables])
        spec.hint_qualified_columns = _uniq(["benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "benh_nhan.so_dien_thoai", "benh_nhan.phuong_xa", "benh_nhan.tinh_thanh", *spec.hint_qualified_columns])
        spec.required_outputs = ["benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "benh_nhan.so_dien_thoai", "benh_nhan.phuong_xa", "benh_nhan.tinh_thanh"]
        wards = thai_binh_wards()
        spec.notes.append("Thái Bình trong dữ liệu mẫu được map sang tinh_thanh = 'Tỉnh Hưng Yên' và phuong_xa thuộc danh sách xã/phường Thái Bình cũ.")
        if wards:
            spec.safe_sql = (
                "SELECT\n"
                "    bn.ma_benh_nhan,\n"
                "    bn.ho_ten,\n"
                "    bn.so_dien_thoai,\n"
                "    bn.phuong_xa,\n"
                "    bn.tinh_thanh\n"
                "FROM benh_nhan AS bn\n"
                "WHERE bn.tinh_thanh = 'Tỉnh Hưng Yên'\n"
                f"  AND bn.phuong_xa IN ({_sql_list(wards)})\n"
                "ORDER BY bn.ma_benh_nhan ASC\n"
                f"{_select_limit(limit)};"
            )
        return _finalize_spec(spec)

    # 6) Bệnh nhân: liệt kê/đếm theo thuộc tính thông dụng.
    patient_secondary_context = contains_any_phrase(qn, ["lich hen", "lich kham", "dat lich", "phieu kham", "don thuoc", "xet nghiem", "hoa don", "vien phi", "bao hiem"])
    if _mentions_patient(qn) and not patient_secondary_context and not _is_restrictive_output_request(qn):
        columns = _patient_lookup_columns(qn, question)
        clauses = _patient_where_clauses(qn, question)
        clinical_or_billing_context = contains_any_phrase(qn, ["huyet ap", "bmi", "sinh hieu", "vien phi", "hoa don", "bao hiem", "lich hen", "phieu kham", "don thuoc", "xet nghiem"])
        if columns and (clauses or _is_list_request(qn) or count_and_list_query or (is_count_query and not clinical_or_billing_context)):
            spec.intent = "patient_lookup" if not is_count_query else ("count_and_list" if count_and_list_query else "patient_count")
            spec.hint_tables = _uniq(["benh_nhan", *spec.hint_tables])
            _add_outputs(spec, columns)
            if clauses:
                spec.notes.append("Khi lọc bệnh nhân theo giới tính, nhóm máu hoặc địa phương, cột dùng để lọc phải xuất hiện trong SELECT để dễ kiểm tra kết quả.")
            if is_count_query and not count_and_list_query:
                spec.required_outputs = ["benh_nhan.ma_benh_nhan"]
                spec.safe_sql = _build_patient_count_sql(clauses)
            else:
                spec.safe_sql = _build_patient_lookup_sql(columns, clauses, limit)
            return _finalize_spec(spec)

    # 7) Lịch hẹn: kênh đặt lịch vs người đặt lịch.
    if contains_any_phrase(qn, ["kenh dat lich", "dat lich qua", "dat qua"]):
        spec.intent = "appointment_channel"
        spec.hint_tables = _uniq(["lich_hen_kham", "benh_nhan", "bac_si", "phong_kham", *spec.hint_tables])
        _add_outputs(spec, _APPOINTMENT_DEFAULT_OUTPUTS)
        spec.notes.append("Kênh đặt lịch = lich_hen_kham.kenh_dat_lich, không dùng nguoi_dat_lich. Khi liệt kê lịch hẹn phải kèm bệnh nhân, bác sĩ, phòng khám, lý do khám, ngày giờ hẹn, kênh và trạng thái nếu người dùng không yêu cầu giới hạn cột.")
        if is_count_query or contains_any_phrase(qn, ["thong ke", "theo kenh", "moi kenh"]):
            spec.required_outputs = ["lich_hen_kham.kenh_dat_lich"]
            spec.safe_sql = (
                "SELECT\n"
                "    lhk.kenh_dat_lich,\n"
                "    COUNT(*) AS so_luot_dat_lich\n"
                "FROM lich_hen_kham AS lhk\n"
                "GROUP BY lhk.kenh_dat_lich\n"
                "ORDER BY so_luot_dat_lich DESC, lhk.kenh_dat_lich ASC;"
            )
        else:
            spec.safe_sql = _build_appointment_list_sql(_appointment_where_clauses(qn), limit)
        return _finalize_spec(spec)

    if contains_any_phrase(qn, ["nguoi dat lich", "ai dat lich"]):
        spec.intent = "appointment_booker"
        spec.hint_tables = _uniq(["benh_nhan", "lich_hen_kham", *spec.hint_tables])
        spec.hint_qualified_columns = _uniq(["lich_hen_kham.nguoi_dat_lich", "lich_hen_kham.kenh_dat_lich", "lich_hen_kham.ngay_gio_hen", "benh_nhan.ho_ten", *spec.hint_qualified_columns])
        spec.required_outputs = ["lich_hen_kham.ma_lich_hen", "benh_nhan.ho_ten", "lich_hen_kham.ngay_gio_hen", "lich_hen_kham.nguoi_dat_lich", "lich_hen_kham.kenh_dat_lich"]
        spec.notes.append("Người đặt lịch = lich_hen_kham.nguoi_dat_lich, không dùng kenh_dat_lich.")
        return _finalize_spec(spec)

    if contains_any_phrase(qn, _APPOINTMENT_TERMS) and not _is_restrictive_output_request(qn):
        spec.intent = "appointment_list" if not is_count_query else ("count_and_list" if count_and_list_query else "appointment_count")
        spec.hint_tables = _uniq(["lich_hen_kham", "benh_nhan", "bac_si", "phong_kham", *spec.hint_tables])
        _add_outputs(spec, _APPOINTMENT_DEFAULT_OUTPUTS)
        spec.notes.append("Khi liệt kê lịch hẹn phải kèm bệnh nhân, bác sĩ, phòng khám, lý do khám, ngày giờ hẹn, kênh đặt lịch và trạng thái nếu người dùng không yêu cầu giới hạn cột.")
        clauses = _appointment_where_clauses(qn)
        if is_count_query and not count_and_list_query:
            where_clause = ("\nWHERE " + " AND ".join(clauses)) if clauses else ""
            spec.required_outputs = ["lich_hen_kham.ma_lich_hen"]
            spec.safe_sql = f"SELECT COUNT(*) AS so_luot_dat_lich\nFROM lich_hen_kham AS lhk{where_clause};"
        else:
            spec.safe_sql = _build_appointment_list_sql(clauses, limit)
        return _finalize_spec(spec)

    # 8) Sinh hiệu / BMI / huyết áp.
    if contains_any_phrase(qn, ["bmi", "chi so khoi co the", "thua can", "beo phi", "gay"]):
        spec.intent = "bmi"
        spec.hint_tables = _uniq(["benh_nhan", "phieu_kham", "sinh_hieu", *spec.hint_tables])
        spec.hint_qualified_columns = _uniq(["benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "sinh_hieu.bmi", "sinh_hieu.chieu_cao_cm", "sinh_hieu.can_nang_kg", *spec.hint_qualified_columns])
        spec.required_outputs = ["benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "sinh_hieu.bmi", "sinh_hieu.chieu_cao_cm", "sinh_hieu.can_nang_kg"]
        spec.notes.append("BMI đã lưu ở sinh_hieu.bmi; chỉ tự tính BMI khi câu hỏi yêu cầu tính lại.")
        return _finalize_spec(spec)

    if contains_any_phrase(qn, ["huyet ap", "tam thu", "tam truong"]):
        spec.intent = "blood_pressure"
        spec.hint_tables = _uniq(["benh_nhan", "phieu_kham", "sinh_hieu", *spec.hint_tables])
        spec.hint_qualified_columns = _uniq(["benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "sinh_hieu.huyet_ap_tam_thu", "sinh_hieu.huyet_ap_tam_truong", "sinh_hieu.thoi_diem_do", *spec.hint_qualified_columns])
        spec.required_outputs = ["benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten", "sinh_hieu.huyet_ap_tam_thu", "sinh_hieu.huyet_ap_tam_truong", "sinh_hieu.thoi_diem_do"]
        if contains_any_phrase(qn, ["cao", "tang huyet ap", "cao huyet ap"]):
            spec.notes.append("Huyết áp cao tham khảo: tâm thu >= 140 hoặc tâm trương >= 90.")
            spec.safe_sql = (
                "SELECT\n"
                "    bn.ma_benh_nhan,\n"
                "    bn.ho_ten,\n"
                "    sh.huyet_ap_tam_thu,\n"
                "    sh.huyet_ap_tam_truong,\n"
                "    sh.thoi_diem_do\n"
                "FROM sinh_hieu AS sh\n"
                "JOIN phieu_kham AS pk ON sh.ma_phieu_kham = pk.ma_phieu_kham\n"
                "JOIN benh_nhan AS bn ON pk.ma_benh_nhan = bn.ma_benh_nhan\n"
                "WHERE sh.huyet_ap_tam_thu >= 140 OR sh.huyet_ap_tam_truong >= 90\n"
                "ORDER BY sh.huyet_ap_tam_thu DESC, sh.huyet_ap_tam_truong DESC\n"
                f"{_select_limit(limit)};"
            )
        return _finalize_spec(spec)

    # 8) Doanh thu/viện phí/tiền bảo hiểm: chưa ép safe SQL trừ count đơn giản, nhưng đưa semantic note.
    if contains_any_phrase(qn, ["doanh thu", "tong tien", "vien phi", "bao hiem duyet", "bao hiem da thanh toan", "benh nhan phai tra", "benh nhan da tra"]):
        spec.intent = "billing_metric"
        spec.hint_tables = _uniq(["hoa_don", "benh_nhan", *spec.hint_tables]) if _mentions_patient(qn) else _uniq(["hoa_don", *spec.hint_tables])
        spec.hint_qualified_columns = _uniq([
            "hoa_don.tong_tien", "hoa_don.tien_bao_hiem_duyet", "hoa_don.tien_bao_hiem_da_thanh_toan", "hoa_don.tien_benh_nhan_phai_tra", "hoa_don.tien_benh_nhan_da_tra", "hoa_don.so_tien_con_lai", *spec.hint_qualified_columns
        ])
        spec.notes.append("Phân biệt: bảo hiểm duyệt != bảo hiểm đã thanh toán; bệnh nhân phải trả != bệnh nhân đã trả; còn nợ = so_tien_con_lai > 0.")
        return _finalize_spec(spec)

    # 9) Fallback theo từ khóa chính.
    if contains_any_phrase(qn, _PATIENT_TERMS):
        spec.hint_tables.append("benh_nhan")
        if not _is_restrictive_output_request(qn):
            _add_outputs(spec, _patient_lookup_columns(qn, question))
        else:
            spec.required_outputs.extend(["benh_nhan.ma_benh_nhan", "benh_nhan.ho_ten"])
    if _mentions_doctor(qn):
        spec.hint_tables.append("bac_si")
        if not _is_restrictive_output_request(qn):
            _add_outputs(spec, _DOCTOR_DEFAULT_OUTPUTS)
    if contains_any_phrase(qn, _APPOINTMENT_TERMS):
        spec.hint_tables.extend(["lich_hen_kham", "benh_nhan", "bac_si", "phong_kham"])
        if not _is_restrictive_output_request(qn):
            _add_outputs(spec, _APPOINTMENT_DEFAULT_OUTPUTS)
    if contains_any_phrase(qn, _SERVICE_TERMS):
        spec.hint_tables.append("dich_vu_y_te")
    if contains_any_phrase(qn, _DRUG_TERMS):
        spec.hint_tables.append("thuoc")
    if contains_any_phrase(qn, _INSURANCE_TERMS):
        spec.hint_tables.extend(["hoa_don", "bao_hiem_benh_nhan", "cong_ty_bao_hiem"])
    if contains_any_phrase(qn, _INVOICE_TERMS):
        spec.hint_tables.extend(["hoa_don", "benh_nhan"])

    return _finalize_spec(spec)


def _finalize_spec(spec: QuerySpec) -> QuerySpec:
    spec.hint_tables = _uniq(spec.hint_tables)
    spec.hint_qualified_columns = _uniq(spec.hint_qualified_columns)
    spec.required_outputs = _uniq(spec.required_outputs)
    spec.notes = _uniq(spec.notes)
    if spec.limit is None:
        spec.limit = 100
    return spec


def query_spec_from_dict(data: Dict[str, Any]) -> QuerySpec:
    return QuerySpec(**{k: data.get(k) for k in QuerySpec.__dataclass_fields__.keys() if k in data})
