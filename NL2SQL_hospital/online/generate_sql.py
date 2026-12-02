from __future__ import annotations

import json
from typing import Any, Dict, List

from core.config_utils import artifact_path, ensure_parent, load_json_config
from core.access_control import enforce_sql_access, read_user_context
from core.sql_scope_validator import validate_sql_against_scope
from core.sql_utils import normalize_sql, sql_mentions_required_outputs, strip_sql_fence
from ollama_client import generate_text


def _load_json_artifact(key: str) -> Dict[str, Any]:
    path = artifact_path(key)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_sql(sql: str) -> None:
    ensure_parent(artifact_path("sql")).write_text(sql.strip() + "\n", encoding="utf-8")


def _default_limit() -> int:
    try:
        cfg = load_json_config("pipeline_config.json")
        return int(cfg.get("sql_default_limit", 100))
    except Exception:
        return 100


def main() -> None:
    prompt = artifact_path("prompt").read_text(encoding="utf-8")
    spec = _load_json_artifact("query_spec")
    scope = _load_json_artifact("schema_scope")
    user_context = read_user_context(default={})
    required = spec.get("required_outputs") or []
    attempts: List[Dict[str, Any]] = []

    # Với rule chắc chắn, ưu tiên SQL deterministic để giảm lỗi LLM ở các câu nghiệp vụ nền.
    safe_sql = spec.get("safe_sql")
    if safe_sql:
        sql = normalize_sql(safe_sql, default_limit=_default_limit())
        scope_validation = validate_sql_against_scope(sql, scope).to_dict()
        sql, access_validation = enforce_sql_access(sql, user_context)
        final_scope_validation = validate_sql_against_scope(sql, scope).to_dict()
        _write_sql(sql)
        ensure_parent(artifact_path("sql_raw")).write_text(sql, encoding="utf-8")
        attempts.append({"attempt": 0, "source": "safe_sql", "ok": True, "missing_required_outputs": [], "scope_validation": scope_validation, "final_scope_validation": final_scope_validation, "access_validation": access_validation.to_dict()})
        ensure_parent(artifact_path("generation_attempts")).write_text(json.dumps(attempts, ensure_ascii=False, indent=2), encoding="utf-8")
        print(sql)
        return

    last_error = ""
    sql = ""
    for attempt in range(1, 4):
        cur_prompt = prompt
        if attempt > 1:
            cur_prompt += (
                "\n\nLẦN TRƯỚC CHƯA ĐẠT. Hãy sửa theo lỗi sau và chỉ trả SQL:\n"
                f"{last_error}\n"
            )
        raw = generate_text(cur_prompt)
        ensure_parent(artifact_path("sql_raw")).write_text(raw, encoding="utf-8")
        try:
            candidate = normalize_sql(strip_sql_fence(raw), default_limit=_default_limit())
            scope_validation = validate_sql_against_scope(candidate, scope).to_dict()
            candidate, access_validation = enforce_sql_access(candidate, user_context)
            final_scope_validation = validate_sql_against_scope(candidate, scope).to_dict()
            missing = sql_mentions_required_outputs(candidate, required)
            if missing and attempt < 3:
                last_error = "SQL thiếu required_outputs: " + ", ".join(missing)
                attempts.append({"attempt": attempt, "source": "ollama", "ok": False, "sql": candidate, "missing_required_outputs": missing, "scope_validation": scope_validation, "final_scope_validation": final_scope_validation, "access_validation": access_validation.to_dict()})
                continue
            sql = candidate
            attempts.append({"attempt": attempt, "source": "ollama", "ok": True, "sql": sql, "missing_required_outputs": missing, "scope_validation": scope_validation, "final_scope_validation": final_scope_validation, "access_validation": access_validation.to_dict()})
            break
        except Exception as exc:
            last_error = str(exc)
            attempts.append({"attempt": attempt, "source": "ollama", "ok": False, "raw": raw, "error": last_error})
            if attempt >= 3:
                raise

    if not sql:
        raise RuntimeError("Không sinh được SQL hợp lệ sau 3 lần thử.")
    _write_sql(sql)
    ensure_parent(artifact_path("generation_attempts")).write_text(json.dumps(attempts, ensure_ascii=False, indent=2), encoding="utf-8")
    print(sql)


if __name__ == "__main__":
    main()
