from __future__ import annotations

import argparse
import json
from pathlib import Path

from core.config_utils import artifact_path, ensure_parent
from core.access_control import filter_schema_by_permissions, read_user_context, role_label
from core.query_spec_utils import infer_query_spec, query_spec_from_dict
from core.retrieval_utils import build_schema_scope
from core.schema_utils import load_schema_raw


def _load_or_infer_spec(question: str, user_context: dict | None = None):
    spec_path = artifact_path("query_spec")
    if spec_path.exists():
        try:
            return query_spec_from_dict(json.loads(spec_path.read_text(encoding="utf-8")))
        except Exception:
            pass
    return infer_query_spec(question, user_context=user_context)


def main() -> None:
    parser = argparse.ArgumentParser(description="Rule-based schema routing with hospital query spec, no embedding/Milvus.")
    parser.add_argument("--question", default=None)
    parser.add_argument("--schema-raw", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    question = args.question
    if not question:
        qpath = artifact_path("rewritten_question") if artifact_path("rewritten_question").exists() else artifact_path("question")
        question = qpath.read_text(encoding="utf-8").strip()

    schema_path = args.schema_raw or artifact_path("schema_raw")
    schema_by_table = load_schema_raw(schema_path)
    user_context = read_user_context(default={})
    if user_context:
        schema_by_table = filter_schema_by_permissions(schema_by_table, user_context)
        if not schema_by_table:
            raise PermissionError("Tài khoản hiện tại chưa có quyền truy cập bảng dữ liệu nào.")
    spec = _load_or_infer_spec(question, user_context=user_context)
    scope = build_schema_scope(question, schema_by_table, query_spec=spec)
    if user_context:
        scope["access_control"] = {
            "username": user_context.get("username"),
            "display_name": user_context.get("display_name"),
            "role": user_context.get("role"),
            "role_label": role_label(user_context.get("role")),
        }

    out_path = ensure_parent(artifact_path("schema_scope") if not args.out else Path(args.out))
    out_path.write_text(json.dumps(scope, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    # Ghi retrieval_context riêng để debug nhanh.
    ctx_path = ensure_parent(artifact_path("retrieval_context"))
    ctx_path.write_text(json.dumps(scope.get("retrieval_context") or {}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    print(f"[OK] Selected tables: {', '.join(scope['selected_tables'])}")
    print(f"[OK] Wrote {out_path}")


if __name__ == "__main__":
    main()
