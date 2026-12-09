#!/bin/bash
# owui-pg-backup.sh - Nightly encrypted PostgreSQL backup (pg_dump -Fc only, no WAL-archive bundling) for owui-db
# OpenProject #1055 (Revision 2 — D2 ruling: Docker owui-postgres container, nightly pg_dump only, no PITR/WAL archiving).
# Run by owui-pg-backup.timer as root on owui-db (10.1.0.168).
#
# What it does:
#   1. Runs `docker exec -i -u postgres owui-postgres pg_dump -Fc -Z 6 --no-password -d openwebui`
#      (consistent MVCC snapshot including pgvector tables/indexes) and
#      `docker exec -i -u postgres owui-postgres pg_dumpall --globals-only`.
#      Note: Per OP #1055 ruling, we accept nightly pg_dump only (no continuous WAL archiving / PITR).
#   2. Validates the custom-format dump TOC with `docker exec -i -u postgres owui-postgres pg_restore --list`.
#   3. Records a MANIFEST with live row counts for user, chat, config, model, access_grant, file, knowledge
#      (and related tables) via `docker exec -i -u postgres owui-postgres psql`, plus SHA256SUMS.
#   4. Encrypts the bundle with tar | zstd | gpg --symmetric AES256 (S2K SHA512 iterated, MDC) using
#      /etc/open-webui-backup/passphrase (root 0400, tracked in Vault at creds/apps/openwebui/backup).
#   5. Verifies end-to-end decryption and archive listing before committing.
#   6. Prunes local backups older than 14 days (RETENTION_DAYS=14).
#   7. Pushes the encrypted archive + .sha256 off-host to TrueNAS2 (10.1.0.4) over DevNet L2
#      via write-only rrsync (`owui-backup@10.1.0.4`), then reads back and verifies SHA-256
#      with the read-only key (keys tracked in Vault at creds/apps/openwebui/backup-offhost).
#
# No secret values are stored in this script.

set -Eeuo pipefail
umask 077
export LC_ALL=C PATH=/usr/sbin:/usr/bin:/sbin:/bin

TAG="owui-pg-backup"
DB_NAME="${OWUI_DB_NAME:-openwebui}"
PG_CONTAINER="${OWUI_PG_CONTAINER:-owui-postgres}"
PG_USER="${OWUI_PG_USER:-postgres}"

DEST="/var/backups/open-webui/pg"
CONF="/etc/open-webui-backup"
PASSFILE="$CONF/passphrase"
RETENTION_DAYS=14
STATUS="$DEST/LAST_STATUS"
FAILMARK="$DEST/BACKUP_FAILED"
OFFHOST_STATUS="$DEST/LAST_OFFHOST_STATUS"
OFFHOST_FAILMARK="$DEST/OFFHOST_FAILED"
REMOTE="owui-backup@10.1.0.4"

STEP="init"
WORK=""
GHOME=""
OUT=""
TMP_RO=""

log() {
  logger -t "$TAG" -p "user.$1" -- "$2" || true
  if [ -t 2 ]; then echo "$TAG: $2" >&2; fi
}

cleanup() {
  if [ -n "$GHOME" ] && [ -d "$GHOME" ]; then
    gpgconf --homedir "$GHOME" --kill all >/dev/null 2>&1 || true
    rm -rf "$GHOME"
  fi
  if [ -n "$WORK" ] && [ -d "$WORK" ]; then rm -rf "$WORK"; fi
  if [ -n "$TMP_RO" ] && [ -d "$TMP_RO" ]; then rm -rf "$TMP_RO"; fi
  if [ -n "$OUT" ] && [ -f "$OUT.part" ]; then rm -f "$OUT.part"; fi
}

fail() {
  local rc=$?
  trap - ERR
  local now
  now=$(date -u +%FT%TZ)
  {
    echo "status=failed"
    echo "time=$now"
    echo "step=$STEP"
    echo "exit=$rc"
  } > "$STATUS.tmp" 2>/dev/null && mv -f "$STATUS.tmp" "$STATUS" || true
  echo "time=$now step=$STEP exit=$rc" > "$FAILMARK" 2>/dev/null || true
  log err "BACKUP FAILED at step '$STEP' (exit $rc); marker $FAILMARK"
  cleanup
  exit "$rc"
}
trap fail ERR
trap cleanup EXIT

run_psql() {
  docker exec -i -u "$PG_USER" "$PG_CONTAINER" psql -X -q "$@"
}

run_pg_dump() {
  docker exec -i -u "$PG_USER" "$PG_CONTAINER" pg_dump "$@"
}

run_pg_dumpall() {
  docker exec -i -u "$PG_USER" "$PG_CONTAINER" pg_dumpall "$@"
}

STEP="preflight"
[ "$(id -u)" -eq 0 ] || { echo "must run as root" >&2; false; }
for t in docker tar zstd gpg gpgconf sha256sum flock logger find rsync ssh stat awk; do
  command -v "$t" >/dev/null
done

docker ps --format '{{.Names}}' | grep -qx "$PG_CONTAINER" || {
  log err "PostgreSQL container $PG_CONTAINER is not running"
  false
}

[ -s "$PASSFILE" ] || { log err "passphrase file $PASSFILE missing or empty"; false; }
[ "$(stat -c '%u %a' "$PASSFILE")" = "0 400" ] || { log err "passphrase file must be root 0400"; false; }
install -d -m 0700 -o root -g root "$DEST"

STEP="lock"
exec 9>/run/owui-pg-backup.lock
flock -n 9 || { log err "another run holds /run/owui-pg-backup.lock"; false; }

TS=$(date -u +%Y%m%dT%H%M%SZ)
OUT="$DEST/owui-pg-$TS.tar.zst.gpg"
WORK=$(mktemp -d "$DEST/.work.XXXXXX")
P="$WORK/owui-pg-$TS"
mkdir -p "$P"
log info "start $TS (container=$PG_CONTAINER db=$DB_NAME)"

STEP="pg-globals"
run_pg_dumpall --globals-only > "$P/globals.sql"

STEP="pg-dump-fc"
# Custom format (-Fc) with compression level 6, consistent snapshot, includes pgvector extension & HNSW/IVFFlat indexes
run_pg_dump -Fc -Z 6 --no-password -d "$DB_NAME" > "$P/openwebui.dump"
[ -s "$P/openwebui.dump" ]

# Verify custom dump TOC readability inside container
docker exec -i -u "$PG_USER" "$PG_CONTAINER" pg_restore --list < "$P/openwebui.dump" > "$P/openwebui.toc"
[ -s "$P/openwebui.toc" ]

STEP="manifest"
{
  echo "backup=owui-pg"
  echo "time=$TS"
  echo "host=$(hostname)"
  echo "container=$PG_CONTAINER"
  echo "image=$(docker inspect --format '{{.Config.Image}}' "$PG_CONTAINER" 2>/dev/null || echo unknown)"
  echo "database=$DB_NAME"
  echo "mode=nightly-pg_dump-only"
  echo "ticket=OpenProject #1055"
  for tbl in user chat config model access_grant file knowledge chat_message chat_file model_history function tool tag note oauth_session auth; do
    cnt=$(run_psql -d "$DB_NAME" -tA -c "SELECT COUNT(*) FROM public.\"$tbl\";" 2>/dev/null || echo "absent")
    echo "rows.$tbl=$cnt"
  done
} > "$P/MANIFEST"

(cd "$P" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum) > "$P/SHA256SUMS"

STEP="encrypt"
GHOME=$(mktemp -d "$WORK/.gnupg.XXXXXX")
GPG=(gpg --homedir "$GHOME" --batch --quiet --no-tty --pinentry-mode loopback
     --passphrase-file "$PASSFILE" --no-symkey-cache)
tar -C "$WORK" -cf - "owui-pg-$TS" |
  zstd -q -T0 -10 |
  "${GPG[@]}" --symmetric --cipher-algo AES256 --s2k-mode 3 --s2k-digest-algo SHA512 \
              --s2k-count 65011712 --compress-algo none --force-mdc -o "$OUT.part"

STEP="verify-archive"
n=$("${GPG[@]}" --decrypt "$OUT.part" | zstd -dq | tar -tf - | wc -l)
[ "$n" -ge 4 ]
mv -f "$OUT.part" "$OUT"
(cd "$DEST" && sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256")
chmod 0600 "$OUT" "$OUT.sha256"

STEP="retention"
find "$DEST" -maxdepth 1 -type f \( -name 'owui-pg-*.tar.zst.gpg' -o -name 'owui-pg-*.tar.zst.gpg.sha256' \) \
     -mtime +$((RETENTION_DAYS - 1)) ! -name "$(basename "$OUT")*" -print -delete |
  while read -r f; do log info "pruned $f"; done
find "$DEST" -maxdepth 1 -name '.work.*' -mmin +360 -exec rm -rf {} + 2>/dev/null || true

STEP="status"
size=$(stat -c %s "$OUT")
sum=$(cut -d' ' -f1 "$OUT.sha256")
{
  echo "status=ok"
  echo "time=$(date -u +%FT%TZ)"
  echo "file=$OUT"
  echo "bytes=$size"
  echo "sha256=$sum"
  echo "entries=$n"
} > "$STATUS.tmp"
mv -f "$STATUS.tmp" "$STATUS"
rm -f "$FAILMARK"
log info "LOCAL BACKUP OK $OUT bytes=$size entries=$n sha256=$sum"

STEP="offhost"
if [ -s "$CONF/offhost_ed25519" ] && [ -s "$CONF/offhost_ro_ed25519" ] && [ -s "$CONF/known_hosts" ]; then
  SSHBASE=(ssh -F /dev/null -o BatchMode=yes -o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$CONF/known_hosts"
           -o GlobalKnownHostsFile=/dev/null -o IdentitiesOnly=yes -o ConnectTimeout=20 -o ServerAliveInterval=15)
  WO="${SSHBASE[*]} -i $CONF/offhost_ed25519"
  RO="${SSHBASE[*]} -i $CONF/offhost_ro_ed25519"
  N=$(basename "$OUT")

  rsync -e "$WO" --timeout=300 -t --chmod=F0600 "$OUT" "$OUT.sha256" "$REMOTE:/"
  rsize=$(rsync -e "$RO" --timeout=120 --list-only "$REMOTE:/$N" | awk 'NR==1{gsub(",","",$2); print $2}')
  [ "$rsize" = "$size" ] || { log err "offhost size '$rsize' != local $size"; false; }

  TMP_RO=$(mktemp -d "$DEST/.offhost.XXXXXX")
  rsync -e "$RO" --timeout=300 "$REMOTE:/$N" "$REMOTE:/$N.sha256" "$TMP_RO/"
  rsum=$(sha256sum "$TMP_RO/$N" | cut -d' ' -f1)
  [ "$rsum" = "$sum" ] || { log err "offhost readback hash $rsum != expected $sum"; false; }
  cmp -s "$TMP_RO/$N.sha256" "$OUT.sha256" || { log err "offhost .sha256 differs from local"; false; }

  {
    echo "status=ok"
    echo "time=$(date -u +%FT%TZ)"
    echo "file=$N"
    echo "remote=$REMOTE:/mnt/tank/open-webui-backups/open-webui/$N"
    echo "bytes=$size"
    echo "sha256=$sum"
    echo "verified=size+sha256 read back with read-only key"
  } > "$OFFHOST_STATUS.tmp"
  mv -f "$OFFHOST_STATUS.tmp" "$OFFHOST_STATUS"
  rm -f "$OFFHOST_FAILMARK"
  log info "OFFHOST OK $N bytes=$size sha256=$sum (verified read-back from TrueNAS2)"
else
  log warning "off-host SSH keys not present in $CONF; skipped off-host push"
fi
