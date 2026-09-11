from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional

import pandas as pd

from .access_control import enforce_sql_access
from .config_utils import load_json_config
from .mysql_client import read_sql_df
from .sql_utils import ensure_select_only

DEFAULT_LIMIT = 50
MAX_LIMIT = 500


@dataclass(frozen=True)
class DataBrowserView:
    key: str
    label: str
    description: str
    sql: str


def _canonical_role(role: str | None) -> str:
    value = str(role or "").strip()
    if value in {"receptionist", "cashier"}:
        return "front_desk"
    return value


def _load_config() -> Dict[str, Any]:
    return load_json_config("data_browser_views.json")


def available_views(user_context: Mapping[str, Any] | None) -> List[DataBrowserView]:
    if not user_context:
        return []
    cfg = _load_config()
    role = _canonical_role(str(user_context.get("role") or user_context.get("vai_tro") or ""))
    role_aliases = cfg.get("aliases") or {}
    role = str(role_aliases.get(role, role))
    view_keys = cfg.get("roles", {}).get(role, [])
    views = cfg.get("views", {})
    out: List[DataBrowserView] = []
    for key in view_keys:
        raw = views.get(str(key)) or {}
        sql = str(raw.get("sql") or "").strip()
        if not sql:
            continue
        out.append(
            DataBrowserView(
                key=str(key),
                label=str(raw.get("label") or key),
                description=str(raw.get("description") or ""),
                sql=sql,
            )
        )
    return out


def get_view(user_context: Mapping[str, Any] | None, view_key: str) -> Optional[DataBrowserView]:
    wanted = str(view_key or "").strip()
    for view in available_views(user_context):
        if view.key == wanted:
            return view
    return None


def _clamp_limit(limit: int | str | None) -> int:
    try:
        value = int(limit or DEFAULT_LIMIT)
    except (TypeError, ValueError):
        value = DEFAULT_LIMIT
    return max(1, min(value, MAX_LIMIT))


def _strip_trailing_semicolon(sql: str) -> str:
    return str(sql or "").strip().rstrip(";").strip()


def _limit_sql(sql: str, limit: int | str | None) -> str:
    base = _strip_trailing_semicolon(sql)
    # Config views intentionally avoid LIMIT so the UI can control sample size.
    # If a future view contains LIMIT already, leave it unchanged to avoid double LIMIT.
    if " limit " in f" {base.lower()} ":
        return base + ";"
    return f"{base}\nLIMIT {_clamp_limit(limit)};"


def run_view(
    user_context: Mapping[str, Any] | None,
    view_key: str,
    *,
    limit: int | str | None = DEFAULT_LIMIT,
) -> pd.DataFrame:
    view = get_view(user_context, view_key)
    if view is None:
        raise PermissionError("Tài khoản hiện tại không có quyền xem màn dữ liệu này.")
    sql = ensure_select_only(_limit_sql(view.sql, limit))
    final_sql, _ = enforce_sql_access(sql, user_context)
    final_sql = ensure_select_only(final_sql)
    return read_sql_df(final_sql)


def filter_dataframe(df: pd.DataFrame, keyword: str) -> pd.DataFrame:
    needle = str(keyword or "").strip().lower()
    if df.empty or not needle:
        return df
    mask = pd.Series(False, index=df.index)
    for column in df.columns:
        values = df[column].astype(str).str.lower()
        mask = mask | values.str.contains(needle, na=False, regex=False)
    return df[mask]
