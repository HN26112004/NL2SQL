from __future__ import annotations

import json
from core.config_utils import artifact_path, ensure_parent
from core.access_control import access_summary_for_prompt, read_user_context
from core.prompt_utils import build_sql_prompt


def main() -> None:
    qpath = artifact_path("rewritten_question") if artifact_path("rewritten_question").exists() else artifact_path("question")
    question = qpath.read_text(encoding="utf-8").strip()
    scope = json.loads(artifact_path("schema_scope").read_text(encoding="utf-8"))
    prompt = build_sql_prompt(question, scope)
    user_context = read_user_context(default={})
    if user_context:
        prompt = prompt.rstrip() + "\n\n" + access_summary_for_prompt(user_context) + "\n"
    out = ensure_parent(artifact_path("prompt"))
    out.write_text(prompt, encoding="utf-8")
    print(f"[OK] Wrote {out}")


if __name__ == "__main__":
    main()
