# Brief: SQLite -> Postgres and Chroma -> pgvector migration method (Rick t17)

Read 00-COMMON.md in this folder first and obey it.

Goal: a rehearsable, verifiable method to move Open WebUI v0.13.4's data from SQLite (webui.db ~184 MB + WAL) and Chroma (vector_db, ~80 collections) on ollama-1 to Postgres 16 + pgvector, keeping users, chats, settings (config table), models + access_grant rows, tools, functions, knowledge, files, OAuth links (user.oauth JSON).

1. Research (vendor docs/source for v0.13.4, GitHub issues/discussions): is there a supported migration path? What community tools exist (e.g. open-webui-postgres-migration), which Open WebUI versions they support, known failure modes (JSON vs JSONB, booleans, sequences, BLOB, large chat rows ~18 MB). Cite sources.
2. Recommended method. Preferred shape: start the SAME v0.13.4 image once against the empty Postgres so ITS migrations create the schema; then copy table data from a consistent SQLite backup in FK order with type conversion; then verify row counts + checksums per table. Write that as a Python script draft at C:\Users\labadmin\Scripts\owui-ha\configs\migrate_sqlite_to_pg.py (stdlib + psycopg only, DSN from env, no secrets in the file, dry-run mode, per-table count report). DO NOT RUN IT against anything live.
3. Consistent source copy: the safe way to take the SQLite snapshot (sqlite3 backup API from INSIDE the container via docker exec, or stop the service) — never an external process on the live file.
4. Vectors: confirm Chroma cannot be converted; confirm the admin "Reindex Knowledge Base Vectors" path (endpoint name) in v0.13.4 and what it rebuilds (knowledge bases only? chat file attachments?). Embedding engine today = local sentence-transformers; note what must match so reindex produces equivalent results.
5. Uploads -> MinIO/S3: env vars for v0.13.4 S3 storage and how existing file rows reference paths (does the files table store a local path that must be rewritten?).

Deliverable: C:\Users\labadmin\Scripts\owui-ha\out\rick-migration.md (+ the script draft).
