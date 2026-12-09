# Open WebUI HA (`owui-db`) — Backup & Restore Runbook (Revision 2)

**Authority:** OpenProject #1055 (Revision 2 — D2 ruling: NFS export `/srv/owui-uploads` on `owui-db`, no MinIO; nightly `pg_dump -Fc` via `docker exec` into `owui-postgres`, no WAL-archive bundling / PITR).
**Target Host:** `owui-db` (`10.1.0.168`, Ubuntu 24.04: Docker `owui-postgres` Postgres 16 + pgvector, Docker `owui-redis` Redis 7.4, host NFSv4.2 export `/srv/owui-uploads` owned by `10055:10055`).
**Off-Host Target:** TrueNAS2 (`10.1.0.4`, `/mnt/tank/open-webui-backups/open-webui/`, user `owui-backup`, write-only + read-only `rrsync`) + Bunker Veeam (`10.1.0.22`) nightly VM image backup.

---

## 1. Credential & Secret Reference (`creds/apps/openwebui/*` — Paths Only, No Values)

All secrets required for disaster recovery or test restoration follow the `creds/apps/openwebui/*` convention in HashiCorp Vault (`https://vault.int.example.internal:8200`) under the `creds/` KV v2 mount:

| Component | Vault Path (KV v2 `creds/`) | Host Path on `owui-db` / `owui-a` / `owui-b` | Key / Env Var Names |
| :--- | :--- | :--- | :--- |
| **Open WebUI Core & Break-Glass** | `creds/apps/openwebui/devnet` | `/etc/open-webui/open-webui.env` (`owui-a`, `owui-b`) | `WEBUI_SECRET_KEY` (`#secret_key`), `WEBUI_ADMIN_EMAIL` (`#admin_email`), `WEBUI_ADMIN_PASSWORD` (`#admin_password`) |
| **PostgreSQL Superuser & App Role** | `creds/apps/openwebui/ha-db` | `/opt/owui-db/secrets.env` (`owui-db`) & `/etc/open-webui/open-webui.env` (`owui-a`, `owui-b`) | `POSTGRES_PASSWORD` (`#superuser_password`), `OPENWEBUI_DB_PASSWORD` (`#openwebui_password`), `DATABASE_URL`, `PGVECTOR_DB_URL` |
| **Redis Authentication** | `creds/apps/openwebui/ha-db` | `/opt/owui-db/secrets.env` (`owui-db`) & `/etc/open-webui/open-webui.env` (`owui-a`, `owui-b`) | `REDIS_PASSWORD` (`#password`), `REDIS_URL`, `WEBSOCKET_REDIS_URL` |
| **Sidecar Bearers (JADX, etc.)** | `creds/apps/openwebui/sidecars` | `ollama-1` sidecars & Open WebUI `config` | `#jadx_bearer` |
| **Backup GPG Passphrase** | `creds/apps/openwebui/backup` | `/etc/open-webui-backup/passphrase` (`0400 root:root`) | `#passphrase` (AES256 symmetric GPG key) |
| **Off-Host TrueNAS2 SSH Keys** | `creds/apps/openwebui/backup-offhost` | `/etc/open-webui-backup/offhost_ed25519` (write-only), `/etc/open-webui-backup/offhost_ro_ed25519` (read-only), `/etc/open-webui-backup/known_hosts` | `#private_key_writeonly`, `#private_key_readonly`, `#known_hosts` |
| **LDAP Bind & Keycloak OIDC** | `creds/infra-accounts/ad/svc-openwebui-ldap` & `creds/apps/keycloak/clients/openwebui-devnet` | `/etc/open-webui/open-webui.env` (`owui-a`, `owui-b`) | `LDAP_APP_PASSWORD`, `OAUTH_CLIENT_SECRET` |

> **CRITICAL (`WEBUI_SECRET_KEY`):** Both `owui-a` (`10.1.0.166`) and `owui-b` (`10.1.0.167`) MUST share the exact `WEBUI_SECRET_KEY` stored in `creds/apps/openwebui/devnet#secret_key`. If `WEBUI_SECRET_KEY` is lost or changed during a restore, all active JWT sessions and encrypted database fields inside the `config` table become undecryptable.

---

## 2. Exact Installation Commands on `owui-db` (`10.1.0.168`)

Run these commands as `root` (or via `sudo -n`) on `owui-db` to install and enable both nightly backup jobs (`owui-pg-backup` at `02:15 America/Denver` and `owui-uploads-backup` at `02:45 America/Denver`):

```bash
# 1. Create backup directories and secret config directory (root 0700)
sudo -n install -d -m 0700 -o root -g root /etc/open-webui-backup /var/backups/open-webui /var/backups/open-webui/pg /var/backups/open-webui/uploads

# 2. Populate /etc/open-webui-backup/{passphrase,offhost_ed25519,offhost_ro_ed25519,known_hosts}
#    from Vault creds/apps/openwebui/backup and creds/apps/openwebui/backup-offhost (or copy from ollama-1),
#    and enforce root:root 0400 on secrets:
sudo -n chown root:root /etc/open-webui-backup/passphrase /etc/open-webui-backup/offhost_ed25519 /etc/open-webui-backup/offhost_ro_ed25519 /etc/open-webui-backup/known_hosts
sudo -n chmod 0400 /etc/open-webui-backup/passphrase /etc/open-webui-backup/offhost_ed25519 /etc/open-webui-backup/offhost_ro_ed25519
sudo -n chmod 0644 /etc/open-webui-backup/known_hosts

# 3. Install backup scripts and systemd units
sudo -n install -m 0750 -o root -g root owui-pg-backup.sh /usr/local/sbin/owui-pg-backup.sh
sudo -n install -m 0750 -o root -g root owui-uploads-backup.sh /usr/local/sbin/owui-uploads-backup.sh
sudo -n install -m 0644 -o root -g root owui-pg-backup.service owui-pg-backup.timer owui-uploads-backup.service owui-uploads-backup.timer /etc/systemd/system/

# 4. Reload systemd, enable timers, and trigger an immediate verification run
sudo -n systemctl daemon-reload
sudo -n systemctl enable --now owui-pg-backup.timer owui-uploads-backup.timer
sudo -n systemctl start owui-pg-backup.service
sudo -n systemctl start owui-uploads-backup.service

# 5. Verify status files
sudo -n cat /var/backups/open-webui/pg/LAST_STATUS /var/backups/open-webui/pg/LAST_OFFHOST_STATUS
sudo -n cat /var/backups/open-webui/uploads/LAST_STATUS /var/backups/open-webui/uploads/LAST_OFFHOST_STATUS
```

---

## 3. Test-Restore Procedure (Non-Destructive Scratch Database via `docker exec`)

Run this procedure after initial deployment, after any upgrade, or monthly to prove backup integrity without touching the live `openwebui` database. All PostgreSQL commands execute inside the `owui-postgres` container via `docker exec`.

### Step 3.1: Locate and Verify Latest Encrypted PostgreSQL Archive

On `owui-db` (`10.1.0.168`):

```bash
set -euo pipefail
DEST="/var/backups/open-webui/pg"
PASSFILE="/etc/open-webui-backup/passphrase"

ARCHIVE=$(sudo -n find "$DEST" -maxdepth 1 -type f -name 'owui-pg-*.tar.zst.gpg' | sort | tail -n1)
echo "Testing archive: $ARCHIVE"

# 1. Verify SHA-256 checksum of encrypted archive
sudo -n sh -c "cd '$DEST' && sha256sum -c '$(basename "$ARCHIVE").sha256'"
```

*(Optional: To pull the latest archive from TrueNAS2 off-host instead of local disk)*:
```bash
RO_SSH="ssh -F /dev/null -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/etc/open-webui-backup/known_hosts -i /etc/open-webui-backup/offhost_ro_ed25519"
sudo -n rsync -e "$RO_SSH" --list-only owui-backup@10.1.0.4:/
sudo -n install -d -m 0700 /tmp/restore-test
sudo -n rsync -e "$RO_SSH" "owui-backup@10.1.0.4:/$(basename "$ARCHIVE")" "owui-backup@10.1.0.4:/$(basename "$ARCHIVE").sha256" /tmp/restore-test/
```

### Step 3.2: Decrypt and Extract Archive to Temporary Workspace

```bash
WORK=$(sudo -n mktemp -d /var/backups/open-webui/.restore-test.XXXXXX)
GHOME=$(sudo -n mktemp -d "$WORK/.gnupg.XXXXXX")
sudo -n chmod 0700 "$WORK" "$GHOME"

sudo -n gpg --homedir "$GHOME" --batch --quiet --no-tty --pinentry-mode loopback \
    --passphrase-file "$PASSFILE" --no-symkey-cache --decrypt "$ARCHIVE" \
  | sudo -n zstd -dq | sudo -n tar -C "$WORK" -xf -

sudo -n gpgconf --homedir "$GHOME" --kill all >/dev/null 2>&1 || true
sudo -n rm -rf "$GHOME"

BUNDLE_DIR=$(sudo -n find "$WORK" -mindepth 1 -maxdepth 1 -type d | head -n1)
sudo -n sh -c "cd '$BUNDLE_DIR' && sha256sum --quiet -c SHA256SUMS"
sudo -n cat "$BUNDLE_DIR/MANIFEST"
```

### Step 3.3: Restore into Scratch Database `openwebui_restore_test` via `docker exec`

```bash
SCRATCH_DB="openwebui_restore_test"

# Drop scratch DB if leftover from a prior test, create fresh, and enable pgvector inside owui-postgres
sudo -n docker exec -i -u postgres owui-postgres psql -X -v ON_ERROR_STOP=1 -d postgres <<SQL
DROP DATABASE IF EXISTS ${SCRATCH_DB};
CREATE DATABASE ${SCRATCH_DB} OWNER openwebui ENCODING 'UTF8' TEMPLATE template0;
\connect ${SCRATCH_DB}
CREATE EXTENSION IF NOT EXISTS vector;
SQL

# Stream openwebui.dump into pg_restore inside the owui-postgres container
sudo -n sh -c "cat '$BUNDLE_DIR/openwebui.dump' | docker exec -i -u postgres owui-postgres pg_restore --no-owner --no-privileges --exit-on-error -d '$SCRATCH_DB'"
```

### Step 3.4: Verification Queries (Row Counts & Integrity Checks via `docker exec`)

Run the verification SQL query against `openwebui_restore_test` inside `owui-postgres` and compare directly against `$BUNDLE_DIR/MANIFEST` (baseline live counts from `ollama-1` as of 2026-11-23: `user=3`, `chat=386`, `config=409`, `model=300`, `access_grant=298`, `file=78`, `knowledge=1`):

```bash
sudo -n docker exec -i -u postgres owui-postgres psql -X -d "$SCRATCH_DB" -v ON_ERROR_STOP=1 <<'SQL'
SELECT table_name, row_count FROM (
    SELECT 'user'         AS table_name, COUNT(*) AS row_count, 1 AS ord FROM public."user"
    UNION ALL
    SELECT 'chat'         AS table_name, COUNT(*) AS row_count, 2 AS ord FROM public."chat"
    UNION ALL
    SELECT 'config'       AS table_name, COUNT(*) AS row_count, 3 AS ord FROM public."config"
    UNION ALL
    SELECT 'model'        AS table_name, COUNT(*) AS row_count, 4 AS ord FROM public."model"
    UNION ALL
    SELECT 'access_grant' AS table_name, COUNT(*) AS row_count, 5 AS ord FROM public."access_grant"
    UNION ALL
    SELECT 'file'         AS table_name, COUNT(*) AS row_count, 6 AS ord FROM public."file"
    UNION ALL
    SELECT 'knowledge'    AS table_name, COUNT(*) AS row_count, 7 AS ord FROM public."knowledge"
    UNION ALL
    SELECT 'chat_message' AS table_name, COUNT(*) AS row_count, 8 AS ord FROM public."chat_message"
    UNION ALL
    SELECT 'oauth_session'AS table_name, COUNT(*) AS row_count, 9 AS ord FROM public."oauth_session"
) t ORDER BY ord;

-- Verify OAuth sub linking on admin user (no secrets printed)
SELECT id, role, (oauth IS NOT NULL) AS has_oauth FROM public."user" ORDER BY role, id;

-- Verify pgvector extension is active
SELECT extname, extversion FROM pg_extension WHERE extname = 'vector';
SQL

# Compare against recorded MANIFEST row counts:
sudo -n grep '^rows\.' "$BUNDLE_DIR/MANIFEST"
```

### Step 3.5: Clean Up Scratch Database and Workspace

```bash
sudo -n docker exec -i -u postgres owui-postgres psql -X -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS ${SCRATCH_DB};"
sudo -n rm -rf "$WORK"
```

---

## 4. Full Production Disaster Recovery Procedure

Use this procedure only during an approved maintenance/outage window when restoring production `owui-db` (`10.1.0.168`). Note: We accept nightly `pg_dump -Fc` backups only (no continuous WAL archiving / PITR).

### Step 4.1: Quiesce Application Nodes (`owui-a` `.166`, `owui-b` `.167`)

```bash
for host in 10.1.0.166 10.1.0.167; do
  ssh -n -i ~/.ssh/claude_admin "claude_admin@$host" "sudo -n systemctl stop open-webui.service"
done
```

### Step 4.2: Restore PostgreSQL Database (`openwebui`) via `docker exec`

On `owui-db` (`10.1.0.168`), after decrypting the target `owui-pg-<TS>.tar.zst.gpg` archive to `$BUNDLE_DIR` as in Step 3.2:

```bash
# Optional: restore globals if rebuilding a blank PostgreSQL container
# sudo -n sh -c "cat '$BUNDLE_DIR/globals.sql' | docker exec -i -u postgres owui-postgres psql -X -v ON_ERROR_STOP=1 -d postgres"

# Recreate openwebui database and restore custom dump
sudo -n docker exec -i -u postgres owui-postgres psql -X -v ON_ERROR_STOP=1 -d postgres <<'SQL'
SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='openwebui' AND pid <> pg_backend_pid();
DROP DATABASE IF EXISTS openwebui;
CREATE DATABASE openwebui OWNER openwebui ENCODING 'UTF8' TEMPLATE template0;
\connect openwebui
CREATE EXTENSION IF NOT EXISTS vector;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT ALL ON SCHEMA public TO openwebui;
SQL

sudo -n sh -c "cat '$BUNDLE_DIR/openwebui.dump' | docker exec -i -u postgres owui-postgres pg_restore --exit-on-error -d openwebui"
```

### Step 4.3: Restore NFS Uploads (`/srv/owui-uploads` and Optional `/srv/owui-samples`)

On `owui-db` (`10.1.0.168`), decrypt the matching `owui-uploads-<TS>.tar.zst.gpg` archive and restore files with ownership `10055:10055` (`owui-uploads` user for NFS `all_squash`):

```bash
UPLOADS_ARCHIVE=$(sudo -n find /var/backups/open-webui/uploads -maxdepth 1 -type f -name 'owui-uploads-*.tar.zst.gpg' | sort | tail -n1)
UWORK=$(sudo -n mktemp -d /var/backups/open-webui/.uploads-restore.XXXXXX)
UGHOME=$(sudo -n mktemp -d "$UWORK/.gnupg.XXXXXX")
sudo -n chmod 0700 "$UWORK" "$UGHOME"

sudo -n gpg --homedir "$UGHOME" --batch --quiet --no-tty --pinentry-mode loopback \
    --passphrase-file /etc/open-webui-backup/passphrase --no-symkey-cache --decrypt "$UPLOADS_ARCHIVE" \
  | sudo -n zstd -dq | sudo -n tar -C "$UWORK" -xf -

sudo -n gpgconf --homedir "$UGHOME" --kill all >/dev/null 2>&1 || true
sudo -n rm -rf "$UGHOME"

UBUNDLE=$(sudo -n find "$UWORK" -mindepth 1 -maxdepth 1 -type d | head -n1)
sudo -n sh -c "cd '$UBUNDLE' && sha256sum --quiet -c SHA256SUMS"

# Restore /srv/owui-uploads and enforce anonuid/anongid 10055:10055
sudo -n rsync -a --delete "$UBUNDLE/owui-uploads/" /srv/owui-uploads/
sudo -n chown -R 10055:10055 /srv/owui-uploads

# Optional: if owui-samples was included in the backup and exists on host
if sudo -n test -d "$UBUNDLE/owui-samples"; then
  sudo -n install -d -m 0755 /srv/owui-samples
  sudo -n rsync -a "$UBUNDLE/owui-samples/" /srv/owui-samples/
fi

sudo -n rm -rf "$UWORK"
```

### Step 4.4: Verify Counts & Start Application Nodes (`owui-a` First, Then `owui-b`)

1. Run the verification query from Step 3.4 against `-d openwebui` and verify `find /srv/owui-uploads -type f | wc -l` matches `SELECT COUNT(*) FROM public."file";`.
2. Start `owui-a` (`10.1.0.166`) first, wait for `/ready` HTTP 200, then start `owui-b` (`10.1.0.167`):
   ```bash
   ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.166 "sudo -n systemctl start open-webui.service"
   ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.167 "sudo -n systemctl start open-webui.service"
   ```
