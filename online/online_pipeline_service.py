from __future__ import annotations

import contextlib
import importlib
import io
import json
import os
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from core.config_utils import PROJECT_ROOT, artifact_path, ensure_parent
from core.run_log_utils import append_run_log


_PIPELINE_LOCK = threading.Lock()


@dataclass
class PhaseResult:
    name: str
    ok: bool
    elapsed_seconds: float
    stdout: str = ""
    error: Optional[str] = None


@dataclass
class PipelineResult:
    question: str
    ok: bool
    elapsed_seconds: float
    answer: str = ""
    sql: str = ""
    dataframe: pd.DataFrame = field(default_factory=pd.DataFrame)
    row_count: int = 0
    source: str = "unknown"
    error: Optional[str] = None
    phases: List[PhaseResult] = field(default_factory=list)
    artifacts: Dict[str, Any] = field(default_factory=dict)
    run_id: str = ""
    artifact_dir: str = ""
    user_context: Dict[str, Any] = field(default_factory=dict)

    def to_display_dict(self) -> Dict[str, Any]:
        """Return JSON-friendly metadata for Streamlit debug panels."""
        return {
            "question": self.question,
            "ok": self.ok,
            "elapsed_seconds": self.elapsed_seconds,
            "row_count": self.row_count,
            "source": self.source,
            "error": self.error,
            "phases": [phase.__dict__ for phase in self.phases],
            "run_id": self.run_id,
            "artifact_dir": self.artifact_dir,
            "user": {
                "username": self.user_context.get("username"),
                "display_name": self.user_context.get("display_name"),
                "role": self.user_context.get("role"),
            } if self.user_context else {},
        }


ARTIFACT_KEYS_TO_CLEAR = [
    "question",
    "user_context",
    "rewritten_question",
    "query_plan",
    "query_spec",
    "advanced_filters",
    "retrieval_context",
    "schema_scope",
    "prompt",
    "sql_raw",
    "sql",
    "generation_attempts",
    "execution_attempts",
    "result_csv",
    "answer",
]

JSON_ARTIFACT_KEYS = [
    "user_context",
    "query_plan",
    "query_spec",
    "advanced_filters",
    "retrieval_context",
    "schema_scope",
    "generation_attempts",
    "execution_attempts",
]

TEXT_ARTIFACT_KEYS = [
    "question",
    "rewritten_question",
    "prompt",
    "sql_raw",
    "sql",
    "answer",
]


def _safe_artifact_path(key: str) -> Optional[Path]:
    try:
        return artifact_path(key)
    except Exception:
        return None


def clear_stale_artifacts() -> None:
    """Remove artifacts from the previous run so the UI never shows stale results."""
    for key in ARTIFACT_KEYS_TO_CLEAR:
        path = _safe_artifact_path(key)
        if path and path.exists():
            try:
                path.unlink()
            except Exception:
                # Best effort cleanup only. A later phase will overwrite critical files.
                pass


def _read_text_artifact(key: str, default: str = "") -> str:
    path = _safe_artifact_path(key)
    if not path or not path.exists():
        return default
    return path.read_text(encoding="utf-8").strip()


def _read_json_artifact(key: str) -> Any:
    path = _safe_artifact_path(key)
    if not path or not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"_read_error": str(exc), "_raw": path.read_text(encoding="utf-8", errors="replace")}


def _read_dataframe_artifact() -> pd.DataFrame:
    path = _safe_artifact_path("result_csv")
    if not path or not path.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(path)
    except Exception:
        return pd.DataFrame()


def _collect_artifacts() -> Dict[str, Any]:
    artifacts: Dict[str, Any] = {}
    for key in TEXT_ARTIFACT_KEYS:
        value = _read_text_artifact(key)
        if value:
            artifacts[key] = value
    for key in JSON_ARTIFACT_KEYS:
        value = _read_json_artifact(key)
        if value is not None:
            artifacts[key] = value
    result_path = _safe_artifact_path("result_csv")
    if result_path and result_path.exists():
        artifacts["result_csv_path"] = str(result_path)
    return artifacts


def _run_module(module_name: str, *args: str) -> PhaseResult:
    """Run one pipeline module in-process while capturing stdout for UI debugging."""
    start = time.perf_counter()
    old_argv = sys.argv[:]
    buffer = io.StringIO()
    try:
        sys.argv = [module_name, *args]
        with contextlib.redirect_stdout(buffer):
            module = importlib.import_module(module_name)
            module.main()
        return PhaseResult(
            name=module_name,
            ok=True,
            elapsed_seconds=time.perf_counter() - start,
            stdout=buffer.getvalue().strip(),
        )
    except Exception as exc:
        return PhaseResult(
            name=module_name,
            ok=False,
            elapsed_seconds=time.perf_counter() - start,
            stdout=buffer.getvalue().strip(),
            error=str(exc),
        )
    finally:
        sys.argv = old_argv


def _new_run_id() -> str:
    return time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]


@contextlib.contextmanager
def _pipeline_environment(*, run_dir: Path, user_context: Dict[str, Any]):
    old_run_dir = os.environ.get("NL2SQL_ONLINE_ARTIFACT_DIR")
    old_user_context = os.environ.get("NL2SQL_USER_CONTEXT_JSON")
    os.environ["NL2SQL_ONLINE_ARTIFACT_DIR"] = str(run_dir)
    os.environ["NL2SQL_USER_CONTEXT_JSON"] = json.dumps(user_context or {}, ensure_ascii=False)
    try:
        yield
    finally:
        if old_run_dir is None:
            os.environ.pop("NL2SQL_ONLINE_ARTIFACT_DIR", None)
        else:
            os.environ["NL2SQL_ONLINE_ARTIFACT_DIR"] = old_run_dir
        if old_user_context is None:
            os.environ.pop("NL2SQL_USER_CONTEXT_JSON", None)
        else:
            os.environ["NL2SQL_USER_CONTEXT_JSON"] = old_user_context


def _detect_sql_source(artifacts: Dict[str, Any]) -> str:
    attempts = artifacts.get("generation_attempts")
    if isinstance(attempts, list) and attempts:
        first = attempts[0]
        source = first.get("source") if isinstance(first, dict) else None
        if source:
            return str(source)
    query_spec = artifacts.get("query_spec")
    if isinstance(query_spec, dict) and query_spec.get("safe_sql"):
        return "safe_sql"
    return "ollama_or_unknown"


def run_question(
    question: str,
    *,
    skip_generate: bool = False,
    user_context: Optional[Dict[str, Any]] = None,
    session_id: str | None = None,
) -> PipelineResult:
    """
    Run the existing NL2SQL pipeline and return a UI-friendly result object.

    Mỗi lần gọi tạo một thư mục artifact riêng dưới artifacts_online/runs/{run_id}
    để tránh ghi đè/lẫn dữ liệu giữa các phiên người dùng.
    """
    clean_question = (question or "").strip()
    safe_user_context = dict(user_context or {})
    if session_id:
        safe_user_context.setdefault("session_id", session_id)

    if not clean_question:
        return PipelineResult(
            question="",
            ok=False,
            elapsed_seconds=0.0,
            error="Câu hỏi đang trống.",
            user_context=safe_user_context,
        )

    phases: List[PhaseResult] = []
    start_time = time.perf_counter()
    run_id = _new_run_id()
    run_dir = PROJECT_ROOT / "artifacts_online" / "runs" / run_id

    with _PIPELINE_LOCK:
        try:
            run_dir.mkdir(parents=True, exist_ok=True)
            with _pipeline_environment(run_dir=run_dir, user_context=safe_user_context):
                clear_stale_artifacts()
                question_path = ensure_parent(artifact_path("question"))
                question_path.write_text(clean_question, encoding="utf-8")
                ensure_parent(artifact_path("user_context")).write_text(
                    json.dumps(safe_user_context, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

                module_sequence = [
                    "online.rewrite_question",
                    "online.plan_query",
                    "online.search_schema",
                    "online.build_prompt",
                ]
                if not skip_generate:
                    module_sequence.extend([
                        "online.generate_sql",
                        "online.execute_sql",
                        "online.summarize_answer",
                    ])

                for module_name in module_sequence:
                    phase = _run_module(module_name)
                    phases.append(phase)
                    if not phase.ok:
                        artifacts = _collect_artifacts()
                        elapsed = time.perf_counter() - start_time
                        append_run_log({
                            "run_id": run_id,
                            "artifact_dir": str(run_dir),
                            "question": clean_question,
                            "ui": "streamlit",
                            "ok": False,
                            "failed_phase": module_name,
                            "error": phase.error,
                            "elapsed_seconds": elapsed,
                            "user": {
                                "username": safe_user_context.get("username"),
                                "role": safe_user_context.get("role"),
                            },
                        })
                        return PipelineResult(
                            question=clean_question,
                            ok=False,
                            elapsed_seconds=elapsed,
                            answer=_read_text_artifact("answer"),
                            sql=_read_text_artifact("sql"),
                            dataframe=_read_dataframe_artifact(),
                            row_count=0,
                            source=_detect_sql_source(artifacts),
                            error=f"Lỗi ở bước {module_name}: {phase.error}",
                            phases=phases,
                            artifacts=artifacts,
                            run_id=run_id,
                            artifact_dir=str(run_dir),
                            user_context=safe_user_context,
                        )

                df = _read_dataframe_artifact()
                artifacts = _collect_artifacts()
                elapsed = time.perf_counter() - start_time
                sql = _read_text_artifact("sql")
                answer = _read_text_artifact("answer")
                source = _detect_sql_source(artifacts)

                append_run_log({
                    "run_id": run_id,
                    "artifact_dir": str(run_dir),
                    "question": clean_question,
                    "ui": "streamlit",
                    "ok": True,
                    "rows": int(len(df)),
                    "source": source,
                    "elapsed_seconds": elapsed,
                    "user": {
                        "username": safe_user_context.get("username"),
                        "role": safe_user_context.get("role"),
                    },
                })

                return PipelineResult(
                    question=clean_question,
                    ok=True,
                    elapsed_seconds=elapsed,
                    answer=answer,
                    sql=sql,
                    dataframe=df,
                    row_count=int(len(df)),
                    source=source,
                    phases=phases,
                    artifacts=artifacts,
                    run_id=run_id,
                    artifact_dir=str(run_dir),
                    user_context=safe_user_context,
                )
        except Exception as exc:
            elapsed = time.perf_counter() - start_time
            # Cố gắng đọc artifact trong đúng run hiện tại trước khi trả lỗi.
            with _pipeline_environment(run_dir=run_dir, user_context=safe_user_context):
                artifacts = _collect_artifacts()
                return PipelineResult(
                    question=clean_question,
                    ok=False,
                    elapsed_seconds=elapsed,
                    answer=_read_text_artifact("answer"),
                    sql=_read_text_artifact("sql"),
                    dataframe=_read_dataframe_artifact(),
                    row_count=0,
                    source=_detect_sql_source(artifacts),
                    error=str(exc),
                    phases=phases,
                    artifacts=artifacts,
                    run_id=run_id,
                    artifact_dir=str(run_dir),
                    user_context=safe_user_context,
                )
