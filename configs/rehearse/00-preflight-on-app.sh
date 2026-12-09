#!/usr/bin/env bash
# Run on EACH app VM after deployment, before database reset.
set -euo pipefail
node="${1:-}"
if [[ "$node" != a && "$node" != b ]]; then
  echo 'Usage: 00-preflight-on-app.sh a|b' >&2; exit 2
fi
mountpoint -q /srv/owui-uploads || { echo 'NFS upload mount missing' >&2; exit 1; }
findmnt -n -o FSTYPE /srv/owui-uploads | grep -Eq '^nfs4?$' || { echo 'Upload mount is not NFS' >&2; exit 1; }
mountpoint -q /srv/owui-samples/jar-samples && { echo 'Jar directory unexpectedly mounted over' >&2; exit 1; }
test -d /srv/owui-samples/jar-samples
# Phase 4 fix: /etc/open-webui is 0750 root, so a plain `test -f` as claude_admin failed silently (set -e, rc=1).
sudo -n test -f /etc/open-webui/open-webui.env || { echo 'open-webui.env missing' >&2; exit 1; }
sudo -n test -f /etc/open-webui/node.env || { echo 'node.env missing' >&2; exit 1; }
sudo -n python3 - "$node" <<'PY'
import sys
node = sys.argv[1]
values = {}
# Same precedence as compose env_file: common file, then node.env (node wins). Phase 4 fix: ENABLE_DB_MIGRATIONS
# lives ONLY in node.env, so reading the common file alone made owui-b fail (default 'true').
for path in ('/etc/open-webui/open-webui.env', '/etc/open-webui/node.env'):
    with open(path) as f:
        for line in f:
            if '=' in line and not line.startswith('#'):
                k, v = line.rstrip('\n').split('=', 1)
                values[k] = v
assert values.get('STORAGE_PROVIDER') == 'local', 'STORAGE_PROVIDER must be local for NFS'
assert values.get('ENABLE_DB_MIGRATIONS', 'true').lower() == ('true' if node == 'a' else 'false')
assert values.get('VECTOR_DB') == 'pgvector'
assert values.get('DATABASE_URL', '').startswith('postgresql://')
assert values.get('WEBUI_SECRET_KEY') and '${' not in values['WEBUI_SECRET_KEY']
PY
sudo -n docker compose -f /etc/open-webui/compose/compose.yaml config --format json |
  python3 -c 'import json,sys; c=json.load(sys.stdin)["services"]["open-webui"]; v=c["volumes"]; assert any(x.get("source")=="/srv/owui-uploads" and x.get("target")=="/app/backend/data/uploads" for x in v), "NFS bind missing"; assert any(x.get("source")=="/srv/owui-samples/jar-samples" and x.get("target")=="/app/backend/data/jar-samples" and x.get("read_only") for x in v), "jar read-only bind missing"'
echo "owui-$node NFS, app env, and compose preflight passed"
