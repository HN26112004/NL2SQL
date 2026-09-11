from __future__ import annotations

from typing import Any, Dict, Iterable, List

from .config_utils import load_json_config


def load_business_rules() -> Dict[str, Any]:
    return load_json_config("business_rules.json")


def rules_for_tables_or_filters(tables: Iterable[str], filter_ids: Iterable[str]) -> List[Dict[str, Any]]:
    table_set = set(tables or [])
    filter_set = set(filter_ids or [])
    out: List[Dict[str, Any]] = []
    for rule in (load_business_rules().get("rules") or []):
        rid = rule.get("id")
        rtables = set(rule.get("tables") or [])
        if rid in filter_set or (rtables and rtables.intersection(table_set)):
            out.append(rule)
    # Các rule phân biệt tiền nên luôn có khi scope có hoa_don.
    return out


def render_business_rules(rules: Iterable[Dict[str, Any]]) -> str:
    lines = []
    for rule in rules:
        meaning = rule.get("meaning") or ""
        if not meaning:
            continue
        lines.append(f"- {rule.get('title') or rule.get('id')}: {meaning}")
    return "\n".join(lines)
