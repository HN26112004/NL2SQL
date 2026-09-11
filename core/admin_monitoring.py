from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from .auth_utils import normalize_role
from .config_utils import PROJECT_ROOT, artifact_path, load_json_config


MAX_TEXT_PREVIEW_CHARS = 12000

ARTIFACT_LABELS: Dict[str, str] = {
    "question.txt": "Câu hỏi gốc",
    "rewritten_question.txt": "Câu hỏi sau chuẩn hóa",
    "query_plan.json": "Kế hoạch truy vấn",
    "query_spec.json": "Đặc tả truy vấn",
    "advanced_filters.json": "Bộ lọc nâng cao",
    "retrieval_context.json": "Ngữ cảnh truy xuất schema",
    "schema_scope.json": "Phạm vi schema",
    "prompt.txt": "Prompt gửi cho LLM",
    "sql_raw.txt": "SQL thô",
    "sql.sql": "SQL thực thi",
    "generation_attempts.json": "Lịch sử sinh SQL",
    "execution_attempts.json": "Lịch sử thực thi SQL",
    "result.csv": "Kết quả truy vấn",
    "answer.txt": "Câu trả lời tóm tắt",
    "user_context.json": "Ngữ cảnh người dùng",
}

TEXT_ARTIFACTS = {"question.txt", "rewritten_question.txt", "prompt.txt", "sql_raw.txt", "sql.sql", "answer.txt"}
JSON_ARTIFACTS = {
    "query_plan.json",
    "query_spec.json",
    "advanced_filters.json",
    "retrieval_context.json",
    "schema_scope.json",
    "generation_attempts.json",
    "execution_attempts.json",
    "user_context.json",
}
CSV_ARTIFACTS = {"result.csv"}


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _read_run_log_path() -> Path:
    return artifact_path("run_log_jsonl")


def read_run_logs(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Read pipeline run logs from artifacts_online/run_log.jsonl.

    The log file is append-only and may contain older records that were created
    before run_id/artifact_dir were added. Invalid lines are ignored so the
    admin page remains usable even when a manual edit corrupts one log line.
    """

    path = _read_run_log_path()
    if not path.exists():
        return []

    logs: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        raw = line.strip()
        if not raw:
            continue
        try:
            item = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            logs.append(item)

    logs.reverse()
    if limit and limit > 0:
        return logs[:limit]
    return logs


def normalize_log_record(item: Dict[str, Any]) -> Dict[str, Any]:
    user = item.get("user") if isinstance(item.get("user"), dict) else {}
    ok_value = item.get("ok")
    if ok_value is None:
        status = "Không rõ"
    else:
        status = "Thành công" if bool(ok_value) else "Lỗi"

    return {
        "created_at": item.get("created_at") or "",
        "run_id": item.get("run_id") or "",
        "artifact_dir": item.get("artifact_dir") or "",
        "question": item.get("question") or "",
        "ui": item.get("ui") or "",
        "ok": ok_value,
        "status": status,
        "rows": _safe_int(item.get("rows"), 0),
        "source": item.get("source") or "",
        "elapsed_seconds": _safe_float(item.get("elapsed_seconds"), 0.0),
        "username": user.get("username") or item.get("username") or "",
        "role": user.get("role") or item.get("role") or "",
        "failed_phase": item.get("failed_phase") or "",
        "error": item.get("error") or "",
    }


def normalized_run_logs(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    return [normalize_log_record(item) for item in read_run_logs(limit=limit)]


def query_statistics(logs: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not logs:
        return {
            "total_queries": 0,
            "successful_queries": 0,
            "failed_queries": 0,
            "average_elapsed_seconds": 0.0,
            "latest_query_at": "",
            "source_counts": {},
            "role_counts": {},
        }

    known_status = [log for log in logs if log.get("ok") is not None]
    successful = sum(1 for log in known_status if bool(log.get("ok")))
    failed = sum(1 for log in known_status if log.get("ok") is False)
    durations = [float(log.get("elapsed_seconds") or 0.0) for log in logs if float(log.get("elapsed_seconds") or 0.0) > 0]
    source_counts = Counter(str(log.get("source") or "Không rõ") for log in logs)
    role_counts = Counter(str(log.get("role") or "Không rõ") for log in logs)

    return {
        "total_queries": len(logs),
        "successful_queries": successful,
        "failed_queries": failed,
        "average_elapsed_seconds": sum(durations) / len(durations) if durations else 0.0,
        "latest_query_at": logs[0].get("created_at") or "",
        "source_counts": dict(source_counts),
        "role_counts": dict(role_counts),
    }


def account_statistics(accounts: List[Dict[str, Any]]) -> Dict[str, Any]:
    role_counts: Counter[str] = Counter()
    logged_in_count = 0
    patient_count = 0

    for account in accounts:
        role = normalize_role(str(account.get("vai_tro") or account.get("role") or "").strip()) or "Không rõ"
        role_counts[role] += 1
        if role == "patient":
            patient_count += 1
        if account.get("lan_dang_nhap_cuoi"):
            logged_in_count += 1

    total = len(accounts)
    return {
        "total_accounts": total,
        "patient_accounts": patient_count,
        "internal_accounts": max(total - patient_count, 0),
        "logged_in_accounts": logged_in_count,
        "role_counts": dict(role_counts),
    }


def load_model_summary() -> Dict[str, Any]:
    try:
        cfg = load_json_config("model_config.json")
    except Exception as exc:
        return {"error": str(exc)}
    return {
        "provider": cfg.get("provider") or "",
        "ollama_model": cfg.get("ollama_model") or "",
        "ollama_base_url": cfg.get("ollama_base_url") or "",
        "timeout_seconds": cfg.get("timeout_seconds") or "",
        "temperature": cfg.get("temperature"),
        "max_tokens": cfg.get("max_tokens"),
        "num_ctx": cfg.get("num_ctx"),
    }


def run_artifact_dir(run_id: str, artifact_dir: str = "") -> Optional[Path]:
    """Return an existing artifact directory for a run.

    Prefer the path stored in the log, but fall back to the current project's
    artifacts_online/runs/{run_id}. This keeps old Windows paths usable after
    copying the project to another machine only when the local run folder exists.
    """

    candidates: List[Path] = []
    if artifact_dir:
        candidates.append(Path(artifact_dir))
    if run_id:
        candidates.append(PROJECT_ROOT / "artifacts_online" / "runs" / run_id)

    for candidate in candidates:
        try:
            if candidate.exists() and candidate.is_dir():
                return candidate
        except OSError:
            continue
    return None


def available_artifacts(run_id: str, artifact_dir: str = "") -> List[Dict[str, Any]]:
    run_dir = run_artifact_dir(run_id, artifact_dir)
    if run_dir is None:
        return []

    items: List[Dict[str, Any]] = []
    for filename, label in ARTIFACT_LABELS.items():
        path = run_dir / filename
        if path.exists() and path.is_file():
            try:
                size_bytes = path.stat().st_size
            except OSError:
                size_bytes = 0
            items.append({
                "filename": filename,
                "label": label,
                "path": str(path),
                "size_bytes": size_bytes,
            })
    return items


def read_text_artifact(run_id: str, filename: str, artifact_dir: str = "") -> str:
    run_dir = run_artifact_dir(run_id, artifact_dir)
    if run_dir is None or filename not in TEXT_ARTIFACTS:
        return ""
    path = run_dir / filename
    if not path.exists() or not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    if len(text) > MAX_TEXT_PREVIEW_CHARS:
        return text[:MAX_TEXT_PREVIEW_CHARS].rstrip() + "\n..."
    return text


def read_json_artifact(run_id: str, filename: str, artifact_dir: str = "") -> Any:
    run_dir = run_artifact_dir(run_id, artifact_dir)
    if run_dir is None or filename not in JSON_ARTIFACTS:
        return None
    path = run_dir / filename
    if not path.exists() or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception as exc:
        return {"read_error": str(exc), "raw": path.read_text(encoding="utf-8", errors="replace")[:MAX_TEXT_PREVIEW_CHARS]}


def read_csv_artifact(run_id: str, filename: str, artifact_dir: str = "", max_rows: int = 100) -> pd.DataFrame:
    run_dir = run_artifact_dir(run_id, artifact_dir)
    if run_dir is None or filename not in CSV_ARTIFACTS:
        return pd.DataFrame()
    path = run_dir / filename
    if not path.exists() or not path.is_file():
        return pd.DataFrame()
    try:
        return pd.read_csv(path).head(max_rows)
    except Exception:
        return pd.DataFrame()
