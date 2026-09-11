from __future__ import annotations

from offline.extract_schema_raw import main as extract_schema_raw
from offline.enrich_schema_and_docs import main as enrich_schema_and_docs


def main() -> None:
    extract_schema_raw()
    enrich_schema_and_docs()
    print("[DONE] Offline pipeline completed.")


if __name__ == "__main__":
    main()
