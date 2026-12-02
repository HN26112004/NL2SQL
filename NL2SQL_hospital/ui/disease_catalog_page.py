from __future__ import annotations

from typing import Any, Dict

import streamlit as st

from core.auth_utils import normalize_role
from core.disease_catalog import VALID_STATUSES, list_disease_groups, list_diseases
from ui.formatters import dataframe_for_display


ALL_GROUPS_LABEL = "Tất cả nhóm bệnh"
ALL_STATUSES_LABEL = "Tất cả trạng thái"


def _is_admin(user: Dict[str, Any]) -> bool:
    return normalize_role(str(user.get("role") or "")) == "admin"


def _filter_value(selected: str, all_label: str) -> str:
    value = str(selected or "").strip()
    return "" if value == all_label else value


def render_disease_catalog_page(user: Dict[str, Any]) -> None:
    if not _is_admin(user):
        st.error("Chỉ quản trị viên được xem danh mục bệnh.")
        return

    st.markdown('<div class="nl2sql-section-card">', unsafe_allow_html=True)
    st.markdown("### Danh mục bệnh")
    st.caption("Danh mục bệnh chuẩn hóa theo mã ICD10 và nhóm bệnh, dùng để hỗ trợ truy vấn NL2SQL theo nhóm bệnh.")
    st.markdown('</div>', unsafe_allow_html=True)

    groups = [ALL_GROUPS_LABEL] + list_disease_groups()
    statuses = [ALL_STATUSES_LABEL] + VALID_STATUSES

    col1, col2, col3 = st.columns([2, 1.2, 1.2])
    with col1:
        keyword = st.text_input("Tìm theo ICD10, tên bệnh, nhóm bệnh", key="disease_keyword")
    with col2:
        group_label = st.selectbox("Nhóm bệnh", groups, key="disease_group_filter")
    with col3:
        status_label = st.selectbox("Trạng thái", statuses, key="disease_status_filter")

    try:
        df = list_diseases(
            keyword=keyword,
            group=_filter_value(group_label, ALL_GROUPS_LABEL),
            status=_filter_value(status_label, ALL_STATUSES_LABEL),
        )
    except Exception as exc:
        st.error(f"Không đọc được danh mục bệnh: {exc}")
        return

    if df.empty:
        st.info("Không có bệnh phù hợp với bộ lọc.")
        return

    st.dataframe(dataframe_for_display(df), use_container_width=True, hide_index=True)
