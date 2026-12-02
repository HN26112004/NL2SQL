from __future__ import annotations

import os
from typing import Any, Dict, Iterable, List, Optional

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL

from .config_utils import load_json_config


def get_db_config() -> Dict[str, Any]:
    cfg = dict(load_json_config("db_config.json"))
    env_map = {
        "dialect": "DB_DIALECT",
        "host": "DB_HOST",
        "port": "DB_PORT",
        "database": "DB_NAME",
        "user": "DB_USER",
        "password": "DB_PASSWORD",
        "charset": "DB_CHARSET",
    }
    for key, env_name in env_map.items():
        value = os.getenv(env_name, "").strip()
        if not value:
            continue
        cfg[key] = int(value) if key == "port" else value
    return cfg


def build_mysql_url(cfg: Optional[Dict[str, Any]] = None, *, database: Optional[str] = None) -> str:
    cfg = cfg or get_db_config()
    user = cfg["user"]
    password = cfg["password"]
    host = cfg.get("host", "127.0.0.1")
    port = int(cfg.get("port", 3306))
    db = database if database is not None else cfg["database"]
    charset = cfg.get("charset", "utf8mb4")
    dialect = str(cfg.get("dialect") or "mysql").strip().lower()
    drivername = "mysql+pymysql" if dialect == "mysql" else dialect
    return URL.create(
        drivername=drivername,
        username=str(user),
        password=str(password),
        host=str(host),
        port=port,
        database=str(db),
        query={"charset": str(charset)},
    ).render_as_string(hide_password=False)


def get_mysql_engine(*, database: Optional[str] = None) -> Engine:
    cfg = get_db_config()
    return create_engine(build_mysql_url(cfg, database=database), pool_pre_ping=True, future=True)


def fetch_all(sql: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    engine = get_mysql_engine()
    with engine.connect() as conn:
        result = conn.execute(text(sql), params or {})
        return [dict(row._mapping) for row in result]


def read_sql_df(sql: str, params: Optional[Dict[str, Any]] = None) -> pd.DataFrame:
    engine = get_mysql_engine()
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn, params=params or {})
