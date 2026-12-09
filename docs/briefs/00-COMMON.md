# OP #1055 — Open WebUI to HA (Option A) — common rules for every seat

AUTHORITY: James approved this work 2026-11-23 (OpenProject #1055, Infrastructure). Coordinator = Claude session labadmin-7e on admin-ws. This is PHASE 1: DISCOVERY AND DRAFTING ONLY.

## Target design (decided)
- owui-a, owui-b: Ubuntu 24.04 VMs, Docker, Open WebUI (same vendor image/version as today, v0.13.4), haproxy + keepalived (VRRP VIP), nginx/TLS on the VIP path.
- owui-db: Ubuntu 24.04 VM, Postgres 16 + pgvector, Redis 7, MinIO (uploads).
- Same URLs: chat.int.example.internal (internal DNS -> VIP) and chat.example.com (Cloudflare tunnel origin -> VIP).
- RULING: ALL MCP/tool servers AND Ollama STAY on ollama-1 (10.1.0.44). The new Open WebUI servers reach them over the network.
- Open WebUI stays vendor-pure: no source patches, configure via env/admin settings/nginx only.

## Hard rules
1. READ-ONLY on every live host. No restarts, no config edits, no package installs, no writes to /var/lib/open-webui. Do not run a command "to see if it refuses".
2. Never attach an external sqlite3/python process to /var/lib/open-webui/webui.db (it tears down the WAL and breaks the app). If you must query, use `docker exec open-webui python3 ...` read-only, or skip it.
3. Never print, copy or write a secret value (env files, tokens, passwords, keys). Name the Vault path / env var name only. Redact by value.
4. SSH: `ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.X` (DevNet). Use `sudo -n`.
5. Your scratch dir is private: C:\Users\labadmin\Scripts\owui-ha\scratch\<your-seat>\ . Clean up anything you leave on remote hosts.
6. Deliverable = ONE markdown file at the path in your brief. Write it, then print "DONE <path>" as your last line. Facts you verified vs guesses must be labelled.
