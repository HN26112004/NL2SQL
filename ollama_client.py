from __future__ import annotations

import os
from typing import Optional

import requests

from core.config_utils import load_json_config


def generate_text(prompt: str, *, model: Optional[str] = None, temperature: Optional[float] = None) -> str:
    cfg = load_json_config("model_config.json")
    base_url = os.getenv("OLLAMA_BASE_URL", str(cfg.get("ollama_base_url", "http://127.0.0.1:11434"))).rstrip("/")
    model = model or os.getenv("OLLAMA_MODEL", "").strip() or cfg.get("ollama_model")
    if not model:
        raise ValueError("Chưa cấu hình ollama_model trong configs/model_config.json")

    options = {
        "temperature": cfg.get("temperature", 0.0) if temperature is None else temperature,
        "num_predict": int(cfg.get("max_tokens", 1024)),
    }
    if cfg.get("num_ctx"):
        options["num_ctx"] = int(cfg["num_ctx"])

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": options,
    }
    if cfg.get("keep_alive"):
        payload["keep_alive"] = cfg["keep_alive"]

    resp = requests.post(
        f"{base_url}/api/generate",
        json=payload,
        timeout=int(cfg.get("timeout_seconds", 180)),
    )
    resp.raise_for_status()
    return resp.json().get("response", "").strip()
