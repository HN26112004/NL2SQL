from __future__ import annotations

import json
from typing import Any, Dict, Iterable, List

from .advanced_filter_support import render_filters_for_prompt
from .business_rules import render_business_rules, rules_for_tables_or_filters
from .config_utils import CONFIG_DIR


def read_prompt_template(name: str) -> str:
    path = CONFIG_DIR / "prompts" / name
    return path.read_text(encoding="utf-8")


def _fmt_list(values: Iterable[str]) -> str:
    vals = [str(v) for v in values if v]
    return "\n".join(f"- {v}" for v in vals) if vals else "- Không có"


def format_query_spec(scope: Dict[str, Any]) -> str:
    spec = scope.get("query_spec") or {}
    if not spec:
        return "Không có query_spec."
    lines = [f"intent: {spec.get('intent', 'lookup')}"]
    lines.append("required_outputs:\n" + _fmt_list(spec.get("required_outputs") or []))
    lines.append("hint_tables:\n" + _fmt_list(spec.get("hint_tables") or []))
    if spec.get("hint_qualified_columns"):
        lines.append("hint_columns:\n" + _fmt_list(spec.get("hint_qualified_columns") or []))
    if spec.get("notes"):
        lines.append("notes:\n" + _fmt_list(spec.get("notes") or []))
    return "\n".join(lines)


def format_advanced_filters(scope: Dict[str, Any]) -> str:
    spec = scope.get("query_spec") or {}
    filters = spec.get("filters") or (scope.get("retrieval_context") or {}).get("advanced_filters") or []
    if not filters:
        return "Không có advanced filter chắc chắn."
    lines = []
    for f in filters:
        lines.append(
            f"- {f.get('label') or f.get('id')}: {f.get('condition')}. "
            f"Bảng: {', '.join(f.get('tables') or [])}. "
            f"Cột: {', '.join(f.get('columns') or [])}. "
            f"Ghi chú: {f.get('note') or ''}"
        )
    return "\n".join(lines)


def format_business_rules(scope: Dict[str, Any]) -> str:
    tables = scope.get("selected_tables") or []
    spec = scope.get("query_spec") or {}
    filter_ids = [f.get("id") for f in spec.get("filters") or []]
    rules = rules_for_tables_or_filters(tables, filter_ids)
    rendered = render_business_rules(rules)
    return rendered or "Không có business rule riêng."


def format_schema_scope(scope: Dict[str, Any]) -> str:
    lines: List[str] = []
    for table in scope.get("tables", []):
        lines.append(f"TABLE `{table['table_name']}` -- {table.get('table_comment') or ''}")
        pk = table.get("primary_key") or []
        if pk:
            lines.append("  PK: " + ", ".join(f"`{c}`" for c in pk))
        fks = table.get("foreign_keys") or []
        if fks:
            for fk in fks:
                if fk.get("ref_table"):
                    lines.append(f"  FK: `{fk.get('column_name')}` -> `{fk.get('ref_table')}`.`{fk.get('ref_column')}`")
        for col in table.get("columns", []):
            nullable = "NULL" if col.get("is_nullable") == "YES" else "NOT NULL"
            comment = col.get("column_comment") or ""
            lines.append(f"  - `{col['column_name']}` {col.get('column_type')} {nullable} {comment}".rstrip())
        lines.append("")
    if scope.get("join_edges"):
        lines.append("JOIN EDGES HỢP LỆ:")
        for e in scope["join_edges"]:
            lines.append(f"  - {e['on']}")
    return "\n".join(lines).strip()


def build_sql_prompt(question: str, scope: Dict[str, Any]) -> str:
    system = read_prompt_template("sql_generation.txt")
    schema_text = format_schema_scope(scope)
    query_spec_text = format_query_spec(scope)
    advanced_filters_text = format_advanced_filters(scope)
    business_rules_text = format_business_rules(scope)
    return (
        f"{system}\n\n"
        f"CÂU HỎI:\n{question}\n\n"
        f"QUERY SPEC / YÊU CẦU ĐẦU RA:\n{query_spec_text}\n\n"
        f"ADVANCED FILTERS ĐÃ NHẬN DIỆN:\n{advanced_filters_text}\n\n"
        f"BUSINESS RULES BẮT BUỘC:\n{business_rules_text}\n\n"
        f"SCHEMA PHÙ HỢP:\n{schema_text}\n\n"
        "YÊU CẦU CUỐI:\n"
        "- Chỉ trả về đúng một câu SQL SELECT MySQL, không giải thích.\n"
        "- Nếu required_outputs có cột liên quan, phải đưa các cột đó hoặc alias tương đương vào SELECT.\n"
        "- Không dùng bảng/cột ngoài SCHEMA PHÙ HỢP.\n"
        "- Nếu câu hỏi chỉ hỏi danh mục, không JOIN bảng phát sinh/hóa đơn.\n"
        "- Nếu JOIN với bảng chi tiết có thể làm lặp thực thể, dùng DISTINCT hoặc GROUP BY phù hợp.\n"
        "\nSQL:"
    )
