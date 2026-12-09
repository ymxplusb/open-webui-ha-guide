# Open WebUI v0.13.4 running as 2 instances: what it needs (OP #1055, seat labadmin-14 / agent-multi)

**Source:** github.com/open-webui/open-webui at tag `v0.13.4` (commit `0666e59d26a4d056e0bacee41742486badd71cf8`, 2026-11-17), cloned shallow into the private scratch dir. All `file:line` references are under `backend/open_webui/` unless they start with `Dockerfile` or `backend/start.sh`.
**Docs:** https://docs.openwebui.com/getting-started/advanced-topics/scaling and the multi-replica troubleshooting page (`open-webui/docs` repo, `docs/troubleshooting/multi-replica.mdx`).
**Labels:** **[V]** means I read it in the v0.13.4 source or vendor docs. **[I]** means I inferred it from the code but did not run it. **[U]** means unverified (community reports, or behaviour that has to be proven in test).
No host was touched. Nothing is secret here: env var names only.

---

## 1. Startup DB migrations

- **[V] Peewee is gone in v0.13.4.** Alembic is the only migration system. `peewee` appears only in a stale comment (`internal/db.py:330-331`) and in the history of one old Alembic revision (`migrations/versions/461111b60977_...`). `pyproject.toml` pins `alembic==1.18.4` and has no peewee. There are 72 revision files.
- **[V] Migrations run at import time on every instance.** `config.py:63-81`: `run_migrations()` calls `command.upgrade(alembic_cfg, 'head')`. It runs `if ENABLE_DB_MIGRATIONS:` while the module is being imported, before the app serves anything. On failure it logs and **re-raises** (`config.py:75-77`), so the process dies.
- **[V] There is no lock.** `migrations/env.py:75-108` opens a connection, optionally sets `search_path`, then calls `alembic.context.configure(...)` and `begin_transaction()` → `run_migrations()`. There is no `pg_advisory_lock` and no `LOCK TABLE alembic_version`. The only advisory lock in the codebase is unrelated (`models/groups.py:243`, group writes).
- **[V] The env var to disable migrations is `ENABLE_DB_MIGRATIONS`** (default `True`, `env.py:151`). Setting it to `false` skips `run_migrations()` (`config.py:80`). It also gates the Milvus schema migration, which is irrelevant to us.
- **What happens if both instances start a new version at once:**
  - **[U]** Both run the same DDL inside transactions. The vendor docs say: "Concurrent migrations can corrupt your database" and that you must "Let only one process run database migrations" (scaling page; enterprise deployment page).
  - **[U]** Maintainer statement in Discussion #21388 (0.8.0 upgrade): a broken startup was caused by running "the upgrade on multiple workers simultaneously", and the fix was to apply the migration by hand.
  - **[U]** A third-party reproduction (r0mdau/owuilite PR #13): starting two instances together on the same Postgres made one exit with `UniqueViolation` or `ProgrammingError` in 2 of 2 tries (first boot, and an upgrade to v0.13.0).
- **[V] Rolling upgrades are not supported.** The vendor multi-replica doc says "rolling, canary, and partial-update strategies are unsupported across a schema-changing release". Its Compose guidance is to scale to one replica, wait until it is healthy, then scale back up.
- **[V] Startup also does unguarded writes to shared state on every instance**, whatever `ENABLE_DB_MIGRATIONS` is set to (`main.py:387-398`):
  - `Config.rename_prefix`, `repair_config_rows` and `seed_defaults` (`config.py:43-46`, `models/config.py:249-275`).
  - `import_legacy_config_json`.
  - The `initialize_runtime_config` upserts (`main.py:634-671`).
  - `migrate_legacy_webhook_config` and `migrate_legacy_image_config`.
  - `seed_defaults` reads the existing keys, then `db.add()`s the missing ones with no `ON CONFLICT`. **[I]** If both instances start on a version that adds config keys, the second commit can raise an IntegrityError on `config.key` and the lifespan fails. Docker restart would recover it, because by then the row exists.
- **Design consequence:**
  - owui-a: `ENABLE_DB_MIGRATIONS=true`. owui-b: `ENABLE_DB_MIGRATIONS=false`.
  - Upgrade procedure: stop B, upgrade A, wait for `/ready` = 200, then upgrade and start B. Never run mixed versions on one database.
  - Take a pg_dump before every upgrade. Reverting the image does not undo a migration (vendor doc).
  - **A vendor upgrade is a short full outage window, not a zero-downtime roll.**

## 2. Persistent config: the `config` table vs env

- **[V] Storage model.** Since v0.9/0.10 the `config` table has one row per key: `key` TEXT PK, `value` JSON, `updated_at` (`models/config.py:104-111`). The reshaping migration is `3ff2c63645b8_reshape_config_to_per_key_rows.py`.
- **[V] Reads.** `Config.get` / `get_many` / `get_namespace` / `get_all` **read the DB on every call**, with no in-process cache (`models/config.py:144-199`). For any setting read through `Config.get` at request time, a change saved on A is seen by B on its next request. No Redis and no restart are needed. The vendor doc agrees that settings changes reach all replicas through the shared database without Redis.
- **[V] `ENABLE_PERSISTENT_CONFIG`** (default `True`, `config.py:3433`). When it is `false`:
  - `get` returns env defaults (`models/config.py:136-149`).
  - `upsert` writes into the in-process `Config.DEFAULTS` dict (`models/config.py:207-209`).
  - **So admin-UI changes stay local to the instance that received them and are lost on restart.** With 2 instances this produces split-brain settings.
  - **Must stay `True`** (the default).
  - **[U]** Issue #26425 (v0.10.1) reported config reverting with `ENABLE_PERSISTENT_CONFIG=False`.
- **[V] `ENABLE_OAUTH_PERSISTENT_CONFIG`** (default `False`, `config.py:3434`). `oauth.*` keys are then always taken from env and never seeded or read from the DB (`models/config.py:136-142`, `263-265`). Any `OAUTH_*` / `OPENID_*` env must therefore be **identical on both instances**.
- **[V] Exceptions: state built once into `app.state` and NOT refreshed on the other instance**:

| State | Where it is set | What happens when an admin changes it on A |
|---|---|---|
| Embedding model / engine (`app.state.ef`, `EMBEDDING_FUNCTION`) | startup `main.py:673-753`; update handler `routers/retrieval.py:513-560` | **B keeps the old embedding function until B restarts** **[I]**. B would embed queries and new documents with the old model, putting vectors in a different space. |
| Reranker (`app.state.rf`, `RERANKING_FUNCTION`) | `routers/retrieval.py:1037-1065` (`/config/update`) | Same: B stays stale until restart **[I]** |
| MCP OAuth 2.1 clients (`app.state.oauth_client_manager`) | `main.py:640-665`, `routers/configs.py:269-290` | A missing client is loaded lazily from the DB (`utils/oauth.py:972-1010`). A **changed or removed** client stays cached on B until restart **[I]** |
| Login OAuth/OIDC providers (`app.state.oauth_manager`) | `main.py:392` (startup only) | Comes from env. Keep the env identical; changes need a restart of both |
| `faster_whisper_model`, TTS synthesiser | `app.state.*` (`main.py`) | Local to each instance and re-created lazily; low impact |

  **Operational rule:** after changing **Documents → embedding/reranking settings**, MCP OAuth tool-server connections, or OAuth env, **restart both instances**. **[I]** I found no Redis pub/sub config-invalidation channel. The only pub/sub channels are task "stop" commands (`tasks.py:27,32-69`), socket.io rooms (`socket/redis_room_channels.py`) and Tether (`utils/tether.py:340-355`).

## 3. Redis: what uses `REDIS_URL` vs `WEBSOCKET_REDIS_URL`

**Env var definitions:**
- `REDIS_URL` (`env.py:369`), `REDIS_CLUSTER` (370), `REDIS_KEY_PREFIX` (372, default `open-webui`).
- `REDIS_SENTINEL_HOSTS` / `_PORT` / `_MAX_RETRY_COUNT` (387-397), `REDIS_SOCKET_*`, `REDIS_HEALTH_CHECK_INTERVAL`, `REDIS_RECONNECT_DELAY` (400-443).
- `WEBSOCKET_MANAGER` (460, **default empty, so the socket.io manager is in-memory**).
- `WEBSOCKET_REDIS_URL` (477, **defaults to `REDIS_URL`**), `WEBSOCKET_REDIS_CLUSTER`, `WEBSOCKET_REDIS_ROOM_CHANNELS` (484, default True), `WEBSOCKET_REDIS_LOCK_TIMEOUT` (486-491), `WEBSOCKET_SENTINEL_HOSTS` / `_PORT` (493-494).
- Sentinel support: `utils/redis.py:60-115` builds a `redis+sentinel://` URL with `SentinelRedisProxy` failover retry (`utils/redis.py:119+`).

| Feature | Client / URL | Source |
|---|---|---|
| socket.io cross-instance message bus (chat streaming events to the browser) | `WEBSOCKET_REDIS_URL`, only if `WEBSOCKET_MANAGER=redis` | `socket/main.py:104-134` |
| Shared model list `app.state.MODELS` (CachedRedisDict `open-webui:models`) | `WEBSOCKET_REDIS_URL`, only if `WEBSOCKET_MANAGER=redis`; otherwise a plain local dict | `socket/main.py:159-175`, `main.py:772` |
| SESSION_POOL (who is connected), USAGE_POOL (models in use), cleanup locks | `WEBSOCKET_REDIS_URL` + `WEBSOCKET_MANAGER=redis` | `socket/main.py:176-210`, `396-432` |
| Task registry, cross-instance **stop/cancel** (pub/sub `open-webui:tasks:commands`), heartbeat (`REDIS_TASK_TTL` default 300) | `REDIS_URL` (`app.state.redis`) | `tasks.py:24-150`, `main.py:430-438` |
| Resumable response streams (`REDIS_RESPONSE_STREAM_TTL` default 3600) | `REDIS_URL` | `tasks.py:26`, `main.py:2207-2230` |
| Base-models cache `open-webui:models:base` | `REDIS_URL` | `utils/models.py:33,130-160`, `routers/ollama.py:290-301` |
| Tool-server and terminal-server spec cache (`:tool_servers`, `:terminal_servers`) | `REDIS_URL` | `utils/tools.py:1370-1410,1552-1555` |
| JWT revocation (per-token / per-user) | `REDIS_URL` | `utils/auth.py:269-327,342-356` |
| Sign-in and token-exchange rate limits | `REDIS_URL`, **silently falls back to per-instance memory** on Redis error | `routers/auths.py:99,764,1628`, `utils/rate_limit.py:47-61` |
| OAuth refresh lock (`redis.lock`) | `REDIS_URL` | `utils/oauth.py:877-885` |
| Tether reverse-connection relay | `REDIS_URL` | `utils/tether.py:340-355` |
| Server-side HTTP session store (starsessions) | `REDIS_URL`, only if `ENABLE_STAR_SESSIONS_MIDDLEWARE=true` (default False, `env.py:979`); otherwise a signed cookie using `WEBUI_SECRET_KEY` | `main.py:2803-2830` |

**Conclusions:**
- **[V]** Set `REDIS_URL` **and** `WEBSOCKET_MANAGER=redis` on both instances. Maintainer guidance (Discussion #9032) is to set `REDIS_URL`, not only `WEBSOCKET_REDIS_URL`.
- Leave `WEBSOCKET_REDIS_URL` unset (it inherits `REDIS_URL`) unless we split the databases.
- `WEBSOCKET_REDIS_ROOM_CHANNELS` must be the same on every instance (vendor scaling doc).
- **[V] Revocation fails open.** If Redis is unreachable, revocation checks log and **accept** the token (`utils/auth.py:326-327`). A Redis outage means logged-out or revoked tokens keep working, and rate limits become per-instance.
- Single Redis 7 on owui-db is a single point of failure. Sentinel is supported if we ever want Redis HA.
- **[U]** Vendor performance doc tuning for Redis: `timeout 1800`, `maxclients 10000`, and a larger pubsub `client-output-buffer-limit`.

## 4. State local to one instance that breaks (or doesn't) with 2 instances

- **Vector DB:**
  - **[V]** The standard image defaults to `VECTOR_DB=chroma` (`config.py:478`). Chroma is files under `DATA_DIR/vector_db`, local to the instance. The vendor doc says embedded ChromaDB "Will Crash in Multi-Process Setups".
  - **Must be `VECTOR_DB=pgvector`** (`PGVECTOR_DB_URL` defaults to `DATABASE_URL`, `config.py:624`).
  - **Moving off Chroma requires re-indexing every knowledge base and file.** No data is migrated.
  - **[V] pgvector initialises at import on every instance** (`retrieval/vector/dbs/pgvector.py:113-160`): `CREATE EXTENSION` inside a `DO` block when `PGVECTOR_CREATE_EXTENSION=true`, then `create_all` and index creation.
  - **[I]** Two concurrent first starts can race on extension, table or index creation. Mitigation: pre-create `vector` as superuser on owui-db, set `PGVECTOR_CREATE_EXTENSION=false`, and start A before B on first boot.
  - **[V]** The column dimension is fixed by `PGVECTOR_INITIALIZE_MAX_VECTOR_LENGTH` (default 1536, `config.py:629`; above 2000 needs `PGVECTOR_USE_HALFVEC=true`). Set it to the real embedding dimension before the first start.
- **Uploads:**
  - **[V]** `UPLOAD_DIR = DATA_DIR/uploads` (`config.py:174`). `STORAGE_PROVIDER` defaults to `local` (`config.py:152`).
  - Use `STORAGE_PROVIDER=s3` with `S3_ENDPOINT_URL`, `S3_BUCKET_NAME`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_REGION_NAME` and `S3_ADDRESSING_STYLE=path` (`config.py:152-163`) against MinIO.
  - **[V]** Changing the provider does not move existing files (vendor doc). Today's uploads must be copied into the bucket and the file rows' paths checked. **[U]** The path format has to be verified in test.
- **Cache dir `/app/backend/data/cache` (889 MB today).** **[V]** Contents by source:
  - `embedding/models`: the HF / SentenceTransformers cache (`Dockerfile:109,116`). **Almost certainly most of the 889 MB.** **[I]**
  - `whisper/models` (`Dockerfile:103`, `config.py:1574`).
  - `tiktoken` (`config.py:1064`).
  - `audio/speech` TTS output (`routers/audio/__init__.py:82,823`).
  - `audio/transcriptions` STT uploads (`routers/audio/__init__.py:1493`).
  - `image/generations` (`routers/images.py:66`).
  - `tools/<id>` and `functions/<id>` scratch dirs (`routers/tools.py:597`, `routers/functions.py:227`).
  - `pipelines` uploads (`routers/pipelines.py:232`).
  - Files are served through `GET /cache/{path}` (`main.py:3196+`).
  - **It does not need to be shared**: everything in it is re-creatable or a per-request cache. Each instance needs its own local volume.
  - **[I]** One gap: a `/cache/...` URL generated on A and fetched through B will 404 (for example a TTS file or tool-output image). Low impact, but worth testing.
  - Pre-seed or bake the models into each VM, or use an external embedding engine (next item), so the first start in an air gap does not need to download.
- **Embedding engine:**
  - **[V]** The default local SentenceTransformers model loads in each process (memory per instance) and auto-updates from HF unless `OFFLINE_MODE` is set (`config.py:1017-1018`). The vendor doc recommends `RAG_EMBEDDING_ENGINE=ollama|openai` for replicas.
  - Our ruling keeps Ollama on ollama-1, so an Ollama embedding engine fits. **Changing the embedding model means re-indexing.**
- **Models list / tool specs:**
  - **[V]** Shared through Redis when `WEBSOCKET_MANAGER=redis` and `REDIS_URL` are set (table above).
  - **[V]** Tool and function *modules* are cached per process but re-validated against DB content on each use (`utils/plugin.py:355-382,384-425`), so edits propagate.
- **Tool / function `requirements` (pip):**
  - **[V]** Installed at startup on each instance (`main.py:427-428`, `utils/plugin.py:463-493`) and on load (`utils/plugin.py:225,273`).
  - **[V] If a function fails to load on one instance, that instance sets `is_active=False` in the shared DB** (`utils/plugin.py:414-419`), disabling it for both. For example: B has no PyPI access, so pip fails, and the function goes off on A too.
  - The vendor doc recommends `ENABLE_PIP_INSTALL_FRONTMATTER_REQUIREMENTS=false` and baking packages into the image. We are vendor-pure, so that means confirming today's functions and tools need no extra pip packages.
- **Background tasks:**
  - **[V]** `scheduler_worker_loop` runs on every instance (`main.py:449-451`, `utils/automations.py:70-125`).
  - Automations use `FOR UPDATE SKIP LOCKED` on Postgres (`models/automations.py:305-356`). Timers use `claim_due_timers`. Calendar alerts dedupe with `with_for_update` and `meta.alerted_at` (`utils/automations.py:553-600`).
  - Session and usage pool cleanup use Redis locks (`socket/main.py:189-205,396+`).
  - Safe for 2 instances.
- **Code interpreter / terminals:**
  - **[I]** Terminal servers and Jupyter are external URLs configured in `Config`, and their specs are cached in Redis (`utils/tools.py:1552`).
  - Pyodide runs in the browser.
  - No per-instance state found beyond the `app.state.TERMINAL_SERVERS` copy, which Redis refreshes.
- **Secret key:**
  - **[V]** `WEBUI_SECRET_KEY` has no fallback (`env.py:772-800`). `backend/start.sh:29-47` auto-generates `.webui_secret_key` in `/app/backend` (the cwd, **not** the `data` volume) when the env var is unset.
  - The key signs JWTs and session cookies. It also derives the MFA encryption key (`utils/mfa.py:60-69`, unless `MFA_ENCRYPTION_KEY` is set), the valve encryption key (`utils/valves.py:9-17`) and the OAuth token encryption key (`env.py:893`, `OAUTH_SESSION_TOKEN_ENCRYPTION_KEY` defaults to it).
  - **Both instances must use the same value, and it must be the value today's instance uses.** Otherwise sessions break and stored encrypted secrets fail to decrypt ("Error decrypting tokens", per the vendor multi-replica doc).
  - **[U]** Phase-1 discovery should confirm where today's key comes from (env vs the generated file). Name it only; do not print it.
- **`UVICORN_WORKERS`**: **[V]** keep it at 1 per instance (vendor scaling doc). Tether refuses more than one worker without Redis (`utils/tether.py:342-343`).

## 5. Health endpoints (haproxy / keepalived)

All in `main.py`:

| Endpoint | Behaviour | Use |
|---|---|---|
| `GET /health` (`main.py:3124-3126`) | Always `{"status": true}` once uvicorn serves. This is the Docker `HEALTHCHECK` (`Dockerfile:217`) | Liveness only. **Not** suitable for LB routing |
| `GET /health/db` (`main.py:3170-3174`) | `SELECT 1` via a raw pool connection (`main.py:3100+`); 500 if the DB is down | DB reachability |
| **`GET /ready`** (`main.py:3129-3167`) | 503 until `app.state.startup_complete` (set at `main.py:519`, after migrations, seeding, pip installs, model and tool prefetch); then DB ping; then Redis `PING` if Redis is configured | **Use for the haproxy backend check**: `option httpchk GET /ready`, `http-check expect status 200` |

- Access logs filter only paths containing `/health` (`config.py:53-58`). **[I]** `/ready` probes every 2 s will appear in the access log, so consider a modest check interval.
- **keepalived:** track the local haproxy process, plus optionally a script that curls the local `/ready`. **[I]** Do not fail VRRP over on `/ready` alone: a shared-Redis or Postgres outage makes **both** nodes 503, so failover gains nothing.
- **WebSockets:**
  - **[V]** With `ENABLE_WEBSOCKET_SUPPORT=true` (default) the server is websocket-only (`socket/main.py:126-127`), and round-robin without stickiness works (vendor doc).
  - Stickiness is required only if websockets are disabled.
  - haproxy needs `timeout tunnel` (for example 1h) for long chat streams and websocket upgrade passthrough.
  - **[U]** `CORS_ALLOW_ORIGIN` must list both public hostnames, or the websocket returns 403 (vendor multi-replica doc).

## 6. Known GitHub issues / reports (v0.10 to v0.13)

- **[U]** Discussion #21388 (Feb 2026, 0.8.0): concurrent migration on multiple workers broke startup. The maintainer prescribed a manual migration fix.
- **[U]** r0mdau/owuilite PR #13: 2-of-2 reproduction of the startup race (`UniqueViolation` / `ProgrammingError`) with v0.13.0 on a shared Postgres. Fix: serialise startup so the second instance waits for the first to be healthy.
- **[U]** Issue #26425 (v0.10.1): repeating socket.io "Cannot receive from redis" errors, and config reverting with `ENABLE_PERSISTENT_CONFIG=False`.
- **[U]** Discussion #15299: with multiple replicas, settings were saved only in Redis and lost (pre-0.9 config model; likely obsolete with the per-key table).
- **[U]** Discussions #5109 and #9032: replicas out of sync when only `WEBSOCKET_REDIS_URL` was set. Fix: set `REDIS_URL`.
- **[U]** Discussion #15834: Redis **Cluster** CROSSSLOT errors. Not relevant to us (single Redis).
- I found no v0.13-specific issue on pgvector with multiple replicas, or on stale embedding settings across replicas. The latter is my source finding in section 2, not a filed issue.
- **Every workaround above is config-only**: env vars, startup ordering, restarting both instances. None needs a patch.

---

## Conclusion

### Required env (identical on owui-a and owui-b unless noted)

```
DATABASE_URL=postgresql://<user>@owui-db:5432/<db>     # password from Vault, never inline in docs
ENABLE_DB_MIGRATIONS=true   (owui-a)  /  false (owui-b)
VECTOR_DB=pgvector
# PGVECTOR_DB_URL unset -> uses DATABASE_URL
PGVECTOR_CREATE_EXTENSION=false          # extension pre-created by DBA on owui-db
PGVECTOR_INITIALIZE_MAX_VECTOR_LENGTH=<real embedding dim>
REDIS_URL=redis://owui-db:6379/0         # auth via Vault
WEBSOCKET_MANAGER=redis
# WEBSOCKET_REDIS_URL unset (inherits REDIS_URL); WEBSOCKET_REDIS_ROOM_CHANNELS same on both (default true)
WEBUI_SECRET_KEY=<SAME value as today's instance>   # from Vault
STORAGE_PROVIDER=s3
S3_ENDPOINT_URL=http(s)://owui-db:9000  S3_BUCKET_NAME=...  S3_ACCESS_KEY_ID/S3_SECRET_ACCESS_KEY (Vault)  S3_ADDRESSING_STYLE=path  S3_REGION_NAME=us-east-1
UVICORN_WORKERS=1
ENABLE_PERSISTENT_CONFIG=true            # default; must NOT be false
CORS_ALLOW_ORIGIN=https://chat.int.example.internal;https://chat.example.com
WEBUI_URL=<public URL>                   # same on both
RAG_EMBEDDING_ENGINE=ollama (recommended) + RAG_OLLAMA_BASE_URL -> ollama-1   # or keep local ST and pre-seed cache on both
OAUTH_*/OPENID_*/LDAP_* env: identical on both (oauth.* is env-authoritative while ENABLE_OAUTH_PERSISTENT_CONFIG=false)
DATABASE_POOL_SIZE / DATABASE_POOL_MAX_OVERFLOW: sized so 2 x (size+overflow) + pgvector pool < Postgres max_connections
optional: MFA_ENCRYPTION_KEY / OAUTH_SESSION_TOKEN_ENCRYPTION_KEY only if already set today (must match)
```

### Things to verify in test
1. Cold first boot: start A alone until `/ready` is 200, then B. Confirm `alembic_version` = head and no IntegrityError in B's log.
2. Simulated upgrade: B down, A on the new tag, then B. Measure the outage window.
3. A deliberate concurrent start of A and B on a scratch database, to see the failure mode (expected: one crashes; Docker restart recovers?).
4. Admin setting changed on A (for example the default model, or a connection URL): visible on B on the next request with no restart.
5. Embedding or reranker change on A: confirm B is stale until restart. Then document "restart both" in the runbook.
6. Chat streaming with the LB pinned to A while the socket is on B, and the reverse. Also test Stop/cancel across instances and reconnect/resume mid-stream.
7. Upload on A, then open and RAG-query it on B. Check the migrated old uploads resolve from MinIO.
8. Logout or password change on A, then the old token is rejected on B. Redis down: confirm the fail-open behaviour is understood.
9. haproxy `/ready` checks: kill A's container and confirm the drain; stop Postgres and confirm both report 503.
10. Every existing tool and function loads on B without pip, so nothing gets auto-deactivated.
11. MCP / tool servers on ollama-1 reachable from both new VMs (firewall/ufw).
12. A `/cache/...` URL (TTS, image) created on A and fetched through the VIP.

### Risks (ranked)
1. **Upgrade and migration race.** There is no lock in vendor code. A wrong `ENABLE_DB_MIGRATIONS` setting or a parallel start can corrupt or half-migrate the schema. Upgrades need a serialized, short full-outage procedure plus a pg_dump first. Rolling or mixed-version operation is unsupported.
2. **Wrong or new `WEBUI_SECRET_KEY`.** All sessions are lost, and MFA, valve and OAuth encrypted data cannot be decrypted. The current key's source must be found and carried over.
3. **Data migration from today's SQLite + Chroma + local uploads.** Vendor tooling does not migrate SQLite to Postgres or Chroma to pgvector. Every document must be re-indexed, and uploads must be copied into MinIO with path checks. This is the largest work item and is out of this brief's scope.
4. **Settings held in `app.state` do not propagate**: embedding, reranker, MCP OAuth clients, OAuth env. Silent divergence between nodes; most dangerous for embeddings. Mitigation is to restart both after such changes.
5. **owui-db is a single point of failure** (Postgres, Redis and MinIO on one VM). The HA covers app nodes only. A Redis outage also degrades security silently (revocation fails open, rate limits become per-node).
6. **Shared `is_active` flip.** A function that fails to load on one node (pip, network) is deactivated for both.
7. **Startup-time concurrent writes** (`seed_defaults` / `rename_prefix` / pgvector DDL) on first boot or upgrade. Mitigated by start ordering.
8. **Postgres connection budget.** Two pools per app instance (main and pgvector) times 2 instances must stay under `max_connections`.
9. **Minor:** `/cache` URLs local to one node; `/ready` log noise; the CORS list must include both hostnames.

Sources: [vendor scaling doc](https://docs.openwebui.com/getting-started/advanced-topics/scaling) · [multi-replica troubleshooting](https://github.com/open-webui/docs/blob/main/docs/troubleshooting/multi-replica.mdx) · [enterprise deployment](https://github.com/open-webui/docs/blob/main/docs/enterprise/deployment/index.md) · [manual DB migration](https://github.com/open-webui/docs/blob/main/docs/troubleshooting/manual-database-migration.md) · [Discussion #21388](https://github.com/open-webui/open-webui/discussions/21388) · [owuilite PR #13](https://github.com/r0mdau/owuilite/pull/13) · [Issue #26425](https://github.com/open-webui/open-webui/issues/26425) · [Discussion #15299](https://github.com/open-webui/open-webui/discussions/15299) · [Discussion #5109](https://github.com/open-webui/open-webui/discussions/5109) · [Discussion #9032](https://github.com/open-webui/open-webui/discussions/9032) · [Discussion #15834](https://github.com/open-webui/open-webui/discussions/15834)
