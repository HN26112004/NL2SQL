from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from .config_utils import load_json_config
from .text_utils import norm_text, phrase_in_text


def load_domain_lexicon() -> Dict[str, Any]:
    return load_json_config("domain_lexicon.json")


def location_alias_matches(question: str) -> List[Dict[str, Any]]:
    lex = load_domain_lexicon()
    qn = norm_text(question)
    out: List[Dict[str, Any]] = []
    for key, meta in (lex.get("location_aliases") or {}).items():
        terms = meta.get("terms") or []
        if any(phrase_in_text(qn, term) for term in terms):
            out.append({"key": key, **meta})
    return out


def thai_binh_wards() -> List[str]:
    lex = load_domain_lexicon()
    tb = (lex.get("location_aliases") or {}).get("thai_binh") or {}
    return list((tb.get("filters") or {}).get("phuong_xa_in") or [])


def table_alias_hits(question: str, table: str) -> List[str]:
    lex = load_domain_lexicon()
    qn = norm_text(question)
    aliases = (lex.get("table_aliases") or {}).get(table, []) + [table]
    return [a for a in aliases if phrase_in_text(qn, a)]


def column_alias_hits(question: str, column: str) -> List[str]:
    lex = load_domain_lexicon()
    qn = norm_text(question)
    aliases = (lex.get("column_aliases") or {}).get(column, []) + [column]
    return [a for a in aliases if phrase_in_text(qn, a)]
