#!/bin/bash
# owui-uploads-backup.sh - Nightly encrypted backup of /srv/owui-uploads (and optional /srv/owui-samples) on owui-db
# OpenProject #1055 (Revision 2 — D2 ruling: NFS export /srv/owui-uploads on owui-db, no MinIO).
# Run by owui-uploads-backup.timer as root on owui-db (10.1.0.168).
#
# What it does:
#   1. Copies /srv/owui-uploads (the NFSv4.2 export mounted by owui-a and owui-b at /srv/owui-uploads
#      and bound into the Open WebUI containers at /app/backend/data/uploads) into a staging directory
#      using rsync -a.
#   2. Optionally includes /srv/owui-samples if present on the host (or when OWUI_INCLUDE_SAMPLES=1).
#   3. Writes a MANIFEST (file count, byte total, timestamp) and SHA256SUMS for every file.
#   4. Packages and encrypts the archive (`owui-uploads-<UTC>.tar.zst.gpg` + `.sha256`) with
#      tar | zstd | gpg --symmetric AES256 (S2K SHA512 iterated, MDC) using /etc/open-webui-backup/passphrase
#      (root 0400, tracked in Vault at creds/apps/openwebui/backup).
#   5. Verifies end-to-end decryption and archive listing before committing, and prunes local archives > 14 days.
#   6. Pushes the encrypted archive + .sha256 off-host to TrueNAS2 (`owui-backup@10.1.0.4`) via
#      write-only rrsync and verifies full SHA-256 read-back with the read-only key
#      (tracked in Vault at creds/apps/openwebui/backup-offhost).
#
# No secret values are stored in this script.

set -Eeuo pipefail
umask 077
export LC_ALL=C PATH=/usr/sbin:/usr/bin:/sbin:/bin

TAG="owui-uploads-backup"
UPLOADS_DIR="${OWUI_UPLOADS_DIR:-/srv/owui-uploads}"
SAMPLES_DIR="${OWUI_SAMPLES_DIR:-/srv/owui-samples}"
INCLUDE_SAMPLES="${OWUI_INCLUDE_SAMPLES:-auto}" # auto | 1 | 0

CONF="/etc/open-webui-backup"
PASSFILE="$CONF/passphrase"
DEST="/var/backups/open-webui/uploads"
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
  log err "UPLOADS BACKUP FAILED at step '$STEP' (exit $rc); marker $FAILMARK"
  cleanup
  exit "$rc"
}
trap fail ERR
trap cleanup EXIT

STEP="preflight"
[ "$(id -u)" -eq 0 ] || { echo "must run as root" >&2; false; }
for t in rsync tar zstd gpg gpgconf sha256sum flock logger find ssh stat awk du; do
  command -v "$t" >/dev/null
done
[ -d "$UPLOADS_DIR" ] || { log err "uploads directory $UPLOADS_DIR does not exist"; false; }
[ -s "$PASSFILE" ] || { log err "passphrase file $PASSFILE missing or empty"; false; }
[ "$(stat -c '%u %a' "$PASSFILE")" = "0 400" ] || { log err "passphrase file $PASSFILE must be root 0400"; false; }

install -d -m 0700 -o root -g root "$DEST"

STEP="lock"
exec 9>/run/owui-uploads-backup.lock
flock -n 9 || { log err "another run holds /run/owui-uploads-backup.lock"; false; }

TS=$(date -u +%Y%m%dT%H%M%SZ)
OUT="$DEST/owui-uploads-$TS.tar.zst.gpg"
WORK=$(mktemp -d "$DEST/.work.XXXXXX")
P="$WORK/owui-uploads-$TS"
mkdir -p "$P/owui-uploads"
log info "start $TS uploads_dir=$UPLOADS_DIR"

STEP="copy-uploads"
rsync -a "$UPLOADS_DIR/" "$P/owui-uploads/"

samples_included="no"
if [ "$INCLUDE_SAMPLES" = "1" ] || { [ "$INCLUDE_SAMPLES" = "auto" ] && [ -d "$SAMPLES_DIR" ]; }; then
  if [ -d "$SAMPLES_DIR" ]; then
    STEP="copy-samples"
    mkdir -p "$P/owui-samples"
    rsync -a "$SAMPLES_DIR/" "$P/owui-samples/"
    samples_included="yes"
  fi
fi

STEP="manifest"
upload_count=$(find "$P/owui-uploads" -type f | wc -l)
upload_bytes=$(du -sb "$P/owui-uploads" | awk '{print $1}')
{
  echo "backup=owui-uploads"
  echo "time=$TS"
  echo "host=$(hostname)"
  echo "uploads_dir=$UPLOADS_DIR"
  echo "files=$upload_count"
  echo "bytes=$upload_bytes"
  echo "samples_included=$samples_included"
  echo "ticket=OpenProject #1055"
} > "$P/MANIFEST"

(cd "$P" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum) > "$P/SHA256SUMS"

STEP="encrypt"
GHOME=$(mktemp -d "$WORK/.gnupg.XXXXXX")
GPG=(gpg --homedir "$GHOME" --batch --quiet --no-tty --pinentry-mode loopback
     --passphrase-file "$PASSFILE" --no-symkey-cache)
tar -C "$WORK" -cf - "owui-uploads-$TS" |
  zstd -q -T0 -10 |
  "${GPG[@]}" --symmetric --cipher-algo AES256 --s2k-mode 3 --s2k-digest-algo SHA512 \
              --s2k-count 65011712 --compress-algo none --force-mdc -o "$OUT.part"

STEP="verify-archive"
n=$("${GPG[@]}" --decrypt "$OUT.part" | zstd -dq | tar -tf - | wc -l)
[ "$n" -ge 2 ]
mv -f "$OUT.part" "$OUT"
(cd "$DEST" && sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256")
chmod 0600 "$OUT" "$OUT.sha256"

STEP="retention"
find "$DEST" -maxdepth 1 -type f \( -name 'owui-uploads-*.tar.zst.gpg' -o -name 'owui-uploads-*.tar.zst.gpg.sha256' \) \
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
  echo "files=$upload_count"
  echo "uploads_bytes=$upload_bytes"
  echo "samples_included=$samples_included"
  echo "archive_bytes=$size"
  echo "sha256=$sum"
} > "$STATUS.tmp"
mv -f "$STATUS.tmp" "$STATUS"
rm -f "$FAILMARK"
log info "LOCAL UPLOADS BACKUP OK $OUT files=$upload_count archive_bytes=$size sha256=$sum"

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
