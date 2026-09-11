from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = PROJECT_ROOT / "configs"

try:
    from dotenv import load_dotenv  # type: ignore

    load_dotenv(PROJECT_ROOT / ".env")
except Exception:
    # python-dotenv chỉ là tiện ích local; thiếu package hoặc thiếu .env không làm hỏng app.
    pass


def load_json_config(name: str) -> Dict[str, Any]:
    path = CONFIG_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"Không tìm thấy config: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def artifact_path(key: str) -> Path:
    artifacts = load_json_config("artifact_files.json")
    if key not in artifacts:
        raise KeyError(f"artifact_files.json chưa khai báo key: {key}")

    configured = Path(artifacts[key])

    # Online pipeline có thể chạy theo từng request/session. Khi biến môi trường
    # NL2SQL_ONLINE_ARTIFACT_DIR được đặt, các artifact online của run hiện tại
    # sẽ được ghi vào thư mục riêng để tránh ghi đè/lẫn dữ liệu giữa người dùng.
    # Artifact offline và run_log tổng vẫn giữ nguyên vị trí cấu hình.
    run_dir = os.getenv("NL2SQL_ONLINE_ARTIFACT_DIR", "").strip()
    is_online_artifact = configured.parts and configured.parts[0] == "artifacts_online"
    if run_dir and is_online_artifact and key != "run_log_jsonl":
        return Path(run_dir) / configured.name

    return PROJECT_ROOT / configured


def ensure_parent(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
