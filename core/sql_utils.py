from __future__ import annotations

import re
from typing import Iterable, List, Optional

try:
    import sqlglot  # type: ignore
except Exception:  # Cho phép chạy validation cơ bản nếu môi trường chưa cài sqlglot.
    sqlglot = None

DENY_KEYWORDS = [
    "insert", "update", "delete", "drop", "alter", "truncate", "create", "replace",
    "grant", "revoke", "call", "exec", "execute", "load data", "load_file", "into outfile"
]


def strip_sql_fence(text: str) -> str:
    text = (text or "").strip()
    # Lấy nội dung code fence SQL nếu có.
    m = re.search(r"```(?:sql)?\s*(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
    if m:
        text = m.group(1).strip()
    text = re.sub(r"^```(?:sql)?", "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"```$", "", text).strip()
    return text


def extract_first_select(text: str) -> str:
    s = strip_sql_fence(text)
    m = re.search(r"(?is)\bselect\b", s)
    if not m:
        return s
    s = s[m.start():]
    # Cắt sau dấu ; đầu tiên nếu có nhiều câu.
    semi = s.find(";")
    if semi >= 0:
        s = s[: semi + 1]
    return s.strip()


def contains_internal_semicolon(sql: str) -> bool:
    s = strip_sql_fence(sql).strip()
    if s.endswith(";"):
        s = s[:-1]
    return ";" in s


def ensure_select_only(sql: str) -> str:
    sql = extract_first_select(sql).strip().rstrip(";") + ";"
    lowered = re.sub(r"\s+", " ", sql.lower()).strip()
    if contains_internal_semicolon(sql):
        raise ValueError("SQL có nhiều hơn một câu lệnh.")
    for kw in DENY_KEYWORDS:
        if re.search(rf"\b{re.escape(kw)}\b", lowered, flags=re.IGNORECASE):
            raise ValueError(f"SQL chứa từ khóa không được phép: {kw}")
    if not lowered.startswith("select"):
        raise ValueError("SQL không bắt đầu bằng SELECT.")
    if sqlglot is not None:
        parsed = sqlglot.parse_one(sql, read="mysql")
        if parsed.key.upper() != "SELECT":
            raise ValueError("SQL không phải SELECT.")
    return sql


def ensure_limit(sql: str, default_limit: int = 100) -> str:
    s = sql.strip().rstrip(";")
    # Không thêm LIMIT cho truy vấn aggregate/count đơn dòng hoặc đã có limit.
    if re.search(r"\blimit\b", s, flags=re.IGNORECASE):
        return s + ";"
    if re.search(r"\b(count|sum|avg|min|max)\s*\(", s, flags=re.IGNORECASE) and not re.search(r"\bgroup\s+by\b", s, flags=re.IGNORECASE):
        return s + ";"
    return s + f"\nLIMIT {default_limit};"


def normalize_sql(sql: str, *, default_limit: int = 100) -> str:
    return ensure_limit(ensure_select_only(sql), default_limit=default_limit)


def sql_mentions_required_outputs(sql: str, required_outputs: Iterable[str]) -> List[str]:
    """Trả về required output chưa thấy trong SQL, kiểm tra mềm theo tên cột.

    Không bắt alias/table tuyệt đối vì LLM có thể dùng alias bn/hd.
    """
    s = sql.lower()
    missing: List[str] = []
    for qcol in required_outputs or []:
        if "(" in qcol:  # expression, bỏ qua kiểm tra mềm
            continue
        col = qcol.split(".")[-1].strip("` ").lower()
        if col and re.search(rf"\b{re.escape(col)}\b", s) is None:
            missing.append(qcol)
    return missing
