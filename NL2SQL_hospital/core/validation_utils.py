from __future__ import annotations

import re

_GMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@gmail\.com$")
_DIGITS_10_RE = re.compile(r"^\d{10}$")
_DIGITS_12_RE = re.compile(r"^\d{12}$")


def is_valid_gmail(email: str) -> bool:
    """Email demo chỉ chấp nhận tài khoản Gmail theo yêu cầu nghiệp vụ đồ án."""

    return bool(_GMAIL_RE.fullmatch((email or "").strip()))


def is_valid_phone(phone: str) -> bool:
    """Số điện thoại hợp lệ trong demo: đúng 10 chữ số."""

    return bool(_DIGITS_10_RE.fullmatch((phone or "").strip()))


def is_valid_cccd(cccd: str) -> bool:
    """CCCD hợp lệ trong demo: đúng 12 chữ số."""

    return bool(_DIGITS_12_RE.fullmatch((cccd or "").strip()))


def validate_optional_gmail(email: str | None) -> str | None:
    value = (email or "").strip()
    if value and not is_valid_gmail(value):
        return "Email phải có dạng ...@gmail.com."
    return None


def validate_optional_phone(phone: str | None) -> str | None:
    value = (phone or "").strip()
    if value and not is_valid_phone(value):
        return "Số điện thoại phải gồm đúng 10 chữ số."
    return None


def validate_optional_cccd(cccd: str | None) -> str | None:
    value = (cccd or "").strip()
    if value and not is_valid_cccd(value):
        return "CCCD phải gồm đúng 12 chữ số."
    return None
