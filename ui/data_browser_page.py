from __future__ import annotations

from typing import Any, Dict

import streamlit as st

from core.access_control import role_label
from core.data_browser import available_views, filter_dataframe, run_view
from ui.formatters import dataframe_for_display


def render_data_browser_page(user: Dict[str, Any]) -> None:
    views = available_views(user)
    if not views:
        st.info("Vai trò hiện tại chưa có màn dữ liệu nghiệp vụ được cấu hình.")
        return

    single_view = len(views) == 1
    selected_view = views[0] if single_view else None
    page_title = selected_view.label if selected_view else "Dữ liệu nghiệp vụ"
    page_caption = (
        selected_view.description
        if selected_view and selected_view.description
        else "Giao diện xem dữ liệu theo cách truyền thống. Các truy vấn chỉ đọc và vẫn áp dụng phân quyền theo tài khoản đăng nhập."
    )

    st.markdown('<div class="nl2sql-section-card">', unsafe_allow_html=True)
    st.markdown(f"### {page_title}")
    st.caption(page_caption)
    st.markdown('</div>', unsafe_allow_html=True)

    if not single_view:
        st.caption(f"Vai trò hiện tại: {role_label(user.get('role'))}")
        view_by_label = {view.label: view for view in views}
        selected_label = st.selectbox("Chọn màn dữ liệu", list(view_by_label.keys()), key="data_browser_view")
        selected_view = view_by_label[selected_label]
        if selected_view.description:
            st.caption(selected_view.description)

    col1, col2 = st.columns([2, 1])
    with col1:
        keyword = st.text_input("Tìm nhanh trong kết quả", key=f"data_browser_keyword_{selected_view.key}")
    with col2:
        limit = st.slider("Số dòng tối đa", min_value=10, max_value=500, value=50, step=10, key=f"data_browser_limit_{selected_view.key}")

    try:
        df = run_view(user, selected_view.key, limit=limit)
    except Exception as exc:
        st.error(f"Không đọc được dữ liệu nghiệp vụ: {exc}")
        return

    shown = filter_dataframe(df, keyword)
    st.caption(f"Đang hiển thị {len(shown)} / {len(df)} dòng đọc được trong phạm vi quyền.")
    if shown.empty:
        st.info("Không có dữ liệu phù hợp.")
        return
    st.dataframe(dataframe_for_display(shown), use_container_width=True, hide_index=True)
