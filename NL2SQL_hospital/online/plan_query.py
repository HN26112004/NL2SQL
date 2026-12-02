from __future__ import annotations

import json

from core.config_utils import artifact_path, ensure_parent
from core.access_control import read_user_context
from core.query_spec_utils import infer_query_spec


def main() -> None:
    qpath = artifact_path("rewritten_question") if artifact_path("rewritten_question").exists() else artifact_path("question")
    question = qpath.read_text(encoding="utf-8").strip()
    user_context = read_user_context(default={})
    spec = infer_query_spec(question, user_context=user_context)
    data = spec.to_dict()

    out = ensure_parent(artifact_path("query_plan"))
    out.write_text(json.dumps({
        "question": question,
        "intent": spec.intent,
        "hint_tables": spec.hint_tables,
        "required_outputs": spec.required_outputs,
        "notes": spec.notes,
        "has_safe_sql": bool(spec.safe_sql),
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    spec_out = ensure_parent(artifact_path("query_spec"))
    spec_out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    filters_out = ensure_parent(artifact_path("advanced_filters"))
    filters_out.write_text(json.dumps(spec.filters, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[OK] Intent: {spec.intent}")
    print(f"[OK] Hint tables: {', '.join(spec.hint_tables) if spec.hint_tables else '(none)'}")
    if spec.safe_sql:
        print("[OK] Safe SQL rule matched.")


if __name__ == "__main__":
    main()
