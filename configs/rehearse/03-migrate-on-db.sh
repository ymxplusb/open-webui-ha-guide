#!/usr/bin/env bash
# Run as root on owui-db with A/B stopped, snapshot and migrator staged.
set -euo pipefail
umask 077
mode="${1:-}"
if [[ "$mode" != dry-run && "$mode" != apply ]]; then
  echo 'Usage: 03-migrate-on-db.sh dry-run|apply' >&2; exit 2
fi
if [[ ! -f /etc/open-webui/rehearsal-only ]]; then
  echo 'Rehearsal marker missing' >&2; exit 2
fi
if [[ ! -f /etc/open-webui/migration.env ]]; then
  echo 'Root-only migration.env with PG_DSN missing' >&2; exit 2
fi
if [[ "$(stat -c %a /etc/open-webui/migration.env)" != 600 ]]; then
  echo 'migration.env must be mode 600' >&2; exit 2
fi
set -a
# Trusted root-owned file; PG_DSN is never printed or passed as an argument.
source /etc/open-webui/migration.env
set +a
if [[ -z "${PG_DSN:-}" ]]; then
  echo 'PG_DSN missing' >&2; exit 2
fi
snapshot=/home/claude_admin/owui-rehearsal/webui-snapshot.db
migrator=/home/claude_admin/owui-rehearsal/migrate_sqlite_to_pg.py
if [[ "$mode" == dry-run ]]; then
  python3 "$migrator" "$snapshot" --storage-mode nfs
else
  python3 "$migrator" "$snapshot" --storage-mode nfs --apply --confirm-disposable-target
fi
