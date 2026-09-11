from __future__ import annotations

import traceback
import uuid
from datetime import date, datetime
from html import escape
from typing import Any, Dict, Optional

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from online.online_pipeline_service import PipelineResult, run_question
from core.access_control import role_label
from core.account_utils import read_my_profile, update_contact_info
from core.auth_utils import (
    AccountManagementError,
    AuthenticationError,
    DEFAULT_TEMPORARY_PASSWORD,
    STAFF_ACCOUNT_ROLES,
    authenticate_user,
    change_password,
    create_patient_account,
    create_staff_account,
    list_chuyen_khoa_options,
    list_khoa_phong_options,
    list_system_accounts,
    normalize_role,
)
from core.config_utils import load_json_config
from core.data_browser import available_views
from core.location_utils import get_province_names, get_ward_names
from core.validation_utils import validate_optional_cccd, validate_optional_gmail, validate_optional_phone
from ui.formatters import (
    compact_answer,
    dataframe_for_display,
    user_answer,
)
from ui.admin_pages import (
    render_admin_dashboard_page,
    render_artifact_review_page,
    render_query_monitoring_page,
    render_schema_explorer_page,
)
from ui.data_browser_page import render_data_browser_page
from ui.disease_catalog_page import render_disease_catalog_page
from ui.styles import apply_css, apply_page_config


PAGE_ADMIN_DASHBOARD = "admin_dashboard"
PAGE_CHAT = "chat"
PAGE_ACCOUNT_MANAGEMENT = "account_management"
PAGE_QUERY_MONITORING = "query_monitoring"
PAGE_ARTIFACT_REVIEW = "artifact_review"
PAGE_SCHEMA_EXPLORER = "schema_explorer"
PAGE_PATIENT_ACCOUNT_CREATION = "patient_account_creation"
PAGE_DATA_BROWSER = "data_browser"
PAGE_DISEASE_CATALOG = "disease_catalog"


ROLE_GROUP_LABELS = {
    "admin": "Quản trị viên",
    "doctor": "Bác sĩ",
    "front_desk": "Lễ tân/Thu ngân",
    "nurse": "Điều dưỡng",
    "lab_staff": "Nhân viên xét nghiệm/Cận lâm sàng",
    "pharmacist": "Dược sĩ",
    "patient": "Bệnh nhân",
}

MIN_BIRTH_DATE = date(1926, 1, 1)


def _parse_date_input(value: str, field_label: str) -> tuple[date | None, str | None]:
    raw = (value or "").strip()
    if not raw:
        return None, f"Vui lòng nhập {field_label.lower()}."
    try:
        parsed = datetime.strptime(raw, "%d/%m/%Y").date()
    except ValueError:
        return None, f"{field_label} phải đúng định dạng dd/mm/yyyy."
    if parsed < MIN_BIRTH_DATE:
        return None, f"{field_label} không được trước ngày 01/01/1926."
    if parsed > date.today():
        return None, f"{field_label} không được lớn hơn ngày hiện tại."
    return parsed, None


def _format_code_option(rows: list[Dict[str, Any]], code_key: str, name_key: str) -> tuple[list[str], Dict[str, Dict[str, Any]]]:
    row_by_code: Dict[str, Dict[str, Any]] = {}
    codes = [""]
    for row in rows:
        code = str(row.get(code_key) or "").strip()
        if not code:
            continue
        row_by_code[code] = dict(row)
        codes.append(code)
    return codes, row_by_code


def _format_department_option(code: str, row_by_code: Dict[str, Dict[str, Any]]) -> str:
    if not code:
        return ""
    row = row_by_code.get(code) or {}
    return f"{code} - {row.get('ten_khoa_phong') or ''}".strip(" -")


def _format_specialty_option(code: str, row_by_code: Dict[str, Dict[str, Any]]) -> str:
    if not code:
        return ""
    row = row_by_code.get(code) or {}
    return f"{code} - {row.get('ten_chuyen_khoa') or ''}".strip(" -")


def _init_state() -> None:
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "auth_user" not in st.session_state:
        st.session_state.auth_user = None
    if "session_id" not in st.session_state:
        st.session_state.session_id = uuid.uuid4().hex
    if "auth_flow" not in st.session_state:
        st.session_state.auth_flow = "login"
    if "scroll_to_latest_result" not in st.session_state:
        st.session_state.scroll_to_latest_result = False
    if "active_page" not in st.session_state:
        st.session_state.active_page = PAGE_CHAT


def _is_patient(user: Dict[str, Any]) -> bool:
    return normalize_role(str(user.get("role") or "")) == "patient"


def _is_admin(user: Dict[str, Any]) -> bool:
    return normalize_role(str(user.get("role") or "")) == "admin"


def _is_front_desk(user: Dict[str, Any]) -> bool:
    return normalize_role(str(user.get("role") or "")) == "front_desk"


def _has_data_browser_page(user: Dict[str, Any]) -> bool:
    # Màn dữ liệu truyền thống được quyết định bởi configs/data_browser_views.json.
    # Không hard-code danh sách view trong Streamlit; role nào không có cấu hình thì không hiện trang.
    return bool(available_views(user))


def _data_browser_nav_item(user: Dict[str, Any]) -> tuple[str, str, str]:
    views = available_views(user)
    if len(views) == 1:
        view = views[0]
        return (
            PAGE_DATA_BROWSER,
            view.label,
            view.description or "Xem dữ liệu tham chiếu theo phạm vi quyền",
        )
    return (
        PAGE_DATA_BROWSER,
        "Dữ liệu nghiệp vụ",
        "Xem dữ liệu nghiệp vụ theo phạm vi quyền",
    )


def _logout() -> None:
    st.session_state.auth_user = None
    st.session_state.messages = []
    st.session_state.auth_flow = "login"
    st.session_state.active_page = PAGE_CHAT
    st.rerun()


def _render_header() -> None:
    user = st.session_state.get("auth_user")
    header_class = "nl2sql-app-header-logged" if user else "nl2sql-app-header-login"

    if user:
        left, center, right = st.columns([1.05, 2.8, 1.05])
        with center:
            st.markdown(
                f"""
                <div class="nl2sql-app-header {header_class}">
                    <h1>Trợ lý dữ liệu bệnh viện Trí Đức</h1>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with right:
            if _is_patient(user):
                _render_account_menu()
            else:
                _render_user_badge(user)
        return

    st.markdown(
        f"""
        <div class="nl2sql-app-header {header_class}">
            <h1>Trợ lý dữ liệu bệnh viện Trí Đức</h1>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_user_badge(user: Dict[str, Any]) -> None:
    display_name = escape(str(user.get("display_name") or user.get("username") or "Người dùng"))
    safe_role_label = escape(str(role_label(user.get("role"))))
    st.markdown(
        f"""
        <div class="nl2sql-user-badge">
            <div class="nl2sql-user-name">{display_name}</div>
            <div class="nl2sql-user-role">{safe_role_label}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if st.button("Đăng xuất", key="logout_header", use_container_width=True):
        _logout()


def _render_login() -> bool:
    """Hiển thị đăng nhập. Trả True nếu đã đăng nhập."""

    user = st.session_state.get("auth_user")
    if user:
        return True

    left, center, right = st.columns([1, 1.05, 1])
    with center:
        with st.form("login_form"):
            st.markdown("### Đăng nhập")
            username = st.text_input("Tên đăng nhập")
            password = st.text_input("Mật khẩu", type="password")
            submitted = st.form_submit_button("Đăng nhập", use_container_width=True)
            if submitted:
                try:
                    authenticated_user = authenticate_user(username, password)
                    st.session_state.auth_user = authenticated_user
                    st.session_state.messages = []
                    st.session_state.auth_flow = "login"
                    st.session_state.active_page = PAGE_ADMIN_DASHBOARD if _is_admin(authenticated_user) else PAGE_CHAT
                    st.rerun()
                except AuthenticationError as exc:
                    st.error(str(exc))

    return False


def _render_profile_table(user: Dict[str, Any]) -> None:
    df, error = read_my_profile(user)
    if error:
        st.warning(error)
        st.json({
            "username": user.get("username"),
            "display_name": user.get("display_name"),
            "role": role_label(user.get("role")),
            "ma_benh_nhan": user.get("ma_benh_nhan"),
            "ma_bac_si": user.get("ma_bac_si"),
            "ma_nhan_vien": user.get("ma_nhan_vien"),
        })
        return
    if df.empty:
        st.info("Chưa tìm thấy thông tin hồ sơ liên kết.")
        return

    display_df = dataframe_for_display(df)
    if len(display_df) == 1:
        profile_df = (
            display_df.iloc[0]
            .rename_axis("Thông tin")
            .reset_index(name="Giá trị")
        )
        st.dataframe(profile_df, use_container_width=True, hide_index=True)
        return

    st.dataframe(display_df, use_container_width=True, hide_index=True)


def _render_contact_update_form(user: Dict[str, Any]) -> None:
    with st.form("update_contact_form"):
        phone = st.text_input("Số điện thoại mới")
        email = st.text_input("Email mới")
        submitted = st.form_submit_button("Cập nhật", use_container_width=True)
        if submitted:
            error = update_contact_info(user, phone=phone, email=email)
            if error:
                st.error(error)
            else:
                current_user = dict(st.session_state.get("auth_user") or user)
                if phone.strip():
                    current_user["so_dien_thoai"] = phone.strip()
                if email.strip():
                    current_user["email"] = email.strip()
                st.session_state.auth_user = current_user
                st.session_state.contact_update_success = True
                st.rerun()


def _render_change_password_form(user: Dict[str, Any]) -> None:
    with st.form("change_password_form"):
        current_password = st.text_input("Mật khẩu hiện tại", type="password")
        new_password = st.text_input("Mật khẩu mới", type="password")
        new_password_2 = st.text_input("Nhập lại mật khẩu mới", type="password")
        submitted = st.form_submit_button("Đổi mật khẩu", use_container_width=True)
        if submitted:
            if new_password != new_password_2:
                st.error("Mật khẩu mới nhập lại không khớp.")
                return
            try:
                change_password(str(user.get("username") or ""), current_password, new_password)
                st.session_state.auth_user = authenticate_user(str(user.get("username") or ""), new_password)
                st.success("Đã đổi mật khẩu.")
            except (AccountManagementError, AuthenticationError) as exc:
                st.error(str(exc))


def _render_account_menu() -> None:
    user = st.session_state.get("auth_user")
    if not user or not _is_patient(user):
        return

    with st.popover("👤 Tài khoản của tôi", use_container_width=True):
        st.markdown(f"**{user.get('display_name') or user.get('username')}**")
        st.caption(f"Vai trò: {role_label(user.get('role'))}")
        if st.session_state.pop("contact_update_success", False):
            st.success("Đã cập nhật thông tin liên hệ.")

        with st.expander("Thông tin của tôi", expanded=True):
            _render_profile_table(user)

        with st.expander("Cập nhật số điện thoại/email", expanded=False):
            _render_contact_update_form(user)

        with st.expander("Đổi mật khẩu", expanded=False):
            _render_change_password_form(user)

        if st.button("Đăng xuất", use_container_width=True):
            _logout()


def _allowed_pages(user: Dict[str, Any]) -> list[tuple[str, str, str]]:
    if _is_admin(user):
        return [
            (PAGE_ADMIN_DASHBOARD, "Tổng quan hệ thống", "Dashboard quản trị, tài khoản và hoạt động truy vấn"),
            (PAGE_CHAT, "Tra cứu dữ liệu", "Đặt câu hỏi tự nhiên với CSDL bệnh viện"),
            (PAGE_ACCOUNT_MANAGEMENT, "Quản lý tài khoản", "Danh sách tài khoản và tạo tài khoản nhân viên"),
            (PAGE_QUERY_MONITORING, "Giám sát truy vấn", "Theo dõi lịch sử xử lý NL2SQL"),
            (PAGE_ARTIFACT_REVIEW, "Log / Artifact", "Xem chi tiết artifact phục vụ kiểm thử"),
            (PAGE_SCHEMA_EXPLORER, "CSDL & Schema", "Xem bảng, cột, khóa ngoại và dữ liệu mẫu"),
            (PAGE_DISEASE_CATALOG, "Danh mục bệnh", "Xem danh mục bệnh theo ICD10/nhóm bệnh"),
        ]

    pages = [(PAGE_CHAT, "Tra cứu dữ liệu", "Đặt câu hỏi tự nhiên với CSDL bệnh viện")]
    if _has_data_browser_page(user):
        pages.append(_data_browser_nav_item(user))
    if _is_front_desk(user):
        pages.append((PAGE_PATIENT_ACCOUNT_CREATION, "Tạo tài khoản bệnh nhân", "Tạo hồ sơ và tài khoản bệnh nhân mới"))
    return pages


def _default_page_for_user(user: Dict[str, Any]) -> str:
    return PAGE_ADMIN_DASHBOARD if _is_admin(user) else PAGE_CHAT


def _ensure_active_page_allowed(user: Dict[str, Any]) -> None:
    allowed_ids = {page_id for page_id, _, _ in _allowed_pages(user)}
    if st.session_state.get("active_page") not in allowed_ids:
        st.session_state.active_page = _default_page_for_user(user)


def _render_page_navigation(user: Dict[str, Any]) -> None:
    pages = _allowed_pages(user)
    if len(pages) <= 1:
        return

    st.markdown('<div class="nl2sql-page-nav-title">Chức năng hệ thống</div>', unsafe_allow_html=True)
    cols = st.columns(len(pages))
    current = st.session_state.get("active_page") or PAGE_CHAT
    for col, (page_id, label, description) in zip(cols, pages):
        active_class = " nl2sql-page-card-active" if page_id == current else ""
        with col:
            st.markdown(
                f"""
                <div class="nl2sql-page-card{active_class}">
                    <div class="nl2sql-page-card-title">{label}</div>
                    <div class="nl2sql-page-card-desc">{description}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button(label, key=f"nav_{page_id}", use_container_width=True):
                st.session_state.active_page = page_id
                st.rerun()


def _role_label_for_list(role: str) -> str:
    canonical = normalize_role(role)
    return ROLE_GROUP_LABELS.get(canonical) or role_label(canonical)


def _account_list_dataframe(accounts: list[Dict[str, Any]]) -> pd.DataFrame:
    if not accounts:
        return pd.DataFrame(columns=["Tên đăng nhập", "Họ và tên", "Vai trò", "Mã liên kết", "SĐT", "Email", "Ngày tạo", "Người tạo"])

    rows = []
    for item in accounts:
        role = normalize_role(str(item.get("vai_tro") or item.get("role") or ""))
        linked_code = item.get("ma_benh_nhan") or item.get("ma_bac_si") or item.get("ma_nhan_vien") or ""
        rows.append({
            "Tên đăng nhập": item.get("ten_dang_nhap") or item.get("username") or "",
            "Họ và tên": item.get("ten_hien_thi") or item.get("display_name") or "",
            "Vai trò": _role_label_for_list(role),
            "Mã liên kết": linked_code,
            "SĐT": item.get("so_dien_thoai") or "",
            "Email": item.get("email") or "",
            "Ngày tạo": item.get("ngay_tao") or "",
            "Đăng nhập gần nhất": item.get("lan_dang_nhap_cuoi") or "",
            "Người tạo": item.get("nguoi_tao") or "",
        })
    return pd.DataFrame(rows)


def _render_account_list(accounts: list[Dict[str, Any]]) -> None:
    st.markdown("#### Danh sách tài khoản")
    if not accounts:
        st.info("Chưa có tài khoản để hiển thị.")
        return

    role_options = [
        "Tất cả",
        "Admin",
        "Bác sĩ",
        "Lễ tân/Thu ngân",
        "Điều dưỡng",
        "Nhân viên xét nghiệm/Cận lâm sàng",
        "Dược sĩ",
        "Bệnh nhân",
    ]
    business_options = ["Tất cả", "Nội bộ bệnh viện", "Bệnh nhân"]
    col1, col2 = st.columns([1, 1])
    with col1:
        selected_role = st.selectbox("Lọc theo vai trò", role_options, key="account_role_filter")
    with col2:
        selected_business = st.selectbox("Phân loại nghiệp vụ", business_options, key="account_business_filter")

    filtered = accounts
    if selected_role != "Tất cả":
        filtered = [item for item in filtered if _role_label_for_list(str(item.get("vai_tro") or item.get("role") or "")) == selected_role]
    if selected_business == "Bệnh nhân":
        filtered = [item for item in filtered if normalize_role(str(item.get("vai_tro") or item.get("role") or "")) == "patient"]
    elif selected_business == "Nội bộ bệnh viện":
        filtered = [item for item in filtered if normalize_role(str(item.get("vai_tro") or item.get("role") or "")) != "patient"]

    df = _account_list_dataframe(filtered)
    st.dataframe(dataframe_for_display(df), use_container_width=True, hide_index=True)


def _render_create_staff_account_form(user: Dict[str, Any]) -> None:
    st.markdown("#### Tạo hồ sơ và tài khoản nhân viên bệnh viện")
    st.caption(
        "Admin nhập hồ sơ nhân sự mới. Hệ thống tự sinh mã bác sĩ/nhân viên, "
        "dùng mã đó làm tên đăng nhập và tạo tài khoản trong bảng tai_khoan."
    )

    role_label_to_value = {label: value for value, label in STAFF_ACCOUNT_ROLES.items()}
    departments = list_khoa_phong_options()
    specialties = list_chuyen_khoa_options()
    department_options, department_by_code = _format_code_option(departments, "ma_khoa_phong", "ten_khoa_phong")
    specialty_options, specialty_by_code = _format_code_option(specialties, "ma_chuyen_khoa", "ten_chuyen_khoa")

    if not department_options or len(department_options) == 1:
        st.error("Chưa đọc được danh sách khoa/phòng từ CSDL.")
        return

    with st.form("create_staff_account_form"):
        selected_role_label = st.selectbox("Vai trò", list(role_label_to_value.keys()))
        role = role_label_to_value[selected_role_label]

        col1, col2 = st.columns(2)
        with col1:
            ho_ten = st.text_input("Họ và tên *")
            birth_text = st.text_input("Ngày tháng năm sinh *")
            gioi_tinh = st.selectbox("Giới tính *", ["", "Nam", "Nữ", "Khác"])
            so_dien_thoai = st.text_input("Số điện thoại *")
        with col2:
            email = st.text_input("Email")
            so_cccd = st.text_input("CCCD *")
            ma_khoa_phong = st.selectbox(
                "Khoa/Phòng *",
                department_options,
                format_func=lambda code: _format_department_option(code, department_by_code),
            )
            if role == "doctor":
                ma_chuyen_khoa = st.selectbox(
                    "Chuyên khoa *",
                    specialty_options,
                    format_func=lambda code: _format_specialty_option(code, specialty_by_code),
                )
            else:
                ma_chuyen_khoa = ""

        if role == "doctor":
            col3, col4 = st.columns(2)
            with col3:
                hoc_vi = st.text_input("Học vị")
                so_nam_kinh_nghiem = st.number_input("Số năm kinh nghiệm", min_value=0, max_value=60, value=0, step=1)
            with col4:
                hoc_ham = st.text_input("Học hàm")
                chung_chi_hanh_nghe = st.text_input("Chứng chỉ hành nghề")
            chuc_vu = ""
        else:
            default_position_map = {
                "front_desk": "Lễ tân",
                "nurse": "Điều dưỡng",
                "lab_staff": "Kỹ thuật viên xét nghiệm",
                "pharmacist": "Dược sĩ",
            }
            chuc_vu = st.text_input("Chức vụ *", value=default_position_map.get(role, "Nhân viên"))
            hoc_vi = ""
            hoc_ham = ""
            so_nam_kinh_nghiem = 0
            chung_chi_hanh_nghe = ""

        st.caption(f"Mã nhân sự, tên đăng nhập và mã tài khoản sẽ được tự động sinh. Mật khẩu mặc định: {DEFAULT_TEMPORARY_PASSWORD}")
        submitted = st.form_submit_button("Tạo hồ sơ và tài khoản nhân viên", use_container_width=True)
        if submitted:
            birth_date, date_error = _parse_date_input(birth_text, "Ngày tháng năm sinh")
            if date_error:
                st.error(date_error)
                return
            if not ho_ten.strip():
                st.error("Vui lòng nhập họ và tên nhân viên/bác sĩ.")
                return
            if not gioi_tinh:
                st.error("Vui lòng chọn giới tính.")
                return
            phone_error = validate_optional_phone(so_dien_thoai)
            if not so_dien_thoai.strip():
                st.error("Vui lòng nhập số điện thoại nhân viên/bác sĩ.")
                return
            if phone_error:
                st.error(phone_error)
                return
            email_error = validate_optional_gmail(email)
            if email_error:
                st.error(email_error)
                return
            if not so_cccd.strip():
                st.error("Vui lòng nhập CCCD nhân viên/bác sĩ.")
                return
            cccd_error = validate_optional_cccd(so_cccd)
            if cccd_error:
                st.error(cccd_error)
                return
            if not ma_khoa_phong:
                st.error("Vui lòng chọn khoa/phòng.")
                return
            if role == "doctor" and not ma_chuyen_khoa:
                st.error("Vui lòng chọn chuyên khoa cho bác sĩ.")
                return
            if role != "doctor" and not chuc_vu.strip():
                st.error("Vui lòng nhập chức vụ nhân viên.")
                return
            try:
                created = create_staff_account(
                    creator_context=user,
                    role=role,
                    ho_ten=ho_ten,
                    ngay_sinh=birth_date,
                    gioi_tinh=gioi_tinh,
                    so_dien_thoai=so_dien_thoai,
                    email=email,
                    so_cccd=so_cccd,
                    ma_khoa_phong=ma_khoa_phong,
                    ma_chuyen_khoa=ma_chuyen_khoa,
                    chuc_vu=chuc_vu,
                    hoc_vi=hoc_vi,
                    hoc_ham=hoc_ham,
                    so_nam_kinh_nghiem=int(so_nam_kinh_nghiem or 0),
                    chung_chi_hanh_nghe=chung_chi_hanh_nghe,
                    temporary_password=DEFAULT_TEMPORARY_PASSWORD,
                )
                st.success(
                    f"Đã tạo hồ sơ và tài khoản `{created.get('username')}` cho "
                    f"{created.get('display_name') or 'nhân viên'} với mật khẩu mặc định `{DEFAULT_TEMPORARY_PASSWORD}`."
                )
            except AccountManagementError as exc:
                st.error(str(exc))


def _render_account_management_page(user: Dict[str, Any]) -> None:
    if not _is_admin(user):
        st.error("Bạn không có quyền truy cập trang quản lý tài khoản.")
        return

    st.markdown('<div class="nl2sql-section-card">', unsafe_allow_html=True)
    st.markdown("### Quản lý tài khoản")
    accounts = list_system_accounts()
    total = len(accounts)
    patient_count = sum(1 for item in accounts if normalize_role(str(item.get("vai_tro") or item.get("role") or "")) == "patient")
    internal_count = total - patient_count
    col1, col2, col3 = st.columns(3)
    col1.metric("Tổng tài khoản", total)
    col2.metric("Tài khoản nội bộ", internal_count)
    col3.metric("Tài khoản bệnh nhân", patient_count)
    st.markdown('</div>', unsafe_allow_html=True)

    tab_list, tab_create = st.tabs(["Danh sách tài khoản", "Tạo hồ sơ và tài khoản nhân viên"])
    with tab_list:
        _render_account_list(accounts)
    with tab_create:
        _render_create_staff_account_form(user)


def _render_patient_account_creation_page(user: Dict[str, Any]) -> None:
    if not _is_front_desk(user):
        st.error("Chỉ tài khoản lễ tân/thu ngân được tạo tài khoản bệnh nhân.")
        return

    st.markdown('<div class="nl2sql-section-card">', unsafe_allow_html=True)
    st.markdown("### Tạo tài khoản bệnh nhân")
    st.caption(
        "Hệ thống tự sinh mã bệnh nhân mới và dùng mã đó làm tên đăng nhập. "
        f"Mật khẩu mặc định: {DEFAULT_TEMPORARY_PASSWORD}."
    )
    st.markdown('</div>', unsafe_allow_html=True)

    province_options = [""] + get_province_names()

    with st.form("create_new_patient_account_form"):
        col1, col2 = st.columns(2)
        with col1:
            ho_ten = st.text_input("Họ và tên bệnh nhân *")
            birth_text = st.text_input("Ngày tháng năm sinh *")
            gioi_tinh = st.selectbox("Giới tính *", ["", "Nam", "Nữ", "Khác"])
            so_dien_thoai = st.text_input("Số điện thoại *")
        with col2:
            email = st.text_input("Email")
            so_cccd = st.text_input("CCCD *")
            tinh_thanh = st.selectbox("Tỉnh/Thành phố *", province_options)
            ward_options = [""] + get_ward_names(tinh_thanh)
            if len(ward_options) > 1:
                phuong_xa = st.selectbox("Phường/Xã *", ward_options)
            else:
                phuong_xa = st.text_input("Phường/Xã *")
        dia_chi_chi_tiet = st.text_input("Địa chỉ chi tiết *")
        submitted = st.form_submit_button("Tạo hồ sơ và tài khoản bệnh nhân", use_container_width=True)
        if submitted:
            birth_date, date_error = _parse_date_input(birth_text, "Ngày tháng năm sinh")
            if date_error:
                st.error(date_error)
                return
            if not ho_ten.strip():
                st.error("Vui lòng nhập họ và tên bệnh nhân.")
                return
            if not gioi_tinh:
                st.error("Vui lòng chọn giới tính bệnh nhân.")
                return
            phone_error = validate_optional_phone(so_dien_thoai)
            if not so_dien_thoai.strip():
                st.error("Vui lòng nhập số điện thoại bệnh nhân.")
                return
            if phone_error:
                st.error(phone_error)
                return
            email_error = validate_optional_gmail(email)
            if email_error:
                st.error(email_error)
                return
            if not so_cccd.strip():
                st.error("Vui lòng nhập CCCD bệnh nhân.")
                return
            cccd_error = validate_optional_cccd(so_cccd)
            if cccd_error:
                st.error(cccd_error)
                return
            if not tinh_thanh.strip():
                st.error("Vui lòng chọn tỉnh/thành phố.")
                return
            if not phuong_xa.strip():
                st.error("Vui lòng nhập hoặc chọn phường/xã.")
                return
            if not dia_chi_chi_tiet.strip():
                st.error("Vui lòng nhập địa chỉ chi tiết.")
                return
            try:
                created = create_patient_account(
                    creator_context=user,
                    ho_ten=ho_ten,
                    ngay_sinh=birth_date,
                    so_dien_thoai=so_dien_thoai,
                    email=email,
                    so_cccd=so_cccd,
                    gioi_tinh=gioi_tinh,
                    dia_chi_chi_tiet=dia_chi_chi_tiet,
                    phuong_xa=phuong_xa,
                    tinh_thanh=tinh_thanh,
                    temporary_password=DEFAULT_TEMPORARY_PASSWORD,
                )
                st.success(
                    f"Đã tạo bệnh nhân `{created.get('ma_benh_nhan')}`. "
                    f"Tên đăng nhập: `{created.get('username')}`. "
                    f"Mật khẩu mặc định: `{DEFAULT_TEMPORARY_PASSWORD}`."
                )
            except AccountManagementError as exc:
                st.error(str(exc))


def _render_welcome() -> None:
    if st.session_state.messages:
        return
    user = st.session_state.get("auth_user") or {}
    display_name = escape(str(user.get("display_name") or user.get("username") or "người dùng"))
    st.markdown(
        f"""
        <div class="nl2sql-welcome">
            <strong>Xin chào, {display_name}!</strong><br>
            Nhập câu hỏi dữ liệu bệnh viện ở ô bên dưới để hệ thống truy vấn theo quyền tài khoản hiện tại.
        </div>
        """,
        unsafe_allow_html=True,
    )


def _load_role_quick_actions(role: str) -> list[dict[str, str]]:
    try:
        cfg = load_json_config("role_quick_actions.json")
        canonical = normalize_role(str(role or ""))
        aliases = cfg.get("aliases") or {}
        canonical = str(aliases.get(canonical, canonical))
        actions = (cfg.get("roles") or {}).get(canonical, [])
        return [action for action in actions if isinstance(action, dict) and action.get("label") and action.get("question")]
    except Exception:
        # Tương thích bản cũ nếu chưa copy role_quick_actions.json.
        if normalize_role(str(role or "")) != "patient":
            return []
        try:
            cfg = load_json_config("patient_quick_actions.json")
            actions = cfg.get("actions") or []
            return [action for action in actions if isinstance(action, dict) and action.get("label") and action.get("question")]
        except Exception:
            return []


def _render_role_quick_actions() -> Optional[str]:
    user = st.session_state.get("auth_user") or {}
    actions = _load_role_quick_actions(str(user.get("role") or ""))
    if not actions:
        return None

    st.markdown("#### Tra cứu nhanh")
    st.caption("Các nút dưới đây chỉ là câu hỏi mẫu theo vai trò; khi bấm vẫn chạy qua pipeline NL2SQL.")
    cols = st.columns(4)
    for idx, action in enumerate(actions):
        key = str(action.get("key") or idx)
        if cols[idx % 4].button(str(action["label"]), key=f"role_quick_{normalize_role(str(user.get('role') or ''))}_{key}", use_container_width=True):
            return str(action["question"])
    return None


def _render_error(result: PipelineResult) -> None:
    message = 'Xin lỗi, hệ thống chưa xử lý được câu hỏi này. Bạn có thể diễn đạt lại rõ hơn hoặc thử lại sau.'
    error_text = result.error or ''
    if 'Không có quyền truy cập dữ liệu' in error_text or 'chưa có quyền' in error_text:
        message = 'Tài khoản hiện tại không có quyền truy vấn phạm vi dữ liệu này.'
    st.markdown(
        f'<div class="nl2sql-error">{message}</div>',
        unsafe_allow_html=True,
    )


def _should_render_table(result: PipelineResult) -> bool:
    df = result.dataframe
    if df is None or df.empty:
        return False
    # A single scalar value is clearer as a sentence than as a one-cell table.
    return not (len(df) == 1 and len(df.columns) == 1)


def _estimate_dataframe_width(df: pd.DataFrame) -> int:
    """Ước lượng chiều rộng bảng theo số cột/nội dung để bảng ngắn không bị kéo full màn hình."""

    if df is None or df.empty:
        return 520

    total_width = 32
    sample = df.head(20)
    for col in df.columns:
        values = [str(col)]
        if col in sample:
            values.extend(str(value) for value in sample[col].fillna("").tolist())
        max_len = max((len(value) for value in values), default=8)
        col_width = min(max(max_len * 9 + 48, 120), 320)
        total_width += col_width

    # Bảng ít cột nên vừa nội dung; bảng nhiều cột vẫn nằm trong khung và kéo ngang được.
    min_width = 420 if len(df.columns) <= 2 else 560
    max_width = 1120
    return int(max(min_width, min(total_width, max_width)))


def _estimate_dataframe_height(df: pd.DataFrame) -> int:
    """Ước lượng chiều cao để bảng ít dòng không tạo khoảng trống quá lớn."""

    if df is None or df.empty:
        return 120
    visible_rows = min(len(df), 12)
    return int(min(max(92, 38 + visible_rows * 36), 500))


def _stringify_dataframe_for_grid(df: pd.DataFrame) -> pd.DataFrame:
    """Chuẩn hóa bảng hiển thị để các cột số không bị Streamlit tự dồn sát mép phải.

    Không dùng DataFrame.applymap() vì API này không còn ổn định giữa các bản pandas.
    Duyệt từng cột và dùng Series.map() để tương thích tốt hơn với môi trường demo.
    """

    if df is None or df.empty:
        return pd.DataFrame()

    # result.csv vẫn giữ kiểu dữ liệu gốc; chỉ bảng UI chuyển sang chuỗi để căn ô đồng đều.
    out = df.copy()
    for column in out.columns:
        out[column] = out[column].map(lambda value: "" if pd.isna(value) else str(value))
    return out


def _render_dataframe_grid(df: pd.DataFrame, *, width: int, height: int) -> None:
    """Render bảng kết quả với kích thước cố định.

    Tách thành hàm riêng để có thể đặt bảng vào cột giữa; cách này đáng tin cậy hơn
    CSS margin auto vì Streamlit tự sinh nhiều lớp container quanh st.dataframe.
    """

    try:
        st.dataframe(df, width=width, height=height, use_container_width=False, hide_index=True)
    except TypeError:
        # Tương thích với một số bản Streamlit cũ không hỗ trợ width/height đầy đủ.
        st.dataframe(df, use_container_width=False, hide_index=True)


def _render_centered_dataframe(df: pd.DataFrame, *, width: int, height: int) -> None:
    """Căn giữa bảng trong vùng nội dung chat, không ép bảng kéo full màn hình."""

    # Ước lượng chiều rộng vùng chat chính. Dùng tỉ lệ cột thay vì CSS để bảng
    # thật sự nằm ở giữa trong Streamlit layout, kể cả khi bảng chỉ có ít cột.
    layout_width = 1400
    if width >= layout_width - 40:
        _render_dataframe_grid(df, width=width, height=height)
        return

    side_weight = max(1, int((layout_width - width) / 2))
    center_weight = max(1, int(width))
    try:
        _, center_col, _ = st.columns([side_weight, center_weight, side_weight], gap="small")
    except TypeError:
        _, center_col, _ = st.columns([side_weight, center_weight, side_weight])

    with center_col:
        _render_dataframe_grid(df, width=width, height=height)


def _render_table(result: PipelineResult) -> None:
    if not _should_render_table(result):
        return

    df = dataframe_for_display(result.dataframe)
    df = _stringify_dataframe_for_grid(df)
    table_width = _estimate_dataframe_width(df)
    table_height = _estimate_dataframe_height(df)

    _render_centered_dataframe(df, width=table_width, height=table_height)


def _render_result(result: PipelineResult) -> None:
    if not result.ok:
        _render_error(result)
        return

    has_table = _should_render_table(result)
    answer = user_answer(result.answer, row_count=result.row_count, has_table=has_table)
    safe_answer = escape(compact_answer(answer, max_chars=5000))
    st.markdown(f'<div class="nl2sql-answer-text">{safe_answer}</div>', unsafe_allow_html=True)
    _render_table(result)


def _execute_question(question: str) -> PipelineResult:
    try:
        return run_question(
            question,
            user_context=st.session_state.get("auth_user") or {},
            session_id=st.session_state.get("session_id"),
        )
    except Exception as exc:
        return PipelineResult(
            question=question,
            ok=False,
            elapsed_seconds=0.0,
            error=f"Lỗi ngoài pipeline: {exc}\n{traceback.format_exc()}",
        )


def _render_messages() -> None:
    for message in st.session_state.messages:
        if message["role"] == "user":
            with st.chat_message("user"):
                st.markdown(message["content"])
        else:
            with st.chat_message("assistant"):
                _render_result(message["content"])


def _process_question(question: str) -> None:
    clean_question = question.strip()
    if not clean_question:
        return

    st.session_state.messages.append({"role": "user", "content": clean_question})

    # Render the submitted question immediately in the current run.
    with st.chat_message("user"):
        st.markdown(clean_question)

    with st.chat_message("assistant"):
        with st.spinner("Đang truy vấn dữ liệu..."):
            result = _execute_question(clean_question)
        _render_result(result)

    st.session_state.messages.append({"role": "assistant", "content": result})
    st.session_state.scroll_to_latest_result = True
    st.rerun()


def _scroll_to_latest_result_once() -> None:
    """Scroll the page down after a quick action/chat rerun so the newest result is visible."""
    if not st.session_state.get("scroll_to_latest_result"):
        return

    st.session_state.scroll_to_latest_result = False
    components.html(
        """
        <script>
        (function () {
            let attempts = 0;
            const timer = setInterval(function () {
                attempts += 1;
                const doc = window.parent.document;
                const chatInput = doc.querySelector('[data-testid="stChatInput"]');
                if (chatInput) {
                    chatInput.scrollIntoView({ behavior: 'smooth', block: 'end' });
                    clearInterval(timer);
                    return;
                }
                if (attempts >= 12) {
                    window.parent.scrollTo({ top: doc.body.scrollHeight, behavior: 'smooth' });
                    clearInterval(timer);
                }
            }, 120);
        })();
        </script>
        """,
        height=0,
    )


def _render_chat_page() -> None:
    _render_welcome()

    pending_question = _render_role_quick_actions()
    _render_messages()
    _scroll_to_latest_result_once()

    if pending_question:
        _process_question(pending_question)

    question = st.chat_input("Nhập câu hỏi của bạn...")
    if question and question.strip():
        _process_question(question)


def main() -> None:
    apply_page_config()
    apply_css()
    _init_state()

    _render_header()
    if not _render_login():
        return

    user = st.session_state.get("auth_user") or {}
    _ensure_active_page_allowed(user)
    _render_page_navigation(user)

    active_page = st.session_state.get("active_page") or _default_page_for_user(user)
    if active_page == PAGE_ADMIN_DASHBOARD:
        render_admin_dashboard_page(list_system_accounts())
        return
    if active_page == PAGE_ACCOUNT_MANAGEMENT:
        _render_account_management_page(user)
        return
    if active_page == PAGE_QUERY_MONITORING:
        render_query_monitoring_page()
        return
    if active_page == PAGE_ARTIFACT_REVIEW:
        render_artifact_review_page()
        return
    if active_page == PAGE_SCHEMA_EXPLORER:
        render_schema_explorer_page(user)
        return
    if active_page == PAGE_DISEASE_CATALOG:
        render_disease_catalog_page(user)
        return
    if active_page == PAGE_DATA_BROWSER:
        render_data_browser_page(user)
        return
    if active_page == PAGE_PATIENT_ACCOUNT_CREATION:
        _render_patient_account_creation_page(user)
        return

    _render_chat_page()


if __name__ == "__main__":
    main()
