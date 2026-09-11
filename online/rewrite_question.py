from __future__ import annotations

import re
import unicodedata

from core.config_utils import artifact_path, ensure_parent


def rewrite_question_text(question: str) -> str:
    """Chuẩn hóa nhẹ câu hỏi trước khi đưa vào pipeline.

    Hàm này cố ý bảo thủ: chỉ xử lý khoảng trắng/ký tự Unicode để tránh
    đổi ý nghĩa câu hỏi. Các bước rewrite theo ngữ cảnh hội thoại sẽ được
    bổ sung sau khi hệ thống có quản lý session/context rõ ràng.
    """

    text = unicodedata.normalize("NFC", question or "")
    text = text.replace("\u00a0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    return text


def main() -> None:
    q = artifact_path("question").read_text(encoding="utf-8").strip()
    rewritten = rewrite_question_text(q)
    out = ensure_parent(artifact_path("rewritten_question"))
    out.write_text(rewritten, encoding="utf-8")
    print(f"[OK] Rewritten question: {rewritten}")


if __name__ == "__main__":
    main()
