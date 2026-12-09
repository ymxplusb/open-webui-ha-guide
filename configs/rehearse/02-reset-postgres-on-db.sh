#!/usr/bin/env bash
# Run as claude_admin on owui-db ONLY after both app services are stopped.
set -euo pipefail
if [[ "${1:-}" != '--confirm-rehearsal-reset' ]]; then
  echo 'Require --confirm-rehearsal-reset' >&2; exit 2
fi
# Phase 4 fix: /etc/open-webui is 0750 root; claude_admin cannot stat inside it, so check with sudo.
if ! sudo -n test -f /etc/open-webui/rehearsal-only; then
  echo 'Missing /etc/open-webui/rehearsal-only marker; refusing reset' >&2; exit 2
fi
if [[ ! -s /home/claude_admin/owui-rehearsal/webui-snapshot.db ]]; then
  echo 'Staged snapshot missing; refusing reset' >&2; exit 2
fi
# This resets only the disposable openwebui database; postgres, Redis and NFS are untouched.
sudo -n docker exec -i -u postgres owui-postgres psql -X -v ON_ERROR_STOP=1 -d postgres <<'SQL'
SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='openwebui' AND pid <> pg_backend_pid();
DROP DATABASE IF EXISTS openwebui;
CREATE DATABASE openwebui OWNER openwebui ENCODING 'UTF8' TEMPLATE template0;
SQL
sudo -n docker exec -i -u postgres owui-postgres psql -X -v ON_ERROR_STOP=1 -d openwebui <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT ALL ON SCHEMA public TO openwebui;
SQL
echo 'Reset disposable openwebui database and created vector extension'
