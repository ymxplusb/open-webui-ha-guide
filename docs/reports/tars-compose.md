# tars-a: Docker deployment files for owui-a, owui-b, owui-db (OP #1055, Phase 1)

Seat: agent-compose (brief `briefs/tars-a-compose.md`), for coordinator labadmin-7e. Drafted files only: nothing was deployed, and every live-host command was read-only.
Labels: **[V]** verified live or in vendor source on 2026-11-23 · **[M]** checked as a yes/no match against an expected non-secret value (the value itself was never printed) · **[G]** guess or design choice, still to be proven.

## Files written (`C:/Users/labadmin/Scripts/owui-ha/configs/compose/`)
| File | What it is |
|---|---|
| `owui-db/compose.yaml` | Postgres 16 + pgvector, Redis 7.4, MinIO. Each has a healthcheck, data under `/srv/<svc>`, binds `OWUI_DB_IP` + 127.0.0.1 only, and uses `restart: unless-stopped` |
| `owui-db/initdb/01-openwebui.sh` | Runs once on an empty data dir. Creates the `openwebui` role and database and runs `CREATE EXTENSION vector`. The password is read with psql `\getenv`, so it never appears in argv |
| `owui-db/.env.template` | `OWUI_DB_IP`, for compose interpolation (not secret) |
| `owui-db/secrets.env.template` | Placeholders for POSTGRES_PASSWORD, OPENWEBUI_DB_PASSWORD, REDIS_PASSWORD, MINIO_ROOT_USER, MINIO_ROOT_PASSWORD |
| `owui-app/compose.yaml` | Open WebUI v0.13.4 at the same digest as .44, identical on owui-a and owui-b |
| `owui-app/open-webui.env.template` | All 61 names from today's env file plus 24 new HA names. Each line is tagged KEEP/CHANGED/NEW with a v0.13.4 source line |
| `owui-app/open-webui.service` | systemd unit that matches the supervision model on .44 today |

## Verified facts used [V]
- The image on .44 is `ghcr.io/open-webui/open-webui:v0.13.4@sha256:d5168bfbc28609eff5bea1b438dd864cf64d185cf6582c02244865e18385b901`. This matches both the image RepoDigests and the unit's ExecStart.
- How .44 runs it today: systemd `open-webui.service` with `Restart=always`/`RestartSec=10`, `ExecStartPre=-docker rm -f`, a foreground `docker run --rm --network host --env-file /etc/open-webui/open-webui.env`, and `ExecStop docker stop -t 30`. The container restart policy is `no`, logging is json-file with no rotation, and the compose plugin is **not installed** (Docker 29.1.3, Ubuntu 24.04.5).
- Mounts today: `/var/lib/open-webui:/app/backend/data`, `/var/log/open-webui:/app/backend/audit`, `int-EXAMPLE-CA.crt` and `oidc-ca-bundle.crt` (both read-only, both 0644).
- Env file: 0600 root, 61 names. [M] `HOST=127.0.0.1`, `PORT=8080`, `SSL_CERT_FILE=/etc/open-webui/oidc-ca-bundle.crt`, `LDAP_CA_CERT_FILE=/etc/open-webui/int-EXAMPLE-CA.crt`, `AUDIT_LOGS_FILE_PATH=/app/backend/audit/audit.log`, `ENABLE_OAUTH_PERSISTENT_CONFIG=false`. `OLLAMA_BASE_URLS` holds 3 URLs: 127.0.0.1, .50.220 and .50.221.
- The oidc CA bundle (151 certs) **contains int-EXAMPLE-CA**, checked by SHA-256 of the DER. So the `:8443` sidecar ingress cert will be trusted through `SSL_CERT_FILE`.
- `owui-sidecars.int.example.internal` **does not resolve yet** (from .44). The DNS record still has to be created.
- Data on .44: webui.db 184 MB + 54 MB WAL, vector_db 134 MB (chroma), uploads 16 MB (78 files), cache 889 MB (embedding models).
- Vendor v0.13.4: every one of the 85 names resolves in env.py, config.py, start.sh or the Dockerfile, with line numbers in the template. The one exception is `SSL_CERT_FILE`, which is not an Open WebUI variable; OpenSSL and httpx read it. Source copies are in `scratch/agent-compose/v0134-*`.

## Design decisions
1. **Host networking everywhere, not `ports:`.** A port Docker publishes is DNAT'd ahead of ufw's INPUT chain, so ufw cannot restrict it. On .44 today Open WebUI uses `--network host`, so ufw is what actually filters there.
   - App nodes: Open WebUI listens on `0.0.0.0:8080`, as the coordinator and Henry asked. ufw allows 8080 only from OWUI_A_IP and OWUI_B_IP; the rules are in the compose header.
   - DB node: each daemon binds `OWUI_DB_IP` + 127.0.0.1 itself. ufw then allows 5432, 6379 and 9000 only from the two app IPs.
2. **Supervision matches .44.** The unit keeps the name `open-webui.service`, which Henry's `owui-ops-relay.service` points to with `Before=`. It runs `docker compose up` in the foreground with `Restart=always`, and the container has `restart: "no"`. The nodes need `apt install docker-compose-v2` [G: package name not checked on a node]. The DB stack uses `restart: unless-stopped` as the brief asked, with no unit.
3. **Henry's input folded in.** Two mounts were added: `/run/owui-ops-relay:/app/backend/data/ops-socket` (his relay unit has `RuntimeDirectoryPreserve=yes`, so the bind survives relay restarts) and `/srv/owui-samples/jar-samples:/app/backend/data/jar-samples:ro`. `OLLAMA_BASE_URLS` now carries his 4 URLs in DB index order: `:8443/ollama`, .220, .221, .20. The order matters because `ollama.api_configs` is keyed by index.
4. **`FORWARDED_ALLOW_IPS` = 127.0.0.1,OWUI_A_IP,OWUI_B_IP (NEW).** It is unset today, so start.sh falls back to `*`. That was harmless while Open WebUI was bound to loopback. On 0.0.0.0 it would let any host spoof X-Forwarded-For into the audit log.
5. **Postgres connection math [V source, G sizing].** Each instance opens 3 pools: sync (db.py:452), async (db.py:529) and pgvector (pgvector.py:94).
   - Per instance: 10+5 sync, 10+5 async and 5+5 pgvector, so 40.
   - Two instances: 80.
   - Reserve 35 for migrations, backup, psql and exporters: `max_connections=120`.
   - Memory settings: shared_buffers 4GB, effective_cache_size 12GB, work_mem 16MB, maintenance_work_mem 1GB (for vector index builds), `shm_size: 1g`.
6. **Redis:** requirepass is written to a tmpfs include file, and the healthcheck uses `REDISCLI_AUTH`. The password is therefore never in argv. Also set: appendonly yes with everysec fsync, maxmemory 1gb, noeviction.
7. **Migrations:** alembic runs on every start (config.py:80), and I found no advisory lock. **Start nodes one at a time**: owui-a until healthy, then owui-b, both on first boot and on every upgrade.

## Your call (James)
1. **MinIO upstream is dead [V].** github.com/minio/minio is archived; the last community release is RELEASE.2025-10-15. `minio/minio` is gone from Docker Hub, and quay.io refuses anonymous pulls. The draft pins `cgr.dev/chainguard/minio:latest-dev@sha256:1c7e1d77…` (Chainguard publishes only latest and latest-dev, with no version tags). Options:
   - (a) Keep Chainguard MinIO.
   - (b) Use a maintained S3 server such as Garage or SeaweedFS (same S3_* variables).
   - (c) Drop S3: `STORAGE_PROVIDER=local` on a shared NFS mount of `/app/backend/data/uploads` (fileshare-devnet or vSAN FS). This is vendor-supported and needs one fewer service.
2. **Plain HTTP to MinIO, Redis and Postgres on DevNet.** Upload contents and prompts would cross the VLAN in clear text. TLS with int-EXAMPLE-CA is possible on all three but has not been drafted.
3. **luna-gpu `.50.20` as Ollama URL index 3:** keep it or disable it (Henry's plan flags this too).

## Unverified / for the next seat
- No `docker compose config` was run, because there is no Docker here and the compose plugin is not on .44. The YAML parses (PyYAML). First action on a built node: `docker compose config -q` in both directories.
- The Chainguard MinIO `-dev` variant: entrypoint path `/usr/bin/minio`, wget or curl present for the healthcheck, runs as uid 65532. Check `/srv/minio` ownership with `docker image inspect` before the first start.
- Docker accepting `uid=`/`gid=` options on the Redis tmpfs. If it doesn't, fall back to `mode=1777`.
- Vault paths `creds/apps/openwebui/*` are **proposed**. I did not look up where today's values live. Lines marked `${KEEP_TODAY_VALUE}` copy today's value unchanged.
- `PGVECTOR_INITIALIZE_MAX_VECTOR_LENGTH` is left at its default of 1536, but I did not check today's embedding model dimension. Chroma to pgvector also means re-embedding or migrating vectors (migration seat).
- Inter-VLAN reach from owui-a/b (DevNet) to .50.220, .50.221 and .50.20 on port 11434 is unchecked (also noted by Henry).
- Docker `env_file` keeps secrets readable through `docker inspect` to anyone in the docker group. That is the same exposure as today.
- Image freshness: pgvector `0.8.7-pg16-bookworm` (tag updated 2026-11-12) and redis `7.4.12-bookworm` (2026-11-05) are both under two weeks old. The digests are the Docker Hub index digests read 2026-11-23.

Nothing was left on any remote host. The scratch copies of the vendor source are in `C:/Users/labadmin/Scripts/owui-ha/scratch/agent-compose/`.

## D2 revision (2026-11-23, James: no MinIO; images at least 2 weeks old)
**Superseded by this section:** every MinIO/S3 mention above (the MinIO service, the S3_* variables, YOUR CALL #1, and the MinIO items under Unverified), and the image tags in the Verified facts.

| Change | File |
|---|---|
| MinIO service removed; header says uploads are NFS; ufw note now covers 5432, 6379 and 2049 from .166/.167 | `owui-db/compose.yaml` |
| MINIO_ROOT_* removed | `owui-db/secrets.env.template` |
| **NEW** export: `/srv/owui-uploads` rw to 10.1.0.166 and .167 only, `sync,no_subtree_check,all_squash,anonuid=10055,anongid=10055,sec=sys` | `owui-db/exports` (goes to `/etc/exports.d/owui-uploads.exports`) |
| **NEW** server and client steps: nfs-kernel-server, v4.2-only nfs.conf, owner account, ufw 2049/tcp per node, client fstab, moving the 78 existing uploads, backup | `owui-db/nfs-notes.md` |
| **NEW** fstab line: `OWUI_DB_IP:/srv/owui-uploads /srv/owui-uploads nfs nfsvers=4.2,hard,proto=tcp,timeo=600,retrans=2,noatime,nosuid,nodev,noexec,_netdev,...` | `owui-app/fstab.owui-uploads` |
| Bind `/srv/owui-uploads:/app/backend/data/uploads` added | `owui-app/compose.yaml` |
| `RequiresMountsFor=/srv/owui-uploads`, so the app never starts writing to an empty local dir | `owui-app/open-webui.service` |
| `STORAGE_PROVIDER=local` (config.py:152); all 8 S3_* lines dropped. The node needs no extra env var: UPLOAD_DIR = DATA_DIR/'uploads' (config.py:174) | `owui-app/open-webui.env.template` |

**root_squash answer: it stays ON, and no_root_squash is NOT needed.**
- Open WebUI runs as **uid 0** in the container [V]: on .44, Config.User is `0:0` and `docker exec open-webui id -u` returns 0. The vendor Dockerfile v0.13.4 has `ARG UID=0` at line 24.
- With root_squash alone, those writes would land as nobody. Instead, `all_squash,anonuid=10055,anongid=10055` maps root and every other client uid to the local `owui-uploads` account, which owns `/srv/owui-uploads`.
- This is safe because LocalStorageProvider only creates, reads, lists and deletes files, with no chown or chmod (storage/provider.py v0.13.4 lines 63-103) [V].
- uid 10055 is a guess [G]: confirm it is free on owui-db.

**Image digests, re-pinned to tags last pushed 14 or more days ago** [V, Docker Hub API 2026-11-23]:
- `pgvector/pgvector:0.8.6-pg16-bookworm@sha256:ccc6e83d6e35e931dc7c5def2022729d5a6c370318d099181995567ff1fb4d6b`, pushed 2026-08-13. The 0.8.7 tags were re-pushed 2026-11-12, which is too new.
- `redis:7.4.11-bookworm@sha256:44960b3100c48159a66d28c18b0588c193492e25f7551d60e51dd464fc3eca5b`, pushed 2026-10-21. 7.4.12 was pushed 2026-11-05, which is too new.
- The Open WebUI digest is unchanged: it is what runs on .44 today.

**D2 consequences and unverified points:**
- `hard` means upload I/O blocks while owui-db is down. owui-db (Postgres and Redis) was already a single point of failure, so this adds no new failure domain.
- NFS traffic is `sec=sys` in clear text on DevNet. krb5p was not drafted.
- I have not checked whether `file.path` rows in the migrated DB keep `/app/backend/data/uploads/...`. They should, because the container path is unchanged [G].
- `rpcbind` may still listen on 111 after a v4-only setup; mask it if nothing else needs it [G].
- None of the NFS steps have been run anywhere.

DONE C:/Users/labadmin/Scripts/owui-ha/out/tars-compose.md
