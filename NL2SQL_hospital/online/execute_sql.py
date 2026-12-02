from __future__ import annotations

import argparse
import json
from typing import Any, Dict, List

import pandas as pd

from core.config_utils import artifact_path, ensure_parent
from core.access_control import enforce_sql_access, read_user_context
from core.mysql_client import read_sql_df
from core.prompt_utils import format_schema_scope, read_prompt_template
from core.sql_scope_validator import validate_sql_against_scope
from core.sql_utils import ensure_select_only, normalize_sql
from ollama_client import generate_text


def _read_json_if_exists(key: str) -> Dict[str, Any]:
    path = artifact_path(key)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _repair_sql(question: str, sql: str, error: str, scope: Dict[str, Any], spec: Dict[str, Any]) -> str:
    template = read_prompt_template("sql_repair.txt")
    prompt = template.format(
        question=question,
        sql=sql,
        error=error,
        query_spec=json.dumps(spec, ensure_ascii=False, indent=2),
        schema=format_schema_scope(scope),
    )
    raw = generate_text(prompt)
    return normalize_sql(raw)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sql", default=None)
    parser.add_argument("--print-rows", type=int, default=20)
    parser.add_argument("--max-repair", type=int, default=2)
    args = parser.parse_args()

    question = artifact_path("rewritten_question").read_text(encoding="utf-8").strip() if artifact_path("rewritten_question").exists() else artifact_path("question").read_text(encoding="utf-8").strip()
    scope = _read_json_if_exists("schema_scope")
    spec = _read_json_if_exists("query_spec")
    user_context = read_user_context(default={})

    sql = args.sql or artifact_path("sql").read_text(encoding="utf-8")
    attempts: List[Dict[str, Any]] = []
    last_exc: Exception | None = None
    df = pd.DataFrame()

    for attempt in range(0, args.max_repair + 1):
        try:
            final_sql = ensure_select_only(sql)
            scope_validation = validate_sql_against_scope(final_sql, scope).to_dict()
            final_sql, access_validation = enforce_sql_access(final_sql, user_context)
            final_sql = ensure_select_only(final_sql)
            final_scope_validation = validate_sql_against_scope(final_sql, scope).to_dict()
            df = read_sql_df(final_sql)
            ensure_parent(artifact_path("sql")).write_text(final_sql.strip() + "\n", encoding="utf-8")
            attempts.append({"attempt": attempt, "ok": True, "rows": int(len(df)), "sql": final_sql, "scope_validation": scope_validation, "final_scope_validation": final_scope_validation, "access_validation": access_validation.to_dict()})
            break
        except Exception as exc:
            last_exc = exc
            attempts.append({"attempt": attempt, "ok": False, "sql": sql, "error": str(exc)})
            if attempt >= args.max_repair:
                break
            try:
                sql = _repair_sql(question, sql, str(exc), scope, spec)
            except Exception as repair_exc:
                attempts.append({"attempt": attempt, "ok": False, "repair_error": str(repair_exc)})
                break

    ensure_parent(artifact_path("execution_attempts")).write_text(json.dumps(attempts, ensure_ascii=False, indent=2), encoding="utf-8")

    if not attempts or not attempts[-1].get("ok"):
        if last_exc:
            raise last_exc
        raise RuntimeError("Execute SQL thất bại nhưng không có lỗi chi tiết.")

    out = ensure_parent(artifact_path("result_csv"))
    df.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"[OK] {len(df)} rows. Wrote {out}")
    if len(df):
        print(df.head(args.print_rows).to_string(index=False))


if __name__ == "__main__":
    main()
