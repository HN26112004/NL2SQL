from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from .config_utils import artifact_path, ensure_parent


def append_run_log(payload: Dict[str, Any]) -> None:
    path = ensure_parent(artifact_path("run_log_jsonl"))
    payload = {"created_at": datetime.now().isoformat(timespec="seconds"), **payload}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")
