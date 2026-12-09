# Brief: Docker deployment files for owui-a, owui-b, owui-db (seat labadmin-6c)

Read 00-COMMON.md in this folder first and obey it.

Draft (files only, nothing deployed) to C:/Users/labadmin/Scripts/owui-ha/configs/compose/ :
1. owui-db/compose.yaml: postgres 16 with pgvector (official pgvector/pgvector:pg16 image, pinned by digest), redis 7 (requirepass from env file, appendonly yes), minio (pinned), each with healthchecks, data on /srv/<svc>, bound to the VM's DevNet IP only (placeholder OWUI_DB_IP), restart unless-stopped. Postgres tuned for a 4 vCPU / 16 GB VM (shared_buffers, effective_cache_size, max_connections sized for 2 Open WebUI instances incl. their pool settings).
2. owui-app/compose.yaml for owui-a and owui-b (identical): ghcr.io/open-webui/open-webui:v0.13.4 pinned by the SAME digest running on ollama-1 today (read it read-only: `ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.44 'sudo -n docker inspect open-webui --format "{{.Image}} {{.Config.Image}}"; sudo -n systemctl cat open-webui'`). Reproduce today's mounts that still apply (CA bundle for int-EXAMPLE-CA, oidc-ca-bundle) and the env-file approach. Bind 0.0.0.0:8080 restricted by ufw to the two app IPs (haproxy runs on both).
3. owui-app/open-webui.env.template: every env var NAME from today's /etc/open-webui/open-webui.env (read var NAMES only: `sudo -n sed 's/=.*/=/' /etc/open-webui/open-webui.env`), plus the HA additions: DATABASE_URL, DATABASE_POOL_SIZE/MAX_OVERFLOW, VECTOR_DB=pgvector, PGVECTOR_DB_URL, REDIS_URL, ENABLE_WEBSOCKET_SUPPORT, WEBSOCKET_MANAGER, WEBSOCKET_REDIS_URL, STORAGE_PROVIDER=s3 + S3_*, UVICORN_WORKERS=1, OLLAMA_BASE_URLS pointing at 10.1.0.44 instead of 127.0.0.1. Values = placeholders like ${VAULT:creds/apps/openwebui/...#field}. Mark each line KEEP / CHANGED / NEW.
4. systemd unit (open-webui-compose.service) or compose restart policy — match how ollama-1 runs it today.
Verify every env var name against the v0.13.4 vendor source (backend/open_webui/env.py and config.py at tag v0.13.4) and cite the line.

Deliverable summary: C:/Users/labadmin/Scripts/owui-ha/out/tars-compose.md
