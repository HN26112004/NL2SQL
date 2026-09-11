from __future__ import annotations

from functools import lru_cache
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set

import pandas as pd
from sqlalchemy import text

from .access_control import load_role_permission_config
from .mysql_client import get_db_config, get_mysql_engine, read_sql_df


DEFAULT_SAMPLE_LIMIT = 20
MAX_SAMPLE_LIMIT = 100


def current_database_name() -> str:
    cfg = get_db_config()
    return str(cfg.get("database") or "").strip()


def _query_information_schema(sql: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    engine = get_mysql_engine(database="information_schema")
    with engine.connect() as conn:
        result = conn.execute(text(sql), params or {})
        return [dict(row._mapping) for row in result]


def _quote_identifier(identifier: str) -> str:
    value = str(identifier or "").strip()
    if not value:
        raise ValueError("Identifier is empty.")
    return "`" + value.replace("`", "``") + "`"


def _clamp_limit(limit: int | str | None) -> int:
    try:
        value = int(limit or DEFAULT_SAMPLE_LIMIT)
    except (TypeError, ValueError):
        value = DEFAULT_SAMPLE_LIMIT
    return max(1, min(value, MAX_SAMPLE_LIMIT))


@lru_cache(maxsize=8)
def list_tables(database: Optional[str] = None) -> List[Dict[str, Any]]:
    db_name = database or current_database_name()
    if not db_name:
        return []
    rows = _query_information_schema(
        """
        SELECT
            TABLE_NAME AS table_name,
            TABLE_TYPE AS table_type,
            TABLE_ROWS AS estimated_rows,
            TABLE_COMMENT AS table_comment,
            CREATE_TIME AS create_time,
            UPDATE_TIME AS update_time
        FROM information_schema.TABLES
        WHERE TABLE_SCHEMA = :database
        ORDER BY TABLE_NAME
        """,
        {"database": db_name},
    )
    return rows


@lru_cache(maxsize=64)
def list_columns(table_name: str, database: Optional[str] = None) -> List[Dict[str, Any]]:
    db_name = database or current_database_name()
    table = str(table_name or "").strip()
    if not db_name or not table:
        return []
    rows = _query_information_schema(
        """
        SELECT
            COLUMN_NAME AS column_name,
            ORDINAL_POSITION AS ordinal_position,
            COLUMN_TYPE AS column_type,
            DATA_TYPE AS data_type,
            IS_NULLABLE AS is_nullable,
            COLUMN_KEY AS column_key,
            COLUMN_DEFAULT AS column_default,
            EXTRA AS extra,
            COLUMN_COMMENT AS column_comment
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = :database AND TABLE_NAME = :table_name
        ORDER BY ORDINAL_POSITION
        """,
        {"database": db_name, "table_name": table},
    )
    return rows


@lru_cache(maxsize=64)
def list_foreign_keys(table_name: Optional[str] = None, database: Optional[str] = None) -> List[Dict[str, Any]]:
    db_name = database or current_database_name()
    if not db_name:
        return []
    params: Dict[str, Any] = {"database": db_name}
    table_filter = ""
    table = str(table_name or "").strip()
    if table:
        table_filter = " AND kcu.TABLE_NAME = :table_name"
        params["table_name"] = table
    rows = _query_information_schema(
        f"""
        SELECT
            kcu.TABLE_NAME AS table_name,
            kcu.COLUMN_NAME AS column_name,
            kcu.CONSTRAINT_NAME AS constraint_name,
            kcu.REFERENCED_TABLE_NAME AS referenced_table_name,
            kcu.REFERENCED_COLUMN_NAME AS referenced_column_name
        FROM information_schema.KEY_COLUMN_USAGE kcu
        WHERE kcu.TABLE_SCHEMA = :database
          AND kcu.REFERENCED_TABLE_NAME IS NOT NULL
          {table_filter}
        ORDER BY kcu.TABLE_NAME, kcu.CONSTRAINT_NAME, kcu.ORDINAL_POSITION
        """,
        params,
    )
    return rows


def table_names(database: Optional[str] = None) -> List[str]:
    return [str(row.get("table_name") or "") for row in list_tables(database) if row.get("table_name")]


def ensure_known_table(table_name: str, database: Optional[str] = None) -> str:
    table = str(table_name or "").strip()
    if not table:
        raise ValueError("Chua chon bang du lieu.")
    if table not in set(table_names(database)):
        raise ValueError(f"Bang `{table}` khong ton tai trong CSDL hien tai.")
    return table


def denied_columns_by_table() -> Dict[str, Set[str]]:
    cfg = load_role_permission_config()
    raw = cfg.get("global_denied_columns") or {}
    denied: Dict[str, Set[str]] = {}
    if isinstance(raw, Mapping):
        for table, columns in raw.items():
            table_name = str(table or "").strip().lower()
            if not table_name:
                continue
            denied[table_name] = {str(col or "").strip().lower() for col in (columns or []) if str(col or "").strip()}
    return denied


def visible_sample_columns(table_name: str, database: Optional[str] = None) -> List[str]:
    table = ensure_known_table(table_name, database)
    denied = denied_columns_by_table().get(table.lower(), set())
    cols = []
    for row in list_columns(table, database):
        col = str(row.get("column_name") or "").strip()
        if not col:
            continue
        if col.lower() in denied:
            continue
        cols.append(col)
    return cols


def denied_columns_for_table(table_name: str) -> Set[str]:
    return denied_columns_by_table().get(str(table_name or "").strip().lower(), set())


def sample_table_data(table_name: str, limit: int | str | None = DEFAULT_SAMPLE_LIMIT, database: Optional[str] = None) -> pd.DataFrame:
    db_name = database or current_database_name()
    table = ensure_known_table(table_name, db_name)
    columns = visible_sample_columns(table, db_name)
    if not columns:
        return pd.DataFrame()
    select_cols = ", ".join(_quote_identifier(col) for col in columns)
    sql = f"SELECT {select_cols} FROM {_quote_identifier(table)} LIMIT {_clamp_limit(limit)}"
    return read_sql_df(sql)


def search_schema(keyword: str, database: Optional[str] = None) -> pd.DataFrame:
    db_name = database or current_database_name()
    needle = str(keyword or "").strip().lower()
    rows: List[Dict[str, Any]] = []
    for table in list_tables(db_name):
        table_name = str(table.get("table_name") or "")
        for column in list_columns(table_name, db_name):
            haystack = " ".join([
                table_name,
                str(column.get("column_name") or ""),
                str(column.get("column_type") or ""),
                str(column.get("column_comment") or ""),
            ]).lower()
            if needle and needle not in haystack:
                continue
            rows.append({
                "table_name": table_name,
                "column_name": column.get("column_name") or "",
                "column_type": column.get("column_type") or "",
                "column_key": column.get("column_key") or "",
                "is_nullable": column.get("is_nullable") or "",
                "column_comment": column.get("column_comment") or "",
            })
    return pd.DataFrame(rows)


def clear_schema_cache() -> None:
    list_tables.cache_clear()
    list_columns.cache_clear()
    list_foreign_keys.cache_clear()
