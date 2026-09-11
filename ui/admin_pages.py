from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List

import pandas as pd
import streamlit as st

from core.access_control import role_label
from core.admin_monitoring import (
    TEXT_ARTIFACTS,
    JSON_ARTIFACTS,
    CSV_ARTIFACTS,
    account_statistics,
    available_artifacts,
    load_model_summary,
    normalized_run_logs,
    query_statistics,
    read_csv_artifact,
    read_json_artifact,
    read_text_artifact,
    run_artifact_dir,
)
from core.auth_utils import normalize_role
from core.schema_explorer import (
    clear_schema_cache,
    current_database_name,
    denied_columns_for_table,
    list_columns,
    list_foreign_keys,
    list_tables,
    sample_table_data,
    search_schema,
)
from ui.formatters import dataframe_for_display, format_duration, format_row_count


ROLE_LABELS = {
    "admin": "Quản trị viên",
    "doctor": "Bác sĩ",
    "front_desk": "Lễ tân/Thu ngân",
    "nurse": "Điều dưỡng",
    "lab_staff": "Nhân viên xét nghiệm/Cận lâm sàng",
    "pharmacist": "Dược sĩ",
    "patient": "Bệnh nhân",
}


SQL_SOURCE_LABELS = {
    "safe_sql": "Rule/Safe SQL",
    "ollama": "Ollama/LLM",
    "ollama_or_unknown": "Ollama/LLM",
    "unknown": "Không rõ",
    "": "Không rõ",
}


def _role_label(role: str) -> str:
    canonical = normalize_role(role)
    return ROLE_LABELS.get(canonical) or role_label(canonical)


def _source_label(source: str) -> str:
    value = str(source or "").strip()
    return SQL_SOURCE_LABELS.get(value, value or "Không rõ")


def _metric_card(label: str, value: Any, help_text: str = "") -> None:
    st.metric(label, value, help=help_text or None)


def _logs_dataframe(logs: List[Dict[str, Any]]) -> pd.DataFrame:
    rows = []
    for log in logs:
        rows.append({
            "Thời gian": log.get("created_at") or "",
            "Người dùng": log.get("username") or "",
            "Vai trò": _role_label(str(log.get("role") or "")) if log.get("role") else "",
            "Câu hỏi": log.get("question") or "",
            "Trạng thái": log.get("status") or "Không rõ",
            "Số dòng": log.get("rows") or 0,
            "Thời gian chạy": format_duration(float(log.get("elapsed_seconds") or 0.0)),
            "Nguồn SQL": _source_label(str(log.get("source") or "")),
            "Run ID": log.get("run_id") or "",
        })
    return pd.DataFrame(rows)


def _role_counts_dataframe(role_counts: Dict[str, int]) -> pd.DataFrame:
    rows = [
        {"Vai trò": _role_label(role), "Số lượng": count}
        for role, count in sorted(role_counts.items(), key=lambda item: str(item[0]))
    ]
    return pd.DataFrame(rows)


def _source_counts_dataframe(source_counts: Dict[str, int]) -> pd.DataFrame:
    rows = [
        {"Nguồn SQL": _source_label(source), "Số lượt": count}
        for source, count in sorted(source_counts.items(), key=lambda item: str(item[0]))
    ]
    return pd.DataFrame(rows)


def render_admin_dashboard_page(accounts: List[Dict[str, Any]]) -> None:
    st.markdown('<div class="nl2sql-section-card">', unsafe_allow_html=True)
    st.markdown("### Tổng quan hệ thống")
    st.markdown('</div>', unsafe_allow_html=True)

    logs = normalized_run_logs(limit=500)
    account_stats = account_statistics(accounts)
    query_stats = query_statistics(logs)
    model = load_model_summary()

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        _metric_card("Tổng tài khoản", format_row_count(account_stats["total_accounts"]))
    with col2:
        _metric_card("Tài khoản nội bộ", format_row_count(account_stats["internal_accounts"]))
    with col3:
        _metric_card("Tài khoản bệnh nhân", format_row_count(account_stats["patient_accounts"]))
    with col4:
        _metric_card("Đã từng đăng nhập", format_row_count(account_stats["logged_in_accounts"]))

    col5, col6, col7, col8 = st.columns(4)
    with col5:
        _metric_card("Lượt truy vấn ghi log", format_row_count(query_stats["total_queries"]))
    with col6:
        _metric_card("Truy vấn thành công", format_row_count(query_stats["successful_queries"]))
    with col7:
        _metric_card("Truy vấn lỗi", format_row_count(query_stats["failed_queries"]))
    with col8:
        _metric_card("Thời gian TB", format_duration(float(query_stats["average_elapsed_seconds"])))

    st.markdown("#### Cấu hình mô hình")
    if model.get("error"):
        st.warning(f"Chưa đọc được cấu hình mô hình: {model['error']}")
    else:
        model_cols = st.columns(4)
        model_cols[0].metric("Provider", model.get("provider") or "")
        model_cols[1].metric("Model", model.get("ollama_model") or "")
        model_cols[2].metric("Timeout", f"{model.get('timeout_seconds') or ''} giây")
        model_cols[3].metric("Context", model.get("num_ctx") or "")

    left, right = st.columns(2)
    with left:
        st.markdown("#### Tài khoản theo vai trò")
        role_df = _role_counts_dataframe(account_stats["role_counts"])
        if role_df.empty:
            st.info("Chưa đọc được danh sách tài khoản từ CSDL.")
        else:
            st.dataframe(role_df, use_container_width=True, hide_index=True)
    with right:
        st.markdown("#### Nguồn SQL gần đây")
        source_df = _source_counts_dataframe(query_stats["source_counts"])
        if source_df.empty:
            st.info("Chưa có log truy vấn.")
        else:
            st.dataframe(source_df, use_container_width=True, hide_index=True)

    st.markdown("#### Truy vấn gần đây")
    recent_df = _logs_dataframe(logs[:10])
    if recent_df.empty:
        st.info("Chưa có lịch sử truy vấn trong run_log.jsonl.")
    else:
        st.dataframe(recent_df, use_container_width=True, hide_index=True)


def render_query_monitoring_page() -> None:
    st.markdown('<div class="nl2sql-section-card">', unsafe_allow_html=True)
    st.markdown("### Giám sát truy vấn NL2SQL")
    st.markdown('</div>', unsafe_allow_html=True)

    logs = normalized_run_logs(limit=1000)
    if not logs:
        st.info("Chưa có dữ liệu trong artifacts_online/run_log.jsonl.")
        return

    role_options = ["Tất cả"] + sorted({_role_label(str(log.get("role") or "")) for log in logs if log.get("role")})
    status_options = ["Tất cả", "Thành công", "Lỗi", "Không rõ"]
    source_options = ["Tất cả"] + sorted({_source_label(str(log.get("source") or "")) for log in logs if log.get("source")})

    col1, col2, col3 = st.columns(3)
    with col1:
        role_filter = st.selectbox("Vai trò", role_options, key="query_monitor_role")
    with col2:
        status_filter = st.selectbox("Trạng thái", status_options, key="query_monitor_status")
    with col3:
        source_filter = st.selectbox("Nguồn SQL", source_options, key="query_monitor_source")

    keyword = st.text_input("Tìm theo câu hỏi/người dùng/run_id", key="query_monitor_keyword")
    keyword_norm = keyword.strip().lower()

    filtered = []
    for log in logs:
        role_label_value = _role_label(str(log.get("role") or "")) if log.get("role") else ""
        source_label_value = _source_label(str(log.get("source") or ""))
        searchable = " ".join([
            str(log.get("question") or ""),
            str(log.get("username") or ""),
            str(log.get("run_id") or ""),
        ]).lower()
        if role_filter != "Tất cả" and role_label_value != role_filter:
            continue
        if status_filter != "Tất cả" and log.get("status") != status_filter:
            continue
        if source_filter != "Tất cả" and source_label_value != source_filter:
            continue
        if keyword_norm and keyword_norm not in searchable:
            continue
        filtered.append(log)

    stats = query_statistics(filtered)
    col4, col5, col6, col7 = st.columns(4)
    col4.metric("Số log đang xem", format_row_count(len(filtered)))
    col5.metric("Thành công", format_row_count(stats["successful_queries"]))
    col6.metric("Lỗi", format_row_count(stats["failed_queries"]))
    col7.metric("Thời gian TB", format_duration(float(stats["average_elapsed_seconds"])))

    df = _logs_dataframe(filtered)
    if df.empty:
        st.info("Không có log phù hợp với bộ lọc.")
    else:
        st.dataframe(df, use_container_width=True, hide_index=True)


def _artifact_run_options(logs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    options = []
    seen = set()
    for log in logs:
        run_id = str(log.get("run_id") or "").strip()
        if not run_id or run_id in seen:
            continue
        seen.add(run_id)
        options.append(log)
    return options


def _format_run_option(log: Dict[str, Any]) -> str:
    question = str(log.get("question") or "")
    if len(question) > 78:
        question = question[:75].rstrip() + "..."
    return f"{log.get('created_at') or ''} | {log.get('run_id') or ''} | {question}"


def render_artifact_review_page() -> None:
    st.markdown('<div class="nl2sql-section-card">', unsafe_allow_html=True)
    st.markdown("### Log / Artifact kiểm thử")
    st.markdown('</div>', unsafe_allow_html=True)

    logs = normalized_run_logs(limit=1000)
    options = _artifact_run_options(logs)
    if not options:
        st.info("Chưa có run_id trong log để xem artifact.")
        return

    selected_index = st.selectbox(
        "Chọn lần chạy",
        options=list(range(len(options))),
        format_func=lambda idx: _format_run_option(options[idx]),
        key="artifact_selected_run",
    )
    selected = options[int(selected_index)]
    run_id = str(selected.get("run_id") or "")
    artifact_dir = str(selected.get("artifact_dir") or "")
    run_dir = run_artifact_dir(run_id, artifact_dir)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Trạng thái", selected.get("status") or "Không rõ")
    col2.metric("Số dòng", format_row_count(int(selected.get("rows") or 0)))
    col3.metric("Thời gian", format_duration(float(selected.get("elapsed_seconds") or 0.0)))
    col4.metric("Nguồn SQL", _source_label(str(selected.get("source") or "")))

    st.markdown("#### Thông tin lần chạy")
    st.json({
        "run_id": run_id,
        "created_at": selected.get("created_at"),
        "username": selected.get("username"),
        "role": selected.get("role"),
        "question": selected.get("question"),
        "artifact_dir": str(run_dir) if run_dir else artifact_dir,
        "error": selected.get("error") or "",
    })

    artifacts = available_artifacts(run_id, artifact_dir)
    if not artifacts:
        st.warning(
            "Chưa tìm thấy thư mục artifact tương ứng. Có thể log này được tạo ở máy/thư mục khác, "
            "hoặc thư mục artifacts_online/runs đã bị xóa."
        )
        return

    filename_options = [item["filename"] for item in artifacts]
    label_by_file = {item["filename"]: item["label"] for item in artifacts}
    selected_file = st.selectbox(
        "Chọn artifact cần xem",
        filename_options,
        format_func=lambda name: f"{label_by_file.get(name, name)} ({name})",
        key="artifact_selected_file",
    )

    st.markdown(f"#### {label_by_file.get(selected_file, selected_file)}")
    if selected_file in TEXT_ARTIFACTS:
        text = read_text_artifact(run_id, selected_file, artifact_dir)
        language = "sql" if selected_file.endswith(".sql") else None
        if language:
            st.code(text or "-- Không có nội dung", language=language)
        else:
            st.text_area(selected_file, text or "Không có nội dung", height=360)
    elif selected_file in JSON_ARTIFACTS:
        st.json(read_json_artifact(run_id, selected_file, artifact_dir))
    elif selected_file in CSV_ARTIFACTS:
        df = read_csv_artifact(run_id, selected_file, artifact_dir)
        if df.empty:
            st.info("File kết quả rỗng hoặc không đọc được.")
        else:
            st.dataframe(dataframe_for_display(df), use_container_width=True, hide_index=True)
    else:
        st.info("Loại artifact này chưa hỗ trợ xem trực tiếp trên giao diện.")



def _format_column_key(value: Any) -> str:
    key = str(value or "").strip().upper()
    return {
        "PRI": "Khóa chính",
        "MUL": "Khóa ngoại/Chỉ mục",
        "UNI": "Duy nhất",
    }.get(key, key or "")


def _schema_tables_dataframe(rows: List[Dict[str, Any]]) -> pd.DataFrame:
    data = []
    for index, row in enumerate(rows, start=1):
        data.append({
            "STT": index,
            "Tên bảng": row.get("table_name") or "",
            "Loại": row.get("table_type") or "",
            "Số dòng ước tính": row.get("estimated_rows") if row.get("estimated_rows") is not None else "",
            "Ghi chú": row.get("table_comment") or "",
        })
    return pd.DataFrame(data)


def _schema_columns_dataframe(table_name: str, rows: List[Dict[str, Any]]) -> pd.DataFrame:
    denied = denied_columns_for_table(table_name)
    data = []
    for row in rows:
        column_name = str(row.get("column_name") or "")
        data.append({
            "STT": row.get("ordinal_position") or "",
            "Tên cột": column_name,
            "Kiểu dữ liệu": row.get("column_type") or "",
            "Bắt buộc": "Có" if str(row.get("is_nullable") or "").upper() == "NO" else "Không",
            "Khóa": _format_column_key(row.get("column_key")),
            "Mặc định": row.get("column_default") if row.get("column_default") is not None else "",
            "Extra": row.get("extra") or "",
            "Dữ liệu mẫu": "Ẩn giá trị" if column_name.lower() in denied else "Hiển thị",
            "Ghi chú": row.get("column_comment") or "",
        })
    return pd.DataFrame(data)


def _schema_foreign_keys_dataframe(rows: List[Dict[str, Any]]) -> pd.DataFrame:
    data = []
    for row in rows:
        data.append({
            "Bảng": row.get("table_name") or "",
            "Cột": row.get("column_name") or "",
            "Ràng buộc": row.get("constraint_name") or "",
            "Tham chiếu bảng": row.get("referenced_table_name") or "",
            "Tham chiếu cột": row.get("referenced_column_name") or "",
        })
    return pd.DataFrame(data)


def _schema_search_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    return df.rename(columns={
        "table_name": "Bảng",
        "column_name": "Cột",
        "column_type": "Kiểu dữ liệu",
        "column_key": "Khóa",
        "is_nullable": "Cho phép NULL",
        "column_comment": "Ghi chú",
    })


def render_schema_explorer_page(user: Dict[str, Any] | None = None) -> None:
    if normalize_role(str((user or {}).get("role") or "")) != "admin":
        st.error("Bạn không có quyền truy cập trang CSDL & Schema.")
        return

    st.markdown('<div class="nl2sql-section-card">', unsafe_allow_html=True)
    st.markdown("### CSDL & Schema")
    st.caption(
        "Trang này chỉ đọc dữ liệu để hỗ trợ kiểm thử NL2SQL: "
        "xem danh sách bảng, cấu trúc cột, khóa ngoại và dữ liệu mẫu giới hạn. "
        "Hệ thống không cho sửa/xóa dữ liệu tại đây."
    )
    st.markdown('</div>', unsafe_allow_html=True)

    try:
        database = current_database_name()
        tables = list_tables(database)
        foreign_keys = list_foreign_keys(database=database)
    except Exception as exc:
        st.error(f"Chưa đọc được schema từ MySQL: {exc}")
        return

    if st.button("Làm mới schema", key="schema_explorer_refresh"):
        clear_schema_cache()
        st.success("Đã làm mới cache schema.")
        st.rerun()

    table_options = [str(row.get("table_name") or "") for row in tables if row.get("table_name")]
    col1, col2, col3 = st.columns(3)
    col1.metric("Database", database or "")
    col2.metric("Số bảng", format_row_count(len(table_options)))
    col3.metric("Khóa ngoại", format_row_count(len(foreign_keys)))

    if not table_options:
        st.info("Chưa tìm thấy bảng nào trong database hiện tại.")
        return

    tab_tables, tab_columns, tab_fk, tab_sample = st.tabs([
        "Danh sách bảng",
        "Cấu trúc bảng",
        "Quan hệ khóa ngoại",
        "Dữ liệu mẫu",
    ])

    with tab_tables:
        st.markdown("#### Danh sách bảng trong MySQL")
        keyword = st.text_input("Tìm tên bảng/cột", key="schema_explorer_keyword")
        if keyword.strip():
            search_df = _schema_search_dataframe(search_schema(keyword, database))
            if search_df.empty:
                st.info("Không có bảng/cột phù hợp với từ khóa.")
            else:
                st.dataframe(dataframe_for_display(search_df), use_container_width=True, hide_index=True)
        else:
            st.dataframe(_schema_tables_dataframe(tables), use_container_width=True, hide_index=True)

    with tab_columns:
        selected_table = st.selectbox("Chọn bảng", table_options, key="schema_explorer_columns_table")
        columns = list_columns(selected_table, database)
        st.markdown(f"#### Cấu trúc bảng `{selected_table}`")
        st.dataframe(_schema_columns_dataframe(selected_table, columns), use_container_width=True, hide_index=True)

    with tab_fk:
        filter_options = ["Tất cả"] + table_options
        selected_fk_table = st.selectbox("Lọc theo bảng", filter_options, key="schema_explorer_fk_table")
        fk_rows = foreign_keys if selected_fk_table == "Tất cả" else list_foreign_keys(selected_fk_table, database)
        fk_df = _schema_foreign_keys_dataframe(fk_rows)
        if fk_df.empty:
            st.info("Bảng đang chọn không có khóa ngoại hoặc chưa đọc được thông tin quan hệ.")
        else:
            st.dataframe(fk_df, use_container_width=True, hide_index=True)

    with tab_sample:
        st.markdown("#### Dữ liệu mẫu giới hạn")
        selected_sample_table = st.selectbox("Chọn bảng xem mẫu", table_options, key="schema_explorer_sample_table")
        limit = st.slider("Số dòng tối đa", min_value=5, max_value=100, value=20, step=5, key="schema_explorer_sample_limit")
        denied = sorted(denied_columns_for_table(selected_sample_table))
        if denied:
            st.info("Một số cột nhạy cảm được ẩn khỏi dữ liệu mẫu theo cấu hình phân quyền.")
        try:
            sample_df = sample_table_data(selected_sample_table, limit=limit, database=database)
        except Exception as exc:
            st.error(f"Không đọc được dữ liệu mẫu: {exc}")
            return
        if sample_df.empty:
            st.info("Bảng không có dữ liệu mẫu hoặc tất cả cột đang bị ẩn.")
        else:
            st.dataframe(dataframe_for_display(sample_df), use_container_width=True, hide_index=True)
