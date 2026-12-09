# Open WebUI HA (OP #1055) — Acceptance & Failover Test Plan

**Seat:** Kimi (`t1t`)  
**Scope:** Pre-cutover baseline capture, post-migration verification, authentication, generation/tools/RAG/uploads, active failover drills, cross-instance state/WebSocket continuity, and rollback drill for `chat.int.example.internal` and `chat.example.com`.  
**Target Architecture:** `owui-a` + `owui-b` (Ubuntu 24.04, Docker Open WebUI `v0.13.4`, `nginx` + `haproxy` + `keepalived` VRRP VIP) backed by `owui-db` (Postgres 16 + `pgvector`, Redis 7, NFS export `/srv/owui-uploads` for uploads (D2 - no MinIO/S3)), with Ollama and all local MCP/OpenAPI/terminal sidecars remaining on `ollama-1` (`10.1.0.44`).

> **Fact vs. Guess / Target Labelling:**
> - **[VERIFIED LIVE 2026-11-23]:** Verified read-only against `ollama-1` (`10.1.0.44`) running Open WebUI `v0.13.4` (`webui.db` SQLite read-only URI + container code & MCP/OpenAPI reachability checks).
> - **[TARGET HA DESIGN]:** Planned HA target endpoints/components (`owui-a`, `owui-b`, `owui-db`, `<VIP>`) per `00-COMMON.md`.

---

## 1. Pre-Cutover Baseline Capture (Read-Only on `ollama-1`)

Run these commands **before** the maintenance window / cutover to freeze the exact reference state into `/tmp/owui-baseline-pre.json` on the operator workstation.

### 1.1 Live Verified Reference Snapshot `[VERIFIED LIVE 2026-11-23]`

| Metric / Object | Verified Count / Value (`ollama-1`) | API Endpoint (`v0.13.4`) | DB Table |
| :--- | :--- | :--- | :--- |
| **Open WebUI Version** | `0.13.4` | `GET /api/version` | `alembic_version` (`1` row) |
| **Health / Readiness** | `{"status": true}` | `GET /health`, `GET /ready`, `GET /health/db` | — |
| **Users** | `3` (`Lab Admin` [admin], `Open WebUI Admin` [admin], `LIRA Eval` [user]) | `GET /api/v1/users/all` | `user` (`3`), `auth` (`3`), `oauth_session` (`5`) |
| **Groups** | `1` (`0` members) | `GET /api/v1/groups/` | `group` (`1`), `group_member` (`0`) |
| **Chats / Messages** | `386` chats, `2108` messages, `73` chat_files, `1` folder, `69` tags | `GET /api/v1/chats/all/db` | `chat` (`386`), `chat_message` (`2108`), `chat_file` (`73`), `folder` (`1`), `tag` (`69`) |
| **Notes** | `25` notes (`0` pinned) | `GET /api/v1/notes/` | `note` (`25`), `pinned_note` (`0`) |
| **Config Keys** | `409` rows | `GET /api/v1/configs/export` | `config` (`409`) |
| **Models (DB rows)** | `300` total (`299` active, `1` deactivated: `nomic-embed-text:latest`) | `GET /api/v1/models/base` | `model` (`300`), `model_history` (`349`) |
| **Access Grants** | `298` total (`296` model grants to `user:*`, `1` knowledge grant, `1` tool grant) | — | `access_grant` (`298`) |
| **Models visible to Admin** | `299` active DB models (+ live backend tags merged via `get_all_models`) | `GET /api/models?refresh=true` (as `admin`) | `BYPASS_ADMIN_ACCESS_CONTROL=True` |
| **Models visible to Non-Admin** | `296` (`15` local + `281` frontier with `user:* read` grant) | `GET /api/models` (as `user` role, e.g., `lira-eval@int.example.internal`) | `access_grant` (`principal_type='user'`, `principal_id='*'`) |
| **Tool Servers** | `17` configured (`15` MCP, `2` OpenAPI — all `enable=True`) | `GET /api/v1/configs/tool_servers` | `config` (`key='tool_server.connections'`) |
| **Terminal Servers** | `2` configured (`ollama1-coding` `:8128`, `ollama1-antigravity` `:8129`) | `GET /api/v1/configs/terminal_servers` | `config` (`key='terminal_server.connections'`) |
| **Workspace Tools** | `2` (`graylog_jars`, `systems_admin_ssh`) | `GET /api/v1/tools/` | `tool` (`2`), `tool_history` (`8`) |
| **Functions (Filters)** | `2` (`cortex_frontier_guardrail`, `cortex_tool_rules` — both active & global) | `GET /api/v1/functions/` | `function` (`2`), `function_history` (`16`) |
| **Knowledge Bases** | `1` (`6ed4ec4e-749b-46c3-b84c-853fbcd88b6d` — *Open WebUI Operations Runbook*, `1` file) | `GET /api/v1/knowledge/` | `knowledge` (`1`), `knowledge_file` (`1`) |
| **Uploaded Files** | `78` files (`/app/backend/data/uploads/<id>_<filename>`) | `GET /api/v1/files/` | `file` (`78`) |

#### Model Visibility Reference `[VERIFIED LIVE 2026-11-23]`
- **Deactivated (`is_active=0`, hidden from BOTH Admin and Non-Admin):**
  - `nomic-embed-text:latest`
- **Admin-Only Active Models (`is_active=1`, NO `user:*` row in `access_grant` — 3 models):**
  - `arena-model` (*Arena Model*)
  - `hf.co/mlasli/Nemotron-3.5-Lightning-30B-A3B-Heretic-Uncensored-Q8_0-GGUF:latest` (on `.50.220`)
  - `nemotron-3.5-lightning-uncensored:30b-q8-luna` (on `.50.20` luna-gpu)
- **Non-Admin Visible Local Models (`is_active=1` + `user:* read` grant — 15 models):**
  - `deepseek-coder-v2:16b`, `devstral:latest`, `gemma4:e4b`, `gpt-oss:120b`, `llama3.2:3b`, `llama4:scout`, `mattcapalbo1432/qwen38-obliterated-cyber:latest`, `muse-glimmer:30b` *(note: OP #1028 open regarding glimmer grant)*, `nemotron-3.5-bolt:latest`, `nemotron-3.5-lightning:30b`, `qwen3-coder:30b`, `qwen3.8:latest`, `qwen3:4b-instruct`, `rinibr20/DeepSeek-V4-Pro-Qwen3.5-9B-UNCENSORED-heretic-GGUF:latest`, `tranhuythang9999/deepseek-v4-pro-9b-heretic:q6k`
- **Non-Admin Visible Frontier Models (`is_active=1` + `user:* read` grant — 281 models):**
  - `openai.*` (`119`), `nvidia.*` (`85`), `gemini.*` (`51`), `anthropic.*` (`14`), `xai.*` (`12`)
- **Live Ollama Backend Tags (`ollama.base_urls`):**
  - Index 0 (`http://127.0.0.1:11434` on `ollama-1`): `tranhuythang9999/deepseek-v4-pro-9b-heretic:q6k`, `gemma4:e4b`, `llama3.2:3b`
  - Index 1 (`http://10.1.2.220:11434` on `GB10-1`): `hf.co/mlasli/Nemotron-3.5-Lightning-30B-A3B-Heretic-Uncensored-Q8_0-GGUF:latest`, `nemotron-3.5-lightning:30b`, `muse-glimmer:30b`, `devstral:latest`
  - Index 2 (`http://10.1.2.221:11434` on `GB10-2`): `qwen3.8:latest`, `nemotron-3.5-bolt:latest`, `gpt-oss:120b`, `qwen3:4b-instruct`, `nomic-embed-text:latest`
  - Index 3 (`http://10.1.2.20:11434` on `luna-gpu`): `nemotron-3.5-lightning-uncensored:30b-q8-luna` *(Note: timed out during 2026-11-23 baseline check when luna-gpu is asleep/offline; verify Luna power state before testing Index 3)*.

#### Tool Server & Terminal Server Reachability Reference `[VERIFIED LIVE 2026-11-23]`

| Index | ID | Name | Type / Auth | Current URL (`ollama-1`) | Live Baseline Reachability (`2026-11-23`) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `TS[0]` | `gitlab` | GitLab | `mcp` / `bearer` | `https://git.int.example.internal/api/v4/mcp` | **OK** (`35` tools) |
| `TS[1]` | `sonarqube` | SonarQube | `mcp` / `bearer` | `https://sonar.int.example.internal/mcp-rw` | **OK** (`29` tools) |
| `TS[2]` | `graylog` | Graylog | `mcp` / `none` | `https://graylog.int.example.internal/api/mcp` | **OK** (`34` tools) |
| `TS[3]` | `openproject` | OpenProject | `mcp` / `bearer` | `https://openproject.int.example.internal/mcp` | **OK** (`23` tools) |
| `TS[4]` | `grafana` | Grafana | `mcp` / `bearer` | `https://graph.int.example.internal/mcp-rw` | **OK** (`89` tools) |
| `TS[5]` | `cloudflare_docs` | Cloudflare Docs | `mcp` / `none` | `https://docs.mcp.cloudflare.com/mcp` | **OK** (`2` tools) |
| `TS[6]` | `cloudflare` | Cloudflare API | `mcp` / `bearer` | `https://mcp.cloudflare.com/mcp` | **OK** (`5` tools) |
| `TS[7]` | `burp` | Burp Suite | `openapi` / `bearer` | `http://127.0.0.1:8790` (`openapi.json`) | **OK** (`HTTP 200`, `27` paths) |
| `TS[8]` | `home-assistant` | Home Assistant | `mcp` / `bearer` | `http://10.1.2.202:8123/api/mcp` | **OK** (`31` tools) |
| `TS[9]` | `bolt` | Bolt | `mcp` / `bearer` | `https://bolt-demo.influencedigital.com/api/mcp` | **FAIL** (`HTTP 401 Unauthorized` — external demo server) |
| `TS[10]` | `cortex-1` | Cortex-1 | `mcp` / `bearer` | `https://cortex-1.int.example.internal/mcp` | **OK** (`43` tools) |
| `TS[11]` | `jarvis-mcp` | Jarvis MCP | `mcp` / `bearer` | `https://cortex-1.int.example.internal/jarvis/mcp` | **OK** (`12` tools) |
| `TS[12]` | `wazuh` | Wazuh | `openapi` / `bearer` | `http://127.0.0.1:8765` (`openapi.json`) | **OK** (`HTTP 200`, `14` paths) |
| `TS[13]` | `ghidra` | Ghidra | `mcp` / `bearer` | `http://localhost:1351/mcp` | **OK** (`42` tools) |
| `TS[14]` | `jadx` | JADX | `mcp` / `bearer` | `http://localhost:8650/mcp` | **OK** (`32` tools) |
| `TS[15]` | `higgsfield` | Higgsfield | `mcp` / `oauth_2.1` | `https://mcp.higgsfield.ai/mcp` | **OAuth 2.1** (user-interactive session auth) |
| `TS[16]` | `veeam-bunker` | Veeam Bunker | `mcp` / `bearer` | `http://127.0.0.1:8794/mcp` | **OK** (`49` tools) |
| `TERM[0]` | `ollama1-coding` | Coding Workspace | `terminal` / `bearer` | `http://127.0.0.1:8128` (`/openapi.json`) | **OK** (`openwebui-coding-terminal`) |
| `TERM[1]` | `ollama1-antigravity` | Antigravity Workspace | `terminal` / `bearer` | `http://127.0.0.1:8129` (`/openapi.json`) | **OK** (`openwebui-antigravity`) |

---

### 1.2 Baseline Capture Steps & Commands

- [ ] **Step 1.2.1 — Capture API Baseline (Version, Health, Admin & Non-Admin Model Views, Counts, Tool Servers):**
   obtain an admin session token via `POST /api/v1/auths/signin` (using break-glass admin `openwebui-admin@int.example.internal` from Vault `creds/apps/openwebui/devnet` — never echo the password) and query the `v0.13.4` endpoints:
  ```bash
  # Run on ollama-1 (or via SSH stdin) against https://chat.int.example.internal
  BASE_URL="https://chat.int.example.internal"
  # Authenticate break-glass admin in memory (read password from Vault creds/apps/openwebui/devnet)
  ADMIN_TOKEN=$(curl -sk -X POST "$BASE_URL/api/v1/auths/signin" \
    -H "Content-Type: application/json" \
    -d "{\"email\":\"openwebui-admin@int.example.internal\",\"password\":\"$OWUI_ADMIN_PW\"}" | jq -r '.token')

  curl -sk "$BASE_URL/api/version" | jq .
  curl -sk "$BASE_URL/health" | jq .
  curl -sk "$BASE_URL/ready" | jq .
  curl -sk "$BASE_URL/health/db" | jq .

  # Capture Admin API counts & lists (never print secret keys)
  curl -sk -H "Authorization: Bearer $ADMIN_TOKEN" "$BASE_URL/api/v1/users/all" | jq '{count: (.users|length), emails: [.users[].email]}'
  curl -sk -H "Authorization: Bearer $ADMIN_TOKEN" "$BASE_URL/api/models?refresh=true" | jq '{admin_visible_models: (.data|length), ids: ([.data[].id]|sort)}'
  curl -sk -H "Authorization: Bearer $ADMIN_TOKEN" "$BASE_URL/api/v1/models/base" | jq '{db_model_rows: length, active: ([.[]|select(.is_active==true)]|length), inactive: [.[ ]|select(.is_active==false)|.id]}'
  curl -sk -H "Authorization: Bearer $ADMIN_TOKEN" "$BASE_URL/api/v1/configs/tool_servers" | jq '[.TOOL_SERVER_CONNECTIONS[] | {id: .info.id, name: .info.name, url: .url, type: .type, auth_type: .auth_type, enable: .config.enable}]'
  curl -sk -H "Authorization: Bearer $ADMIN_TOKEN" "$BASE_URL/api/v1/configs/terminal_servers" | jq '[.TERMINAL_SERVER_CONNECTIONS[] | {id: .id, name: .name, url: .url, auth_type: .auth_type, enabled: .enabled}]'
  curl -sk -H "Authorization: Bearer $ADMIN_TOKEN" "$BASE_URL/api/v1/functions/" | jq '[.[] | {id: .id, name: .name, type: .type, is_active: .is_active, is_global: .is_global}]'
  curl -sk -H "Authorization: Bearer $ADMIN_TOKEN" "$BASE_URL/api/v1/tools/" | jq '[.[] | {id: .id, name: .name}]'
  curl -sk -H "Authorization: Bearer $ADMIN_TOKEN" "$BASE_URL/api/v1/knowledge/" | jq '[.[] | {id: .id, name: .name}]'
  curl -sk -H "Authorization: Bearer $ADMIN_TOKEN" "$BASE_URL/api/v1/files/" | jq 'length'
  ```

- [ ] **Step 1.2.2 — Capture Read-Only DB & Reachability Snapshot (`pre-cutover.json`):**
  Run inside the `open-webui` container (using read-only SQLite URI `file:/app/backend/data/webui.db?mode=ro` per Hard Rule #2):
  ```powershell
  $py = @'
  import asyncio, sqlite3, json, urllib.request
  from open_webui.utils.mcp.client import MCPClient

  con = sqlite3.connect("file:/app/backend/data/webui.db?mode=ro", uri=True)
  cur = con.cursor()
  tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
  counts = {t: cur.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in sorted(tables)}

  admin_models = sorted([r[0] for r in cur.execute("SELECT id FROM model WHERE is_active=1").fetchall()])
  inactive_models = sorted([r[0] for r in cur.execute("SELECT id FROM model WHERE is_active=0").fetchall()])
  non_admin_models = sorted([r[0] for r in cur.execute(
      "SELECT m.id FROM model m JOIN access_grant a ON a.resource_id=m.id "
      "WHERE m.is_active=1 AND a.resource_type='model' AND a.principal_type='user' AND a.principal_id='*' AND a.permission='read'"
  ).fetchall()])
  admin_only_models = sorted(list(set(admin_models) - set(non_admin_models)))

  ts = json.loads(cur.execute("SELECT value FROM config WHERE key='tool_server.connections'").fetchone()[0])
  tms = json.loads(cur.execute("SELECT value FROM config WHERE key='terminal_server.connections'").fetchone()[0])
  ollama_urls = json.loads(cur.execute("SELECT value FROM config WHERE key='ollama.base_urls'").fetchone()[0])

  async def probe_tools():
      results = []
      for c in ts:
          info = c.get("info", {})
          cid, name, url, t, auth = info.get("id"), info.get("name"), c.get("url",""), c.get("type","openapi"), c.get("auth_type","none")
          key, path = c.get("key",""), c.get("path","")
          headers = dict(c.get("headers") or {}) if isinstance(c.get("headers"), dict) else {}
          if auth == "bearer" and key:
              headers["Authorization"] = f"Bearer {key}"
          status_str = "UNKNOWN"
          if t == "mcp":
              if auth in ("oauth_2.1", "oauth_2.1_static"):
                  status_str = "OAUTH_2.1_INTERACTIVE"
              else:
                  client = MCPClient()
                  try:
                      await asyncio.wait_for(client.connect(url, headers=headers or None), timeout=6)
                      specs = await asyncio.wait_for(client.list_tool_specs(), timeout=6)
                      await client.disconnect()
                      status_str = f"OK:{len(specs or [])}_tools"
                  except Exception as e:
                      try: await client.disconnect()
                      except Exception: pass
                      status_str = f"FAIL:{type(e).__name__}"
          else:
              full_url = url.rstrip("/") + "/" + (path.lstrip("/") if path else "openapi.json")
              try:
                  with urllib.request.urlopen(urllib.request.Request(full_url, headers=headers), timeout=5) as r:
                      d = json.loads(r.read().decode())
                      status_str = f"OK:HTTP_{r.status}:{len(d.get('paths',{}))}_paths"
              except Exception as e:
                  status_str = f"FAIL:{type(e).__name__}"
          results.append({"id": cid, "name": name, "type": t, "auth_type": auth, "url": url, "status": status_str})
      return results

  out = {
      "table_counts": counts,
      "models": {
          "active_count": len(admin_models),
          "inactive": inactive_models,
          "non_admin_count": len(non_admin_models),
          "admin_only": admin_only_models,
          "non_admin_ids": non_admin_models,
      },
      "ollama_base_urls": ollama_urls,
      "tool_servers": asyncio.run(probe_tools()),
      "terminal_servers": [{"id": x.get("id"), "name": x.get("name"), "url": x.get("url"), "enabled": x.get("enabled")} for x in tms],
      "functions": cur.execute("SELECT id, name, type, is_active, is_global FROM function ORDER BY id").fetchall(),
      "tools": cur.execute("SELECT id, name FROM tool ORDER BY id").fetchall(),
      "knowledge": cur.execute("SELECT id, name FROM knowledge ORDER BY id").fetchall(),
      "users": cur.execute("SELECT id, email, role FROM user ORDER BY email").fetchall(),
  }
  print(json.dumps(out, indent=2))
  '@
  $py | ssh -i ~/.ssh/claude_admin claude_admin@10.1.0.44 "sudo -n docker exec -i open-webui python3 -" > C:\Users\labadmin\Scripts\owui-ha\scratch\t1t\baseline-pre.json
  ```
- [ ] **Pass Criteria (Section 1):** `baseline-pre.json` is saved cleanly with exit code 0, zero secrets written, all 15 non-demo/non-OAuth2 tool servers report `OK`, and table counts match Section 1.1 (+ any chats created between 2026-11-23 and cutover freeze).

---

## 2. Post-Migration Baseline Capture & Diff (`owui-a` / `owui-b` / `owui-db`)

Run immediately after data migration to Postgres 16 (`owui-db`) and container startup on `owui-a` and `owui-b`, **before** announcing cutover complete.

- [ ] **Step 2.1 — Run Post-Migration Snapshot against `owui-a` (using SQLAlchemy session inside container):**
  ```powershell
  $pyPost = @'
  import asyncio, json, urllib.request
  from sqlalchemy import text
  from open_webui.internal.db import get_db_context
  from open_webui.utils.mcp.client import MCPClient

  with get_db_context() as db:
      tables = [r[0] for r in db.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'")).fetchall()]
      counts = {t: db.execute(text(f'SELECT count(*) FROM "{t}"')).scalar() for t in sorted(tables)}
      admin_models = sorted([r[0] for r in db.execute(text("SELECT id FROM model WHERE is_active=true")).fetchall()])
      inactive_models = sorted([r[0] for r in db.execute(text("SELECT id FROM model WHERE is_active=false")).fetchall()])
      non_admin_models = sorted([r[0] for r in db.execute(text(
          "SELECT m.id FROM model m JOIN access_grant a ON a.resource_id=m.id "
          "WHERE m.is_active=true AND a.resource_type='model' AND a.principal_type='user' AND a.principal_id='*' AND a.permission='read'"
      )).fetchall()])
      admin_only_models = sorted(list(set(admin_models) - set(non_admin_models)))
      raw_ts = db.execute(text("SELECT value FROM config WHERE key='tool_server.connections'")).scalar()
      ts = json.loads(raw_ts) if isinstance(raw_ts, str) else raw_ts
      raw_tms = db.execute(text("SELECT value FROM config WHERE key='terminal_server.connections'")).scalar()
      tms = json.loads(raw_tms) if isinstance(raw_tms, str) else raw_tms
      raw_ollama = db.execute(text("SELECT value FROM config WHERE key='ollama.base_urls'")).scalar()
      ollama_urls = json.loads(raw_ollama) if isinstance(raw_ollama, str) else raw_ollama
      functions = [list(r) for r in db.execute(text("SELECT id, name, type, is_active, is_global FROM function ORDER BY id")).fetchall()]
      tools = [list(r) for r in db.execute(text("SELECT id, name FROM tool ORDER BY id")).fetchall()]
      knowledge = [list(r) for r in db.execute(text("SELECT id, name FROM knowledge ORDER BY id")).fetchall()]
      users = [list(r) for r in db.execute(text("SELECT id, email, role FROM \"user\" ORDER BY email")).fetchall()]

  async def probe_tools():
      results = []
      for c in ts:
          info = c.get("info", {})
          cid, name, url, t, auth = info.get("id"), info.get("name"), c.get("url",""), c.get("type","openapi"), c.get("auth_type","none")
          key, path = c.get("key",""), c.get("path","")
          headers = dict(c.get("headers") or {}) if isinstance(c.get("headers"), dict) else {}
          if auth == "bearer" and key:
              headers["Authorization"] = f"Bearer {key}"
          status_str = "UNKNOWN"
          if t == "mcp":
              if auth in ("oauth_2.1", "oauth_2.1_static"):
                  status_str = "OAUTH_2.1_INTERACTIVE"
              else:
                  client = MCPClient()
                  try:
                      await asyncio.wait_for(client.connect(url, headers=headers or None), timeout=6)
                      specs = await asyncio.wait_for(client.list_tool_specs(), timeout=6)
                      await client.disconnect()
                      status_str = f"OK:{len(specs or [])}_tools"
                  except Exception as e:
                      try: await client.disconnect()
                      except Exception: pass
                      status_str = f"FAIL:{type(e).__name__}"
          else:
              full_url = url.rstrip("/") + "/" + (path.lstrip("/") if path else "openapi.json")
              try:
                  with urllib.request.urlopen(urllib.request.Request(full_url, headers=headers), timeout=5) as r:
                      d = json.loads(r.read().decode())
                      status_str = f"OK:HTTP_{r.status}:{len(d.get('paths',{}))}_paths"
              except Exception as e:
                  status_str = f"FAIL:{type(e).__name__}"
          results.append({"id": cid, "name": name, "type": t, "auth_type": auth, "url": url, "status": status_str})
      return results

  out = {
      "table_counts": counts,
      "models": {
          "active_count": len(admin_models),
          "inactive": inactive_models,
          "non_admin_count": len(non_admin_models),
          "admin_only": admin_only_models,
          "non_admin_ids": non_admin_models,
      },
      "ollama_base_urls": ollama_urls,
      "tool_servers": asyncio.run(probe_tools()),
      "terminal_servers": [{"id": x.get("id"), "name": x.get("name"), "url": x.get("url"), "enabled": x.get("enabled")} for x in tms],
      "functions": functions,
      "tools": tools,
      "knowledge": knowledge,
      "users": users,
  }
  print(json.dumps(out, indent=2))
  '@
  $pyPost | ssh -i ~/.ssh/claude_admin claude_admin@<OWUI_A_IP> "sudo -n docker exec -i open-webui python3 -" > C:\Users\labadmin\Scripts\owui-ha\scratch\t1t\baseline-post.json
  ```

- [ ] **Step 2.2 — Diff `baseline-pre.json` vs `baseline-post.json`:**
  ```powershell
  python -c "
  import json, difflib
  pre = open(r'C:\Users\labadmin\Scripts\owui-ha\scratch\t1t\baseline-pre.json').readlines()
  post = open(r'C:\Users\labadmin\Scripts\owui-ha\scratch\t1t\baseline-post.json').readlines()
  print(''.join(difflib.unified_diff(pre, post, fromfile='pre', tofile='post')))
  "
  ```
- [ ] **Pass Criteria (Section 2):**
  The diff between `baseline-pre.json` and `baseline-post.json` MUST be empty **except** for these explicitly documented items:
  1. `ollama.base_urls[0]`: `http://127.0.0.1:11434` $\rightarrow$ `http://10.1.0.44:11434`
  2. `tool_server.connections` URLs for the 5 local sidecars on `ollama-1` (`burp` `:8790`, `wazuh` `:8765`, `ghidra` `:1351`, `jadx` `:8650`, `veeam-bunker` `:8794`): `127.0.0.1` / `localhost` $\rightarrow$ `10.1.0.44`
  3. `terminal_server.connections` URLs (`ollama1-coding` `:8128`, `ollama1-antigravity` `:8129`): `127.0.0.1` $\rightarrow$ `10.1.0.44`
  4. `pgvector` tables created by Open WebUI/pgvector in Postgres (`collections` / vector storage tables if inside the same public schema) and `config_old` (empty legacy SQLite table if omitted).
  5. Every single row count for `user` (`3`), `auth` (`3`), `chat` (`386+`), `chat_message` (`2108+`), `chat_file` (`73+`), `file` (`78+`), `model` (`300`), `access_grant` (`298`), `function` (`2`), `tool` (`2`), `knowledge` (`1`), `knowledge_file` (`1`), `note` (`25`), `folder` (`1`), and `tag` (`69`) **must match 100%**.

---

## 3. Sign-In & Authentication Tests

Verify all three authentication mechanisms and access controls against the new HA VIP.

- [ ] **3.1 — Keycloak OIDC on Internal URL (`https://chat.int.example.internal`):**
  - **Steps:**
    1. Open a fresh private browser window to `https://chat.int.example.internal`.
    2. Click **Continue with Keycloak** (`GET /oauth/oidc/login` $\rightarrow$ redirects to Keycloak realm `devnet`, client `openwebui-devnet` with S256 PKCE).
    3. Sign in as `labadmin`.
  - **Pass Criteria:**
    - Callback to `https://chat.int.example.internal/oauth/oidc/callback` succeeds with HTTP 302/200.
    - Lands on existing user profile `<OWUI_OIDC_APP_ID>` (`labadmin@int.example.internal`, role `admin`) with all 386+ historical chats intact (no duplicate user account created).
    - Non-member of `OpenWebUI-Users` (e.g., `codex_admin`) is denied at Keycloak before app callback (HTTP 401/403).

- [ ] **3.2 — Keycloak OIDC on External Cloudflare Tunnel URL (`https://chat.example.com`):**
  - **Steps:**
    1. Open a fresh private browser window to `https://chat.example.com`.
    2. Complete Cloudflare Access gate (if applicable) and click **Continue with Keycloak**.
    3. Verify redirect URI uses `https://chat.example.com/oauth/oidc/callback` (or configured `WEBUI_URL`).
  - **Pass Criteria:**
    - OAuth state/PKCE cookie is preserved across the VIP/load balancer (`WEBUI_SECRET_KEY` and `oauth_session` / Redis state shared across `owui-a` and `owui-b`).
    - Sign-in lands on the same `labadmin@int.example.internal` account.

- [ ] **3.3 — AD LDAPS Fallback (`POST /api/v1/auths/ldap`):**
  - **Steps:**
    Run a non-destructive LDAP login test (or use the UI LDAP form) for an `OpenWebUI-Users` member and a non-member:
    ```bash
    # Verify LDAPS reachability & CA trust from BOTH owui-a and owui-b containers to dc1.int.example.internal:636
    ssh -n -i ~/.ssh/claude_admin claude_admin@<OWUI_A_IP> 'sudo -n docker exec open-webui python3 -c "import ssl, socket; ctx=ssl.create_default_context(cafile=\"/etc/open-webui/int-EXAMPLE-CA.crt\"); s=ctx.wrap_socket(socket.socket(), server_hostname=\"dc1.int.example.internal\"); s.connect((\"dc1.int.example.internal\", 636)); print(\"OWUI-A LDAPS OK:\", s.version())"'
    ssh -n -i ~/.ssh/claude_admin claude_admin@<OWUI_B_IP> 'sudo -n docker exec open-webui python3 -c "import ssl, socket; ctx=ssl.create_default_context(cafile=\"/etc/open-webui/int-EXAMPLE-CA.crt\"); s=ctx.wrap_socket(socket.socket(), server_hostname=\"dc1.int.example.internal\"); s.connect((\"dc1.int.example.internal\", 636)); print(\"OWUI-B LDAPS OK:\", s.version())"'
    ```
    Then test sign-in via the UI ("Sign in with LDAP") using `labadmin` (sAMAccountName).
  - **Pass Criteria:**
    - Both `owui-a` and `owui-b` have `/etc/open-webui/int-EXAMPLE-CA.crt` (and `/etc/open-webui/oidc-ca-bundle.crt`) mounted and verify `dc1.int.example.internal:636` with TLSv1.2/1.3.
    - LDAP sign-in succeeds for `OpenWebUI-Users` member (`labadmin`) and rejects non-members.

- [ ] **3.4 — Break-Glass Local Admin (`POST /api/v1/auths/signin`):**
  - **Steps:**
    ```bash
    curl -sk -X POST "https://chat.int.example.internal/api/v1/auths/signin" \
      -H "Content-Type: application/json" \
      -d "{\"email\":\"openwebui-admin@int.example.internal\",\"password\":\"$OWUI_ADMIN_PW\"}" | jq '{id, email, role, has_token: (.token != null)}'
    ```
  - **Pass Criteria:** Returns HTTP 200 with `id: "c6b3f143-0183-45cb-934f-4ae3814a0bdc"`, `role: "admin"`, and a valid JWT `token`.

---

## 4. Functional Tests: Chat Generation, MCP Tool Servers, RAG & NFS Uploads

### 4.1 Streaming Chat Generation Across All 4 Ollama Backends

> **Safety Note:** Do NOT test `.50.220` with `llama4:scout` (evicts production CORTEX model) or `muse-glimmer:30b` (standing DO-NOT-USE rule). Use the designated safe models below.

- [ ] **Backend 0 — `ollama-1` (`10.1.0.44:11434`) using `llama3.2:3b`:**
  ```bash
  curl -sk -N -X POST "https://chat.int.example.internal/api/chat/completions" \
    -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
    -d '{"model":"llama3.2:3b","stream":true,"messages":[{"role":"user","content":"Reply with the single word PONG-OLLAMA1."}]}' | head -n 15
  ```
  - **Pass Criteria:** HTTP 200 `text/event-stream` chunks (`data: {"id":...}`) stream immediately and output `PONG-OLLAMA1`.

- [ ] **Backend 1 — `GB10-1` (`10.1.2.220:11434`) using `nemotron-3.5-lightning:30b`:**
  ```bash
  curl -sk -N -X POST "https://chat.int.example.internal/api/chat/completions" \
    -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
    -d '{"model":"nemotron-3.5-lightning:30b","stream":true,"messages":[{"role":"user","content":"Reply with the single word PONG-220."}]}' | head -n 15
  ```
  - **Pass Criteria:** HTTP 200 SSE stream returns `PONG-220` without evicting `nemotron-3.5-lightning:30b`.

- [ ] **Backend 2 — `GB10-2` (`10.1.2.221:11434`) using `qwen3:4b-instruct`:**
  ```bash
  curl -sk -N -X POST "https://chat.int.example.internal/api/chat/completions" \
    -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
    -d '{"model":"qwen3:4b-instruct","stream":true,"messages":[{"role":"user","content":"Reply with the single word PONG-221."}]}' | head -n 15
  ```
  - **Pass Criteria:** HTTP 200 SSE stream returns `PONG-221`.

- [ ] **Backend 3 — `luna-gpu` (`10.1.2.20:11434`) using `nemotron-3.5-lightning-uncensored:30b-q8-luna`:**
  *(Prerequisite: confirm workstation `10.1.2.20` is powered on and listening on `:11434`)*
  ```bash
  curl -sk -N -X POST "https://chat.int.example.internal/api/chat/completions" \
    -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
    -d '{"model":"nemotron-3.5-lightning-uncensored:30b-q8-luna","stream":true,"messages":[{"role":"user","content":"Reply with the single word PONG-LUNA."}]}' | head -n 15
  ```
  - **Pass Criteria:** HTTP 200 SSE stream returns `PONG-LUNA`.

### 4.2 Tool Call Through Each MCP / OpenAPI Tool Server on `ollama-1` (`10.1.0.44`)

When Open WebUI runs on `owui-a` and `owui-b`, all 5 local tool servers on `ollama-1` (`10.1.0.44`) plus the 2 terminal servers and `ops-broker` (`systems_admin_ssh`) are called over the network (`10.1.0.44`). Run this verification from **BOTH** `owui-a` and `owui-b`:

- [ ] **Step 4.2.1 — Execute Read-Only Tool Call on All 5 `ollama-1` Tool Servers (`ghidra`, `jadx`, `veeam-bunker`, `wazuh`, `burp`):**
  ```powershell
  $pyTools = @'
  import asyncio, json, urllib.request
  from sqlalchemy import text
  from open_webui.internal.db import get_db_context
  from open_webui.utils.mcp.client import MCPClient

  with get_db_context() as db:
      raw_ts = db.execute(text("SELECT value FROM config WHERE key='tool_server.connections'")).scalar()
      ts = {c.get("info",{}).get("id"): c for c in (json.loads(raw_ts) if isinstance(raw_ts, str) else raw_ts)}

  async def test_ollama1_sidecars():
      # 1. MCP servers on ollama-1 (.202.44): ghidra (:1351), jadx (:8650), veeam-bunker (:8794)
      for cid in ["ghidra", "jadx", "veeam-bunker"]:
          c = ts[cid]
          headers = {"Authorization": f"Bearer {c['key']}"} if c.get("auth_type") == "bearer" and c.get("key") else None
          client = MCPClient()
          await asyncio.wait_for(client.connect(c["url"], headers=headers), timeout=8)
          specs = await asyncio.wait_for(client.list_tool_specs(), timeout=8)
          first_tool = specs[0]["name"] if specs else None
          print(f"MCP {cid} ({c['url']}): connected, {len(specs)} tools, sample={first_tool}")
          await client.disconnect()

      # 2. OpenAPI servers on ollama-1 (.202.44): wazuh (:8765), burp (:8790)
      for cid, test_path in [("wazuh", "/openapi.json"), ("burp", "/openapi.json")]:
          c = ts[cid]
          headers = {"Authorization": f"Bearer {c['key']}"} if c.get("auth_type") == "bearer" and c.get("key") else {}
          req = urllib.request.Request(c["url"].rstrip("/") + test_path, headers=headers)
          with urllib.request.urlopen(req, timeout=6) as r:
              d = json.loads(r.read().decode())
              print(f"OPENAPI {cid} ({c['url']}): HTTP {r.status}, title={d.get('info',{}).get('title')}, paths={len(d.get('paths',{}))}")

  asyncio.run(test_ollama1_sidecars())
  '@
  $pyTools | ssh -i ~/.ssh/claude_admin claude_admin@<OWUI_A_IP> "sudo -n docker exec -i open-webui python3 -"
  $pyTools | ssh -i ~/.ssh/claude_admin claude_admin@<OWUI_B_IP> "sudo -n docker exec -i open-webui python3 -"
  ```
- [ ] **Step 4.2.2 — End-to-End Chat Tool Invocation via UI/API:**
  - In a chat with `qwen3-coder:30b` (or a frontier model), enable each `ollama-1` tool server and invoke a read-only tool:
    - [ ] **Wazuh (`server:wazuh`):** Ask *"Check Wazuh manager status / health"* $\rightarrow$ verifies OpenAPI call to `10.1.0.44:8765`.
    - [ ] **Veeam Bunker (`server:mcp:veeam-bunker`):** Ask *"List Veeam backup jobs summary"* $\rightarrow$ verifies MCP call to `10.1.0.44:8794/mcp`.
    - [ ] **Ghidra (`server:mcp:ghidra`):** Ask *"Check Ghidra project/binary status"* $\rightarrow$ verifies MCP call to `10.1.0.44:1351/mcp`.
    - [ ] **JADX (`server:mcp:jadx`):** Ask *"Check JADX loaded APK status"* $\rightarrow$ verifies MCP call to `10.1.0.44:8650/mcp`.
    - [ ] **Burp Suite (`server:burp`):** Ask *"List Burp proxy history summary"* $\rightarrow$ verifies OpenAPI call to `10.1.0.44:8790`.
    - [ ] **Terminal Servers (`ollama1-coding` `:8128`, `ollama1-antigravity` `:8129`):** Open Coding Workspace terminal in UI $\rightarrow$ verifies terminal connection to `10.1.0.44:8128` and `:8129`.
  - **Pass Criteria:** All 5 tool servers and 2 terminal servers respond with HTTP 200 and return valid tool outputs from both `owui-a` and `owui-b`.

- [ ] **Step 4.2.3 - Source-IP allowlists on REMOTE services (migration checklist item, found in rehearsal 2026-11-24):**
  Any remote service that allowlists the OLD Open WebUI host by IP must also allow the new nodes, or its tools 403 after cutover.
  Found and fixed in P4: Grafana `.202.80` `/opt/monitoring/nginx/conf.d/default.conf` and SonarQube `.202.76`
  `/etc/nginx/sites-available/sonarqube` - `location = /mcp` and `= /mcp-rw` allowed only `10.1.0.44`; added `.166` and `.167`.
  Check: run the in-container MCP `list_tools` for EVERY tool server from BOTH nodes (not just the .44 sidecars), sending each
  connection's custom `headers` too (Graylog and Grafana authenticate via custom headers, not `auth_type`). Also grep remote
  nginx/firewalls for the old IP: `grep -rn 10.1.0.44 /etc/nginx /opt/*/nginx*`.
  Note: `open_webui.internal.db.get_db_context` does not exist in v0.13.4 - use `get_async_db_context` in the 4.2.1 script.

### 4.3 RAG Knowledge Base Reindex (`pgvector`) & Retrieval Test

- [ ] **Step 4.3.1 — Trigger Knowledge Base Vector Reindex (`POST /api/v1/knowledge/reindex`):**
  ```bash
  curl -sk -X POST "https://chat.int.example.internal/api/v1/knowledge/reindex" \
    -H "Authorization: Bearer $ADMIN_TOKEN"
  ```
  - **Pass Criteria:** Returns `true` (HTTP 200). Logs show `Starting reindexing for 1 knowledge bases (1 files)` using `sentence-transformers/all-MiniLM-L6-v2` into `owui-db` Postgres `pgvector` for KB `6ed4ec4e-749b-46c3-b84c-853fbcd88b6d` (*Open WebUI Operations Runbook*, file `93bdd122-5a5d-4865-8979-33d05103b4ef`).

- [ ] **Step 4.3.2 — Query Knowledge Base (`POST /api/v1/retrieval/query/collection`) & Chat RAG:**
  ```bash
  curl -sk -X POST "https://chat.int.example.internal/api/v1/retrieval/query/collection" \
    -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
    -d '{"collection_names":["6ed4ec4e-749b-46c3-b84c-853fbcd88b6d"],"query":"Systems Admin SSH and JAR inventory","k":3}' | jq '{documents_found: (.documents[0]|length)}'
  ```
  - **Pass Criteria:** Returns `documents_found >= 1` with chunks from `open-webui-configuration-runbook.html`, and a chat referencing `#Open WebUI Operations Runbook` answers with inline citation `[1]`.

### 4.4 Cross-Instance File Upload & Retrieval (NFS share from `owui-db`, D2)

> Uploads are plain files on the NFS export `owui-db:/srv/owui-uploads`, mounted at `/srv/owui-uploads` on both nodes and bound to
> `/app/backend/data/uploads` (`STORAGE_PROVIDER=local`, no `S3_*` variables). There is no MinIO.

- [ ] **Step 4.4.1 — Upload a Test File Directly to `owui-a` and Retrieve Content from `owui-b`:**
  ```bash
  # 1. Create a unique test payload and upload directly via owui-a
  TEST_PAYLOAD="owui-ha-nfs-verification-$(date +%s)"
  echo "$TEST_PAYLOAD" > /tmp/owui-ha-test.txt

  FILE_ID=$(curl -sk --resolve "chat.int.example.internal:443:<OWUI_A_IP>" \
    -X POST "https://chat.int.example.internal/api/v1/files/" \
    -H "Authorization: Bearer $ADMIN_TOKEN" \
    -F "file=@/tmp/owui-ha-test.txt" | jq -r '.id')
  echo "Uploaded FILE_ID=$FILE_ID on owui-a"

  # 2. Retrieve the raw file content directly from owui-b
  RETRIEVED=$(curl -sk --resolve "chat.int.example.internal:443:<OWUI_B_IP>" \
    -H "Authorization: Bearer $ADMIN_TOKEN" \
    "https://chat.int.example.internal/api/v1/files/$FILE_ID/content")
  echo "Retrieved from owui-b: $RETRIEVED"

  # 3. Also verify a pre-existing historical file (e.g. 43c3d335-8ded-4202-a08e-2191ea62b97f jar.txt) from BOTH nodes
  curl -sk -o /dev/null -w "owui-a historical file HTTP: %{http_code}\n" --resolve "chat.int.example.internal:443:<OWUI_A_IP>" -H "Authorization: Bearer $ADMIN_TOKEN" "https://chat.int.example.internal/api/v1/files/43c3d335-8ded-4202-a08e-2191ea62b97f/content"
  curl -sk -o /dev/null -w "owui-b historical file HTTP: %{http_code}\n" --resolve "chat.int.example.internal:443:<OWUI_B_IP>" -H "Authorization: Bearer $ADMIN_TOKEN" "https://chat.int.example.internal/api/v1/files/43c3d335-8ded-4202-a08e-2191ea62b97f/content"

  # 3b. The bytes really are on the shared NFS export (same file visible on both nodes and on owui-db)
  for h in 10.1.0.166 10.1.0.167; do ssh -n -i ~/.ssh/claude_admin claude_admin@$h "findmnt -n -o SOURCE,FSTYPE /srv/owui-uploads; sudo -n ls -l /srv/owui-uploads/ | grep -c $FILE_ID"; done
  ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.168 "sudo -n ls -l /srv/owui-uploads/ | grep -c $FILE_ID"

  # 4. Clean up test file
  curl -sk -X DELETE "https://chat.int.example.internal/api/v1/files/$FILE_ID" -H "Authorization: Bearer $ADMIN_TOKEN"
  rm -f /tmp/owui-ha-test.txt
  ```
- [ ] **Pass Criteria:**
  - `RETRIEVED` from `owui-b` matches `$TEST_PAYLOAD` byte-for-byte.
  - Historical migrated file `43c3d335-8ded-4202-a08e-2191ea62b97f` returns `HTTP 200` from both `owui-a` and `owui-b`.
  - Step 3b: `findmnt` shows `<owui-db>:/srv/owui-uploads nfs4` on both nodes, and the new file is listed (count `1`) on owui-a, owui-b and owui-db.

---

## 5. High Availability Failover Drills

Keep a browser signed in to `https://chat.int.example.internal` as `labadmin@int.example.internal` throughout all three drills. **Do not sign in again manually.**

### 5.1 Drill A — Stop `open-webui` Container on Active Backend Node During Streaming Answer

- [ ] **Steps:**
  1. Identify which backend (`owui-a` or `owui-b`) is serving your active streaming request (or check `haproxy` stats).
  2. Start a long streaming generation in the browser (e.g., on `llama3.2:3b`: *"Count from 1 to 200 with a short sentence for each number"*).
  3. After ~20 lines have streamed, stop the `open-webui` container on that node:
     ```bash
     ssh -n -i ~/.ssh/claude_admin claude_admin@<ACTIVE_BACKEND_IP> "sudo -n systemctl stop open-webui"
     ```
  4. Record user experience and recovery time, then send a follow-up prompt in the **same chat tab**.
  5. Restart the container when finished:
     ```bash
     ssh -n -i ~/.ssh/claude_admin claude_admin@<ACTIVE_BACKEND_IP> "sudo -n systemctl start open-webui"
     ```
- [ ] **Expected Observation & Pass Criteria:**
  - **What the user sees:** The in-flight HTTP chunked stream either completes via Redis/Socket.IO pub/sub or pauses/truncates at the moment the container stops; Socket.IO client automatically reconnects to the surviving instance via `haproxy` within **2–5 seconds**.
  - **Session persistence:** User remains **signed in** (no redirect to `/auth` or Keycloak).
  - **Next prompt:** Clicking "Regenerate" or sending the next message in the same chat succeeds immediately on the surviving backend node (`HTTP 200`).
  - **Recorded Failover Time:** `______ seconds` (Target: `< 5 s` for HAProxy `/health` detection + Socket.IO reconnect).

### 5.2 Drill B — Stop `keepalived` / `nginx` on the VRRP VIP Holder (`owui-a`)

- [ ] **Steps:**
  1. Confirm `owui-a` holds `<VIP>` (`ip -4 addr show` on `owui-a`).
  2. Start a continuous health probe loop from the operator workstation to record exact VIP outage window:
     ```bash
     while true; do
       printf "%s -> %s\n" "$(date -u +%H:%M:%S.%3N)" "$(curl -sk -m 2 -o /dev/null -w '%{http_code}' https://chat.int.example.internal/health || echo 'ERR')"
       sleep 0.5
     done
     ```
  3. On `owui-a`, stop `nginx` (which triggers the `keepalived` track script to drop priority / transition VRRP MASTER to `owui-b`):
     ```bash
     ssh -n -i ~/.ssh/claude_admin claude_admin@<OWUI_A_IP> "sudo -n systemctl stop nginx"
     ```
  4. Verify `<VIP>` moves to `owui-b` (`ip -4 addr show` on `owui-b`), refresh / continue chatting in the signed-in browser tab on both `chat.int.example.internal` and `chat.example.com`.
  5. Restore `nginx` on `owui-a`:
     ```bash
     ssh -n -i ~/.ssh/claude_admin claude_admin@<OWUI_A_IP> "sudo -n systemctl start nginx"
     ```
- [ ] **Expected Observation & Pass Criteria:**
  - **What the user sees:** VRRP failover completes within **1–3 seconds** (1–3 missed `0.5s` probes at most); gratuitous ARP updates the switch/Cloudflare connector and browser WebSocket reconnects transparently.
  - **Session persistence:** User remains **signed in** on both `chat.int.example.internal` and `chat.example.com`.
  - **Recorded VIP Failover Time:** `______ seconds` (Target: `< 3 s`).

### 5.3 Drill C — Hard Power-Off of Active VM (`owui-a`)

- [ ] **Steps:**
  1. With `owui-a` active and holding `<VIP>`, start a streaming answer in the browser and keep the `0.5s` health probe loop running.
  2. Issue an immediate ungraceful power-off (or guest halt / vCenter power-off) of `owui-a` (simulating ESXi host or VM crash).
  3. Observe VRRP VIP takeover on `owui-b` and HAProxy backend marking `owui-a:8080` DOWN.
  4. Send a new chat message, upload a file, and run an MCP tool call in the browser.
  5. Power `owui-a` back on and verify `open-webui`, `haproxy`, `nginx`, and `keepalived` auto-start cleanly and rejoin the pool without disrupting active sessions.
- [ ] **Expected Observation & Pass Criteria:**
  - **What the user sees:** Brief stream interruption (`3–4 seconds` while VRRP dead-timer expires and `owui-b` claims `<VIP>`), followed by automatic WebSocket reconnection.
  - **Session persistence:** User stays **signed in**; all chat history, file uploads (NFS share from `owui-db`), and tool calls (`ollama-1`) work normally on `owui-b` alone.
  - **Recorded Hard Power-Off Recovery Time:** `______ seconds` (Target: `< 5 s`).

---

## 6. Cross-Instance Continuity & Redis WebSocket Event Delivery (`owui-a` $\leftrightarrow$ `owui-b`)

Verify that Redis (`WEBSOCKET_MANAGER=redis`, `WEBSOCKET_REDIS_URL`) and Postgres on `owui-db` share all chat state and real-time Socket.IO events across instances.

- [ ] **Steps:**
  1. **Pin Browser/Client 1 to `owui-a`:**
     Add `<OWUI_A_IP> chat.int.example.internal` to `/etc/hosts` (or `C:\Windows\System32\drivers\etc\hosts`) on Client 1 (or use a browser launched with `--host-resolver-rules="MAP chat.int.example.internal <OWUI_A_IP>"`).
  2. **Pin Browser/Client 2 to `owui-b`:**
     Launch a second browser instance with `--host-resolver-rules="MAP chat.int.example.internal <OWUI_B_IP>"`, signed in as the **same user** (`labadmin@int.example.internal`).
  3. **Start Chat on `owui-a`:**
     In Browser 1 (`owui-a`), create a new chat and send prompt: *"Explain how VRRP works in 3 bullet points."*
  4. **Observe Real-Time WebSocket Events in Browser 2 (`owui-b`):**
     Watch Browser 2 (`owui-b`) with DevTools $\rightarrow$ Network $\rightarrow$ WS (`/ws/socket.io/?EIO=4&transport=websocket`) open on the same chat.
  5. **Continue Chat on `owui-b`:**
     Update Client 1's `/etc/hosts` to point `chat.int.example.internal` to `<OWUI_B_IP>` (without closing the tab or signing out) and send follow-up prompt: *"Now summarize those 3 bullet points in one sentence."*
  6. Remove the temporary `/etc/hosts` entry after testing.
- [ ] **Pass Criteria:**
  - Both `owui-a` and `owui-b` establish `transport=websocket` (`HTTP 101 Switching Protocols`) with zero 400/session-mismatch errors (proving Redis Socket.IO manager shares session IDs).
  - `chat-events` (streaming delta chunks, status updates, title generation completion) emitted by `owui-a` arrive live over the WebSocket connected to `owui-b` via Redis pub/sub (`AsyncRedisRoomChannelManager`).
  - Continuing the conversation on `owui-b` preserves full multi-turn context stored in `owui-db`.

---

## 7. Rollback Drill (`VIP` $
ightarrow$ `ollama-1` `10.1.0.44`): DNS ONLY

Because `ollama-1` (`10.1.0.44`) stays untouched during cutover (`open-webui.service`, `/var/lib/open-webui/webui.db`, and
BOTH vhosts `/etc/nginx/sites-enabled/chat` + `chat-public` with their certs stay intact on `.202.44`), rollback is **two DNS records**.

> **The Cloudflare tunnel is NEVER changed, at cutover or at rollback.** Its ingress for `chat.example.com` targets the
> **hostname** `https://chat.int.example.internal` (originServerName chat.int, caPool int-EXAMPLE-CA; remotely managed, version 51),
> so it follows the DC1 record. Do **not** edit the tunnel, the Cloudflare DNS CNAME, the Access app or WAF
> (source: `out/kimi-edge.md` sections 1 and 10).
> Data caveat: anything created on the new stack after cutover is not in `.44`'s SQLite (migration seat's scope).

- [ ] **Step 7.1 — Pre-Rollback Verification on `ollama-1` (`10.1.0.44`):**
  Confirm `open-webui` and `nginx` on `10.1.0.44` are running and healthy for BOTH names before switching traffic back:
  ```bash
  ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.44 "curl -sk -o /dev/null -w 'chat.int %{http_code}
' https://chat.int.example.internal/health --resolve chat.int.example.internal:443:127.0.0.1; curl -sk -o /dev/null -w 'chat.example.com %{http_code}
' https://chat.example.com/health --resolve chat.example.com:443:127.0.0.1"
  ```
- [ ] **Step 7.2 — Revert BOTH internal DNS records (same minute):**
  1. **DC1** (`10.1.0.5`), zone `int.example.internal`: A `chat` from `10.1.0.169` back to `10.1.0.44`.
  2. **UDM** static DNS record id `<CF_DNS_RECORD_ID>`: A `chat.example.com` from `10.1.0.169` back to `10.1.0.44` (TTL 0).
  3. `Clear-DnsServerCache` on DC1 and DC2 (they forward `example.com` to the UDM and cache the answer).
- [ ] **Step 7.3 — Rolling `cloudflared` restart (NOT a tunnel config change):**
  `sudo systemctl restart cloudflared` on tunnel1 `10.1.0.84`, wait for 4 healthy connections, then tunnel2 `10.1.0.85`.
  This only drops keep-alive/WebSocket origin connections still open to the VIP, so cloudflared re-resolves `chat.int` to `.44`.
- [ ] **Step 7.4 — Confirm Rollback Resolution & Functionality:**
  ```bash
  # 1. Verify BOTH records
  nslookup chat.int.example.internal 10.1.0.5          # -> 10.1.0.44
  nslookup chat.example.com 10.1.0.1              # -> 10.1.0.44 (UDM)
  ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.84 "getent hosts chat.int.example.internal"   # -> .44 (tunnel1's view)

  # 2. Verify internal, LAN-public and external health & version
  curl -sk https://chat.int.example.internal/api/version
  curl -sk https://chat.example.com/api/version        # from a LAN client = direct to .44 via the UDM record
  # from OUTSIDE the LAN (phone off Wi-Fi): https://chat.example.com = Cloudflare -> tunnel -> chat.int -> .44
  ```
- [ ] **Pass Criteria:**
  - `chat.int` resolves to `10.1.0.44` on DC1 and on tunnel1; `chat.example.com` resolves to `10.1.0.44` on the UDM.
  - `https://chat.int.example.internal/api/version` and `https://chat.example.com/api/version` (LAN and external) return `{"version":"0.13.4","deployment_id":""}` served from `ollama-1`: the `.44` nginx access log shows the request, owui-a/b logs do not.
  - Browser sign-in and a test chat on `llama3.2:3b` succeed on `ollama-1`.
  - Cloudflare tunnel config version is still **51** (unchanged): `journalctl -u cloudflared | grep 'Updated to new configuration' | tail -1` on tunnel1.

---

## Sign-Off Checklist Summary

| # | Gate | Status | Verified By / Timestamp |
| :--- | :--- | :--- | :--- |
| 1 | Pre-cutover baseline (`baseline-pre.json`) captured (`3` users, `386+` chats, `300` models, `296` non-admin grants, `17` tool servers) | `[ ]` | |
| 2 | Post-migration diff (`baseline-post.json`) empty except documented `.202.44` URLs & Postgres schema tables | `[ ]` | |
| 3 | Sign-in verified: Keycloak OIDC (`chat.int` & `chat.example.com`), AD LDAPS fallback, break-glass admin | `[ ]` | |
| 4 | Streaming chat verified on all 4 Ollama backends (`ollama-1`, `.220`, `.221`, `Luna`), all `.202.44` MCP/OpenAPI tool servers, RAG after `POST /api/v1/knowledge/reindex`, cross-node file upload/download | `[ ]` | |
| 5 | Failover Drills A (container stop), B (`keepalived`/`nginx` stop), and C (VM power-off) passed with user staying signed in | `[ ]` | |
| 6 | Cross-instance chat & Redis WebSocket streaming events verified between `owui-a` and `owui-b` | `[ ]` | |
| 7 | Rollback drill (DNS only: DC1 `chat.int` + UDM `chat.example.com` -> `.44`; tunnel unchanged at v51) verified | `[ ]` | |
