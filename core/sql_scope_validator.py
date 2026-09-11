from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Set

try:
    import sqlglot  # type: ignore
    from sqlglot import exp  # type: ignore
except Exception:  # Cho phép fallback regex nếu môi trường chưa có sqlglot.
    sqlglot = None
    exp = None  # type: ignore


@dataclass
class SqlScopeValidationResult:
    """Kết quả kiểm tra SQL có nằm trong schema scope đã chọn hay không."""

    ok: bool
    tables_used: List[str] = field(default_factory=list)
    columns_checked: List[str] = field(default_factory=list)
    violations: List[str] = field(default_factory=list)
    mode: str = "sqlglot"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class SqlScopeValidationError(ValueError):
    """SQL dùng bảng/cột ngoài phạm vi schema được phép."""

    def __init__(self, result: SqlScopeValidationResult):
        self.result = result
        message = "SQL vượt phạm vi schema được chọn: " + "; ".join(result.violations)
        super().__init__(message)


def _scope_tables(scope: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    tables = scope.get("tables") or []
    if isinstance(tables, list):
        return [t for t in tables if isinstance(t, Mapping)]
    if isinstance(tables, Mapping):
        # Hỗ trợ cả dạng {table_name: meta} nếu các pipeline sau đổi format.
        out: List[Mapping[str, Any]] = []
        for name, meta in tables.items():
            if isinstance(meta, MutableMapping):
                item = dict(meta)
                item.setdefault("table_name", name)
                out.append(item)
        return out
    return []


def build_allowed_columns(scope: Mapping[str, Any]) -> Dict[str, Set[str]]:
    """Trích danh sách bảng/cột được phép từ schema_scope.json."""

    allowed: Dict[str, Set[str]] = {}
    for table_meta in _scope_tables(scope):
        table_name = str(table_meta.get("table_name") or "").strip()
        if not table_name:
            continue
        columns: Set[str] = set()
        for col in table_meta.get("columns") or []:
            if isinstance(col, Mapping):
                col_name = str(col.get("column_name") or "").strip()
                if col_name:
                    columns.add(col_name.lower())
        allowed[table_name.lower()] = columns

    # selected_tables có thể tồn tại ngay cả khi scope không có đủ metadata cột.
    for table in scope.get("selected_tables") or []:
        table_name = str(table or "").strip().lower()
        if table_name:
            allowed.setdefault(table_name, set())
    return allowed


def _cte_names(parsed: Any) -> Set[str]:
    names: Set[str] = set()
    if exp is None:
        return names
    with_expr = parsed.args.get("with") if hasattr(parsed, "args") else None
    if not with_expr:
        return names
    for cte in with_expr.find_all(exp.CTE):
        alias = cte.alias
        if alias:
            names.add(str(alias).lower())
    return names


def _derived_table_aliases(parsed: Any) -> Set[str]:
    aliases: Set[str] = set()
    if exp is None:
        return aliases
    for subq in parsed.find_all(exp.Subquery):
        alias = subq.alias
        if alias:
            aliases.add(str(alias).lower())
    return aliases


def _select_aliases(parsed: Any) -> Set[str]:
    aliases: Set[str] = set()
    if exp is None:
        return aliases
    for select in parsed.find_all(exp.Select):
        for expression in select.expressions:
            alias = getattr(expression, "alias", None)
            if alias:
                aliases.add(str(alias).lower())
    return aliases


def _collect_table_aliases(parsed: Any, allowed_columns: Mapping[str, Set[str]]) -> tuple[Dict[str, str], List[str], List[str]]:
    alias_to_table: Dict[str, str] = {}
    tables_used: List[str] = []
    violations: List[str] = []
    ctes = _cte_names(parsed)

    if exp is None:
        return alias_to_table, tables_used, violations

    for table in parsed.find_all(exp.Table):
        table_name = str(table.name or "").strip().lower()
        if not table_name:
            continue
        # Table reference có thể là CTE, không phải bảng vật lý trong DB.
        if table_name in ctes:
            continue

        alias = str(table.alias_or_name or table_name).strip().lower()
        if table_name not in allowed_columns:
            violations.append(f"Bảng `{table_name}` không nằm trong schema_scope")
            continue

        if table_name not in tables_used:
            tables_used.append(table_name)
        alias_to_table[table_name] = table_name
        if alias:
            alias_to_table[alias] = table_name

    return alias_to_table, tables_used, violations


def _validate_with_sqlglot(sql: str, allowed_columns: Mapping[str, Set[str]]) -> SqlScopeValidationResult:
    if sqlglot is None or exp is None:
        raise RuntimeError("sqlglot chưa khả dụng")

    parsed = sqlglot.parse_one(sql, read="mysql")
    alias_to_table, tables_used, violations = _collect_table_aliases(parsed, allowed_columns)
    ctes = _cte_names(parsed)
    derived_aliases = _derived_table_aliases(parsed)
    select_aliases = _select_aliases(parsed)
    columns_checked: List[str] = []

    for column in parsed.find_all(exp.Column):
        col_name = str(column.name or "").strip().lower()
        qualifier = str(column.table or "").strip().lower()
        if not col_name or col_name == "*":
            continue

        # ORDER BY/GROUP BY có thể dùng alias SELECT, ví dụ COUNT(*) AS so_luong.
        if not qualifier and col_name in select_aliases:
            continue

        if qualifier:
            if qualifier in alias_to_table:
                table_name = alias_to_table[qualifier]
                db_columns = allowed_columns.get(table_name, set())
                if db_columns and col_name not in db_columns:
                    violations.append(f"Cột `{qualifier}.{col_name}` không tồn tại trong bảng `{table_name}` của schema_scope")
                else:
                    columns_checked.append(f"{table_name}.{col_name}")
            elif qualifier in ctes or qualifier in derived_aliases:
                # Cột thuộc CTE/subquery nội bộ; bảng vật lý bên trong đã được kiểm tra riêng.
                continue
            else:
                violations.append(f"Alias/bảng `{qualifier}` không xác định trong schema_scope")
            continue

        # Cột không có alias bảng: cho phép nếu xuất hiện trong ít nhất một bảng được chọn.
        matching_tables = [table for table, cols in allowed_columns.items() if col_name in cols]
        if matching_tables:
            columns_checked.append(col_name)
        elif col_name not in select_aliases:
            violations.append(f"Cột `{col_name}` không nằm trong các bảng của schema_scope")

    return SqlScopeValidationResult(
        ok=not violations,
        tables_used=sorted(set(tables_used)),
        columns_checked=sorted(set(columns_checked)),
        violations=violations,
        mode="sqlglot",
    )


def _validate_with_regex(sql: str, allowed_columns: Mapping[str, Set[str]]) -> SqlScopeValidationResult:
    """Fallback nhẹ khi thiếu sqlglot: chỉ kiểm tra bảng FROM/JOIN và cột có qualifier."""

    allowed_tables = set(allowed_columns)
    tables_used: List[str] = []
    violations: List[str] = []
    alias_to_table: Dict[str, str] = {}

    for match in re.finditer(r"\b(?:from|join)\s+`?([a-zA-Z_][\w]*)`?(?:\s+(?:as\s+)?`?([a-zA-Z_][\w]*)`?)?", sql, flags=re.IGNORECASE):
        table_name = match.group(1).lower()
        alias = (match.group(2) or table_name).lower()
        if table_name not in allowed_tables:
            violations.append(f"Bảng `{table_name}` không nằm trong schema_scope")
            continue
        tables_used.append(table_name)
        alias_to_table[table_name] = table_name
        alias_to_table[alias] = table_name

    columns_checked: List[str] = []
    for match in re.finditer(r"\b`?([a-zA-Z_][\w]*)`?\s*\.\s*`?([a-zA-Z_][\w]*)`?", sql):
        qualifier = match.group(1).lower()
        col_name = match.group(2).lower()
        table_name = alias_to_table.get(qualifier)
        if not table_name:
            violations.append(f"Alias/bảng `{qualifier}` không xác định trong schema_scope")
            continue
        cols = allowed_columns.get(table_name, set())
        if cols and col_name not in cols:
            violations.append(f"Cột `{qualifier}.{col_name}` không tồn tại trong bảng `{table_name}` của schema_scope")
        else:
            columns_checked.append(f"{table_name}.{col_name}")

    return SqlScopeValidationResult(
        ok=not violations,
        tables_used=sorted(set(tables_used)),
        columns_checked=sorted(set(columns_checked)),
        violations=violations,
        mode="regex_fallback",
    )


def validate_sql_against_scope(sql: str, scope: Mapping[str, Any] | None) -> SqlScopeValidationResult:
    """Kiểm tra SQL không dùng bảng/cột ngoài schema_scope.

    Hàm này không thay thế kiểm tra SELECT-only. Nó chỉ bổ sung lớp bảo vệ
    sau khi hệ thống đã chọn schema_scope cho câu hỏi hiện tại.
    """

    if not scope:
        result = SqlScopeValidationResult(
            ok=False,
            violations=["Thiếu schema_scope, không được thực thi SQL."],
            mode="no_scope",
        )
        raise SqlScopeValidationError(result)

    allowed_columns = build_allowed_columns(scope)
    if not allowed_columns:
        result = SqlScopeValidationResult(
            ok=False,
            violations=["schema_scope không có bảng/cột hợp lệ."],
            mode="empty_scope",
        )
        raise SqlScopeValidationError(result)

    if sqlglot is not None:
        result = _validate_with_sqlglot(sql, allowed_columns)
    else:
        result = _validate_with_regex(sql, allowed_columns)

    if not result.ok:
        raise SqlScopeValidationError(result)
    return result
