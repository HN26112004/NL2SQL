from __future__ import annotations

import json
from typing import Any, Dict

import pandas as pd

from core.config_utils import artifact_path, ensure_parent
from core.text_utils import contains_any_phrase, norm_text


def _format_row_count(n: int) -> str:
    return f"{int(n):,}".replace(",", ".")


def _format_scalar(value: Any) -> str:
    if pd.isna(value):
        return "không có dữ liệu"
    if isinstance(value, float):
        if abs(value - round(value)) < 1e-9:
            return _format_row_count(int(round(value)))
        return f"{value:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    if isinstance(value, int):
        return _format_row_count(value)
    return str(value)


def _read_text_artifact(key: str) -> str:
    path = artifact_path(key)
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()


def _read_json_artifact(key: str) -> Dict[str, Any]:
    path = artifact_path(key)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _entity_label(question: str, spec: Dict[str, Any], column_name: str = "") -> str:
    qn = norm_text(question)
    intent = str(spec.get("intent") or "")
    col = norm_text(column_name)
    outputs = " ".join(str(x) for x in spec.get("required_outputs") or [])
    haystack = f"{qn} {intent} {norm_text(outputs)} {col}"

    if contains_any_phrase(haystack, ["benh nhan", "nguoi benh", "ma_benh_nhan", "so_benh_nhan"]):
        return "bệnh nhân"
    if contains_any_phrase(haystack, ["bac si", "bac sy", "ma_bac_si", "so_bac_si"]):
        return "bác sĩ"
    if contains_any_phrase(haystack, ["lich hen", "lich kham", "dat lich", "so_luot_dat_lich"]):
        if contains_any_phrase(qn, ["zalo"]):
            return "lịch hẹn được đặt qua Zalo"
        return "lịch hẹn"
    if contains_any_phrase(haystack, ["phieu kham", "luot kham", "so_phieu_kham"]):
        return "phiếu khám"
    if contains_any_phrase(haystack, ["hoa don", "vien phi", "so_hoa_don"]):
        return "hóa đơn"
    if contains_any_phrase(haystack, ["thuoc", "duoc pham", "so_thuoc"]):
        return "thuốc"
    if contains_any_phrase(haystack, ["dich vu", "dich vu y te", "so_dich_vu"]):
        return "dịch vụ"
    if contains_any_phrase(haystack, ["thanh toan", "giao dich"]):
        return "giao dịch thanh toán"
    return "kết quả"


def _scalar_answer(value: Any, column_name: str, question: str, spec: Dict[str, Any]) -> str:
    text_value = _format_scalar(value)
    entity = _entity_label(question, spec, column_name)
    qn = norm_text(question)
    col = norm_text(column_name)
    intent = str(spec.get("intent") or "")

    if intent == "patient_self_debt_status" or "tong_no_vien_phi" in col:
        try:
            amount = float(value or 0)
        except Exception:
            amount = 0.0
        if amount <= 0:
            return "Bạn hiện không còn nợ viện phí."
        return f"Bạn hiện còn nợ viện phí tổng cộng {text_value} đồng."

    if contains_any_phrase(f"{qn} {col} {intent}", ["bao nhieu", "so luong", "dem", "tong so", "count"]):
        if entity == "kết quả":
            return f"Có tổng cộng {text_value} kết quả phù hợp."
        return f"Có tổng cộng {text_value} {entity} trong hệ thống."

    return f"Kết quả truy vấn là {text_value}."


def _build_answer(df: pd.DataFrame, *, question: str = "", spec: Dict[str, Any] | None = None) -> str:
    """
    Build a concise end-user answer.

    The detailed rows are already displayed by Streamlit as a dataframe, so this
    summary intentionally avoids dumping technical column names or the first N
    records into the chat message.
    """
    spec = spec or {}
    row_count = int(len(df))
    if row_count == 0:
        return "Không tìm thấy bản ghi phù hợp với câu hỏi này trong cơ sở dữ liệu."

    if row_count == 1 and len(df.columns) == 1:
        return _scalar_answer(df.iloc[0, 0], str(df.columns[0]), question, spec)

    if row_count == 1:
        return "Tìm thấy 1 kết quả phù hợp. Thông tin chi tiết được hiển thị trong bảng bên dưới."

    return f"Tìm thấy {_format_row_count(row_count)} kết quả phù hợp. Kết quả chi tiết được hiển thị trong bảng bên dưới."


def main() -> None:
    csv_path = artifact_path("result_csv")
    if not csv_path.exists():
        raise FileNotFoundError("Chưa có result.csv. Hãy chạy execute_sql trước.")

    df = pd.read_csv(csv_path)
    question = _read_text_artifact("rewritten_question") or _read_text_artifact("question")
    spec = _read_json_artifact("query_spec")
    answer = _build_answer(df, question=question, spec=spec)

    out = ensure_parent(artifact_path("answer"))
    out.write_text(answer + "\n", encoding="utf-8")
    print(answer)


if __name__ == "__main__":
    main()
