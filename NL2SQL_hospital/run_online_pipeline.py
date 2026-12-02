from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path

from core.config_utils import artifact_path, ensure_parent
from core.run_log_utils import append_run_log


def run_module(module: str, *args: str) -> None:
    """Chạy từng bước pipeline trong cùng process để dễ debug và tránh treo subprocess trên một số môi trường."""
    print("[*]", module, *args, flush=True)
    old_argv = sys.argv[:]
    try:
        sys.argv = [module, *args]
        mod = importlib.import_module(module)
        mod.main()
    finally:
        sys.argv = old_argv


def _clear_stale_artifacts() -> None:
    # Tránh đọc nhầm kết quả cũ khi một bước lỗi giữa chừng.
    for key in [
        "user_context", "rewritten_question", "query_plan", "query_spec", "advanced_filters", "retrieval_context",
        "schema_scope", "prompt", "sql_raw", "sql", "generation_attempts", "execution_attempts",
        "result_csv", "answer",
    ]:
        try:
            p = artifact_path(key)
            if p.exists():
                p.unlink()
        except Exception:
            pass


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--question", required=True)
    parser.add_argument("--skip-generate", action="store_true", help="Chỉ build schema_scope/prompt, chưa gọi Ollama/chạy SQL")
    args = parser.parse_args()

    _clear_stale_artifacts()
    ensure_parent(artifact_path("question")).write_text(args.question.strip(), encoding="utf-8")
    # Pipeline chạy bằng CLI không qua màn hình đăng nhập Streamlit, nên dùng
    # ngữ cảnh hệ thống quyền admin để giữ tương thích cách chạy cũ.
    ensure_parent(artifact_path("user_context")).write_text(json.dumps({
        "username": "system_cli",
        "display_name": "System CLI",
        "role": "admin",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    run_module("online.rewrite_question")
    run_module("online.plan_query")
    run_module("online.search_schema")
    run_module("online.build_prompt")
    if not args.skip_generate:
        run_module("online.generate_sql")
        run_module("online.execute_sql")
        run_module("online.summarize_answer")
    append_run_log({"question": args.question, "skip_generate": args.skip_generate})
    print("[DONE] Online pipeline completed.")


if __name__ == "__main__":
    main()
