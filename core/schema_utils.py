from __future__ import annotations

import json
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set


def load_schema_raw(schema_raw_path: str | Path) -> Dict[str, Any]:
    path = Path(schema_raw_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "tables" in data:
        data = data["tables"]
    return {t["table_name"]: t for t in data}


def build_fk_graph(schema_by_table: Dict[str, Any]) -> Dict[str, Set[str]]:
    graph: Dict[str, Set[str]] = defaultdict(set)
    for table_name, table_meta in schema_by_table.items():
        graph[table_name]
        for fk in table_meta.get("foreign_keys") or []:
            ref_table = fk.get("ref_table") or fk.get("referenced_table_name")
            if ref_table:
                graph[table_name].add(ref_table)
                graph[ref_table].add(table_name)
    return graph


def shortest_path(graph: Dict[str, Set[str]], src: str, dst: str) -> Optional[List[str]]:
    if src == dst:
        return [src]
    q = deque([src])
    parent = {src: None}
    while q:
        cur = q.popleft()
        for nxt in sorted(graph.get(cur, [])):
            if nxt in parent:
                continue
            parent[nxt] = cur
            if nxt == dst:
                path = [dst]
                while parent[path[-1]] is not None:
                    path.append(parent[path[-1]])
                return list(reversed(path))
            q.append(nxt)
    return None


def expand_tables_with_join_paths(schema_by_table: Dict[str, Any], seed_tables: Iterable[str], hub: str = "benh_nhan") -> List[str]:
    graph = build_fk_graph(schema_by_table)
    selected: Set[str] = set(t for t in seed_tables if t in schema_by_table)
    if hub in schema_by_table and selected:
        selected.add(hub)
    for t in list(selected):
        if hub in schema_by_table:
            path = shortest_path(graph, hub, t)
            if path:
                selected.update(path)
    return sorted(selected)


def collect_join_edges(schema_by_table: Dict[str, Any], tables: Iterable[str]) -> List[Dict[str, str]]:
    table_set = set(tables)
    edges: List[Dict[str, str]] = []
    for table_name in table_set:
        meta = schema_by_table.get(table_name, {})
        for fk in meta.get("foreign_keys") or []:
            ref_table = fk.get("ref_table")
            col = fk.get("column_name")
            ref_col = fk.get("ref_column")
            if ref_table in table_set and col and ref_col:
                edges.append({
                    "left_table": table_name,
                    "left_column": col,
                    "right_table": ref_table,
                    "right_column": ref_col,
                    "on": f"`{table_name}`.`{col}` = `{ref_table}`.`{ref_col}`",
                    "constraint": fk.get("constraint_name", "")
                })
    seen = set()
    out = []
    for e in edges:
        key = (e["left_table"], e["left_column"], e["right_table"], e["right_column"])
        if key not in seen:
            seen.add(key)
            out.append(e)
    return out
