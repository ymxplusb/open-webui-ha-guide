# OP #1055 — chat.int Open WebUI to HA (Option A): merged build plan

Status: Phase 1 (discovery + drafts) complete 2026-11-23. Nothing built or changed. Sources: out/*.md, configs/.

## Target
| Role | IP | Host / datastore (proposed) | Runs |
|---|---|---|---|
| owui-a | 10.1.0.166 | esxi-1 / Host_1_Local | Open WebUI v0.13.4 (same digest as .44), nginx TLS, haproxy, keepalived MASTER. ENABLE_DB_MIGRATIONS=true |
| owui-b | 10.1.0.167 | esxi-2 / Host_2_Local | same, keepalived BACKUP. ENABLE_DB_MIGRATIONS=false |
| owui-db | 10.1.0.168 | vSAN (D1), verify no esxi-7 components | Postgres 16 + pgvector 0.8.7, Redis 7.4, NFS export /srv/owui-uploads (D2) |
| VIP | 10.1.0.169 | keepalived | chat.int A record moves here at cutover |
| ollama-1 | 10.1.0.44 | unchanged | Ollama + all 7 tool servers stay; new TLS ingress :8443 (owui-sidecars.int) allowlisted to .166/.167; ops-broker via chrooted SSH socket relay |

Chain: client / cloudflared -> VIP:443 nginx -> haproxy (roundrobin + secure sticky cookie, check /ready) -> owui-a|b :8080 (host network, ufw to .166/.167 only).

## Cutover facts (Kimi edge)
- Only DNS changes, same minute: DC1 A `chat.int` .202.44 -> .169 (TTL 1h -> 5 min a day ahead) AND UDM static A `chat.example.com` (id <CF_DNS_RECORD_ID>) .44 -> .169; then flush DC caches and restart cloudflared on tunnel1 .84 / tunnel2 .85 one at a time.
- Cloudflare tunnel <CF_TUNNEL_ID> ingress, Access app, WAF, Keycloak client, WEBUI_URL: unchanged.
- New nginx: two server blocks (chat + chat-public) with both int-EXAMPLE-CA certs (req 198 chat.int, req 238 chat.example.com) on both nodes; keepalived track = local nginx + haproxy active + /health (never /ready); OP1041/1051 redirects + CSP copied; 443 allowed from .84/.85.
- Rollback: both records (DC1 chat.int + UDM chat.example.com) back to .44, flush, rolling cloudflared restart; tunnel never changes. .44 left untouched until sign-off.

## Data move
- SQLite -> Postgres: owui-a v0.13.4 bootstraps the schema on empty Postgres, then `migrate_sqlite_to_pg.py` (Rick, fixed after Kimi's 3 blocker + 5 high/medium findings) copies a consistent snapshot taken inside the container, with per-table count + checksum verify. Rehearse on a snapshot first.
- Chroma -> pgvector: no converter; run Admin "Reindex Knowledge Base Vectors" on owui-a after start (embedding model unchanged).
- Uploads (16 MB) -> D2 storage; jar-samples (327 MB) per D4.
- WEBUI_SECRET_KEY: already in .44 env file; copied as-is to both nodes (no logouts, stored secrets readable).
- Stored URLs: 7 tool/terminal servers -> https://owui-sidecars.int.example.internal:8443/<svc>; Ollama idx0 -> :8443/ollama; .220/.221 unchanged; Luna per D3. Set via admin API after migration.

## Operating rules learned
- Upgrades: pg_dump, stop B, upgrade A, wait /ready, start B (no rolling upgrades; migrations unlocked).
- After changing the embedding model, reranker or MCP OAuth clients: restart both nodes.
- Pre-create pgvector extension; PGVECTOR_CREATE_EXTENSION=false; always start A before B.
- FORWARDED_ALLOW_IPS = 127.0.0.1, .166, .167.

## Build steps (after approval)
1. Recheck IPs (Registry, DNS, ping, UniFi), reserve; /deploy-vm x3; DRS anti-affinity owui-a-b-separate-hosts.
2. Fleet baseline: Registry rows, Salt baseline, Wazuh, Graylog, node_exporter, Nessus, DNS A/PTR.
3. owui-db: compose up, backups (Kimi t1s scripts) + one test restore.
4. ollama-1: add :8443 ingress + ufw + relay user (reversible; current localhost services untouched).
5. Rehearsal: snapshot .44 DB -> migrate into owui-db -> start A then B -> run Kimi t1t test plan via /etc/hosts. Wipe and repeat at cutover.
6. Cutover in James's window: stop .44 Open WebUI, final snapshot + migrate, start A, B, reindex, flip DNS, restart cloudflared, test plan, sign-off.

## Decisions for James (answered 2026-11-23)
D1 = vSAN + verify no esxi-7 components. D2 = NFS export from owui-db (James: "aren't you building a db vm?"). D3 = keep Luna. D4 = keep graylog_jars, read-only jar copy on both nodes. D5 = pending.

D1 owui-db storage: vSAN (HA restart, may land on esxi-7 slow SSDs) vs Host_3_Local (fast, no HA restart).
D2 upload storage: MinIO upstream is archived (only Chainguard image) — NFS export from owui-db vs Chainguard MinIO.
D3 Luna .50.20 Ollama backend: keep vs drop.
D4 graylog_jars tool (327 MB jar, list_dir already broken): keep with read-only copy on both nodes vs retire.
D5 cutover window (30-60 min outage).

## Open checks during build
Home LAN Ollama reachability from .166/.167; Redis tmpfs uid option; Vault paths under creds/apps/openwebui/*; relay chroot test on .44; nginx -t / haproxy -c / docker compose config -q on nodes; pgvector/Redis images <2 weeks old (pick older digests).

## Late changes (2026-11-24, from OP #1051/#1052 session labadmin-2d)
- UDM static DNS A chat.example.com -> .202.44 (id <CF_DNS_RECORD_ID>): LAN bypasses Cloudflare. CUTOVER: repoint to VIP .169 too.
- .44 nginx now has vhost chat-public (chat.example.com, int-EXAMPLE-CA req 238, to 2027-11-24) and chat.int `location /` 302s document loads to chat.example.com. New nodes must mirror both vhosts + both certs.
- Kali MCP (other session, being installed on ollama-1) goes behind :8443 at /kali; details pending.
- Kali MCP (OP #1053): mcpo OpenAPI 127.0.0.1:8791 on .44, bearer (mcpo --strict-auth, Vault creds/apps/claude-code/mcp/kali), upstream ssh mcp@kali-1 .202.23 (forced command). Registered in current OWUI as ADMINS ONLY (James); migration keeps access private and repoints to :8443/kali.
- 2026-11-24: D1 follow-up (James): owui-db stays on vSAN despite 1 data replica + 2 home components on esxi-7; MONITOR with Grafana disk-latency alert (>20 ms 10 min). Baseline sync-write 8 KB: owui-db 4.2 ms, owui-a 0.55 ms. DRS placed owui-db on esxi-6. Datastore labels: Host_2_Local is on .27, Host_3_Local on .26.
- Secrets convention: creds/apps/openwebui/* (JADX bearer moved to creds/apps/openwebui/sidecars#jadx_bearer). Backups: nightly pg_dump only (no PITR).
- 2026-11-24 ops decisions (James): Grafana .202.80 now has SMTP via relay + contact point "James email" (fg58aukm8kpvke), route op=1055,host=owui-db; Grafana container recreated once (~10 s). UniFi fixed IPs .166/.167/.168 set (VIP noted on a/b clients). Registry id 447 chat-vip "Chat VIP" .169 (change 18147). CUTOVER TODO: set fqdn on Registry 447.
