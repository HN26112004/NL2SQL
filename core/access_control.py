from __future__ import annotations

from dataclasses import asdict, dataclass, field
from copy import deepcopy
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Optional, Set, Tuple

from .config_utils import artifact_path, load_json_config


_SQL_RESERVED_ALIAS_WORDS = {
    "where", "join", "left", "right", "inner", "outer", "full", "cross",
    "on", "group", "order", "limit", "having", "union", "as",
}


@dataclass
class AccessValidationResult:
    ok: bool
    role: str = "anonymous"
    tables_used: List[str] = field(default_factory=list)
    allowed_tables: List[str] = field(default_factory=list)
    applied_filters: List[str] = field(default_factory=list)
    violations: List[str] = field(default_factory=list)
    sql_rewritten: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class AccessControlError(PermissionError):
    """SQL hoặc schema vượt quyền truy cập của người dùng hiện tại."""

    def __init__(self, result: AccessValidationResult):
        self.result = result
        msg = "Không có quyền truy cập dữ liệu: " + "; ".join(result.violations)
        super().__init__(msg)


def load_role_permission_config() -> Dict[str, Any]:
    """Đọc toàn bộ cấu hình phân quyền.

    File role_permissions.json ngoài danh sách role còn có thể chứa các rule chung
    như global_denied_columns. Tách hàm này để phần kiểm soát cột không phải
    hard-code tên cột nhạy cảm trong Python.
    """

    return load_json_config("role_permissions.json")


def load_role_permissions() -> Dict[str, Any]:
    return load_role_permission_config().get("roles", {})


def role_policy(role: str | None) -> Dict[str, Any]:
    roles = load_role_permissions()
    role_name = (role or "").strip() or "anonymous"
    return roles.get(role_name, {})


def role_label(role: str | None) -> str:
    policy = role_policy(role)
    return str(policy.get("label") or role or "Chưa xác định")


def _allowed_tables_for_policy(policy: Mapping[str, Any], all_tables: Iterable[str] | None = None) -> Set[str]:
    allowed = [str(t).strip() for t in (policy.get("allowed_tables") or []) if str(t).strip()]
    if "*" in allowed:
        return set(str(t) for t in (all_tables or [])) if all_tables is not None else {"*"}
    return set(allowed)


def _normalize_column_rules(raw: Mapping[str, Any] | None) -> Dict[str, Set[str]]:
    rules: Dict[str, Set[str]] = {}
    for table, columns in (raw or {}).items():
        table_name = str(table or "").strip().lower()
        if not table_name:
            continue
        rules[table_name] = {str(col).strip().lower() for col in (columns or []) if str(col).strip()}
    return rules


def _denied_columns_for_policy(policy: Mapping[str, Any]) -> Dict[str, Set[str]]:
    """Gộp cột cấm toàn hệ thống và cột cấm riêng theo role."""

    cfg = load_role_permission_config()
    denied = _normalize_column_rules(cfg.get("global_denied_columns") or {})
    for table, columns in _normalize_column_rules(policy.get("denied_columns") or {}).items():
        denied.setdefault(table, set()).update(columns)
    return denied


def _column_allowlist_for_policy(policy: Mapping[str, Any]) -> Dict[str, Set[str]]:
    """Danh sách cột được phép theo bảng nếu role cần giới hạn hẹp hơn mức bảng."""

    return _normalize_column_rules(policy.get("column_allowlist") or {})


def _filter_columns_for_policy(table: str, meta: Any, policy: Mapping[str, Any]) -> Any:
    """Trả bản sao table metadata đã bỏ cột ngoài quyền trước khi đưa vào prompt."""

    if not isinstance(meta, Mapping):
        return meta
    table_name = str(table or "").strip().lower()
    allowlist = _column_allowlist_for_policy(policy).get(table_name)
    denied = _denied_columns_for_policy(policy).get(table_name, set())
    if allowlist is None and not denied:
        return deepcopy(meta)

    filtered = deepcopy(dict(meta))
    columns = []
    for col in filtered.get("columns") or []:
        if not isinstance(col, Mapping):
            columns.append(col)
            continue
        col_name = str(col.get("column_name") or "").strip().lower()
        if not col_name:
            columns.append(col)
            continue
        if col_name in denied:
            continue
        if allowlist is not None and col_name not in allowlist:
            continue
        columns.append(col)
    filtered["columns"] = columns
    return filtered


def is_table_allowed(table: str, user_context: Mapping[str, Any] | None, *, all_tables: Iterable[str] | None = None) -> bool:
    if not user_context:
        return False
    policy = role_policy(str(user_context.get("role") or ""))
    allowed = _allowed_tables_for_policy(policy, all_tables=all_tables)
    return "*" in allowed or table in allowed


def filter_schema_by_permissions(schema_by_table: Dict[str, Any], user_context: Mapping[str, Any] | None) -> Dict[str, Any]:
    """Giới hạn schema đưa vào LLM theo vai trò người dùng.

    Hàm này không sửa schema gốc, chỉ trả về bản đã lọc để search_schema/build_prompt
    không đưa bảng ngoài quyền vào prompt.
    """

    if not user_context:
        return {}
    policy = role_policy(str(user_context.get("role") or ""))
    allowed = _allowed_tables_for_policy(policy, all_tables=schema_by_table.keys())
    if not allowed:
        return {}
    return {
        table: _filter_columns_for_policy(table, meta, policy)
        for table, meta in schema_by_table.items()
        if table in allowed
    }


def read_user_context(default: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Đọc user_context từ artifact của run hiện tại hoặc từ biến môi trường."""

    env_raw = os.getenv("NL2SQL_USER_CONTEXT_JSON", "").strip()
    if env_raw:
        try:
            data = json.loads(env_raw)
            if isinstance(data, dict):
                return data
        except Exception:
            pass

    try:
        path = artifact_path("user_context")
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass

    return default or {}


def access_summary_for_prompt(user_context: Mapping[str, Any] | None) -> str:
    if not user_context:
        return (
            "Người dùng chưa đăng nhập. Không được sinh SQL truy cập dữ liệu bệnh viện."
        )
    role = str(user_context.get("role") or "")
    policy = role_policy(role)
    label = policy.get("label") or role
    allowed = policy.get("allowed_tables") or []
    row_scope = policy.get("row_scope") or {}
    lines = [
        "RÀNG BUỘC PHÂN QUYỀN DỮ LIỆU:",
        f"- Người dùng hiện tại: {user_context.get('display_name') or user_context.get('username')} ({label}).",
        "- Chỉ được sinh SQL với các bảng xuất hiện trong SCHEMA PHÙ HỢP bên trên.",
    ]
    if allowed and "*" not in allowed:
        lines.append("- Các bảng được phép theo vai trò: " + ", ".join(str(t) for t in allowed) + ".")
    if row_scope.get("enabled"):
        filters = row_scope.get("filters") or {}
        concrete = []
        for table, mapping in filters.items():
            if not isinstance(mapping, Mapping):
                continue
            for column, context_key in mapping.items():
                value = user_context.get(str(context_key))
                if value:
                    concrete.append(f"{table}.{column} = '{value}'")
        if concrete:
            lines.append("- Mọi truy vấn dữ liệu nghiệp vụ phải lọc theo phạm vi người dùng: " + "; ".join(concrete) + ".")
            lines.append("- Nếu truy vấn bảng chi tiết không có cột lọc trực tiếp, phải JOIN qua bảng cha có điều kiện lọc trên.")
    return "\n".join(lines)


def _sql_literal(value: Any) -> str:
    if value is None:
        return "NULL"
    s = str(value)
    return "'" + s.replace("'", "''") + "'"


def _strip_semicolon(sql: str) -> str:
    return (sql or "").strip().rstrip(";").strip()


def _collect_table_aliases(sql: str) -> Tuple[Dict[str, str], List[str]]:
    """Trích alias bảng từ FROM/JOIN bằng regex nhẹ, phù hợp với SELECT phẳng của pipeline."""

    alias_to_table: Dict[str, str] = {}
    tables_used: List[str] = []
    pattern = re.compile(
        r"\b(?:from|join)\s+`?([a-zA-Z_][\w]*)`?(?:\s+(?:as\s+)?`?([a-zA-Z_][\w]*)`?)?",
        flags=re.IGNORECASE,
    )
    for match in pattern.finditer(sql):
        table = match.group(1).lower()
        alias = (match.group(2) or table).lower()
        if alias in _SQL_RESERVED_ALIAS_WORDS:
            alias = table
        if table not in tables_used:
            tables_used.append(table)
        alias_to_table[table] = table
        alias_to_table[alias] = table
    return alias_to_table, tables_used


def _collect_query_table_refs(sql: str) -> Dict[str, str]:
    """Lấy alias thật sự xuất hiện trong FROM/JOIN.

    Khác với _collect_table_aliases, hàm này không thêm đồng thời cả tên bảng
    khi bảng đã có alias. Nhờ vậy kiểm tra join graph không tạo thêm node giả.
    """

    refs: Dict[str, str] = {}
    pattern = re.compile(
        r"\b(?:from|join)\s+`?([a-zA-Z_][\w]*)`?(?:\s+(?:as\s+)?`?([a-zA-Z_][\w]*)`?)?",
        flags=re.IGNORECASE,
    )
    for match in pattern.finditer(sql):
        table = match.group(1).lower()
        alias = (match.group(2) or table).lower()
        if alias in _SQL_RESERVED_ALIAS_WORDS:
            alias = table
        refs[alias] = table
    return refs


def _join_alias_graph(sql: str, aliases: Mapping[str, str]) -> Dict[str, Set[str]]:
    """Tạo graph alias từ các điều kiện nối dạng alias.col = alias.col."""

    graph: Dict[str, Set[str]] = {alias: set() for alias in aliases}
    pattern = re.compile(
        r"`?([a-zA-Z_][\w]*)`?\s*\.\s*`?[a-zA-Z_][\w]*`?\s*=\s*`?([a-zA-Z_][\w]*)`?\s*\.\s*`?[a-zA-Z_][\w]*`?",
        flags=re.IGNORECASE,
    )
    for match in pattern.finditer(sql):
        left = match.group(1).lower()
        right = match.group(2).lower()
        if left in aliases and right in aliases and left != right:
            graph.setdefault(left, set()).add(right)
            graph.setdefault(right, set()).add(left)
    return graph


def _reachable_aliases(graph: Mapping[str, Set[str]], starts: Iterable[str]) -> Set[str]:
    seen: Set[str] = set()
    stack = [s for s in starts if s in graph]
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(sorted(graph.get(cur, set()) - seen))
    return seen


def _top_level_from_segment(sql: str) -> str:
    lowered = sql.lower()
    match = re.search(r"\bfrom\b", lowered)
    if not match:
        return ""
    start = match.end()
    positions = _top_level_clause_positions(sql)
    following = [span[0] for name, span in positions.items() if name in {"where", "group by", "having", "order by", "limit"} and span[0] > start]
    end = min(following) if following else len(sql)
    return sql[start:end]


def _split_top_level_csv(text: str) -> List[str]:
    parts: List[str] = []
    start = 0
    depth = 0
    quote: str | None = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in {"'", '"', "`"}:
            quote = ch
            i += 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            parts.append(text[start:i].strip())
            start = i + 1
        i += 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _select_list_segment(sql: str) -> str:
    match = re.search(r"\bselect\b", sql, flags=re.IGNORECASE)
    from_match = re.search(r"\bfrom\b", sql, flags=re.IGNORECASE)
    if not match or not from_match or from_match.start() <= match.end():
        return ""
    return sql[match.end():from_match.start()].strip()


def _row_scope_shape_violations(sql: str, policy: Mapping[str, Any]) -> List[str]:
    """Chặn các dạng SQL dễ làm rò dữ liệu khi role có row-level scope.

    Đây là guard ở mức demo: vẫn cho phép JOIN nghiệp vụ hợp lệ, nhưng không cho
    subquery/CTE/UNION/CROSS JOIN/comma join/JOIN thiếu điều kiện thật.
    """

    row_scope = policy.get("row_scope") or {}
    if not row_scope.get("enabled"):
        return []

    lowered = sql.lower()
    violations: List[str] = []
    if re.search(r"\bwith\b", lowered):
        violations.append("Role có row-level scope không được dùng WITH/CTE.")
    if re.search(r"\bunion\b", lowered):
        violations.append("Role có row-level scope không được dùng UNION.")
    if len(re.findall(r"\bselect\b", lowered)) > 1 or re.search(r"\(\s*select\b", lowered):
        violations.append("Role có row-level scope không được dùng subquery.")
    if re.search(r"\b(from|join)\s*\(\s*select\b", lowered):
        violations.append("Role có row-level scope không được dùng derived table.")
    if re.search(r"\bcross\s+join\b", lowered):
        violations.append("Không được dùng CROSS JOIN với role có row-level scope.")
    if "," in _top_level_from_segment(sql):
        violations.append("Không được dùng comma join; hãy dùng JOIN ... ON rõ ràng.")

    join_blocks = re.finditer(
        r"\bjoin\s+`?[a-zA-Z_][\w]*`?(?:\s+(?:as\s+)?`?[a-zA-Z_][\w]*`?)?(.*?)(?=\b(?:left|right|inner|outer|full|cross)?\s*join\b|\bwhere\b|\bgroup\s+by\b|\border\s+by\b|\bhaving\b|\blimit\b|$)",
        sql,
        flags=re.IGNORECASE | re.DOTALL,
    )
    for block in join_blocks:
        tail = block.group(1) or ""
        if not re.search(r"\bon\b", tail, flags=re.IGNORECASE):
            violations.append("Mỗi JOIN với role có row-level scope phải có điều kiện ON.")
            continue
        if re.search(r"\bon\s*(?:\(?\s*1\s*=\s*1\s*\)?|\(?\s*true\s*\)?)\b", tail, flags=re.IGNORECASE):
            violations.append("Không được JOIN không ràng buộc kiểu ON 1=1 hoặc ON TRUE.")
    return violations


def _row_scope_join_graph_violations(sql: str, policy: Mapping[str, Any]) -> List[str]:
    row_scope = policy.get("row_scope") or {}
    if not row_scope.get("enabled"):
        return []

    aliases = _collect_query_table_refs(sql)
    if len(aliases) <= 1:
        return []

    filters = row_scope.get("filters") or {}
    direct_filter_tables = {str(t).lower() for t in filters.keys()}
    unrestricted = {str(t).lower() for t in (row_scope.get("unrestricted_tables") or [])}
    protected_aliases = {alias for alias, table in aliases.items() if table not in unrestricted}
    anchor_aliases = {alias for alias, table in aliases.items() if table in direct_filter_tables}

    if not protected_aliases or not anchor_aliases:
        return []

    reachable = _reachable_aliases(_join_alias_graph(sql, aliases), anchor_aliases)
    disconnected = sorted(
        f"{alias}->{aliases[alias]}"
        for alias in protected_aliases
        if alias not in reachable
    )
    if not disconnected:
        return []
    return [
        "Các bảng nghiệp vụ phải JOIN bằng điều kiện khóa rõ ràng về bảng có filter row-level. "
        "Alias chưa nối được: " + ", ".join(disconnected)
    ]


def _column_policy_violations(sql: str, policy: Mapping[str, Any]) -> List[str]:
    """Kiểm tra cột bị cấm/ngoài allowlist trước khi chạy SQL."""

    denied = _denied_columns_for_policy(policy)
    allowlists = _column_allowlist_for_policy(policy)
    if not denied and not allowlists:
        return []

    aliases = _collect_query_table_refs(sql)
    if not aliases:
        return []

    violations: List[str] = []
    select_parts = _split_top_level_csv(_select_list_segment(sql))
    tables_with_rules = {
        table for table in set(aliases.values())
        if table in denied or table in allowlists
    }

    def check_column(table: str, column: str, qualifier: str | None = None) -> None:
        table_name = table.lower()
        col_name = column.lower()
        if col_name in denied.get(table_name, set()):
            prefix = f"{qualifier}." if qualifier else f"{table_name}."
            violations.append(f"Cột `{prefix}{col_name}` là cột nhạy cảm không được truy vấn bằng NL2SQL.")
            return
        allowlist = allowlists.get(table_name)
        if allowlist is not None and col_name not in allowlist:
            prefix = f"{qualifier}." if qualifier else f"{table_name}."
            violations.append(f"Cột `{prefix}{col_name}` không nằm trong phạm vi cột được phép của vai trò hiện tại.")

    for part in select_parts:
        item = part.strip()
        if not item:
            continue
        if item == "*":
            for table in sorted(tables_with_rules):
                violations.append(f"Không được SELECT * từ bảng `{table}` vì bảng này có giới hạn cột.")
            continue
        m_star = re.match(r"^`?([a-zA-Z_][\w]*)`?\s*\.\s*\*\s*$", item)
        if m_star:
            alias = m_star.group(1).lower()
            table = aliases.get(alias)
            if table in tables_with_rules:
                violations.append(f"Không được SELECT {alias}.* vì bảng `{table}` có giới hạn cột.")
            continue

        m_col = re.match(r"^`?([a-zA-Z_][\w]*)`?\s*\.\s*`?([a-zA-Z_][\w]*)`?(?:\s+(?:as\s+)?`?[a-zA-Z_][\w]*`?)?\s*$", item, flags=re.IGNORECASE)
        if m_col:
            alias = m_col.group(1).lower()
            column = m_col.group(2).lower()
            table = aliases.get(alias)
            if table:
                check_column(table, column, alias)
            continue

        if len(set(aliases.values())) == 1:
            m_plain = re.match(r"^`?([a-zA-Z_][\w]*)`?(?:\s+(?:as\s+)?`?[a-zA-Z_][\w]*`?)?\s*$", item, flags=re.IGNORECASE)
            if m_plain:
                table = next(iter(aliases.values()))
                check_column(table, m_plain.group(1).lower())

    for qualifier, column in re.findall(r"`?([a-zA-Z_][\w]*)`?\s*\.\s*`?([a-zA-Z_][\w]*)`?", sql):
        alias = qualifier.lower()
        table = aliases.get(alias)
        if table:
            check_column(table, column.lower(), alias)

    # Với cột cực nhạy cảm, chặn cả tham chiếu không qualifier trong SQL một bảng.
    if len(set(aliases.values())) == 1:
        table = next(iter(aliases.values()))
        sql_no_strings = re.sub(r"'([^']|'')*'", " ", sql)
        for column in denied.get(table, set()):
            if re.search(rf"\b{re.escape(column)}\b", sql_no_strings, flags=re.IGNORECASE):
                check_column(table, column)

    return sorted(set(violations))


def _matches_clause_at(lowered: str, index: int, pattern: str) -> re.Match[str] | None:
    """Match một mệnh đề SQL tại vị trí index, cho phép xuống dòng/khoảng trắng."""

    return re.match(pattern, lowered[index:], flags=re.IGNORECASE)


def _top_level_clause_positions(sql: str) -> Dict[str, Tuple[int, int]]:
    """Tìm vị trí các mệnh đề top-level trong SELECT phẳng.

    Hàm này tránh nhận nhầm keyword nằm trong chuỗi, tên cột quoted hoặc subquery.
    Nó cũng xử lý được SQL xuống dòng, ví dụ WHERE ...\nORDER BY ...
    """

    positions: Dict[str, Tuple[int, int]] = {}
    lowered = sql.lower()
    depth = 0
    quote: str | None = None
    i = 0
    patterns = [
        ("where", r"\bwhere\b"),
        ("group by", r"\bgroup\s+by\b"),
        ("having", r"\bhaving\b"),
        ("order by", r"\border\s+by\b"),
        ("limit", r"\blimit\b"),
    ]
    while i < len(sql):
        ch = sql[i]
        if quote:
            if ch == quote:
                if quote == "'" and i + 1 < len(sql) and sql[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in {"'", '"', "`"}:
            quote = ch
            i += 1
            continue
        if ch == "(":
            depth += 1
            i += 1
            continue
        if ch == ")":
            depth = max(0, depth - 1)
            i += 1
            continue
        if depth == 0:
            for name, pattern in patterns:
                if name in positions:
                    continue
                match = _matches_clause_at(lowered, i, pattern)
                if match:
                    positions[name] = (i, i + match.end())
                    i += match.end()
                    break
            else:
                i += 1
            continue
        i += 1
    return positions


def _condition_exists(sql: str, qualifier: str, column: str, value: Any) -> bool:
    """Kiểm tra SQL đã có điều kiện row-level tương đương hay chưa."""

    literal = re.escape(str(value))
    qualifier_pattern = rf"`?{re.escape(str(qualifier))}`?"
    column_pattern = rf"`?{re.escape(str(column))}`?"
    pattern = rf"{qualifier_pattern}\s*\.\s*{column_pattern}\s*=\s*'{literal}'"
    return re.search(pattern, sql, flags=re.IGNORECASE) is not None


def _inject_where_conditions(sql: str, conditions: List[str]) -> str:
    if not conditions:
        return _strip_semicolon(sql) + ";"

    s = _strip_semicolon(sql)
    positions = _top_level_clause_positions(s)
    condition_text = " AND ".join(f"({c})" for c in conditions)

    if "where" in positions:
        where_start, where_end = positions["where"]
        following_clause_starts = [
            span[0]
            for name, span in positions.items()
            if name in {"group by", "having", "order by", "limit"} and span[0] > where_end
        ]
        where_condition_end = min(following_clause_starts) if following_clause_starts else len(s)
        existing_condition = s[where_end:where_condition_end].strip()
        suffix = s[where_condition_end:]
        if existing_condition:
            rewritten_where = f"WHERE {condition_text} AND ({existing_condition})"
        else:
            rewritten_where = f"WHERE {condition_text}"
        return s[:where_start].rstrip() + " " + rewritten_where + (" " + suffix.lstrip() if suffix else "") + ";"

    clause_positions = [
        span[0]
        for name, span in positions.items()
        if name in {"group by", "having", "order by", "limit"}
    ]
    insert_at = min(clause_positions) if clause_positions else len(s)
    suffix = s[insert_at:]
    return s[:insert_at].rstrip() + f" WHERE {condition_text}" + (" " + suffix.lstrip() if suffix else "") + ";"

def _row_filter_conditions(
    sql: str,
    user_context: Mapping[str, Any],
    policy: Mapping[str, Any],
) -> Tuple[List[str], List[str], List[str]]:
    row_scope = policy.get("row_scope") or {}
    if not row_scope.get("enabled"):
        return [], [], []

    alias_to_table, tables_used = _collect_table_aliases(sql)
    filters = row_scope.get("filters") or {}
    unrestricted = {str(t).lower() for t in (row_scope.get("unrestricted_tables") or [])}
    direct_filter_tables = {str(t).lower() for t in filters.keys()}
    protected_tables = [t for t in tables_used if t not in unrestricted]
    has_anchor = any(t in direct_filter_tables for t in tables_used)
    violations: List[str] = []

    if row_scope.get("anchor_required") and protected_tables and not has_anchor:
        violations.append(
            "Truy vấn cần JOIN qua ít nhất một bảng có điều kiện lọc theo người dùng hiện tại "
            f"({', '.join(sorted(direct_filter_tables))})"
        )

    conditions: List[str] = []
    applied: List[str] = []
    for alias, table in alias_to_table.items():
        if alias != table and table not in filters:
            continue
        mapping = filters.get(table)
        if not isinstance(mapping, Mapping):
            continue
        # Chỉ sinh điều kiện một lần theo alias ưu tiên alias thật trong SQL.
        for column, context_key in mapping.items():
            value = user_context.get(str(context_key))
            if value in (None, ""):
                violations.append(f"Thiếu thông tin người dùng `{context_key}` để lọc bảng `{table}`")
                continue
            qualifier = alias
            if _condition_exists(sql, qualifier, str(column), value):
                if f"{table}.{column}={value}" not in applied:
                    applied.append(f"{table}.{column}={value}")
                continue
            condition = f"`{qualifier}`.`{column}` = {_sql_literal(value)}"
            if condition not in conditions:
                conditions.append(condition)
                applied.append(f"{table}.{column}={value}")
        if table == alias:
            # Nếu bảng có alias riêng, alias_to_table đã có cả table và alias. Tránh nhân đôi.
            aliases_for_table = [a for a, t in alias_to_table.items() if t == table and a != table]
            if aliases_for_table:
                # Bỏ điều kiện theo tên bảng nếu trong SQL đã có alias cụ thể.
                for column, context_key in (mapping or {}).items():
                    value = user_context.get(str(context_key))
                    table_condition = f"`{table}`.`{column}` = {_sql_literal(value)}"
                    if table_condition in conditions:
                        conditions.remove(table_condition)
                        try:
                            applied.remove(f"{table}.{column}={value}")
                        except ValueError:
                            pass

    return conditions, applied, violations


def enforce_sql_access(sql: str, user_context: Mapping[str, Any] | None) -> Tuple[str, AccessValidationResult]:
    """Kiểm tra bảng theo vai trò và tự thêm điều kiện row-level nếu có cấu hình.

    Hàm này là lớp bảo vệ sau prompt/schema_scope: dù LLM sinh SQL sai, SQL vẫn bị
    chặn hoặc bị bổ sung điều kiện giới hạn phạm vi người dùng trước khi thực thi.
    """

    if not user_context:
        result = AccessValidationResult(ok=False, violations=["Người dùng chưa đăng nhập."])
        raise AccessControlError(result)

    role = str(user_context.get("role") or "")
    policy = role_policy(role)
    if not policy:
        result = AccessValidationResult(ok=False, role=role, violations=[f"Vai trò `{role}` chưa được cấu hình phân quyền."])
        raise AccessControlError(result)

    _, tables_used = _collect_table_aliases(sql)
    allowed = _allowed_tables_for_policy(policy)
    if "*" in allowed:
        allowed_display = ["*"]
        table_violations: List[str] = []
    else:
        allowed_display = sorted(allowed)
        table_violations = [f"Bảng `{table}` không nằm trong quyền của vai trò `{role}`" for table in tables_used if table not in allowed]

    shape_violations = _row_scope_shape_violations(sql, policy)
    graph_violations = _row_scope_join_graph_violations(sql, policy)
    column_violations = _column_policy_violations(sql, policy)
    conditions, applied, row_violations = _row_filter_conditions(sql, user_context, policy)
    violations = table_violations + shape_violations + graph_violations + column_violations + row_violations
    if violations:
        result = AccessValidationResult(
            ok=False,
            role=role,
            tables_used=sorted(set(tables_used)),
            allowed_tables=allowed_display,
            applied_filters=applied,
            violations=violations,
        )
        raise AccessControlError(result)

    rewritten = _inject_where_conditions(sql, conditions) if conditions else _strip_semicolon(sql) + ";"
    result = AccessValidationResult(
        ok=True,
        role=role,
        tables_used=sorted(set(tables_used)),
        allowed_tables=allowed_display,
        applied_filters=applied,
        sql_rewritten=(rewritten.strip() != (_strip_semicolon(sql) + ";").strip()),
    )
    return rewritten, result
