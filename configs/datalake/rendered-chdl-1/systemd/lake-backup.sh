#!/usr/bin/env bash
# OP #1065 chdl-1: nightly ClickHouse BACKUP -> sha256 -> off-host push (rrsync write-only) -> read-back verify (read-only key).
# Credentials: /etc/clickhouse-backup/client.xml (backup_job, root 0600), keys offhost_ed25519 / offhost_ro_ed25519 (root 0400).
# Status: /srv/clickhouse-backups/LAST_STATUS, LAST_OFFHOST_STATUS; failure markers BACKUP_FAILED / OFFHOST_FAILED; syslog tag lake-backup.
set -euo pipefail
export LC_ALL=C PATH=/usr/sbin:/usr/bin:/sbin:/bin
D=/etc/clickhouse-backup; B=/srv/clickhouse-backups; RETENTION_DAYS=7; REMOTE=lake-backup@10.1.0.4
exec 9>/run/lake-backup.lock; flock -n 9 || { logger -t lake-backup "another run holds the lock"; exit 1; }
TS=$(date -u +%Y%m%dT%H%M%SZ); NAME="lake-$TS.zip"
log(){ logger -t lake-backup "$*"; echo "$*"; }
fail(){ log "FAILED: $*"; echo "$TS failed: $*" > "$B/LAST_STATUS"; touch "$B/BACKUP_FAILED"; exit 1; }
CH=(clickhouse-client --config-file "$D/client.xml" --format TSV)
"${CH[@]}" --query "BACKUP DATABASE siem, DATABASE net, DATABASE metrics, DATABASE ops TO Disk('backup_local', '$NAME') SETTINGS id = 'nightly-$TS'" >/dev/null || fail "BACKUP statement"
st=$("${CH[@]}" --query "SELECT status FROM system.backups WHERE id = 'nightly-$TS'") || fail "status query"
[ "$st" = BACKUP_CREATED ] || fail "status $st"
cd "$B"; sha256sum "$NAME" > "$NAME.sha256"; chown clickhouse:clickhouse "$NAME.sha256"
size=$(stat -c %s "$NAME"); echo "$TS ok $NAME $size bytes" > LAST_STATUS; rm -f BACKUP_FAILED
log "backup ok $NAME size=$size"
SSHO="-o IdentitiesOnly=yes -o BatchMode=yes -o UserKnownHostsFile=$D/known_hosts -o StrictHostKeyChecking=yes"
if rsync -t -e "ssh -i $D/offhost_ed25519 $SSHO" "$NAME" "$NAME.sha256" "$REMOTE:/" </dev/null \
   && rm -rf "$B/.verify" && mkdir -p "$B/.verify" \
   && rsync -t -e "ssh -i $D/offhost_ro_ed25519 $SSHO" "$REMOTE:/$NAME" "$REMOTE:/$NAME.sha256" "$B/.verify/" </dev/null \
   && (cd "$B/.verify" && sha256sum -c --quiet "$NAME.sha256") && cmp -s "$B/.verify/$NAME" "$B/$NAME"; then
  echo "$TS ok $NAME verified=size+sha256 read back with read-only key" > LAST_OFFHOST_STATUS; rm -f OFFHOST_FAILED
  log "offhost ok $NAME verified with read-only key"
else
  echo "$TS failed $NAME" > LAST_OFFHOST_STATUS; touch OFFHOST_FAILED; log "OFFHOST FAILED $NAME"; rm -rf "$B/.verify"; exit 2
fi
rm -rf "$B/.verify"
find "$B" -maxdepth 1 -name 'lake-*.zip*' -mtime +"$RETENTION_DAYS" -print -delete | sed 's/^/pruned local: /' | logger -t lake-backup
