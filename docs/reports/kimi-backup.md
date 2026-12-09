# OpenProject #1055 — Backup & Restore Design for `owui-db` (Kimi t1s)

**Authority:** James approved 2026-11-23 (OpenProject #1055, Infrastructure — Phase 1: Discovery and Drafting Only).  
**Target Host:** `owui-db` (Ubuntu 24.04 VM: PostgreSQL 16 + pgvector, Redis 7, MinIO).

---

## 1. Facts Verified vs. Recommendations / Assumptions

### Verified Facts (Live & Memory Inspection, 2026-11-23)
- **[VERIFIED] Existing Open WebUI Backup Architecture on `ollama-1` (`10.1.0.44`):**
  - Built under **OpenProject #502** (local encrypted nightly backup) and **OpenProject #503** (off-host push to TrueNAS2), running live via `/etc/systemd/system/open-webui-backup.timer` (`02:30:00 America/Denver`).
  - Uses `/usr/local/sbin/open-webui-backup` and `/usr/local/sbin/open-webui-backup-offhost`.
  - Encrypts archives with `tar | zstd -T0 -10 | gpg --symmetric --cipher-algo AES256 --s2k-mode 3 --s2k-digest-algo SHA512 --s2k-count 65011712 --force-mdc` using `/etc/open-webui-backup/passphrase` (`root:root 0400`).
  - Pushes `.tar.zst.gpg` + `.sha256` off-host to **TrueNAS2 (`10.1.0.4`)** as user `owui-backup` (uid 3006, password disabled, no SMB) into `/mnt/tank/open-webui-backups/open-webui/` (dataset `tank/open-webui-backups`, quota 20 GiB) using a **write-only `rrsync` SSH key** (`rrsync -wo -no-del -munge`), then verifies file size and full SHA-256 read-back using a separate **read-only `rrsync` SSH key** (`rrsync -ro -munge`).
  - Last live run on `ollama-1`: `2026-11-23T09:32:36Z`, `status=ok`, `open-webui-20261123T093226Z.tar.zst.gpg` (`58,238,435` bytes, 14 daily archives retained locally and off-host).
- **[VERIFIED] Current Data Footprint & Live Row Counts on `ollama-1` (`v0.13.4`):**
  - Read-only via `docker exec open-webui python3` (`mode=ro`):
    - `user`: **3**
    - `chat`: **386** (`chat_message`: **2,108**, `chat_file`: **73**)
    - `config`: **409**
    - `model`: **300** (`model_history`: **349**)
    - `access_grant`: **298**
    - `file`: **78**
    - `knowledge`: **1** (`knowledge_file`: **1**)
    - Other populated tables: `auth` (3), `chat_view_state` (4), `folder` (1), `function` (2), `function_history` (16), `group` (1), `note` (25), `oauth_session` (5), `tag` (69), `tool` (2), `tool_history` (8), `alembic_version` (1).
  - Disk footprint in `/var/lib/open-webui`: `webui.db` = **176 MB** (+ 52 MB WAL), `uploads/` = **16 MB**, `vector_db/` = **134 MB**, `cache/` = **889 MB** (excluded from backup), `jar-samples/` = **313 MB**.
- **[VERIFIED] Vault Path Structure (`creds/apps/openwebui/*` — Names & Metadata Only, No Secret Values Read):**
  - `creds/apps/openwebui/devnet` — fields: `admin_email`, `admin_password`, `created_at`, `env_file`, `host`, `image`, `ldap_bind`, `notes`, `secret_key`, `url`.
  - `creds/apps/openwebui/backup` — fields: `backups`, `cipher`, `created`, `host`, `host_file`, `passphrase`, `script`, `ticket` (OP #502).
  - `creds/apps/openwebui/backup-offhost` — fields: `created`, `host_files`, `host_key_fingerprint`, `known_hosts`, `passphrase_path`, `private_key_readonly`, `private_key_writeonly`, `public_key_readonly`, `public_key_writeonly`, `restriction_readonly`, `restriction_writeonly`, `script`, `target`, `ticket`, `user` (OP #503).
  - Related auth paths used in `/etc/open-webui/open-webui.env`:
    - `creds/infra-accounts/ad/svc-openwebui-ldap` (`LDAP_APP_PASSWORD`)
    - `creds/apps/keycloak/clients/openwebui-devnet` (`OAUTH_CLIENT_SECRET`)
  - Other keys under `creds/apps/openwebui/`: `lira-eval`, `mcp-gitlab`, `mcp-gitlab-rw`, `mcp-grafana`, `mcp-grafana-rw`, `mcp-graylog`, `mcp-openproject`, `mcp-openproject-rw`, `mcp-sonarqube`, `mcp-sonarqube-rw`, `owui-lab-admin`, `owui-lab-lira-eval`, `user-labadmin/{gitlab,grafana,graylog,openproject,sonarqube}`.

### Design Decisions & Recommendations (Phase 1 Draft)
- **[RECOMMENDED] `pg_dump -Fc` + Continuous WAL Archiving over `pgBackRest`:**
  - At current scale (~176 MB database + ~134 MB vectors = <500 MB in PostgreSQL 16), `pg_dump -Fc -Z 6` completes in <5 seconds, produces a single self-contained logical custom-format archive (`openwebui.dump`) that can be selectively or fully restored into a scratch database (`openwebui_restore_test`) on the same PostgreSQL instance with `pg_restore -d openwebui_restore_test` without spinning up a separate cluster or container.
  - Physical backup tools like `pgBackRest` operate at the cluster level (`PGDATA`) and cannot natively restore a single database alongside the live database into a scratch database on the same Postgres service without starting a separate Postgres instance on a different port/directory.
  - Combining nightly `pg_dump -Fc` (+ `pg_dumpall --globals-only`) with local `archive_command` WAL segment archiving (bundled nightly into the encrypted `.tar.zst.gpg` archive and pruned at 14 days) satisfies both **fast single-command scratch test restores** and **Point-in-Time Recovery (PITR)** with zero third-party repository daemon complexity.
- **[RECOMMENDED] Where Backups Land (Dual-Tier: Application-Level Encrypted Push to TrueNAS2 `.202.4` + Bunker Veeam `.202.22` VM Backups):**
  - **How other DevNet VMs are backed up today (Verified from memory):**
    1. **Bunker Veeam (`10.1.0.22`, Windows Server 2025, VBR 13.1.2.57):** Performs nightly VM-image backups using HotAdd / encrypted NBD proxy transport to `\\truenas2.int.example.internal\veeam-repository\Bunker\Backups` (`10.1.0.4`, DevNet L2 10G). Covers `Vault & FileShare`, `Applications` (GitLab, Grafana, OpenProject, Keycloak, InfluxDB). For example, GitLab keeps 2 days of local dumps and relies on nightly Veeam backups (OP #470).Note: `ollama-1` could *not* be snapped by Veeam because of PCI passthrough L4 GPUs (`InvalidState`), whereas `owui-db`, `owui-a`, and `owui-b` have no PCI passthrough and **can** be backed up by Bunker Veeam.
    2. **Application-Level Encrypted Push via `rrsync` to TrueNAS:** Used by `ollama-1` (`open-webui-backup-offhost` -> TrueNAS2 `10.1.0.4:/mnt/tank/open-webui-backups/open-webui/`, OP #503) and `metrics-1` (InfluxDB -> TrueNAS `10.1.2.247`, `VirtualMachines/metrics-home-backups`).
    3. **TrueNAS1 DevNet Fast Path (`fileshare-devnet.int.example.internal`, `10.1.0.94` on VLAN 55):** General user/application SMB file share (`//10.1.0.94/fileshare`, 500 GiB quota, replicated to TrueNAS2 `tank/replica/truenas-personal`). Not used for database dumps.
  - **Recommendation for `owui-db`:**
    1. **Primary Application Backup Destination:** Reuse the proven **OP #502/#503 pattern to TrueNAS2 (`10.1.0.4`)** dataset `tank/open-webui-backups` (`/mnt/tank/open-webui-backups/open-webui/`) via `owui-backup@10.1.0.4` write-only/read-only `rrsync` keys. Both `owui-db` and `truenas2` sit on **DevNet VLAN 55 L2 (`10.1.0.0/24`)** (no UDM router/IPS traversal), backup payloads are GPG-encrypted before leaving `owui-db` (TrueNAS2 never sees the passphrase), write-only `rrsync -wo -no-del` prevents a compromised VM from deleting off-host backups, and read-only `rrsync -ro` proves every nightly push by reading back and verifying the SHA-256 hash.
    2. **Secondary VM-Image Backup:** Enrol `owui-db` (and `owui-a`/`owui-b`) in the nightly **Bunker Veeam `Applications` job** (`10.1.0.22` -> TrueNAS2 `veeam-repository`) for whole-VM disaster recovery (14 restore points).

---

## 2. Backup Design Details (`owui-db`)

### 2.1 PostgreSQL 16 + `pgvector` (`openwebui` database)
- **Local Staging & Retention:** `/var/backups/open-webui/pg/owui-pg-<UTC>.tar.zst.gpg` (+ `.sha256`), mode `0600 root:root`, **14 daily backups retained** (`find -mtime +13 -delete`).
- **Schedule:** `owui-pg-backup.timer` at `02:15:00 America/Denver` daily (`Persistent=true`, `RandomizedDelaySec=5min`).
- **WAL Archiving Configuration (`/etc/postgresql/16/main/conf.d/99-owui-wal.conf`):**
  ```ini
  wal_level = replica
  archive_mode = on
  archive_command = 'test ! -f /var/lib/postgresql/16/wal_archive/%f && cp %p /var/lib/postgresql/16/wal_archive/%f'
  archive_timeout = 900
  ```
- **Nightly Payload Contents (`owui-pg-<UTC>/`):**
  - `openwebui.dump`: Custom-format dump (`pg_dump -Fc -Z 6 -d openwebui`), validated via `pg_restore --list`. Includes all relational tables, `pgvector` extension declaration, vector embeddings, and HNSW/IVFFlat index definitions.
  - `globals.sql`: Cluster roles/grants (`pg_dumpall --globals-only`).
  - `wal/`: Archived WAL segments from the last 26 hours after forcing `SELECT pg_switch_wal();`. Local `/var/lib/postgresql/16/wal_archive` retains 14 days of WAL files.
  - `MANIFEST` & `SHA256SUMS`: Live row counts (`user`, `chat`, `config`, `model`, `access_grant`, `file`, `knowledge`, etc.) and per-file SHA-256 digests inside the encrypted tarball.

### 2.2 MinIO Bucket (`openwebui`)
- **Bucket Mirroring (`owui-minio-mirror.sh`):**
  - Uses MinIO Client (`mc mirror --overwrite --remove`) with credentials sourced from `/etc/open-webui-backup/minio-mirror.env` (`root:root 0400`).
  - Mirrors `local/openwebui` (`http://127.0.0.1:9000/openwebui`) to local directory `/var/backups/open-webui/minio/mirror/openwebui` (and optionally directly to a secondary S3/MinIO target if `OWUI_MINIO_SECONDARY_TARGET` is set).
  - Packages the mirror directory + `MANIFEST` (object count and byte total) + `SHA256SUMS` into a GPG-encrypted archive `/var/backups/open-webui/minio/owui-minio-<UTC>.tar.zst.gpg` (+ `.sha256`), retains **14 daily archives**, and pushes off-host to **TrueNAS2 (`owui-backup@10.1.0.4`)** with read-only SHA-256 verification.
- **Schedule:** `owui-minio-mirror.timer` at `02:45:00 America/Denver` daily.

### 2.3 Redis 7
- Redis on `owui-db` stores ephemeral WebSocket coordination, session locks, and cache state across `owui-a` and `owui-b`. No persistent source-of-truth data lives exclusively in Redis; however, enabling standard `appendonly yes` (AOF) or default RDB snapshots in `/var/lib/redis` is covered by the nightly Bunker Veeam VM backup, and a clean Redis state is safe on DR restore.

### 2.4 Open WebUI Secret Key & Environment (`/etc/open-webui/open-webui.env`)
- Stored on `owui-a` and `owui-b` at `/etc/open-webui/open-webui.env` (`root:root 0600`).
- **Authoritative Source of Truth:** HashiCorp Vault (`https://vault.int.example.internal:8200`):
  - `creds/apps/openwebui/devnet` -> `secret_key` (`WEBUI_SECRET_KEY`), `admin_email` (`WEBUI_ADMIN_EMAIL`), `admin_password` (`WEBUI_ADMIN_PASSWORD`).
  - `creds/infra-accounts/ad/svc-openwebui-ldap` -> `password` (`LDAP_APP_PASSWORD`).
  - `creds/apps/keycloak/clients/openwebui-devnet` -> `client_secret` (`OAUTH_CLIENT_SECRET`).
  - Proposed new Vault entry `creds/apps/openwebui/ha-db` -> Postgres `openwebui` user password (`DATABASE_URL`), Redis password (`REDIS_URL`), and MinIO `openwebui` access/secret keys (`S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`).
- All 61 currently configured environment variable names on `ollama-1` (verified without reading values) are preserved, adding the HA database, Redis, and S3 storage variables for `owui-a` and `owui-b`.

---

## 3. Drafted Files Inventory

All configuration scripts, systemd units, and the restore runbook have been written (with zero secret values):

1. [owui-pg-backup.sh](file:///C:/Users/labadmin/Scripts/owui-ha/configs/backup/owui-pg-backup.sh) — Nightly `pg_dump -Fc` + globals + WAL switch/archive bundle + `MANIFEST` row counts + AES256 GPG encryption + 14-day retention + TrueNAS2 `rrsync` push and SHA-256 readback proof.
2. [owui-minio-mirror.sh](file:///C:/Users/labadmin/Scripts/owui-ha/configs/backup/owui-minio-mirror.sh) — Nightly `mc mirror` of bucket `openwebui` + AES256 GPG encrypted snapshot + 14-day retention + TrueNAS2 `rrsync` push and SHA-256 readback proof.
3. [owui-pg-backup.service](file:///C:/Users/labadmin/Scripts/owui-ha/configs/backup/owui-pg-backup.service) & [owui-pg-backup.timer](file:///C:/Users/labadmin/Scripts/owui-ha/configs/backup/owui-pg-backup.timer) — Systemd oneshot service and `02:15:00 America/Denver` timer.
4. [owui-uploads-backup.service](file:///C:/Users/labadmin/Scripts/owui-ha/configs/backup/owui-uploads-backup.service) & [owui-uploads-backup.timer](file:///C:/Users/labadmin/Scripts/owui-ha/configs/backup/owui-uploads-backup.timer) — Systemd oneshot service and `02:45:00 America/Denver` timer (replaces `owui-minio-mirror.*` per Revision 2 below).
5. [RESTORE.md](file:///C:/Users/labadmin/Scripts/owui-ha/configs/backup/RESTORE.md) — Complete restore runbook including Vault secret path index, non-destructive scratch database test-restore procedure (`openwebui_restore_test`), exact verification SQL queries (`user`, `chat`, `config`, `model`, `access_grant`, `file`, `knowledge`, `chat_message`, `oauth_session`), and full production DR restore steps.

---

## 4. Revision 2 (2026-11-23 — James's Rulings: NFS `/srv/owui-uploads`, No MinIO, Docker `pg_dump` Only)

**Superseded from Phase 1 draft above:** All MinIO/S3 mirror components (`owui-minio-mirror.*`), host-package PostgreSQL fallback, continuous WAL-archive bundling / PITR, and the `creds/apps/openwebui/ha-db` path name are superseded by this section.

### 4.1 Rulings Incorporated
1. **No MinIO — NFSv4.2 Export `/srv/owui-uploads` on `owui-db` (`10.1.0.168`):**
   - `owui-minio-mirror.sh`, `owui-minio-mirror.service`, and `owui-minio-mirror.timer` have been **deleted** from `configs/backup/`.
   - Added [owui-uploads-backup.sh](file:///C:/Users/labadmin/Scripts/owui-ha/configs/backup/owui-uploads-backup.sh), [owui-uploads-backup.service](file:///C:/Users/labadmin/Scripts/owui-ha/configs/backup/owui-uploads-backup.service), and [owui-uploads-backup.timer](file:///C:/Users/labadmin/Scripts/owui-ha/configs/backup/owui-uploads-backup.timer) (`02:45:00 America/Denver`).
   - `owui-uploads-backup.sh` copies `/srv/owui-uploads` via `rsync -a` (plus `/srv/owui-samples` automatically if present on the host, controlled by `OWUI_INCLUDE_SAMPLES=auto|1|0`), writes `MANIFEST` (file count, byte total) and `SHA256SUMS`, encrypts with `tar | zstd -T0 -10 | gpg --symmetric --cipher-algo AES256 --s2k-mode 3 --s2k-digest-algo SHA512 --s2k-count 65011712 --force-mdc` using `/etc/open-webui-backup/passphrase`, verifies decryption/listing, retains 14 daily archives in `/var/backups/open-webui/uploads/owui-uploads-<UTC>.tar.zst.gpg`, and pushes off-host to TrueNAS2 (`owui-backup@10.1.0.4`) via write-only `rrsync` with read-only SHA-256 readback verification.
2. **PostgreSQL Backup via `docker exec` into `owui-postgres` (Nightly `pg_dump -Fc` Only, No WAL Archiving):**
   - We accept nightly `pg_dump -Fc` backups only (no continuous WAL archiving / PITR). All WAL-switch and WAL-archive bundling steps have been removed from [owui-pg-backup.sh](file:///C:/Users/labadmin/Scripts/owui-ha/configs/backup/owui-pg-backup.sh).
   - `owui-pg-backup.sh` executes directly against the `owui-postgres` container (`pgvector/pgvector:0.8.6-pg16-bookworm`):
     - `docker exec -i -u postgres owui-postgres pg_dumpall --globals-only > "$P/globals.sql"`
     - `docker exec -i -u postgres owui-postgres pg_dump -Fc -Z 6 --no-password -d openwebui > "$P/openwebui.dump"`
     - `docker exec -i -u postgres owui-postgres pg_restore --list < "$P/openwebui.dump" > "$P/openwebui.toc"`
     - `docker exec -i -u postgres owui-postgres psql -X -q -d openwebui -tA -c "SELECT COUNT(*) FROM public.\"$tbl\";"`
3. **Vault Secrets Convention (`creds/apps/openwebui/*`):**
   - `creds/apps/openwebui/devnet` -> `#secret_key` (`WEBUI_SECRET_KEY`), `#admin_email`, `#admin_password`
   - `creds/apps/openwebui/postgres` -> `#superuser_password` (`POSTGRES_PASSWORD`), `#openwebui_password` (`OPENWEBUI_DB_PASSWORD`)
   - `creds/apps/openwebui/redis` -> `#password` (`REDIS_PASSWORD`)
   - `creds/apps/openwebui/sidecars` -> `#jadx_bearer` (and sidecar tokens)
   - `creds/apps/openwebui/backup` -> `#passphrase` (`/etc/open-webui-backup/passphrase`, `0400 root:root`)
   - `creds/apps/openwebui/backup-offhost` -> `#private_key_writeonly` (`offhost_ed25519`), `#private_key_readonly` (`offhost_ro_ed25519`), `#known_hosts`

### 4.2 Exact Commands for the Human Install Guide (`owui-db` `10.1.0.168`)

#### A. Install & Enable Nightly Backups on `owui-db`
```bash
# 1. Create backup directories and secret config directory (root 0700)
sudo -n install -d -m 0700 -o root -g root /etc/open-webui-backup /var/backups/open-webui /var/backups/open-webui/pg /var/backups/open-webui/uploads

# 2. Place /etc/open-webui-backup/{passphrase,offhost_ed25519,offhost_ro_ed25519,known_hosts}
#    from Vault creds/apps/openwebui/backup and creds/apps/openwebui/backup-offhost, then lock permissions:
sudo -n chown root:root /etc/open-webui-backup/passphrase /etc/open-webui-backup/offhost_ed25519 /etc/open-webui-backup/offhost_ro_ed25519 /etc/open-webui-backup/known_hosts
sudo -n chmod 0400 /etc/open-webui-backup/passphrase /etc/open-webui-backup/offhost_ed25519 /etc/open-webui-backup/offhost_ro_ed25519
sudo -n chmod 0644 /etc/open-webui-backup/known_hosts

# 3. Install scripts and systemd units
sudo -n install -m 0750 -o root -g root owui-pg-backup.sh /usr/local/sbin/owui-pg-backup.sh
sudo -n install -m 0750 -o root -g root owui-uploads-backup.sh /usr/local/sbin/owui-uploads-backup.sh
sudo -n install -m 0644 -o root -g root owui-pg-backup.service owui-pg-backup.timer owui-uploads-backup.service owui-uploads-backup.timer /etc/systemd/system/

# 4. Enable timers and run initial backup verification
sudo -n systemctl daemon-reload
sudo -n systemctl enable --now owui-pg-backup.timer owui-uploads-backup.timer
sudo -n systemctl start owui-pg-backup.service
sudo -n systemctl start owui-uploads-backup.service

# 5. Check status markers
sudo -n cat /var/backups/open-webui/pg/LAST_STATUS /var/backups/open-webui/pg/LAST_OFFHOST_STATUS
sudo -n cat /var/backups/open-webui/uploads/LAST_STATUS /var/backups/open-webui/uploads/LAST_OFFHOST_STATUS
```

#### B. Scratch Database Test-Restore Commands (`docker exec` into `owui-postgres`)
```bash
set -euo pipefail
DEST="/var/backups/open-webui/pg"
PASSFILE="/etc/open-webui-backup/passphrase"
SCRATCH_DB="openwebui_restore_test"

ARCHIVE=$(sudo -n find "$DEST" -maxdepth 1 -type f -name 'owui-pg-*.tar.zst.gpg' | sort | tail -n1)
sudo -n sh -c "cd '$DEST' && sha256sum -c '$(basename "$ARCHIVE").sha256'"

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

sudo -n docker exec -i -u postgres owui-postgres psql -X -v ON_ERROR_STOP=1 -d postgres <<SQL
DROP DATABASE IF EXISTS ${SCRATCH_DB};
CREATE DATABASE ${SCRATCH_DB} OWNER openwebui ENCODING 'UTF8' TEMPLATE template0;
\connect ${SCRATCH_DB}
CREATE EXTENSION IF NOT EXISTS vector;
SQL

sudo -n sh -c "cat '$BUNDLE_DIR/openwebui.dump' | docker exec -i -u postgres owui-postgres pg_restore --no-owner --no-privileges --exit-on-error -d '$SCRATCH_DB'"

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
SQL

sudo -n grep '^rows\.' "$BUNDLE_DIR/MANIFEST"

# Clean up scratch DB and temp dir
sudo -n docker exec -i -u postgres owui-postgres psql -X -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS ${SCRATCH_DB};"
sudo -n rm -rf "$WORK"
```

