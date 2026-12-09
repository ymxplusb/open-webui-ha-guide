# OP #1055 Phase 4: migration REHEARSAL + test plan (seat t1y, session labadmin-6c)

2026-11-24 ~03:30-04:45 UTC. Brief `briefs/p4-kimi-rehearsal.md`. Production chat on ollama-1 (.44) served users throughout.
On .44 I ran only the in-container snapshot (01), the read-only upload stream, and read-only in-container Chroma listing/counts
(the last one is a deviation, later authorised by the coordinator for the chunk question).
No chat DNS, UDM, Cloudflare, old nginx, old open-webui or ops-broker changes.
**State at hand-off: both app nodes RUNNING** (open-webui active, unit still `disabled`), both haproxy backends UP (L7OK on `/ready`),
VIP .169 on owui-a (prio 150 / 100). James can try it via a hosts override: `10.1.0.169 chat.int.example.internal chat.example.com`.

## Verdict

**Rehearsal PASSED. One cutover blocker was found and FIXED** (the Grafana/SonarQube MCP allowlists named only .44).
The open items are outside this migration: .221 Ollama (external), Luna asleep, Bolt (fails in production too).
The interactive Keycloak/LDAP login as labadmin is left for his own hosts-override test.

## Wall-clock timings (for the cutover window)

| Step | Time | Notes |
|---|---|---|
| 01 in-container SQLite snapshot (.44) | **4 s** | 183,721,984 B, sha256 `3fbce047…` |
| transfer .44 -> owui-db (`scp -3` via workstation) | ~5 s | sha256 identical both ends |
| 02 reset rehearsal DB | ~2 s | |
| bootstrap schema (owui-a alone, start -> /health + stop) | **45 s + 5 s** | alembic to `9f6c2a8d1b43` = snapshot; first start also downloads the embedding model (HF) |
| 03 migrator dry run | ~4 s | 52 tables |
| 03 migrator apply (after fix F4) | **18 s** | 52/52 count+hash verified |
| upload copy (78 files, 16.5 MB) + chown + manifest | **3 s** + ~2 s | manifest `96452556…` identical |
| start owui-a -> /ready | **30 s** | |
| start owui-b -> /ready | **54 s** | first start downloads the embedding model into b's local cache |
| 05 stored-URL update (9 URLs + JADX key) | **0.6 s** | readback verified |
| 06 knowledge + metadata reindex | **5 s** | 58 chunks + `knowledge-bases` |
| standalone file reprocess (77 files) | **633 s** | CPU-bound on owui-a (~230 % of 4 vCPU). **Can run AFTER users are let in**, see "Cutover sizing" |

**Cutover sizing:** the critical path is snapshot, transfer, reset, bootstrap, migrate, files, start a, start b, URL update and KB reindex,
about **3 min** plus checks. File reprocess (~10.5 min) can run in the background after users are in. While it runs, attachments still download and preview
(they are plain files on NFS); only RAG retrieval over an *old* attachment returns nothing until that file's vectors are rebuilt.
Optional: split the 77 files across owui-a and owui-b to roughly halve it.

## Results per test

| # | Test | Result | Evidence |
|---|---|---|---|
| P | 00 preflight a / b | **PASS** (after fix F1) | "owui-a/-b NFS, app env, and compose preflight passed" |
| 1 | Baseline from .44 (API, read-only) | captured | `scratch/t1y/baseline-pre.json` (no secrets; key hashes only) |
| M | Migration | **PASS** | 52/52 `match=True`; dry-run vs apply planned hashes identical; user 3, chat 386, chat_message 2108, file 78, model 300, model_history 349, access_grant 298, config 409, note 25, tag 69, tool 2, function 2, knowledge 1, oauth_session 5 |
| F | Uploads + jar | **PASS** | upload manifest identical; 78 files visible on a and b via NFS (10055:10055); jar sha `9da2e703…` on a and b |
| 2 | Post-migration API diff (VIP vs .44) | **PASS** | ONLY intended diffs: 9 URLs -> `owui-sidecars…:8443/*`; JADX key empty (`e3b0…`) -> Vault (`dfa86fa3…`). Identical: version, health/ready/db, users, **316** admin-visible models, 300 rows (1 inactive), 386 chats, files, functions, 20 tools, knowledge, groups, 462 config-export keys, every tool key hash and `config.access_grants` |
| 3.1/3.2 | Keycloak OIDC chain (both names via VIP) | **PASS (non-interactive part)** | chat.int `/oauth/oidc/login` -> 302 to the public host (OP1041); public host -> 302 Keycloak `devnet`, `client_id=openwebui-devnet`, `redirect_uri=https://chat.example.com/oauth/oidc/callback`, `code_challenge_method=S256`; `owui-session` + `OWUISRV` cookies Secure/HttpOnly. **Interactive login as james = his hosts-override test** |
| 3.3 | LDAPS | **PASS (transport)** | both containers: dc1:636 TLSv1.3 verified with `/etc/open-webui/int-EXAMPLE-CA.crt`; Keycloak discovery 200 from both containers. A member LDAP login needs a real user password (not attempted: STIG lockout = 3) |
| 3.4 | Break-glass local admin | **PASS** | both names via VIP: HTTP 200, id `c6b3f143-0183-45cb-934f-4ae3814a0bdc`, role admin, token; wrong password -> 400 |
| 4.1 | Streaming chat, 4 Ollama backends | **2 PASS / 2 external** | ollama-1 `llama3.2:3b` via `:8443/ollama` PONG (15 s cold load); .220 `nemotron-3.5-lightning:30b` PONG (2.2 s); **.221 `qwen3:4b-instruct` 500 "Server disconnected", same from owui-a DIRECT to `10.1.2.221:11434` (empty reply after 40 s; nothing loaded) = .221 problem, not migration (coordinator flags to James)**; Luna "model not found" = asleep (same in prod) |
| 4.2 | Tool servers (in-container MCP/OpenAPI with real stored keys) | **PASS** (after fix F6) | from BOTH nodes: ghidra 42 tools, jadx 32, veeam 49, wazuh 14 paths, burp 27, kali 12, both terminals 200 = baseline. Remote: gitlab 35, openproject 23, graylog 34, cloudflare_docs 2, cloudflare 5, home-assistant 31, cortex-1 43, jarvis 12, **grafana 89 and sonarqube 29 after F6** (were 403); bolt fails (fails in production too) |
| 4.2 | systems_admin_ssh (ops-broker) | expected FAIL in rehearsal | relay not set up (moves at C3, Henry's v2 relay) |
| 4.2 | Frontier providers | PASS (no-cost check) | model list identical (316) proves each provider API is reachable with a valid key; no completion sent (cost rule) |
| 4.3 | RAG (KB + standalone file) | **PASS** | both nodes: KB query -> 3 chunks from `open-webui-configuration-runbook.html`; file collection query -> 2 |
| 4.4 | Cross-node upload over NFS | **PASS** | uploaded on owui-a -> read on owui-b byte-identical (sha `ab3b5d72…`); historical migrated file 200; listed on a, b and owui-db; delete via b removed it |
| V | Vector migration completeness | **PASS (+2 files)** | pgvector 17,706 chunks / 80 collections. All **76** file collections that exist on .44 Chroma have **identical** chunk counts; the +4,776 = **2 files that never had vectors on .44** (`46d5f151…`, `89c6f8a1…`, 2,388 each). Settings identical (config table hash-verified: chunk 1000/100, `all-MiniLM-L6-v2`, default splitter/extraction) |
| 5.A | Stop open-webui on the active backend mid-stream | **PASS** | in-flight answer completed (932 chunks) during the 30 s graceful stop, then reset; next prompt with the same token + stale owui-a cookie -> 200 on owui-b in **0.5 s**, 1st attempt; still signed in. Note: `systemctl stop open-webui` took **69.5 s** (graceful drain) |
| 5.B | Stop keepalived on the VIP holder | **PASS** | VIP -> owui-b and back (preempt); **0 / 36 probes failed** at 0.25 s; still signed in |
| 5.N | Stop nginx on the VIP holder (plan variant) | **PASS with a note** | ~**5.4 s** outage (3 failed probes) = track script detection (interval 2 s × fall 3); failback 0 failures. Target in the plan <3 s: tune to `interval 1, fall 2` (~2 s) if wanted. **Your call: more flap-prone** |
| 5.C | Hard power-off | not run | not in the P4 brief (A + B requested) |
| 6 | Cross-instance Socket.IO via Redis | **PASS** | Socket.IO client connected to **owui-b** (websocket transport); chat completion processed on **owui-a** bound to that session -> **63 events received on owui-b** (`response:completion` 53, `chat:completion` 5, `chat:active` 2, `chat:list` 2, `chat:outlet` 1) for the right chat_id; the chat then read and deleted via owui-b |

## Defects found and fixed (all "clearly correct"; none changes the design)

| # | Where | Defect | Fix |
|---|---|---|---|
| F1 | `configs/rehearse/00-preflight-on-app.sh` | runs as claude_admin but did `test -f` inside `/etc/open-webui` (0750 root) -> silent rc=1; also read `ENABLE_DB_MIGRATIONS` only from the common env (it now lives in `node.env`) -> owui-b would fail | `sudo -n test -f` for both files; read common then `node.env` (compose precedence) |
| F2 | `configs/rehearse/02-reset-postgres-on-db.sh` | same `test -f` on the root-only marker -> refused | `sudo -n test -f` |
| F3 | `configs/compose/owui-app/open-webui.service` | `docker compose up --abort-on-container-exit` exits **130** on a normal `systemctl stop`, so the unit shows "failed" | `SuccessExitStatus=130 143` (installed on both nodes) |
| F4 | `configs/migrate_sqlite_to_pg.py` | **apply hung, then Postgres killed it after 5 min** (OperationalError; rolled back, 0 rows). faulthandler stack: `cursor.executemany -> _pipeline.__exit__ -> wait_poll`; server `idle in transaction / ClientRead`. psycopg 3.1.17 (Ubuntu `python3-psycopg`) runs executemany in **pipeline mode** and deadlocks on multi-MB `chat` rows (largest 13.4 MB); owui-db has `idle_in_transaction_session_timeout=5min` | one `cur.execute` per row (no pipeline), same single transaction -> 18 s, 52/52 verified |
| F5 | `configs/rehearse/05-update-stored-urls.py` | checked Kali admin-only via a top-level `access_grants`, which v0.13.4 does not have -> could never pass | check `config.access_grants` (vendor `utils/access_control` `has_connection_access` line 164: missing/None/[] = admin-only) and verify on readback that **every** connection's grants are unchanged |
| F6 | Grafana `.202.80` `/opt/monitoring/nginx/conf.d/default.conf`; SonarQube `.202.76` `/etc/nginx/sites-available/sonarqube` | `/mcp` and `/mcp-rw` allowed only `10.1.0.44` -> both nodes 403 -> **cutover blocker** | coordinator-approved: `allow 10.1.0.166; allow 10.1.0.167;` after each .44 line (4 places), backups, nginx -t, reload (Grafana inside its `nginx` container). Verified: a, b **and .44** all OK (89 / 29 tools) |
| F7 | `out/kimi-testplan.md` | 4.2.1 used `get_db_context` (not in v0.13.4); remote-service allowlists were not a checklist item; MCP test ignored custom `headers` (Graylog/Grafana auth) | added step 4.2.3 with all three |
| F8 | rehearsal README step 6 / script 04 | SSH **agent forwarding into .44** (anyone with root there could use the claude_admin key while forwarded) | not used. Equivalent pipe via the workstation (`ssh .44 'sudo tar -cf - …' \| ssh .168 'sudo tar -xf -'`), same chown + manifest. Jar already copied and verified in Phase 3 |

Self-inflicted and corrected: my `mode=ro` integrity read of the staged snapshot created an empty `-wal` + `-shm` (the backup carries
WAL mode); the migrator correctly refused it. I removed them after checking the WAL was 0 bytes and the db sha unchanged. Use `immutable=1` for any read of a staged snapshot.

## Discrepancies (not fixed here)

- **.221 Ollama** returns an empty reply for `qwen3:4b-instruct` (also direct, bypassing Open WebUI). External; coordinator informed.
- **Windows Schannel curl** fails revocation on the chat certs (`CRYPT_E_REVOCATION_OFFLINE`): RequestId 198 predates the CA's
  HTTP CDP fix (OP262, memory internal-ca-int-EXAMPLE-CA), so its CDP is a `file://` URL. Browsers soft-fail; strict clients fail. Pre-existing.
  Re-issue req 198 (chat.int) to embed the HTTP CDP when convenient (req 238 should already have it).
- `CORS_ALLOW_ORIGIN='*'` warning at startup: today's `.44` setting carried over unchanged (vendor-pure; not changed here).
- Unauthenticated Hugging Face downloads on first start of each node (embedding model into the per-node cache). Works; at cutover
  both caches are already warm.

## Commands as run (secrets = `<placeholders>`)

Hosts: `S`=.44, `D`=owui-db .168, `A`=owui-a .166, `B`=owui-b .167, all `ssh -i ~/.ssh/claude_admin claude_admin@…`, remote `sudo -n`.
Helpers in `scratch/t1y/` (no secrets in any file): `p4_vault_lib.py`, `p4_db_prereq.py`, `p4_baseline.py`, `p4_token_on_a.py`, `p4_token.py`,
`p4_diag05.py`, `p4_reprocess.py`, `p4_chat.py`, `p4_tools_in_container.py`, `p4_tools_remote*.py`, `p4_rag_upload.py`, `p4_drills.py`, `p4_ws_listen.py`, `p4_ws_trigger.py`.
Reports: `p4-migrate-dryrun.txt`, `p4-migrate-apply.txt` (table/count/hash only), `baseline-pre.json`, `baseline-post.json`.

```
# prerequisites (D)
D: apt-get install -y python3-psycopg                                   -> psycopg 3.1.17
p4_db_prereq.py: Vault creds/apps/openwebui/ha-db -> stdin -> D:/etc/open-webui/migration.env (0600) PG_DSN=postgresql://openwebui:<pg_password>@127.0.0.1:5432/openwebui
   -> "connected as openwebui db openwebui public tables 0 superuser False"
D: echo "rehearsal-only: …verified 0 public tables…" > /etc/open-webui/rehearsal-only
stage: S 01 ; D 02 03 migrate_sqlite_to_pg.py ; A 00 05 06 ; B 00   (~/owui-rehearsal, 0700)
A/B: bash 00-preflight-on-app.sh a|b        -> FIRST silent rc=1 (F1) -> fixed -> "passed" both
# baseline (section 1)
p4_baseline.py pre dns   (break-glass signin from Vault creds/apps/openwebui/devnet, token only on curl stdin; --ssl-no-revoke, see discrepancies)
# 1-2 snapshot
A,B: systemctl is-active open-webui -> inactive, 0 containers
S: bash 01-snapshot-on-ollama1.sh -> "Staged …/webui-snapshot.db" (4 s); sha256 3fbce047…
scp -3 S:…/webui-snapshot.db D:…/webui-snapshot.db ; sha256 identical ; S: rm after sha check
# 3 reset
D: bash 02-reset-postgres-on-db.sh --confirm-rehearsal-reset -> FIRST refused (F2) -> fixed -> DROP/CREATE DATABASE, CREATE EXTENSION, "Reset…" ; 0 tables, vector 0.8.6
# 4 bootstrap
A: systemctl start open-webui -> /health 200 + /ready 200 at 45 s; image sha256:d5168bfb… ; alembic 9c… -> 9f6c2a8d1b43
A: systemctl stop open-webui -> unit "failed", status 130 (F3) -> SuccessExitStatus=130 143 on A and B, daemon-reload, reset-failed
D: PG alembic 9f6c2a8d1b43 == snapshot ; 54 tables (53 source incl. alembic + app-created) ; 1 auto-created admin (cleared by the migrator)
# 5 migrate
D: 03 dry-run -> FIRST "refusing snapshot with WAL/SHM" (my -wal/-shm) -> removed (WAL 0 B, sha unchanged) -> dry run 52 tables OK
D: 03 apply -> 305 s then OperationalError (F4). Diagnosed: PG log "terminating connection due to idle-in-transaction timeout";
   idle_in_transaction_session_timeout=300000 (owui-db compose); pg_stat_activity "idle in transaction | Client:ClientRead | INSERT INTO chat";
   faulthandler.dump_traceback_later(60) -> executemany -> _pipeline.__exit__ -> wait_poll
   FIX migrator: per-row cur.execute ; re-stage ; 03 apply -> 18 s, "Committed verified target", 52 x match=True
   diff dry-run vs apply planned hashes -> identical
# 6 files (no agent forwarding, F8)
S 'sudo tar -C /var/lib/open-webui/uploads -cf - .' | D 'sudo tar -C /srv/owui-uploads --no-same-owner -xf -; sudo chown -R 10055:10055 /srv/owui-uploads'   (3 s)
manifest: (cd dir; find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum) on S and D -> 96452556… both
A,B: find /srv/owui-uploads -type f | wc -l -> 78 ; jar sha 9da2e703… both
# 7 start
A: start -> /ready 200 at 30 s ; B: start -> /ready 200 at 54 s ; logs: only "Cannot connect 127.0.0.1:87xx/81xx" = old stored URLs (fixed in 8)
# 8 URLs
p4_token.py: Vault devnet + sidecars#jadx_bearer -> stdin -> A: p4_token_on_a.py signs in on 127.0.0.1:8080 -> /root/owui-p4/admin.env 0600 (OWUI_ADMIN_TOKEN, JADX_BEARER)
A: set -a; . /root/owui-p4/admin.env; python3 -I 05-update-stored-urls.py -> FIRST "ValueError" (F5) -> diag (structure only) -> fixed
A: 05 (dry) -> tool slots [7,12,13,14,16] Kali 17, terminals [0,1], Ollama slot 0 ; 05 --apply -> "Admin API readback verified" (0.6 s)
# 9 vectors
A: 06-reindex-knowledge.py --apply -> true / "metadata reindex succeeded for 1 bases" (5 s) ; pgvector 117 chunks / 3 collections
A: p4_reprocess.py -> 77 x POST /api/v1/retrieval/process/file -> {200: 77}, 633 s ; pgvector 17,706 / 80 (78 file-*)
# tests: see table; post baseline: p4_baseline.py post 10.1.0.169 ; diff -> only intended
# F6 allowlists (coordinator-approved)
.80: cp -p default.conf default.conf.bak-20261124-1055 ; sed: after each "allow 10.1.0.44;" add ".166" + ".167" lines ; docker exec nginx nginx -t -> ok ; docker exec nginx nginx -s reload
.76: cp -p sonarqube /root/sonarqube.nginx.bak-20261124-1055 ; same sed ; nginx -t ok ; systemctl reload nginx ; sites-enabled is a symlink to the edited file
verify: in-container MCP list_tools grafana 89 / sonarqube 29 from A, B and S
# cleanup
test chat deleted via B ; test upload deleted via B ; container /tmp files removed ; /tmp on hosts clean
```

## Left in place (intentional)

- D: `~/owui-rehearsal/webui-snapshot.db` (sensitive; **delete after sign-off**, the cutover takes a NEW snapshot), `/etc/open-webui/migration.env`,
  `/etc/open-webui/rehearsal-only` (**remove before production use**, or the reset script can still wipe the live DB).
- A, B: `/root/owui-p4/admin.env` (break-glass session token + JADX bearer, 0600 root). Delete after cutover verification, or sign out the token.
- Rehearsal data in Postgres/NFS: cutover re-runs reset + migrate + copy from the final snapshot (README cutover addendum).
- Backups: `.80 default.conf.bak-20261124-1055`, `.76 /root/sonarqube.nginx.bak-20261124-1055`.
