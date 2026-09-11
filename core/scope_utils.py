from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable, List, Set, Tuple

from .schema_utils import build_fk_graph, collect_join_edges, shortest_path


def _uniq(values: Iterable[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for v in values:
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    return out


def table_has_column(schema_by_table: Dict[str, Any], table: str, column: str) -> bool:
    return any(c.get("column_name") == column for c in (schema_by_table.get(table, {}).get("columns") or []))


def table_columns(schema_by_table: Dict[str, Any], table: str) -> List[str]:
    return [c.get("column_name") for c in (schema_by_table.get(table, {}).get("columns") or []) if c.get("column_name")]


def qualified_column_table(qcol: str) -> str | None:
    if not qcol or "." not in qcol:
        return None
    return qcol.split(".", 1)[0]


def expand_minimal_join_subgraph(schema_by_table: Dict[str, Any], seed_tables: Iterable[str], *, max_tables: int = 10) -> List[str]:
    """Mở rộng seed bằng đường join ngắn nhất giữa các bảng seed.

    Khác bản cũ: không tự thêm hub benh_nhan cho câu chỉ cần một bảng
    (ví dụ danh mục dịch vụ hoặc tồn kho thuốc). Điều này giảm JOIN thừa
    và giảm lỗi lặp bản ghi.
    """
    seeds = [t for t in _uniq(seed_tables) if t in schema_by_table]
    if not seeds:
        return []
    if len(seeds) == 1:
        return seeds

    graph = build_fk_graph(schema_by_table)
    selected: Set[str] = set(seeds)
    for i, src in enumerate(seeds):
        for dst in seeds[i + 1:]:
            path = shortest_path(graph, src, dst)
            if path:
                selected.update(path)
            if len(selected) >= max_tables:
                break
        if len(selected) >= max_tables:
            break
    return sorted(selected)


def rank_tables_by_score(scores: Dict[str, float]) -> List[str]:
    return [t for t, s in sorted(scores.items(), key=lambda x: (-x[1], x[0])) if s > 0]


def build_scope_payload(
    *,
    question: str,
    schema_by_table: Dict[str, Any],
    selected_tables: Iterable[str],
    table_scores: Dict[str, float],
    query_spec: Dict[str, Any] | None = None,
    retrieval_context: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    tables = [schema_by_table[t] for t in selected_tables if t in schema_by_table]
    return {
        "question": question,
        "selected_tables": [t for t in selected_tables if t in schema_by_table],
        "table_scores": {k: v for k, v in sorted(table_scores.items(), key=lambda x: (-x[1], x[0])) if v > 0},
        "query_spec": query_spec or {},
        "retrieval_context": retrieval_context or {},
        "tables": tables,
        "join_edges": collect_join_edges(schema_by_table, selected_tables),
    }
