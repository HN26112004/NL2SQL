from __future__ import annotations

import argparse
from core.config_utils import artifact_path, ensure_parent


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--question", required=True)
    args = parser.parse_args()
    path = ensure_parent(artifact_path("question"))
    path.write_text(args.question.strip(), encoding="utf-8")
    print(f"[OK] Wrote {path}")

if __name__ == "__main__":
    main()
