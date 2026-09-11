from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from .advanced_filter_support import match_advanced_filters
from .config_utils import load_json_config
from .domain_lexicon import column_alias_hits, table_alias_hits
from .query_spec_utils import QuerySpec, infer_query_spec
from .scope_utils import build_scope_payload, expand_minimal_join_subgraph, qualified_column_table, rank_tables_by_score
from .text_utils import norm_text, phrase_in_text


def _table_schema_text(table: str, meta: Dict[str, Any]) -> str:
    parts = [table, meta.get("table_comment") or ""]
    for col in meta.get("columns") or []:
        parts.append(str(col.get("column_name") or ""))
        parts.append(str(col.get("column_comment") or ""))
    return norm_text(" ".join(parts))


def score_tables(question: str, schema_by_table: Dict[str, Any], *, query_spec: Optional[QuerySpec] = None) -> Dict[str, float]:
    rules = load_json_config("retrieval_rules.json")
    qn = norm_text(question)
    scores = {t: 0.0 for t in schema_by_table}

    # QuerySpec/advanced filters là tín hiệu mạnh nhất.
    if query_spec:
        for table in query_spec.hint_tables:
            if table in scores:
                scores[table] += 40
        for qcol in query_spec.hint_qualified_columns + query_spec.required_outputs:
            table = qualified_column_table(qcol)
            if table in scores:
                scores[table] += 12
        for f in query_spec.filters:
            for table in f.get("tables") or []:
                if table in scores:
                    scores[table] += 25

    # Alias bảng.
    for table in schema_by_table:
        hits = table_alias_hits(question, table)
        if hits:
            scores[table] += 14 * len(hits)

    # Alias cột.
    for table, meta in schema_by_table.items():
        for col in meta.get("columns") or []:
            col_name = col.get("column_name")
            if not col_name:
                continue
            hits = column_alias_hits(question, col_name)
            if hits:
                scores[table] += 5 * len(hits)

    # Token lexical nhẹ trên tên bảng/cột/comment.
    tokens = [tok for tok in qn.split() if len(tok) >= 3]
    for table, meta in schema_by_table.items():
        schema_text = _table_schema_text(table, meta)
        for tok in tokens:
            if tok in schema_text:
                scores[table] += 0.5

    # Expansions config vẫn dùng nhưng giảm trọng số, tránh kéo thừa.
    for expansion in rules.get("domain_query_expansions", []):
        if any(phrase_in_text(qn, term) for term in expansion.get("match_terms", [])):
            for table in expansion.get("expand_terms", []):
                if table in scores:
                    scores[table] += 3

    # Base table chỉ là fallback rất nhẹ, không để lấn át danh mục độc lập.
    for base in rules.get("base_tables", []):
        if base in scores:
            scores[base] += 0.2

    return scores


def build_retrieval_context(question: str, schema_by_table: Dict[str, Any], query_spec: Optional[QuerySpec] = None) -> Dict[str, Any]:
    filters = match_advanced_filters(question)
    return {
        "normalized_question": norm_text(question),
        "advanced_filters": [f.to_dict() for f in filters],
        "query_spec": query_spec.to_dict() if query_spec else {},
    }


def build_schema_scope(
    question: str,
    schema_by_table: Dict[str, Any],
    max_tables: int | None = None,
    query_spec: Optional[QuerySpec] = None,
) -> Dict[str, Any]:
    cfg = load_json_config("pipeline_config.json")
    max_tables = max_tables or int(cfg.get("max_scope_tables", 10))
    query_spec = query_spec or infer_query_spec(question)
    scores = score_tables(question, schema_by_table, query_spec=query_spec)
    ranked = rank_tables_by_score(scores)

    # Seeds: ưu tiên hint_tables. Với safe_sql/rule chắc chắn, scope chỉ cần các bảng trong rule.
    seeds: List[str] = []
    for t in query_spec.hint_tables:
        if t in schema_by_table and t not in seeds:
            seeds.append(t)

    if not query_spec.safe_sql:
        # Fallback LLM cần thêm ngữ cảnh, nhưng chỉ lấy top vừa đủ để giảm nhiễu.
        ranked_budget = max(3, min(max_tables, len(seeds) + 4))
        for t in ranked:
            if t not in seeds and len(seeds) < ranked_budget:
                seeds.append(t)

    if not seeds:
        seeds = ["benh_nhan"] if "benh_nhan" in schema_by_table else [next(iter(schema_by_table))]

    selected = expand_minimal_join_subgraph(schema_by_table, seeds[:max_tables], max_tables=max_tables)

    # Nếu expand chưa chứa seed quan trọng, thêm trong giới hạn.
    for t in seeds:
        if t not in selected and len(selected) < max_tables:
            selected.append(t)

    # Cắt bớt theo score nếu vượt giới hạn, nhưng giữ tất cả hint_tables nếu có thể.
    if len(selected) > max_tables:
        must_keep = [t for t in query_spec.hint_tables if t in selected]
        ordered = []
        for t in must_keep + ranked:
            if t in selected and t not in ordered:
                ordered.append(t)
            if len(ordered) >= max_tables:
                break
        selected = sorted(ordered)
    else:
        selected = sorted(selected)

    retrieval_context = build_retrieval_context(question, schema_by_table, query_spec)
    return build_scope_payload(
        question=question,
        schema_by_table=schema_by_table,
        selected_tables=selected,
        table_scores=scores,
        query_spec=query_spec.to_dict(),
        retrieval_context=retrieval_context,
    )
