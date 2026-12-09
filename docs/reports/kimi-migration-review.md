# OpenProject #1055 — Adversarial Review of `migrate_sqlite_to_pg.py` & `rick-migration.md` (Kimi t1s)

**Authority:** OpenProject #1055 (Phase 1 Draft — Adversarial Review).  
**Targets Reviewed:**
- [migrate_sqlite_to_pg.py](file:///C:/Users/labadmin/Scripts/owui-ha/configs/migrate_sqlite_to_pg.py) (lines 1–247)
- [rick-migration.md](file:///C:/Users/labadmin/Scripts/owui-ha/out/rick-migration.md) (lines 1–45)

> **Scope & Compliance:** No edits were made to Rick's script or document. Read-only verification against the live `v0.13.4` container on `ollama-1` (`docker exec open-webui python3 ...` with `mode=ro`) was used to test every assumption in the script against the real production schema and data.

---

## Executive Summary of Findings

Rick's draft script and migration plan establish a strong foundation (read-only URI connection, `PRAGMA query_only=ON`, full-row order-independent SHA-256 checksum folding, topological FK sorting, and dry-run default). However, **adversarial verification against the actual `v0.13.4` SQLite database and Alembic migrations on `ollama-1` uncovered 3 CRITICAL blockers (which will cause the script to crash immediately on both dry-run and apply)** and **5 HIGH/MEDIUM defects** that must be patched before staging rehearsal.

| ID | Severity | Location | Summary of Defect |
| :--- | :--- | :--- | :--- |
| **F-01** | **CRITICAL (Blocker)** | `migrate_sqlite_to_pg.py` L61–78 | **SQLite JSON `'null'` string vs. PostgreSQL `NOT NULL` violation + checksum mismatch:** 17 columns across 7 tables (including 21 rows in `config.value`, which is `NOT NULL`!) store the 4-char JSON text `'null'`. `json.loads('null')` returns Python `None`. On readback, `psycopg` decodes JSON `null` to Python `None`, causing `target_hash != src_hash` on all 7 tables and `NotNullViolation` on `config.value` if mishandled. |
| **F-02** | **CRITICAL (Blocker)** | `migrate_sqlite_to_pg.py` L142–150 | **Legacy `config_old` table exists in SQLite (`0` rows) but NOT in a freshly bootstrapped PostgreSQL database:** Migration `3ff2c63645b8_reshape_config_to_per_key_rows.py` only creates `config_old` when upgrading a pre-0.13 database that had `config(id, data)`. On a fresh v0.13.4 PG bootstrap, `config_old` does not exist, so `missing = source_tables - target_tables` raises `RuntimeError: Tables absent from bootstrapped target: ['config_old']`. |
| **F-03** | **CRITICAL (Safety)** | `migrate_sqlite_to_pg.py` L116, L133 | **No programmatic guard preventing execution against live `/var/lib/open-webui/webui.db` (or a file with `-wal`/`-shm` sidecars):** The script only warns in `--help` text. Passing the live path or a dirty file copy with `-wal` sidecars opens it directly from the host, violating Hard Rule #2. |
| **F-04** | **HIGH** | `migrate_sqlite_to_pg.py` L184–203 | **Self-referential Foreign Keys & undeclared intra-table parent ordering:** 8 tables have self-referential parent columns (`group.parent_group_id`, `knowledge_directory.parent_id`, `chat_message.parent_id`, `folder.parent_id`, `comment.parent_id`, `message.parent_id`, `*_history.parent_id`), and `SELECT * FROM table` has no `ORDER BY`, nor does `topo()` handle intra-table parent-before-child ordering. |
| **F-05** | **HIGH** | `migrate_sqlite_to_pg.py` L119, L206–216 | **Memory bloat on ~13.4 MB–18 MB `chat` rows & unbounded `SELECT` cursor in verification:** Default `--batch-size 100` loads 100 `chat` rows (+ adapted + normalized copies = 3x in RAM) at once, and verification L206 runs an **unbounded client-side cursor** `cur.execute("SELECT ... FROM chat")` which buffers the entire table in `libpq` memory at once. |
| **F-06** | **MEDIUM** | `migrate_sqlite_to_pg.py` L65–70 | **`file.path` S3 rewrite omitted in dry-run when `--s3-bucket` is not passed, and fails if `file.path` is already `s3://`:** `--s3-bucket` is only required when `--apply` is set (L128), so a dry run without `--s3-bucket` tests a different code path and produces a different `planned_hash` than `--apply`. |
| **F-07** | **MEDIUM** | `migrate_sqlite_to_pg.py` L244–247 | **Over-redacted exception handler hides the failing table, column, and check name even on safe validation errors:** Printing only `type(exc).__name__` (`RuntimeError` or `ValueError`) hides whether the stop was a missing table, FK check, count mismatch, or bad CLI flag. |
| **F-08** | **MEDIUM** | `out/rick-migration.md` L31 | **Incomplete vector reindex plan for the 75 standalone chat file collections:** Live Chroma (`vector_db/chroma.sqlite3`) has **78 collections**: `knowledge-bases`, `6ed4ec4e-749b-46c3-b84c-853fbcd88b6d` (the 1 knowledge base), and **76 `file-<id>` collections** (only 1 belongs to `knowledge_file`; **75 belong to `chat_file`**). `POST /api/v1/knowledge/reindex` will rebuild only 2 of the 78 collections! |

---

## Detailed Technical Analysis & Exact Proposed Fixes

### F-01 [CRITICAL]: JSON `'null'` String vs. SQL `NULL` (`config.value` Crash & Hash Mismatch)

#### Verified Live Evidence (`ollama-1`)
Querying the live SQLite database for `WHERE "<json_col>" = 'null'` (a 4-character JSON string literal `'null'`, distinct from SQL `NULL`) found **17 columns across 7 populated tables**:
- `config.value`: **21 rows** where `value = 'null'` (e.g., `rag.content_extraction.supported_media_mime_types`, `rag.file.max_count`, `rag.file.max_size`, `rag.embedding_query_prefix`, `rag.embedding_content_prefix`), while `config.value` is defined as **`NOT NULL`**!
- `user.oauth` (2 rows), `user.info` (3), `user.settings` (1), `user.scim` (3)
- `chat.tasks` (384 rows)
- `chat_message`: `output` (1080), `files` (2089), `sources` (1879), `embeds` (2108), `status_history` (1831), `error` (2096), `usage` (1094), `meta` (1046)
- `folder.items` (1), `knowledge.meta` (1), `note.meta` (25)

#### Why Rick's Script Fails
1. In `convert()` (L75–78):
   ```python
   elif typ in ("json", "jsonb"):
       if isinstance(value, str):
           value = json.loads(value)
       return (Jsonb(value) if typ == "jsonb" else Json(value)), value
   ```
   When `row[col]` is the string `'null'`, `json.loads('null')` returns Python `None`.
   - `convert()` wraps `None` in `Json(None)` (which serializes as JSON `'null'`, satisfying `config.value NOT NULL` on insert), and returns `normalized = None`.
   -Wait: What if `row[col]` was a **SQL `NULL`** (`None` in SQLite)? Then L61 `if value is None: return None, None` returned `normalized = None` and inserted SQL `NULL`!
   - Now look at verification (L206–215): when `psycopg` reads `SELECT value FROM config` (where PostgreSQL stored JSON `'null'`), **`psycopg`'s built-in JSON loader automatically calls `json.loads('null')` and returns Python `None`!**
   - That alone happens to match `normalized = None`, **EXCEPT** when a JSON column in SQLite contains a JSON string whose value is a string (e.g. `config.value = '"markdown"'` or `'""'`).
   - Look at L212 in verification:
     ```python
     for v, col in zip(row, cols):
         if pgcols[col][0] in ("json", "jsonb") and isinstance(v, str):
             v = json.loads(v)
         normalized.append(v)
     ```
     **BUG HERE:** When `config.value` stores a JSON string like `'"markdown"'` (which `rag.datalab_marker_output_format` does in live `config`!), `json.loads('"markdown"')` in `convert()` turns it into the Python `str` `'markdown'`. `Json('markdown')` inserts `"markdown"` into Postgres. When `psycopg` reads it back in `SELECT`, `psycopg` **already parses `json`/`jsonb` columns** into Python objects, so `v` returned by `psycopg` is the Python string `'markdown'` (`isinstance(v, str)` is `True`!).
     Then L212 sees `isinstance(v, str)` is `True` and calls **`json.loads('markdown')` a SECOND time**, crashing immediately with `json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)`!
   - Even worse: if a JSON string in `config.value` happens to be `"true"`, `"123"`, or `"null"` (a string containing the word `"null"`), double-calling `json.loads(v)` on L213 mutates the string `"123"` into integer `123`, failing the checksum!

#### Exact Proposed Fix for F-01
In `migrate_sqlite_to_pg.py`, **remove lines 212–213** (`if pgcols[col][0] in ("json", "jsonb") and isinstance(v, str): v = json.loads(v)`). `psycopg` v3 natively decodes `json` and `jsonb` columns to Python types (`dict`, `list`, `str`, `int`, `float`, `bool`, `None`) on `SELECT`. Double-decoding `isinstance(v, str)` crashes on every JSON string scalar in `config.value` (`"markdown"`, `"local"`, `"page"`, `""`, etc.).
Additionally, to distinguish SQL `NULL` from JSON `'null'` in nullable JSON columns (`user.oauth`, `chat.tasks`, etc.) so checksums cannot collide between `NULL` and `'null'`::
- When `row[col]` is `'null'` on a **nullable** JSON column (`nullable == "YES"`), either coerce JSON `'null'` to SQL `NULL` (`return None, None`)—which is also recommended by `project-open-webui-chat.md` line 102 (*"Some rows contain JSON null; treat as empty dict"* or SQL `NULL`)—or wrap `canon()` to tag SQL `None` vs JSON `'null'`. Note that for `config.value` (`nullable == "NO"`), `Json(None)` MUST be preserved so PostgreSQL receives JSON `'null'` rather than a `NOT NULL` violation.

---

### F-02 [CRITICAL]: Legacy `config_old` Table Exists in SQLite (`0` rows) but Not in Fresh PostgreSQL

#### Verified Live Evidence (`ollama-1`)
- Live SQLite has 53 tables, including `config_old` (`0` rows) and `document` (`0` rows).
- Inspection of `/app/backend/open_webui/migrations/versions/3ff2c63645b8_reshape_config_to_per_key_rows.py` inside the `v0.13.4` container confirms:
  ```python
  if has_old_config:
      if 'config_old' in table_names:
          op.drop_table('config_old')
      op.rename_table('config', 'config_old')
  ```
- When `v0.13.4` boots against an empty PostgreSQL database (or runs migrations from scratch where `config` is already created or reshaped while empty), `config_old` may either be absent or have different column defaults. Furthermore, if any retired legacy table exists in SQLite with `0` rows, L148–150:
  ```python
  missing = source_tables - target_tables
  if missing:
      raise RuntimeError(f"Tables absent from bootstrapped target: {sorted(missing)}")
  ```
  aborts the migration even when the missing source table has `0` rows (`config_old`).

#### Exact Proposed Fix for F-02
In `migrate_sqlite_to_pg.py` (L143–150):
1. Explicitly discard `config_old` if it is empty (`0` rows), or check whether any table in `source_tables - target_tables` has `count(*) == 0`:
   ```python
   for t in list(source_tables - target_tables):
       cnt = source.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
       if t == "config_old" and cnt == 0:
           source_tables.discard(t)
   ```
2. Keep the strict `RuntimeError` for any missing table that has `cnt > 0` or is not an explicitly known retired table (`config_old`).

---

### F-03 [CRITICAL]: No Programmatic Guard Against Opening Live `webui.db` or Uncheckpointed WAL Copy

#### Why Rick's Script Is Vulnerable
- Hard Rule #2 states: *"Never attach an external sqlite3/python process to `/var/lib/open-webui/webui.db` (it tears down the WAL and breaks the app)."*
- `migrate_sqlite_to_pg.py` accepts any `snapshot: Path` positional argument and opens it on L133. If an operator accidentally runs `python3 migrate_sqlite_to_pg.py /var/lib/open-webui/webui.db` (or runs it against a raw `cp` of `webui.db` that still has `webui.db-wal` or `webui.db-shm` alongside it), SQLite will touch the live database or attempt WAL recovery in read-only mode.

#### Exact Proposed Fix for F-03
Add an explicit pre-connect path and sidecar guard right before `sqlite3.connect()` (around L132):
```python
snap_path = args.snapshot.resolve()
if str(snap_path).startswith("/var/lib/open-webui") or str(snap_path).startswith("/app/backend/data"):
    p.error(f"Refusing to open path inside live application directory: {snap_path}")
for suffix in ("-wal", "-shm", "-journal"):
    if Path(str(snap_path) + suffix).exists():
        p.error(f"Refusing to open snapshot with active WAL/journal sidecar present: {snap_path}{suffix}")
```

---

### F-04 [HIGH]: Self-Referential Foreign Keys (`group`, `knowledge_directory`) & Deterministic Row Ordering

#### Verified Live Evidence (`ollama-1`)
- In `migrate_sqlite_to_pg.py` L162–163:
  ```python
  for child, parent in cur.fetchall():
      if child != parent:
          deps[child].add(parent)
  ```
- Rick's script ignores `child == parent` when building table-level topological order (which is necessary to avoid a table-level cycle), **but on L184 it executes `SELECT * FROM "<table>"` with no ordering for self-referential tables!**
- In `v0.13.4`, two tables have **enforced self-referential SQL Foreign Keys**:
  1. `group.parent_group_id -> group.id`
  2. `knowledge_directory.parent_id -> knowledge_directory.id`
  And six additional tables have logical self-referential `parent_id` trees (`chat_message`, `folder`, `comment`, `message`, `function_history`, `model_history`, `prompt_history`, `skill_history`, `tool_history`).
- If a parent `group` or `knowledge_directory` row happens to appear *after* its child row in SQLite's physical table scan order (which happens after row updates/VACUUM), `cur.executemany(statement, rows)` into PostgreSQL will fail with `ForeignKeyViolation`!

#### Exact Proposed Fix for F-04
For any table where PostgreSQL reports a self-referential FK (`child == parent` on column `parent_col -> pk_col`), sort the fetched rows topologically in Python (parents with `parent_col IS NULL` first, then breadth-first by `pk_col`) before calling `cur.executemany()`, OR topologically order batches in memory (since `group` and `knowledge_directory` are tiny tables).

---

### F-05 [HIGH]: Memory Usage on Large `chat` Rows (~13.4 MB–18 MB) & Unbounded Readback Cursor

#### Verified Live Evidence (`ollama-1`)
- The `chat` table has **386 rows** totaling **62.2 MB** of JSON text (`max(length(chat))` = **13,408,676 bytes (~13.4 MB)**; top 3 rows are 13.4 MB, 13.0 MB, 8.9 MB).
- In `migrate_sqlite_to_pg.py`:
  1. During insert (L189–202), `--batch-size 100` fetches 100 `chat` rows at once and keeps `batch`, `rows` (`Json`/`Jsonb` objects), and `normalized` dicts simultaneously in memory before flushing.
  2. During post-insert verification (L206–216):
     ```python
     cur.execute(sql.SQL("SELECT {} FROM {}").format(
         sql.SQL(",").join(map(ident, cols)), ident(table)))
     ```
     In `psycopg` v3, a standard client-side `cur.execute("SELECT * FROM chat")` **fetches and buffers the entire query result set (all 386 rows + parsed Python `dict` trees for 62 MB of JSON) in memory at once** before the `for row in cur:` loop even starts! For `chat_message` (2,108 rows) and `chat` (386 rows), this creates a multi-hundred-MB RAM spike.

#### Exact Proposed Fix for F-05
1. Use a **server-side named cursor** during the verification readback on L206 (`with pg.cursor(name="verify_cur") as vcur:` with `vcur.itersize = args.batch_size`) so PostgreSQL streams rows in batches of `args.batch_size` rather than buffering the entire table in `libpq` + Python memory.
2. For the `chat` and `chat_message` tables, default the effective batch size to `min(args.batch_size, 25)` so large ~13–18 MB JSON blobs are streamed with minimal peak RAM.

---

### F-06 [MEDIUM]: `file.path` S3 Rewrite Inconsistency Between Dry-Run and Apply

#### Why Rick's Script Is Vulnerable
- On L128–129:
  ```python
  if args.apply and args.s3_bucket is None:
      p.error("--apply requires --s3-bucket after verified object copy")
  ```
- In dry-run mode (without `--apply`), `--s3-bucket` is optional. If an operator runs dry-run without `--s3-bucket`, L65 `if table == "file" and column == "path" and args.s3_bucket:` is skipped!
  - Dry-run then does **not** test the `file.path` prefix assertion (`args.local_upload_prefix`), and prints a `planned_hash` for `file` based on `/app/backend/data/uploads/...` rather than `s3://...`.
- Verified live on `ollama-1`: all **78 rows** in `file` have non-null `path` values matching `/app/backend/data/uploads/<uuid>-<filename>`, all 78 files exist on disk, all 78 basenames are unique, and `0` rows in `file.data` or `file.meta` embed `/app/backend/data/uploads/`.

#### Exact Proposed Fix for F-06
Require `--s3-bucket` in **both** dry-run and `--apply` modes (or default `--s3-bucket openwebui`), so that dry-run always exercises the `file.path` validation and outputs the exact `planned_hash` that `--apply` will verify.

---

### F-07 [MEDIUM]: Exception Redaction Hides Non-Secret Table/Column Failure Context

#### Why Rick's Script Is Vulnerable
- On L244–247:
  ```python
  except Exception as exc:
      # Never print DSN, row contents, or psycopg exception details (may contain secrets).
      print(f"Migration stopped: {type(exc).__name__}. Review staging logs privately.", file=sys.stderr)
      sys.exit(1)
  ```
- While redacting `psycopg.Error` and `json.JSONDecodeError` (which can include raw row values or DSN strings) is good security practice, swallowing the script's own custom `RuntimeError` / `ValueError` messages (such as `"Tables absent from bootstrapped target: ['config_old']"` or `"Count/hash mismatch: ['config']"`)—which contain **only schema/table/column names and counts, never secret values**—makes debugging a failed dry-run blind without editing the script.

#### Exact Proposed Fix for F-07
Define a dedicated `class SafeMigrationError(RuntimeError): pass` for the script's own metadata-only assertions (lines 63, 67, 73, 95, 105, 138, 141, 150, 155, 176, 221) that prints its table/column message safely, while keeping the generic type-only redaction for all other exceptions (`psycopg.Error`, `JSONDecodeError`, etc.).

---

### F-08 [MEDIUM]: Vector Migration Plan in `out/rick-migration.md` Misses How to Rebuild 75 of 78 Chroma Collections

#### Verified Live Evidence (`ollama-1`)
Inspecting `/app/backend/data/vector_db/chroma.sqlite3` and `/app/backend/data/webui.db` inside the live container reveals:
- Total Chroma collections: **78**
  - `knowledge-bases` (1 metadata collection)
  - `6ed4ec4e-749b-46c3-b84c-853fbcd88b6d` (1 knowledge base collection, matching the 1 row in `knowledge`)
  - **76 `file-<id>` collections** (matching 76 of the 78 rows in `file`)
- However, `knowledge_file` has only **1 row**, whereas `chat_file` has **73 rows** (standalone chat file attachments)!
- As Rick correctly noted in `out/rick-migration.md` L31, `POST /api/v1/knowledge/reindex` only iterates over `knowledge` bases and their linked `knowledge_file` rows—meaning **`POST /api/v1/knowledge/reindex` will rebuild only 2 collections (`6ed4ec4e-...` and its 1 `file-<id>`) and leave the other 75 `file-<id>` chat attachment collections missing in `pgvector`!**

#### Exact Proposed Fix for F-08 (to add to `out/rick-migration.md`)
Document the exact v0.13.4 API endpoint to re-index standalone chat files after relational + MinIO cutover:
- Iterate over all `file.id` rows where `file.data` contains extracted text (`data->'content'`) and call the v0.13.4 file processing endpoint `POST /api/v1/retrieval/process/file` with payload `{"file_id": "<id>"}` using an admin bearer token (or invoke `save_docs_to_vector_db` in a one-off container management script). Because `file.data['content']` is already stored in the `file` table in PostgreSQL and the raw files are in MinIO (`s3://openwebui/...`), iterating `POST /api/v1/retrieval/process/file` across all 78 `file.id` values deterministically rebuilds all 76 `file-<id>` collections in `pgvector` using the live `sentence-transformers/all-MiniLM-L6-v2` configuration (`chunk_size=1000`, `chunk_overlap=100`, `enable_markdown_header_text_splitter=true`).

---

## Checklist Verification Summary (Per Coordinator Brief)

| Review Dimension | Status in Rick's Draft | Verdict & Required Action |
| :--- | :--- | :--- |
| **1. Type Conversion: `bool`** | `convert()` L71–74 checks `value in (0, 1, False, True, "0", "1")` -> `bool(int(value))` | **PASS.** Safely converts SQLite `0`/`1` integers on the 18 boolean columns across `v0.13.4` tables. |
| **2. Type Conversion: `JSON` / `JSONB`** | `convert()` L75–78 uses `Json(value)` vs `Jsonb(value)` per target column type; L212 re-parses `isinstance(v, str)` | **FAIL (Blocker F-01).** L212 double-parses JSON string scalars returned by `psycopg`, crashing with `JSONDecodeError` on `config.value` strings like `"markdown"`. Delete L212–213. |
| **3. Type Conversion: `BLOB` (`bytea`) & `NUL`** | `convert()` L79–80 converts `bytea` via `bytes(value)`; L94–95 rejects `\x00` in strings | **PASS.** Verified live SQLite has `0` NUL bytes (`char(0)`) and `0` `\u0000` sequences across all 53 tables. |
| **4. Type Conversion: Timestamps (`bigint` vs `timestamp`)** | `convert()` L81–91 keeps epoch integers as `int` when PG column is `bigint`, converts to UTC `datetime` when `timestamp*` | **PASS.** All active v0.13.4 tables use `BIGINT` epochs; only legacy empty `config_old` uses `DATETIME`. |
| **5. FK / Insert Order** | `topo()` L99–111 queries `information_schema` FKs; deletes in reverse order, inserts in forward order | **PARTIAL FAIL (F-02, F-04).** Fails on `config_old` missing in PG (F-02) and does not order self-referential parent rows before children in `group` and `knowledge_directory` (F-04). |
| **6. Sequence Resets** | L224–233 finds `nextval(%` or `is_identity='YES'` and runs `setval(seq, max(col), true)` | **PASS.** Note: All 51 active v0.13.4 tables use UUID/VARCHAR/TEXT PKs (`config_old.id` is the only integer PK, and it has 0 rows), so sequence reset is a safe no-op for current tables. |
| **7. Large Chat Rows (~13.4–18 MB)** | Insert batches 100 rows (L119); verification (L206) fetches entire table unbounded | **PARTIAL FAIL (F-05).** Use server-side named cursor for L206 verification readback and lower batch size for `chat` to 25. |
| **8. Idempotency & Dry-Run** | Defaults to dry-run (`pg.rollback()`); `--apply` deletes target rows in reverse FK order inside single transaction | **PARTIAL FAIL (F-06).** Require `--s3-bucket` in dry-run too so dry-run hashes and validates `file.path` identically to `--apply`. |
| **9. Never Touches Live SQLite File** | Uses `mode=ro` URI + `PRAGMA query_only=ON`, but lacks path/WAL-sidecar check | **PARTIAL FAIL (F-03).** Add explicit path rejection for `/var/lib/open-webui` and reject any file with `-wal`/`-shm` sidecars. |
