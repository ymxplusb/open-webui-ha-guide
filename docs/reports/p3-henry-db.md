# #1055 Phase 3: owui-db (10.1.0.168) brought up

Seat t1y (session labadmin-14), 2026-11-24 03:15–03:30 UTC. Brief: `briefs/p3-henry-owui-db.md`. Changes only on owui-db, plus Vault `creds/apps/openwebui/ha-db`.
Inputs used as-is: `configs/compose/owui-db/{compose.yaml,initdb/01-openwebui.sh,exports}`, `configs/backup/*` (Kimi rev 2, sha256 prefixes pg `2383b8d1…`, uploads `6741dabb…`, unchanged since bundling). **No Open WebUI data loaded.**
Kimi (labadmin-6c) was told when each piece was ready: Vault path → DB+Redis → NFS.

## 1. Result

| Item | State | Evidence |
|---|---|---|
| Vault `creds/apps/openwebui/ha-db` (KV v2, v2) | **created** | Secret fields: `pg_password` (app role `openwebui`), `redis_password`, `pg_superuser_password`. Non-secret: `pg_user=openwebui`, `pg_database=openwebui`, `pg_host=10.1.0.168`, `pg_port=5432`, `redis_host`, `redis_port=6379`, `host`, `host_files`, `ticket`. Values generated inside the helper (`secrets.token_urlsafe(30)`) and never printed |
| `/srv/owui-db/{compose.yaml,.env,secrets.env,initdb/}` | deployed | dir root 0750. `secrets.env` **root 0600**, 178 bytes, keys `POSTGRES_PASSWORD OPENWEBUI_DB_PASSWORD REDIS_PASSWORD`. `.env` `OWUI_DB_IP=10.1.0.168`. initdb dir 0755 (see fixes) |
| Images | pinned digests pulled | `pgvector/pgvector:0.8.6-pg16-bookworm@sha256:ccc6e83d6e35…`, `redis:7.4.11-bookworm@sha256:44960b3100c4…` (`docker images --digests` matches compose) |
| `owui-postgres` | **running, healthy** | PostgreSQL 16.15, `vector 0.8.6` in DB `openwebui`. DB owner `openwebui`, role super=false login=true. listen `10.1.0.168,127.0.0.1`. max_connections 120, shared_buffers 4GB, scram-sha-256, data_checksums on. Init log: `CREATE ROLE / CREATE DATABASE / CREATE EXTENSION` |
| `owui-redis` | **running, healthy** | bind .168 + 127.0.0.1:6379. Unauthenticated `PING` → `NOAUTH` (control). PID 1 argv = `redis-server 10.1.0.168:6379` (no password) |
| App access from owui-a and owui-b | **verified** | Throwaway containers from the same pinned images, password on stdin: `openwebui|10.1.0.168|0.8.6|CREATE=t`. Wrong password rc=2 (control). Redis `PONG`, SET/GET/DEL ok. Containers and images removed afterwards (0 left) |
| ufw | **set** | See §2. Control from ollama-1 .44: 5432/6379/2049 all **timed out** (rc=124) |
| NFS export | **live** | `/srv/owui-uploads` owui-uploads **10055:10055 0750**. Exports .166 + .167 only `rw,sync,no_subtree_check,all_squash,anonuid=10055,anongid=10055,sec=sys` (root_squash on). nfsd versions `-3 +4 -4.0 -4.1 +4.2`. rpcbind.socket/.service + rpc-statd **masked**, port 111 gone |
| NFS client test (both nodes) | **pass** | temporary mount `vers=4.2,hard,proto=tcp,timeo=600,retrans=2,noatime,nosuid,nodev,noexec`. Write as root → client sees **10055 10055**. Read, delete, umount OK, mountpoint removed. **NFSv3 mount control fails** (rc=124) |
| Backups | **installed, enabled, run** | `/usr/local/sbin/owui-{pg,uploads}-backup.sh` 0750, 4 units. Timers 02:15 / 02:45 America/Denver (next 09:19 / 09:49 UTC). Secrets `/etc/open-webui-backup/{passphrase,offhost_ed25519,offhost_ro_ed25519}` root 0400, `known_hosts` 0644, 0 CR bytes. Keys match Vault public halves (`X6mKX/tSLLNA…` wo, `7XSp6+CjPFPt…` ro). known_hosts `SHA256:ctFrqcMtVMre…` matches Vault |
| First backups | **ok + off-host verified** | pg `owui-pg-20261124T032812Z` (2131 B) and uploads `owui-uploads-20261124T032817Z` (415 B, 0 files): `status=ok`; off-host `verified=size+sha256 read back with read-only key` on TrueNAS2 |
| Test restore | **pass** | §3 |

## 2. `ufw status numbered` (owui-db, final)
```
[ 1] 22/tcp                     ALLOW IN    Anywhere
[ 2] 9100/tcp                   ALLOW IN    10.1.0.80             # Prometheus node exporter
[ 3] 5432/tcp                   ALLOW IN    10.1.0.166            # owui-a postgres (OP 1055)
[ 4] 6379/tcp                   ALLOW IN    10.1.0.166            # owui-a redis (OP 1055)
[ 5] 2049/tcp                   ALLOW IN    10.1.0.166            # owui-a nfs (OP 1055)
[ 6] 5432/tcp                   ALLOW IN    10.1.0.167            # owui-b postgres (OP 1055)
[ 7] 6379/tcp                   ALLOW IN    10.1.0.167            # owui-b redis (OP 1055)
[ 8] 2049/tcp                   ALLOW IN    10.1.0.167            # owui-b nfs (OP 1055)
[ 9] 22/tcp (v6)                ALLOW IN    Anywhere (v6)
```
Listeners: 2049, 22, 5432/6379 (.168 + lo), 9100, plus 2 high ephemeral `rpc.mountd` ports that ufw drops.

## 3. Backup → restore proof
An empty DB proves little, so a **temporary canary** was used: schema `restore_canary_1055` in `openwebui`, 500 rows with a `vector(3)` column and an HNSW index.
1. live `count:md5` = `500:<CF_ID_2>`
2. `systemctl start owui-pg-backup` → `owui-pg-20261124T032857Z.tar.zst.gpg` ok
3. `sha256sum -c` OK. gpg decrypt | zstd | tar → bundle `SHA256SUMS` OK. MANIFEST image = pinned digest, mode nightly-pg_dump-only
4. scratch DB `openwebui_restore_test` + `pg_restore --no-owner --no-privileges --exit-on-error` → restored `500:<CF_ID_2>` → **RESTORE VERIFIED live == restored**. `vector 0.8.6`, HNSW index `t_emb_idx` restored, nearest-neighbour query returns id 10 (correct)
5. Control: one byte flipped in a copy of the dump → checksum differs (detected)
6. Cleanup: scratch DB dropped, canary schema dropped. Live DB: schemas = `public` only, 0 tables. Databases: openwebui, postgres, template0/1. Workspace removed. **Clean backup `owui-pg-20261124T032903Z` taken, off-host verified**
- Note: archive `owui-pg-20261124T032857Z` (local and TrueNAS2) contains the throwaway canary only, no user data. The write-only rrsync key can't delete, so it ages out under the 14-day retention.
- The uploads archive had 0 files to restore (export is empty). Its restore path is the same gpg/zstd/tar chain and gets exercised at the rehearsal.

## 4. Deviations, fixes, findings
1. **Vault path naming.** The brief says `creds/apps/openwebui/ha-db`, which is what's used. `configs/compose/owui-db/secrets.env.template` and `configs/backup/RESTORE.md` §1 still name `creds/apps/openwebui/postgres` and `.../redis`; **those docs should point at `ha-db`** (Kimi told). Added field **`pg_superuser_password`**: the brief listed two fields, but the stack needs the Postgres superuser password too. It lives only on owui-db.
2. **initdb dir permissions.** Staged as 0750 root, which the image's init step (runs as postgres uid 999) can't read. Changed to 0755 before first start. The script holds no secrets.
3. **CRLF from my Vault helper.** Python text-mode stdout on Windows turned `\n` into `\r\n` in the two multi-line private keys (`ssh-keygen` reported "not a key file"). Fixed the helper to write raw bytes and reinstalled all four backup files. Verified 0 CR bytes, keys parse, fingerprints match Vault. Single-line values (DB/Redis passwords, passphrase) contain no newline and were never affected; the successful logins confirm it.
4. **`/etc/exports.d` doesn't exist on Ubuntu 24.04.** The NFS setup script now creates it (and `/etc/nfs.conf.d`).
5. **Host uid 999 = `salt`, gid 999 = `systemd-journal`.** The container uid/gid for Postgres/Redis data is 999 per the image, so `/srv/postgres/data` and `/srv/redis/data` list as `salt:systemd-journal 0700` on the host. Cosmetic: the salt user can't use it, since salt-minion runs as root anyway. Worth knowing when reading `ls -l`.
6. **Hardening option, not done:** pg_hba ends with the image default `host all all all scram-sha-256`. ufw is the network filter. For defence in depth, a later change could pin it to `.166/.167/127.0.0.1`.
7. **Both containers read the whole `secrets.env`** (compose design: shared env_file), so Redis's environment also holds the PG passwords. Splitting into per-service files is a small later hardening step.
8. Not done (not asked): a reboot test of the stack + NFS ordering. `restart: unless-stopped`, docker and nfs-server are enabled.

## 5. Rollback
`cd /srv/owui-db && docker compose down` (add `-v` none; data is bind-mounted in `/srv/postgres`, `/srv/redis`). Then:
- `rm -f /etc/exports.d/owui-uploads.exports /etc/nfs.conf.d/50-owui-v4.2-only.conf && exportfs -ra`
- `systemctl unmask rpcbind.socket rpcbind.service rpc-statd.service`
- `ufw delete` rules 3–8
- `systemctl disable --now owui-pg-backup.timer owui-uploads-backup.timer`
- Vault `creds/apps/openwebui/ha-db`: soft-delete

Deploy artifacts are kept in `/root/owui-db-bundle-1055/` (no secrets).

## 6. Commands as run (secrets as `<placeholders>`)
Helper on admin-ws: `scratch/t1y/vaultkv.py` (claude.admin LDAP login via `~/.claude/tools/vault/claude_cred.py`, token revoked on exit). It prints field names only, and its `get` writes raw bytes to a pipe and refuses a TTY.

### 6.1 Vault (step 1)
```bash
python vaultkv.py list apps/openwebui/                    # backup, backup-offhost, devnet, sidecars, ... (no ha-db)
python vaultkv.py fields apps/openwebui/backup            # passphrase present (OP #502)
python vaultkv.py fields apps/openwebui/backup-offhost    # wo/ro keys present (OP #503); restrictions = restrict,command=rrsync (no from=)
python vaultkv.py gen apps/openwebui/ha-db pg_password redis_password pg_superuser_password   # 200 written version 1
printf '%s' '{"pg_user":"openwebui",...,"ticket":"OpenProject #1055"}' | python vaultkv.py put apps/openwebui/ha-db   # version 2
```

### 6.2 Stage files and secrets (step 1)
```bash
tar --force-local -C configs -cf owui-db-bundle.tar compose/owui-db/{compose.yaml,initdb/01-openwebui.sh,exports} backup/*.sh backup/*.service backup/*.timer
#   FIX: without --force-local / a /c/ path, GNU tar read "C:" as a remote host
scp owui-db-bundle.tar db-stage.sh render-secrets.sh claude_admin@10.1.0.168:/tmp/
ssh ... 'sudo -n bash /tmp/db-stage.sh'
#   install -d -m 0750 /srv/owui-db /srv/owui-db/initdb; install compose.yaml (0640), initdb/01-openwebui.sh (0755);
#   .env OWUI_DB_IP=10.1.0.168; install -d -m 0700 -o 999 -g 999 /srv/postgres/data /srv/redis/data
ssh ... 'sudo -n chmod 0755 /srv/owui-db/initdb'          # FIX (see §4.2)
{ python vaultkv.py get apps/openwebui/ha-db pg_superuser_password; echo; \
  python vaultkv.py get apps/openwebui/ha-db pg_password; echo; \
  python vaultkv.py get apps/openwebui/ha-db redis_password; echo; } \
  | ssh claude_admin@10.1.0.168 'sudo -n bash /tmp/render-secrets.sh'
#   -> root:root 600 178 bytes /srv/owui-db/secrets.env ; keys POSTGRES_PASSWORD OPENWEBUI_DB_PASSWORD REDIS_PASSWORD
```

### 6.3 Compose up (step 2)
```bash
ssh ... 'sudo -n bash -c "cd /srv/owui-db && docker compose config -q && docker compose pull -q && docker images --digests"'
#   compose-config-OK; listen_addresses=10.1.0.168,127.0.0.1; digests ccc6e83d.../44960b31... match
#   (FIX: `cd /srv/owui-db` as claude_admin -> Permission denied; run the whole thing inside sudo bash -c)
ssh ... 'sudo -n bash -c "cd /srv/owui-db && docker compose up -d"'   # wait loop on .State.Health.Status -> healthy/healthy
ssh ... 'sudo -n bash /tmp/db-verify.sh'
#   ss listeners; psql: vector 0.8.6, owner openwebui, super=false; settings; pg_hba;
#   PGPASSWORD= psql -w -h 127.0.0.1 -U openwebui -> rc=2 (control); redis-cli ping -> NOAUTH (control); /proc/1/cmdline has no secret
```

### 6.4 ufw (step 4)
```bash
ufw allow from 10.1.0.166 to any port 5432 proto tcp comment 'owui-a postgres (OP 1055)'   # + 6379, 2049; same for .167
ufw status numbered
ssh claude_admin@10.1.0.44 'timeout 5 bash -c "</dev/tcp/10.1.0.168/<port>"'          # 5432/6379/2049 -> rc=124 (blocked)
```

### 6.5 App-node access test (step 2)
```bash
scp client-test.sh claude_admin@<.166|.167>:/tmp/
{ python vaultkv.py get apps/openwebui/ha-db pg_password; echo; python vaultkv.py get apps/openwebui/ha-db redis_password; echo; } \
  | ssh claude_admin@<node> 'sudo -n bash /tmp/client-test.sh'
#   docker run --rm -i --network host <pgvector digest> sh -c 'IFS= read -r PGPASSWORD; export PGPASSWORD; psql -w -h 10.1.0.168 -U openwebui -d openwebui -c "select current_user, inet_server_addr(), <vector ver>, has_database_privilege(..CREATE)"'
#     -> openwebui|10.1.0.168|0.8.6|t ; wrong password rc=2
#   docker run --rm -i --network host <redis digest> sh -c 'IFS= read -r REDISCLI_AUTH; export REDISCLI_AUTH; redis-cli -h 10.1.0.168 ping/set/get/del'
#     -> PONG OK ok 1 ; then docker rmi both images; 0 test containers left
#   RETRY: first run's SQL used unquoted '@' concatenation -> syntax error AFTER successful auth; query fixed and rerun
```

### 6.6 NFS (step 3)
```bash
ssh ... 'sudo -n bash /tmp/nfs-setup.sh'
#   groupadd -g 10055 owui-uploads; useradd -r -u 10055 -g 10055 -d /nonexistent -s /usr/sbin/nologin owui-uploads
#   install -d -m 0750 -o owui-uploads -g owui-uploads /srv/owui-uploads
#   install -d -m 0755 /etc/exports.d /etc/nfs.conf.d          # FIX: /etc/exports.d absent on first run
#   install exports -> /etc/exports.d/owui-uploads.exports
#   /etc/nfs.conf.d/50-owui-v4.2-only.conf: [nfsd] vers3=n vers4.0=n vers4.1=n vers4.2=y
#   systemctl restart nfs-server; exportfs -ra; exportfs -v; cat /proc/fs/nfsd/versions -> -3 +4 -4.0 -4.1 +4.2
systemctl list-dependencies --reverse rpcbind.socket rpcbind.service   # nfs-server, rpc-statd only
systemctl stop rpc-statd rpcbind.socket rpcbind.service; systemctl mask rpcbind.socket rpcbind.service rpc-statd.service; systemctl restart nfs-server
#   -> nfs-server active, rpcbind inactive+masked, :111 gone, exports still 2
ssh claude_admin@<.166|.167> 'sudo -n bash /tmp/nfs-client-test.sh'
#   mount -t nfs -o nfsvers=4.2,hard,proto=tcp,timeo=600,retrans=2,noatime,nosuid,nodev,noexec 10.1.0.168:/srv/owui-uploads /mnt/owui-nfs-test-1055
#   write as root -> ls -ln 10055 10055; read; rm; umount; rmdir; control: mount -o nfsvers=3 -> rc=124
```

### 6.7 Backups (step 5)
```bash
ssh ... 'sudo -n install -d -m 0700 -o root -g root /etc/open-webui-backup /var/backups/open-webui{,/pg,/uploads}'
python vaultkv.py get apps/openwebui/backup passphrase \
  | ssh claude_admin@10.1.0.168 "sudo -n install -m 0400 -o root -g root /dev/stdin /etc/open-webui-backup/passphrase"
#   same for backup-offhost#private_key_writeonly -> offhost_ed25519 (0400), #private_key_readonly -> offhost_ro_ed25519 (0400),
#   #known_hosts -> known_hosts (0644)
#   FIX: first pass wrote CRLF into the keys (§4.3); helper now writes bytes; reinstalled; tr -cd '\r' | wc -c = 0 on all four
ssh-keygen -y -f offhost_ed25519 | ssh-keygen -lf -   # == fingerprint of Vault public_key_writeonly (X6mKX...); ro likewise (7XSp6...)
install -m 0750 owui-pg-backup.sh owui-uploads-backup.sh /usr/local/sbin/; install -m 0644 *.service *.timer /etc/systemd/system/
systemctl daemon-reload; systemctl enable --now owui-pg-backup.timer owui-uploads-backup.timer
systemctl start owui-pg-backup.service; systemctl start owui-uploads-backup.service     # rc=0 both
cat /var/backups/open-webui/{pg,uploads}/LAST_STATUS /var/backups/open-webui/{pg,uploads}/LAST_OFFHOST_STATUS   # status=ok x4, verified read-back
ssh ... 'sudo -n bash /tmp/restore-test.sh'      # §3: canary -> backup -> sha256 -> decrypt -> pg_restore scratch -> compare -> control -> cleanup -> clean backup
```

DONE C:\Users\labadmin\Scripts\owui-ha\out\p3-henry-db.md
