# Offline pipeline

Offline pipeline có 2 bước:

```powershell
python -m offline.extract_schema_raw
python -m offline.enrich_schema_and_docs
```

Hoặc chạy gộp:

```powershell
python run_offline_pipeline.py
```

Kết quả:

- `artifacts_offline/schema_raw.json`: schema đọc trực tiếp từ MySQL `information_schema`.
- `artifacts_offline/schema_docs.json`: schema đã enrich bằng mô tả, alias trong `configs/domain_lexicon.json`.

Không dùng Milvus, embedding hay vector search.
