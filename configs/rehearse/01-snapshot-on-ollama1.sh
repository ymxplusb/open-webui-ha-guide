#!/usr/bin/env bash
# Run as claude_admin on ollama-1. The only reader of live webui.db is Python INSIDE open-webui.
set -euo pipefail
umask 077
stage=/home/claude_admin/owui-rehearsal
if [[ "${1:-}" == '--final' ]]; then
  snapshot_name=webui-final-snapshot.db
elif [[ $# -eq 0 ]]; then
  snapshot_name=webui-snapshot.db
else
  echo 'Usage: 01-snapshot-on-ollama1.sh [--final]' >&2; exit 2
fi
container_copy=/tmp/owui-rehearsal-${snapshot_name}
mkdir -p "$stage"
chmod 700 "$stage"
if [[ -e "$stage/$snapshot_name" ]]; then
  echo 'Snapshot already staged; remove it explicitly before another rehearsal.' >&2
  exit 1
fi
if sudo -n docker exec open-webui test -e "$container_copy"; then
  echo 'Container snapshot path already exists; inspect before retry.' >&2
  exit 1
fi
cleanup_container() { sudo -n docker exec open-webui rm -f "$container_copy" || true; }
trap cleanup_container EXIT
sudo -n docker exec open-webui python3 -c '
import os, sqlite3
import sys
os.umask(0o077)
src = sqlite3.connect("file:/app/backend/data/webui.db?mode=ro", uri=True)
dst = sqlite3.connect(sys.argv[1])
try:
    src.backup(dst, pages=1000, sleep=0.1)
finally:
    dst.close()
    src.close()
' "$container_copy"
sudo -n docker cp "open-webui:$container_copy" "$stage/$snapshot_name"
sudo -n chown claude_admin:claude_admin "$stage/$snapshot_name"
chmod 600 "$stage/$snapshot_name"
echo "Staged $stage/$snapshot_name"
