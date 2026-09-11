from __future__ import annotations

import re
import unicodedata
from typing import Iterable, Optional


def strip_accents(text: str) -> str:
    """Bỏ dấu tiếng Việt, đồng thời chuẩn hóa riêng đ/Đ.

    unicodedata không biến 'đ' thành 'd', vì vậy phải xử lý tường minh.
    Đây là lỗi nền khiến các cụm như 'được', 'đặt lịch', 'điện thoại'
    không match rule khi chuyển sang dạng không dấu.
    """
    text = (text or "").replace("Đ", "D").replace("đ", "d")
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFC", text)


def norm_text(text: str) -> str:
    text = strip_accents(text or "").lower()
    text = re.sub(r"[^a-z0-9_\s]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def phrase_in_text(text_norm: str, phrase: str) -> bool:
    phrase_norm = norm_text(phrase)
    if not phrase_norm:
        return False
    return f" {phrase_norm} " in f" {text_norm} "


def contains_any_phrase(text_norm: str, phrases: Iterable[str]) -> bool:
    return any(phrase_in_text(text_norm, p) for p in phrases if p)


def contains_all_phrases(text_norm: str, phrases: Iterable[str]) -> bool:
    return all(phrase_in_text(text_norm, p) for p in phrases if p)


def infer_requested_limit(question: str, default: Optional[int] = None) -> Optional[int]:
    """Lấy số dòng/top N nếu câu hỏi có nêu.

    Không dùng số này cho ngưỡng nghiệp vụ kiểu 'dưới 50'; ngưỡng sẽ được
    xử lý riêng ở advanced_filter/query_spec.
    """
    qn = norm_text(question)
    patterns = [
        r"\btop\s+(\d+)\b",
        r"\b(\d+)\s+(?:nguoi|benh nhan|hoa don|thuoc|dich vu|dong|ban ghi)\b",
        r"\blay\s+(\d+)\b",
        r"\bhien\s+(\d+)\b",
    ]
    for pat in patterns:
        m = re.search(pat, qn)
        if m:
            n = int(m.group(1))
            if 0 < n <= 1000:
                return n
    return default


def extract_first_int(question: str) -> Optional[int]:
    m = re.search(r"\b(\d{1,9})\b", norm_text(question))
    return int(m.group(1)) if m else None


def extract_threshold_int(question: str) -> Optional[int]:
    """Lấy số dùng làm ngưỡng lọc nghiệp vụ, tách khỏi số TOP/LIMIT.

    Ví dụ: "Top 10 thuốc tồn kho dưới 50" phải hiểu 10 là LIMIT,
    còn 50 là ngưỡng tồn kho.
    """

    qn = norm_text(question)
    patterns = [
        r"\b(?:duoi|nho hon|thap hon|it hon|be hon|duoi muc)\s+(\d{1,9})\b",
        r"\b(?:tren|lon hon|cao hon|vuot qua|qua)\s+(\d{1,9})\b",
        r"\b(?:tu|toi thieu|it nhat)\s+(\d{1,9})\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, qn)
        if match:
            return int(match.group(1))
    return None


def compact_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()
