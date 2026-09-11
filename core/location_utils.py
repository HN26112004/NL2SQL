from __future__ import annotations

from functools import lru_cache
from typing import Any, Dict, List

from .config_utils import load_json_config


@lru_cache(maxsize=1)
def load_vn_administrative_units() -> Dict[str, Any]:
    """Đọc danh mục tỉnh/thành và phường/xã từ file JSON local.

    File này được dùng cho form tạo hồ sơ bệnh nhân. Nếu cần dữ liệu đầy đủ hơn,
    chỉ cần thay configs/vn_administrative_units.json mà không phải sửa code UI.
    """

    try:
        data = load_json_config("vn_administrative_units.json")
    except Exception:
        return {"provinces": []}
    provinces = data.get("provinces")
    if not isinstance(provinces, list):
        return {"provinces": []}
    return data


def get_province_names() -> List[str]:
    data = load_vn_administrative_units()
    names: list[str] = []
    for item in data.get("provinces", []):
        name = str(item.get("name") or "").strip()
        if name:
            names.append(name)
    return names


def get_ward_names(province_name: str) -> List[str]:
    province_name = (province_name or "").strip()
    if not province_name:
        return []
    data = load_vn_administrative_units()
    for item in data.get("provinces", []):
        if str(item.get("name") or "").strip() == province_name:
            wards = item.get("wards") or []
            return [str(ward).strip() for ward in wards if str(ward).strip()]
    return []
