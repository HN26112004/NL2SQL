from __future__ import annotations

# Facade tương tự source 2, chỉ re-export các hàm lõi đã adapt cho MySQL/Ollama/hospital.
from core.advanced_filter_support import AdvancedFilterMatch, match_advanced_filters, render_filters_for_prompt
from core.business_rules import load_business_rules, render_business_rules, rules_for_tables_or_filters
from core.domain_lexicon import load_domain_lexicon, location_alias_matches, thai_binh_wards
from core.prompt_utils import build_sql_prompt, format_schema_scope
from core.query_spec_utils import QuerySpec, infer_query_spec, query_spec_from_dict
from core.retrieval_utils import build_schema_scope, score_tables
from core.schema_utils import build_fk_graph, collect_join_edges, load_schema_raw, shortest_path
from core.sql_utils import ensure_limit, ensure_select_only, normalize_sql, strip_sql_fence
from core.text_utils import contains_any_phrase, extract_first_int, infer_requested_limit, norm_text, strip_accents

__all__ = [
    "AdvancedFilterMatch", "match_advanced_filters", "render_filters_for_prompt",
    "load_business_rules", "render_business_rules", "rules_for_tables_or_filters",
    "load_domain_lexicon", "location_alias_matches", "thai_binh_wards",
    "build_sql_prompt", "format_schema_scope",
    "QuerySpec", "infer_query_spec", "query_spec_from_dict",
    "build_schema_scope", "score_tables",
    "build_fk_graph", "collect_join_edges", "load_schema_raw", "shortest_path",
    "ensure_limit", "ensure_select_only", "normalize_sql", "strip_sql_fence",
    "contains_any_phrase", "extract_first_int", "infer_requested_limit", "norm_text", "strip_accents",
]
