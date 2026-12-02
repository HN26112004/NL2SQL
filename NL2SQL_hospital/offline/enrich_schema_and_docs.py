from __future__ import annotations

import json
from typing import Any, Dict, List

from core.config_utils import artifact_path, ensure_parent, load_json_config


def main() -> None:
    schema_path = artifact_path("schema_raw")
    if not schema_path.exists():
        raise FileNotFoundError("Chưa có schema_raw.json. Hãy chạy: python -m offline.extract_schema_raw")
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    lex = load_json_config("domain_lexicon.json")
    table_aliases = lex.get("table_aliases", {})
    col_aliases = lex.get("column_aliases", {})

    docs: List[Dict[str, Any]] = []
    for table in schema:
        tname = table["table_name"]
        aliases = table_aliases.get(tname, [])
        col_docs = []
        for col in table.get("columns", []):
            cname = col["column_name"]
            col_docs.append({
                "column_name": cname,
                "column_type": col.get("column_type"),
                "column_comment": col.get("column_comment") or "",
                "aliases": col_aliases.get(cname, []),
            })
        docs.append({
            "table_name": tname,
            "table_comment": table.get("table_comment") or "",
            "aliases": aliases,
            "primary_key": table.get("primary_key", []),
            "columns": col_docs,
            "foreign_keys": table.get("foreign_keys", []),
        })

    out_path = ensure_parent(artifact_path("schema_docs"))
    out_path.write_text(json.dumps(docs, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"[OK] Wrote {out_path} ({len(docs)} table docs)")


if __name__ == "__main__":
    main()
