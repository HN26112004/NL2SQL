from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .config_utils import CONFIG_DIR
from .text_utils import contains_all_phrases, contains_any_phrase, extract_first_int, extract_threshold_int, norm_text, phrase_in_text


@dataclass
class AdvancedFilterMatch:
    id: str
    label: str
    tables: List[str] = field(default_factory=list)
    columns: List[str] = field(default_factory=list)
    condition: str = ""
    note: str = ""
    confidence: float = 1.0
    params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def load_advanced_filter_catalog() -> Dict[str, Any]:
    path = CONFIG_DIR / "advanced_filter_catalog.json"
    if not path.exists():
        return {"filters": []}
    return json.loads(path.read_text(encoding="utf-8"))


def _rule_matches(qn: str, rule: Dict[str, Any]) -> bool:
    if rule.get("match_all") and not contains_all_phrases(qn, rule.get("match_all") or []):
        return False
    if rule.get("match_any") and not contains_any_phrase(qn, rule.get("match_any") or []):
        return False
    if rule.get("exclude_any") and contains_any_phrase(qn, rule.get("exclude_any") or []):
        return False
    return True


def match_advanced_filters(question: str) -> List[AdvancedFilterMatch]:
    qn = norm_text(question)
    number = extract_threshold_int(question) or extract_first_int(question)
    out: List[AdvancedFilterMatch] = []
    for rule in load_advanced_filter_catalog().get("filters") or []:
        if not _rule_matches(qn, rule):
            continue
        condition = str(rule.get("condition") or "")
        params: Dict[str, Any] = {}
        if "<number_from_question>" in condition:
            if number is None:
                # Không match chắc chắn nếu thiếu ngưỡng số lượng.
                continue
            condition = condition.replace("<number_from_question>", str(number))
            params["number_from_question"] = number
        out.append(AdvancedFilterMatch(
            id=str(rule.get("id")),
            label=str(rule.get("label") or rule.get("id")),
            tables=list(rule.get("tables") or []),
            columns=list(rule.get("columns") or []),
            condition=condition,
            note=str(rule.get("note") or ""),
            confidence=float(rule.get("confidence", 1.0)),
            params=params,
        ))
    # Ưu tiên rule cụ thể hơn trước.
    out.sort(key=lambda f: (len(f.tables), len(f.columns), f.confidence), reverse=True)
    return out


def filters_to_dicts(filters: Iterable[AdvancedFilterMatch]) -> List[Dict[str, Any]]:
    return [f.to_dict() for f in filters]


def render_filters_for_prompt(filters: Iterable[AdvancedFilterMatch]) -> str:
    rows = []
    for f in filters:
        rows.append(f"- {f.label}: {f.condition}. Bảng: {', '.join(f.tables)}. Cột: {', '.join(f.columns)}. Ghi chú: {f.note}")
    return "\n".join(rows)
