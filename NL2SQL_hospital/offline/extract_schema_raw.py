from __future__ import annotations

import json
from collections import defaultdict
from typing import Any, Dict, List

from sqlalchemy import text

from core.config_utils import artifact_path, ensure_parent, load_json_config
from core.mysql_client import get_mysql_engine


def fetch_all(conn, sql: str, params: Dict[str, Any]) -> List[Dict[str, Any]]:
    result = conn.execute(text(sql), params)
    return [dict(row._mapping) for row in result]


def main() -> None:
    db_cfg = load_json_config("db_config.json")
    database = db_cfg["database"]
    engine = get_mysql_engine()
    print(f"[*] Extract schema from MySQL database={database!r} ...")

    with engine.connect() as conn:
        tables = fetch_all(conn, """
            SELECT TABLE_NAME AS table_name, TABLE_COMMENT AS table_comment
            FROM information_schema.TABLES
            WHERE TABLE_SCHEMA = :db AND TABLE_TYPE = 'BASE TABLE'
            ORDER BY TABLE_NAME
        """, {"db": database})

        columns = fetch_all(conn, """
            SELECT TABLE_NAME AS table_name,
                   COLUMN_NAME AS column_name,
                   DATA_TYPE AS data_type,
                   COLUMN_TYPE AS column_type,
                   IS_NULLABLE AS is_nullable,
                   COLUMN_DEFAULT AS column_default,
                   COLUMN_COMMENT AS column_comment,
                   CHARACTER_MAXIMUM_LENGTH AS character_maximum_length,
                   NUMERIC_PRECISION AS numeric_precision,
                   NUMERIC_SCALE AS numeric_scale,
                   ORDINAL_POSITION AS ordinal_position,
                   EXTRA AS extra
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = :db
            ORDER BY TABLE_NAME, ORDINAL_POSITION
        """, {"db": database})

        pk_rows = fetch_all(conn, """
            SELECT TABLE_NAME AS table_name, COLUMN_NAME AS column_name, ORDINAL_POSITION AS ordinal_position
            FROM information_schema.KEY_COLUMN_USAGE
            WHERE TABLE_SCHEMA = :db AND CONSTRAINT_NAME = 'PRIMARY'
            ORDER BY TABLE_NAME, ORDINAL_POSITION
        """, {"db": database})

        fk_rows = fetch_all(conn, """
            SELECT TABLE_NAME AS table_name,
                   COLUMN_NAME AS column_name,
                   CONSTRAINT_NAME AS constraint_name,
                   REFERENCED_TABLE_NAME AS ref_table,
                   REFERENCED_COLUMN_NAME AS ref_column
            FROM information_schema.KEY_COLUMN_USAGE
            WHERE TABLE_SCHEMA = :db
              AND REFERENCED_TABLE_NAME IS NOT NULL
            ORDER BY TABLE_NAME, CONSTRAINT_NAME, ORDINAL_POSITION
        """, {"db": database})

    cols_by_table = defaultdict(list)
    for c in columns:
        cols_by_table[c["table_name"]].append(c)
    pk_by_table = defaultdict(list)
    for pk in pk_rows:
        pk_by_table[pk["table_name"]].append(pk["column_name"])
    fk_by_table = defaultdict(list)
    for fk in fk_rows:
        fk_by_table[fk["table_name"]].append(fk)

    output = []
    for t in tables:
        name = t["table_name"]
        output.append({
            "table_name": name,
            "table_comment": t.get("table_comment") or "",
            "primary_key": pk_by_table.get(name, []),
            "columns": cols_by_table.get(name, []),
            "foreign_keys": fk_by_table.get(name, []),
        })

    out_path = ensure_parent(artifact_path("schema_raw"))
    out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"[OK] Wrote {out_path} ({len(output)} tables)")


if __name__ == "__main__":
    main()
